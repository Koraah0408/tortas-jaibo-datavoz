"""Agente Orquestador (supervisor): transcribe, clasifica la intención, resuelve el contexto,
valida cada paso de los especialistas, decide reintentos y actualiza la memoria."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from ..basedatos import resumen_ventas
from ..config import obtener_config
from ..herramientas import detectar_alertas_tool, exportar_reporte_tool, transcribir_voz_tool
from ..llm import ErrorLLM, invocar_llm
from ..herramientas.recordatorio import es_recordatorio
from ..seguridad import es_intencion_peligrosa
from ..utilidades import normalizar
from . import prompts
from .base import EstadoDataVoz, contexto_para_prompt, historial_para_prompt, nodo
from .asesor_negocio import ANALISIS
from .revision_sql import revisar_semantica

INTENCIONES = {"consulta_datos", "reporte", "limpieza_datos", "conversacion", "fuera_de_alcance", "peligrosa"}

RESPUESTA_PELIGROSA = ("No puedo hacer eso: DataVoz solo tiene permiso para **leer** tus datos, nunca para "
                       "borrarlos, modificarlos ni agregar registros. Si quieres, puedo ayudarte a analizarlos; "
                       "por ejemplo: «¿Qué productos se vendieron más en diciembre?» o «¿Cuánto vendí por mes?».")

_PATRON_REPORTE = re.compile(r"\b(genera|generar|exporta|exportar|descarga|descargar|crea|crear|hazme|haz|dame|"
                             r"quiero)\b.*\b(reporte|informe|pdf)\b|\b(reporte|informe)\s+(pdf|de la sesion)\b")
# El PDF de la CONVERSACIÓN solo si la nombra; «reporte de ventas del 18» es el reporte de ventas de ese día
_PATRON_CONVERSACION = re.compile(r"\b(conversacion|sesion|chat|platica|preguntas que (te )?hice)\b")
_PATRON_REPORTE_VENTAS = re.compile(r"\b(reporte|informe|resumen|corte|pdf)\b")


# Preguntas de gerente: finanzas, estrategia y decisiones abiertas del negocio (van directo al Gerente).
# No se usan si la pregunta es de pan, compras, canales, promociones o reportes: esas tienen su herramienta.
_PATRON_GERENTE = re.compile(
    r"\bpunto de equilibrio\b|\bestado de resultados\b|\butilidad(es)?\b|\bcuanto (es lo que )?gano\b|"
    r"\bganancia(s)? (real|reales|neta|netas|de verdad|del negocio|del mes|al mes)\b|\bcuanto me queda (libre|de ganancia|al mes)\b|"
    r"\b(es|sera) rentable (el|mi) negocio\b|\bfood ?cost\b|\bcosto de (mis|las|cada) (tortas|recetas|platillos)\b|"
    r"\bcuanto me cuesta (hacer|preparar)\b|\bmargen (de ganancia|del negocio|de cada)\b|\bingenieria de menu\b|"
    r"\b(quitar|quito|saco|sacar) del menu\b|\bque (platillo|producto)s? (quito|debo quitar|le quito)\b|"
    r"\b(subir|subo|subirle|aumentar|aumento|bajar|bajo|bajarle) (el|los|mis|un poco (el|los)) precios?\b|"
    r"\b(subir|subo|subirle|subimos|aumentar|aumentarle|bajar|bajarle) (le )?(\$ ?\d+|\d+ ?(pesos|%|por ?ciento))(?!\w)|"
    r"\bflujo de (efectivo|caja)\b|\bfondo de emergencia\b|\bahorr(ar|o)\b|\bprestamo\b|\bfinanciamiento\b|"
    r"\bcredito (bancario|del banco)\b|\binvert(ir|irle)\b|\binversion\b|\bsucursal\b|\bcontratar\b|"
    r"\b(otro|mas) (empleado|trabajador|ayudante)\b|\bsueldos?\b|\bnomina\b|\brenta del local\b|\bimpuestos?\b|"
    r"\bresico\b|\bsat\b|\bregimen fiscal\b|\bcomo (va|anda|esta|vamos con) (el|mi) negocio\b|\bcomo vamos\b|"
    r"\bsalud (financiera )?del negocio\b|\bdiagnostico\b|\bestrategia\b|\bplan de negocio\b|"
    r"\b(abrir|abro|cerrar|cierro|descansar) (los|el) (lunes|martes|miercoles|jueves|viernes|sabados?|domingos?)\b|"
    r"\bgerente\b|\basesor(ia)? (financier[oa]|de negocios?)\b|\bpor que (bajaron|bajan|estan bajando|cayeron) (mis |las )?ventas\b")
_PATRON_NO_GERENTE = re.compile(r"\b(promo\w*|combo\w*|oferta\w*|pan|panes|compras?|lista|reporte|corte|didi|rappi|"
                                r"apps?|comision\w*|canal\w*)\b")


def es_pregunta_de_gerente(pregunta: str) -> bool:
    """Pregunta abierta de finanzas o estrategia que no tiene una herramienta propia (pan, compras, canales…)."""
    t = normalizar(pregunta)
    return bool(_PATRON_GERENTE.search(t)) and not _PATRON_NO_GERENTE.search(t)


# Preguntas ambiguas: «¿qué se vendió más?» no dice si en piezas o en dinero → se pregunta antes de consultar
_SUJETO_AMBIGUO = re.compile(r"^\s*(que|cual|cuales)\s+(cosa\s+|cosas\s+)?(se\s+)?(vend\w*)\s+(mas|menos)\b")
_SUJETO_CANAL = re.compile(r"^\s*(que|cual|en que)\s+(canal|app|aplicacion|dia|mes|hora|sucursal)\s+(se\s+)?(vend\w*)\s+(mas|menos)\b")
_METRICA_DICHA = re.compile(r"\b(pieza|piezas|unidades|cantidad|dinero|pesos|cobr\w*|ingreso\w*|ganancia\w*|monto|"
                            r"orden|ordenes|pedido|pedidos|ticket|tickets|tortas)\b|\$")
ACLARACIONES = {
    "producto": "¿Lo quieres en **piezas vendidas** o en **dinero**? Respóndeme «en piezas» o «en dinero».",
    "canal": "¿Lo quieres en **dinero** o en **número de órdenes**? Respóndeme «en dinero» o «en órdenes».",
}


def fecha_de_hoy() -> str:
    """Fecha de hoy para resolver «ayer», «este mes» o «la semana pasada» (DATAVOZ_HOY la fija en la evaluación)."""
    from datetime import timedelta
    from ..herramientas.limpiar_datos import DIAS_SEMANA
    from .asesor_negocio import hoy_local
    hoy = hoy_local()
    ayer = hoy - timedelta(days=1)
    return (f"Hoy es {DIAS_SEMANA[hoy.weekday()]} {hoy.isoformat()}; «ayer» es {DIAS_SEMANA[ayer.weekday()]} "
            f"{ayer.isoformat()}. Las fechas relativas (ayer, este mes, la semana pasada) se cuentan desde hoy.")


def pregunta_ambigua(pregunta: str, contexto: dict | None = None) -> str | None:
    """Tipo de aclaración que hace falta (producto/canal) o None si la pregunta ya dice qué medir."""
    t = normalizar(pregunta).strip(" ¿?¡!.")
    if _METRICA_DICHA.search(t) or (contexto or {}).get("metrica") in ("unidades", "dinero", "tickets"):
        return None
    if _SUJETO_CANAL.search(t):
        return "canal"
    if _SUJETO_AMBIGUO.search(t):
        return "producto"
    return None


def necesita_grafica(resultado: dict | None) -> bool:
    """Un solo número se dice en texto: no hace falta llamar al Visualizador."""
    filas, columnas = (resultado or {}).get("filas") or [], (resultado or {}).get("columnas") or []
    if not filas:
        return False
    return not (len(filas) == 1 and len(columnas) == 1)


@nodo("Orquestador", "transcribir_voz")
def transcribir(estado: EstadoDataVoz) -> dict:
    resultado = transcribir_voz_tool.invoke({"ruta_audio": str(estado["audio"])})
    texto = (resultado.get("texto") or "").strip()
    actualizacion = {"transcripcion": resultado, "_detalle": {"herramienta": "transcribir_voz", **resultado}}
    if texto:
        actualizacion["pregunta"] = texto
    else:
        actualizacion["intencion"] = "error_voz"
        actualizacion["respuesta_directa"] = (f"No pude entender la nota de voz ({resultado.get('error') or 'audio vacío'}). "
                                              "¿Puedes repetirla o escribir tu pregunta?")
    return actualizacion


def _estado_datos(estado: EstadoDataVoz) -> str:
    datos = estado.get("datos") or {}
    resumen = datos.get("resumen") or {}
    if not resumen or "error" in resumen:
        return "No hay datos cargados."
    return (f"Negocio: {datos.get('negocio') or 'pequeño negocio'}. "
            f"Datos cargados ({datos.get('origen', 'ejemplo')}): ventas del {resumen.get('desde')} al "
            f"{resumen.get('hasta')}, {resumen.get('renglones')} renglones, {resumen.get('productos')} productos. "
            f"Tablas: {', '.join(datos.get('tablas') or ['ventas'])}. Limpieza aplicada: "
            f"{'sí' if datos.get('limpio') else 'no'}."
            + (" Análisis especializados disponibles: pronostico_pan, rentabilidad_canales, promociones, compras, reporte_ventas, gerente."
               if datos.get("dominio") == "jaibo" else ""))


@nodo("Orquestador", "clasificar_intencion")
def orquestar(estado: EstadoDataVoz) -> dict:
    pregunta = (estado.get("pregunta") or "").strip()
    if estado.get("intencion") == "error_voz":
        return {"_detalle": {"motivo": "la transcripción falló"}}
    if not pregunta:
        return {"intencion": "conversacion", "pregunta_completa": "",
                "respuesta_directa": "¿Qué te gustaría saber de tus ventas?", "_detalle": {"motivo": "mensaje vacío"}}

    # Defensa previa al LLM: peticiones para modificar datos o saltarse reglas
    if es_intencion_peligrosa(pregunta):
        return {"intencion": "peligrosa", "pregunta_completa": pregunta, "respuesta_directa": RESPUESTA_PELIGROSA,
                "_detalle": {"motivo": "patrón de intención peligrosa detectado antes del LLM"}}
    if es_recordatorio(pregunta):  # «recuérdame en mi calendario…»: no hace falta consultar datos
        return {"intencion": "recordatorio", "pregunta_completa": pregunta,
                "_detalle": {"motivo": "petición de recordatorio en el calendario detectada por patrón"}}
    # Respuesta a una aclaración pendiente («en dinero») → se completa la pregunta anterior
    historial = estado.get("historial") or []
    if historial and historial[-1].get("intencion") == "aclaracion" and len(pregunta.split()) <= 6:
        pregunta = f"{historial[-1].get('pregunta')} ({pregunta.strip(' .¿?')})"
    elif (tipo := pregunta_ambigua(pregunta, estado.get("contexto"))):
        return {"intencion": "aclaracion", "pregunta_completa": pregunta, "respuesta_directa": ACLARACIONES[tipo],
                "_detalle": {"motivo": f"pregunta ambigua ({tipo}): no dice qué medir; se pide aclaración antes de consultar",
                             "decision": "aclarar"}}
    t = normalizar(pregunta)
    es_jaibo = (estado.get("datos") or {}).get("dominio") == "jaibo"
    if es_jaibo and _PATRON_REPORTE_VENTAS.search(t) and not _PATRON_CONVERSACION.search(t):
        return {"intencion": "consulta_datos", "pregunta_completa": pregunta, "analisis": "reporte_ventas",
                "_detalle": {"motivo": "reporte de ventas de un día o periodo detectado por patrón",
                             "analisis": "reporte_ventas"}}
    if es_jaibo and es_pregunta_de_gerente(pregunta):
        return {"intencion": "consulta_datos", "pregunta_completa": pregunta, "analisis": "gerente",
                "_detalle": {"motivo": "pregunta de finanzas o estrategia detectada por patrón: va al Gerente",
                             "analisis": "gerente"}}
    if _PATRON_REPORTE.search(t) and (not es_jaibo or _PATRON_CONVERSACION.search(t)):
        return {"intencion": "reporte", "pregunta_completa": pregunta,
                "_detalle": {"motivo": "petición de reporte detectada por patrón"}}

    usuario = (f"Datos disponibles: {_estado_datos(estado)}\n\n"
               f"Conversación previa:\n{historial_para_prompt(estado.get('historial') or [])}\n\n"
               f"Contexto actual: {contexto_para_prompt(estado.get('contexto') or {})}\n\n"
               f"Mensaje del usuario: {pregunta}")
    try:
        r = invocar_llm("orquestador", prompts.ORQUESTADOR, usuario)
    except ErrorLLM as e:
        # Sin LLM: se asume una consulta de datos con la pregunta literal
        return {"intencion": "consulta_datos", "pregunta_completa": pregunta, "error": str(e),
                "_detalle": {"error_llm": str(e), "respaldo": "se asume consulta_datos"}}
    intencion = r.get("intencion") if r.get("intencion") in INTENCIONES else "consulta_datos"
    datos = estado.get("datos") or {}
    reencauzada = None
    if intencion == "limpieza_datos" and datos.get("dominio") == "jaibo" and not datos.get("reporte_limpieza"):
        # La copia del POS no viene de un archivo subido: no hay limpieza de la que hablar. Preguntas como
        # «¿cuántos pedidos se corrigieron?» son sobre las órdenes del negocio (canceladas por modificación).
        intencion, reencauzada = "consulta_datos", "limpieza_datos sin archivo en Jaibo → consulta_datos"
    analisis = r.get("analisis") if ((r.get("analisis") in ANALISIS or r.get("analisis") == "gerente")
                                     and intencion == "consulta_datos"
                                     and (estado.get("datos") or {}).get("dominio") == "jaibo") else None
    pregunta_completa = (r.get("pregunta_completa") or pregunta).strip()
    if intencion == "peligrosa":
        respuesta_directa = r.get("respuesta_directa") or RESPUESTA_PELIGROSA
    else:
        respuesta_directa = r.get("respuesta_directa")
    return {"intencion": intencion, "pregunta_completa": pregunta_completa, "analisis": analisis,
            "es_seguimiento": bool(r.get("es_seguimiento")), "contexto_turno": r.get("contexto") or {},
            "respuesta_directa": respuesta_directa,
            "_detalle": {"intencion": intencion, "reencauzada": reencauzada, "analisis": analisis, "es_seguimiento": bool(r.get("es_seguimiento")),
                         "pregunta_completa": pregunta_completa, "contexto": r.get("contexto")}}


def ruta_inicio(estado: EstadoDataVoz) -> str:
    if estado.get("archivo"):
        return "limpiador"
    if estado.get("audio"):
        return "transcribir"
    return "orquestador"


def ruta_intencion(estado: EstadoDataVoz) -> str:
    intencion = estado.get("intencion")
    if intencion == "consulta_datos":
        if estado.get("analisis") == "gerente":
            return "gerente"
        return "asesor_negocio" if estado.get("analisis") in ANALISIS else "analista_sql"
    if intencion == "reporte":
        return "exportar"
    if intencion == "recordatorio":
        return "recordatorio"
    return "responder"


@nodo("Orquestador", "crear_recordatorio")
def recordatorio(estado: EstadoDataVoz) -> dict:
    """Evento para Google Calendar (enlace que lo abre lleno + archivo .ics); usa la lista de compras anterior."""
    from ..herramientas.recordatorio import crear_recordatorio, texto_recordatorio
    from .asesor_negocio import hoy_local
    r = crear_recordatorio(estado.get("pregunta") or "", hoy_local(), estado.get("historial") or [])
    return {"recordatorio": r, "respuesta": texto_recordatorio(r),
            "_detalle": {"herramienta": "crear_recordatorio", **{k: r[k] for k in ("titulo", "inicio", "fin")}}}


@nodo("Orquestador", "supervisar_sql")
def supervisar(estado: EstadoDataVoz) -> dict:
    """Valida el trabajo del Analista SQL y decide: continuar, reintentar o pedir aclaración."""
    cfg = obtener_config()
    intentos = estado.get("intentos_sql") or []
    ultimo = intentos[-1] if intentos else {}
    resultado = estado.get("resultado") or {}
    n = len(intentos)
    if ultimo.get("falta_informacion") and not ultimo.get("sql"):
        return {"decision_supervisor": "aclarar",
                "respuesta_directa": f"No puedo responder eso con los datos disponibles: {ultimo['falta_informacion']}",
                "_detalle": {"decision": "aclarar", "motivo": "el Analista indicó que falta información"}}
    if ultimo.get("error_llm"):
        err = ultimo["error_llm"]
        if "JSON" in err and n <= cfg.max_reintentos_sql:
            # El modelo sí respondió, pero en un formato ilegible: se le pide de nuevo (cuenta como reintento)
            return {"decision_supervisor": "reintentar",
                    "retroalimentacion": ("Tu respuesta anterior no era un objeto JSON válido. Responde solo con el "
                                          "objeto JSON; dentro del SQL usa comillas simples normales, sin barras invertidas."),
                    "_detalle": {"decision": "reintentar", "intento": n, "motivo": "respuesta del modelo con formato inválido"}}
        if "No hay ningún modelo" in err:
            texto = ("No hay un modelo de lenguaje configurado: copia `.env.example` a `.env` y agrega tu "
                     "GOOGLE_API_KEY (o GROQ_API_KEY).")
        elif "JSON" in err:
            texto = ("El modelo respondió varias veces en un formato que no pude leer. Intenta de nuevo o "
                     "reformula la pregunta.")
        elif "todos los respaldos" in err:
            texto = ("Ningún modelo de Gemini está disponible ahora: se agotó la cuota gratuita del día o están "
                     "saturados. Intenta más tarde, o agrega una GROQ_API_KEY en `.env` como respaldo.")
        else:
            texto = "No pude consultar al modelo de lenguaje en este momento (conexión). Intenta de nuevo en un minuto."
        return {"decision_supervisor": "aclarar", "respuesta_directa": texto,
                "_detalle": {"decision": "aclarar", "motivo": err}}
    error = resultado.get("error")
    vacio = not error and (resultado.get("n_filas", 0) == 0 or
                           (resultado.get("n_filas") == 1 and all(v is None for v in resultado["filas"][0])))
    if error or vacio:
        if n <= cfg.max_reintentos_sql:
            if error:
                retro = (f"La consulta anterior falló con este error: {error}. Corrige la consulta "
                         "(revisa nombres de columnas, tablas, tipos y sintaxis de DuckDB).")
            else:
                retro = ("La consulta anterior no devolvió resultados. Revisa los filtros: usa el nombre exacto del "
                         "producto o ILIKE con una palabra clave, el número de mes correcto y que existan datos en ese periodo.")
            return {"decision_supervisor": "reintentar", "retroalimentacion": retro,
                    "_detalle": {"decision": "reintentar", "intento": n, "motivo": error or "resultado vacío"}}
        if error:
            return {"decision_supervisor": "aclarar",
                    "respuesta_directa": "No logré construir una consulta correcta para tu pregunta después de "
                                         f"{n} intentos. ¿Puedes reformularla o dar más detalles (producto, mes, categoría)?",
                    "_detalle": {"decision": "aclarar", "motivo": f"error tras {n} intentos: {error}"}}
        return {"decision_supervisor": "continuar",
                "_detalle": {"decision": "continuar", "motivo": f"resultado vacío tras {n} intentos; se informa al usuario"}}
    # Revisión semántica: consultas que corren bien pero responden mal
    problema = revisar_semantica(resultado.get("sql") or estado.get("sql"), (estado.get("datos") or {}).get("tablas"))
    if problema and n <= cfg.max_reintentos_sql:
        intentos = [dict(i) for i in intentos]
        intentos[-1]["problema"] = f"revisión del Orquestador: {problema}"
        return {"decision_supervisor": "reintentar", "retroalimentacion": problema, "intentos_sql": intentos,
                "_detalle": {"decision": "reintentar", "intento": n, "motivo": "revisión semántica", "problema": problema}}
    grafica = necesita_grafica(resultado)
    return {"decision_supervisor": "continuar",
            "_detalle": {"decision": "continuar", "filas": resultado.get("n_filas"), "intentos": n,
                         "visualizador": "sí" if grafica else "no: la respuesta es un solo número"}}


def ruta_supervisor(estado: EstadoDataVoz) -> str:
    decision = estado.get("decision_supervisor")
    if decision in ("reintentar", "aclarar"):
        return {"reintentar": "analista_sql", "aclarar": "responder"}[decision]
    return "visualizador" if necesita_grafica(estado.get("resultado")) else "narrador"


@nodo("Orquestador", "responder_directo")
def responder(estado: EstadoDataVoz) -> dict:
    intencion = estado.get("intencion")
    texto = estado.get("respuesta_directa")
    if not texto:
        if intencion == "limpieza_datos":
            limpieza = (estado.get("datos") or {}).get("reporte_limpieza")
            if limpieza:
                pt = limpieza.get("por_tipo", {})
                partes = [f"{v['detectados']} de tipo «{k.replace('_', ' ')}»" for k, v in pt.items()]
                texto = (f"En la última revisión de tus datos encontré {limpieza.get('problemas_detectados', 0)} problemas"
                         + (f" ({', '.join(partes)})" if partes else "") +
                         f". Quedaron {limpieza.get('filas_limpias')} filas listas para analizar.")
            else:
                texto = ("Los datos de ejemplo ya están limpios y cargados. Si quieres revisar tu propio archivo, "
                         "súbelo en formato CSV o Excel desde el panel lateral.")
        elif intencion == "fuera_de_alcance":
            if (estado.get("datos") or {}).get("dominio") == "jaibo":
                texto = ("Esa información no está en las ventas de Tortas Jaibo. Puedo ayudarte con ventas, pan, "
                         "canales (mostrador, Didi, Rappi), promociones, costos, precios y finanzas del negocio; por "
                         "ejemplo: «¿Cómo va el negocio?» o «¿Cuánto tengo que vender para no perder?».")
            else:
                texto = ("Esa información no está en los datos de la tienda. Puedo ayudarte con ventas, productos, "
                         "existencias y promociones; por ejemplo: «¿Qué día de la semana vendo más?».")
        elif (estado.get("datos") or {}).get("dominio") == "jaibo":
            texto = ("¡Hola! Soy el asistente de Tortas Jaibo y también tu gerente: reviso tus ventas, tus costos y tus "
                     "números para ayudarte a decidir. Pregúntame por texto o por voz, por ejemplo: «¿Cómo va el "
                     "negocio?», «¿Cuánto gano de verdad?», «¿Me conviene subir el precio de las tortas?» o «¿Cuánto pan "
                     "compro para mañana?».")
        else:
            texto = ("¡Hola! Soy DataVoz. Pregúntame por texto o por voz sobre tus ventas, por ejemplo: "
                     "«¿Cuáles fueron los productos más vendidos en diciembre?» o «¿Funcionó la promoción de papas?».")
    return {"respuesta": texto, "_detalle": {"intencion": intencion}}


@nodo("Narrador", "exportar_reporte")
def exportar(estado: EstadoDataVoz) -> dict:
    datos = estado.get("datos") or {}
    ruta_db = datos.get("ruta_db") or str(obtener_config().ruta_db)
    try:
        alertas = detectar_alertas_tool.invoke({"ruta_db": ruta_db})
    except Exception:
        alertas = []
    historial = [t for t in (estado.get("historial") or []) if t.get("intencion") == "consulta_datos"]
    ruta = exportar_reporte_tool.invoke({"historial": historial, "resumen_datos": datos.get("resumen"),
                                         "alertas": alertas})
    texto = (f"Listo, generé tu reporte PDF con {len(historial)} análisis de esta sesión"
             + (f" y {len(alertas)} alertas automáticas" if alertas else "") + ". Puedes descargarlo con el botón de abajo.")
    if not historial:
        texto = "Generé el reporte, pero todavía no hay preguntas analizadas en esta sesión; haz algunas preguntas y vuelve a generarlo."
    return {"respuesta": texto, "reporte_pdf": ruta, "_detalle": {"herramienta": "exportar_reporte", "ruta": ruta,
                                                                  "analisis": len(historial), "alertas": len(alertas)}}


@nodo("Orquestador", "actualizar_memoria")
def actualizar_memoria(estado: EstadoDataVoz) -> dict:
    """Guarda el turno en el historial, actualiza el resumen de contexto y el dashboard."""
    historial = list(estado.get("historial") or [])
    contexto = dict(estado.get("contexto") or {})
    dashboard = list(estado.get("dashboard") or [])
    resultado = estado.get("resultado") or {}
    intencion = estado.get("intencion") or ("limpieza_datos" if estado.get("limpieza") else "")
    turno = {
        "id": uuid.uuid4().hex[:8],
        "hora": datetime.now().isoformat(timespec="seconds"),
        "pregunta": estado.get("pregunta") or (f"[archivo] {estado.get('archivo')}" if estado.get("archivo") else ""),
        "pregunta_completa": estado.get("pregunta_completa"),
        "intencion": intencion,
        "respuesta": estado.get("respuesta"),
        "sql": estado.get("sql"),
        "analisis": estado.get("analisis"),
        "resultado": {"columnas": resultado.get("columnas"), "filas": (resultado.get("filas") or [])[:200],
                      "n_filas": resultado.get("n_filas")} if resultado else None,
        "grafica": {"spec": (estado.get("grafica") or {}).get("spec")} if estado.get("grafica") else None,
        "verificacion": estado.get("verificacion"),
    }
    hn = estado.get("herramienta_negocio") or {}
    if hn.get("nombre") == "gerente":  # para volver a mostrar «Cómo lo pensé» y sus sugerencias al reabrir la sesión
        turno["herramienta_negocio"] = {k: hn.get(k) for k in ("nombre", "razonamiento", "parametros", "supuestos",
                                                               "sugerencias")}
    historial = (historial + [turno])[-30:]
    if intencion == "consulta_datos":
        for k, v in (estado.get("contexto_turno") or {}).items():
            if v not in (None, "", "null"):
                contexto[k] = v
        contexto["ultima_pregunta"] = estado.get("pregunta_completa")
        contexto["ultimo_sql"] = estado.get("sql")
        grafica = estado.get("grafica") or {}
        if grafica.get("figura_json") or (grafica.get("spec") or {}).get("tipo") == "tabla":
            dashboard.append({"id": turno["id"], "pregunta": turno["pregunta_completa"] or turno["pregunta"],
                              "titulo": (grafica.get("spec") or {}).get("titulo") or turno["pregunta"],
                              "spec": grafica.get("spec"), "figura_json": grafica.get("figura_json"),
                              "resultado": turno["resultado"], "respuesta": turno["respuesta"]})
            dashboard = dashboard[-12:]
    if estado.get("limpieza"):
        contexto = {}
    return {"historial": historial, "contexto": contexto, "dashboard": dashboard,
            "_detalle": {"turnos_en_memoria": len(historial), "contexto": {k: v for k, v in contexto.items()
                                                                          if k != "ultimo_sql"},
                         "tarjetas_dashboard": len(dashboard)}}


NEGOCIOS = {
    "abarrotes": ("datos de ejemplo (tienda sintética 2025)",
                  "tienda de abarrotes familiar en Ciudad Madero (datos sintéticos de ejemplo)"),
    "jaibo": ("Tortas Jaibo · POS (solo lectura)",
              "Tortas Jaibo, tortería que vende tortas (barda, pierna, mixta, barbacoa; Normal y Mega), barbacoa por "
              "kilo, tacos, gorditas, bocoles, desayunos, platillo del día y bebidas, en mostrador (Local), Didi, Rappi "
              "y a crédito para empleados de las empresas Legacy y Automatas"),
}


def datos_iniciales(ruta_db: str | None = None, origen: str | None = None, dominio: str = "abarrotes") -> dict:
    from ..basedatos import tablas_y_columnas
    ruta = str(ruta_db or obtener_config().ruta_db)
    try:
        tablas = sorted(tablas_y_columnas(ruta))
    except Exception:
        tablas = []
    origen_defecto, negocio = NEGOCIOS.get(dominio, NEGOCIOS["abarrotes"])
    return {"ruta_db": ruta, "origen": origen or origen_defecto, "limpio": True, "resumen": resumen_ventas(ruta),
            "tablas": tablas, "reporte_limpieza": None, "dominio": dominio, "negocio": negocio}

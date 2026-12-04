"""Agente Gerente (Tortas Jaibo): razona en varios pasos como un gerente general y asesor financiero.

Para preguntas abiertas de negocio («¿cómo va el negocio?», «¿cuánto gano de verdad?», «¿subo el precio de las
tortas?», «¿abro los lunes?», «¿pido un préstamo?») una sola consulta no basta: hay que juntar varios cálculos,
compararlos contra referencias y pensar en opciones. El Gerente:

  1. Lee la FICHA DEL NEGOCIO (menú y precios, indicadores de 30 días, tendencia, costos conocidos y faltantes,
     alertas), el MANUAL DEL GERENTE (prácticas de asesores de restaurantes) y la conversación.
  2. PLANEA (LLM): qué herramientas necesita y con qué parámetros; anota los datos que da el dueño (renta,
     sueldos, comisiones, precio de la carne) si el número aparece de verdad en su mensaje.
  3. EJECUTA las herramientas (Python, solo lectura). Cada parámetro se valida con reglas.
  4. RESPONDE (LLM): diagnóstico, cifras, opciones, supuestos y recomendación. Si le falta un cálculo lo pide
     (una ronda más como máximo), y las cuentas nuevas las hace la calculadora, nunca el modelo.
  5. VERIFICA cada cifra contra la ficha, los resultados, el manual y lo que dijo el dueño; si alguna no está
     respaldada, pide reescribir una vez.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

from ..basedatos import ejecutar_select
from ..config import obtener_config
from ..herramientas import HERRAMIENTAS_FINANZAS, HERRAMIENTAS_NEGOCIO, generar_grafica_tool
from ..herramientas import finanzas_jaibo as fin
from ..herramientas.negocio_jaibo import (CANALES_APP, GASTOS_FIJOS, INSUMOS, ErrorAnalisis, _consulta, cargar_costos,
                                          fechas_de_pregunta, guardar_datos_dueno, insumos_de_pregunta, productos_de,
                                          resolver_producto)
from ..llm import ErrorLLM, invocar_llm
from ..seguridad import neutralizar, valores_sospechosos
from ..utilidades import formato_numero, normalizar, tabla_markdown
from ..verificacion import calcular_hechos, extraer_numeros, verificar_texto
from . import prompts
from .asesor_negocio import _fraccion, _numero, hoy_local
from .base import EstadoDataVoz, historial_para_prompt, nodo
from .revision_sql import revisar_semantica

MAX_HERRAMIENTAS = 4          # por ronda
MAX_RONDAS_EXTRA = 1          # rondas de herramientas que puede pedir al responder
MAX_LLAMADAS = 5              # llamadas al LLM por pregunta (planear + responder + extra + corrección)
GRAFICABLES = ("barras", "barras_horizontales", "lineas", "pastel", "mapa_calor", "tabla")


# ---------------------------------------------------------------------------
# Conocimiento fijo: manual del gerente y diccionario de datos (van en el prompt de sistema)
# ---------------------------------------------------------------------------
_sistema: str | None = None


def _texto_conocimiento(nombre: str) -> str:
    ruta = obtener_config().dir_conocimiento / "jaibo" / nombre
    texto = ruta.read_text(encoding="utf-8") if ruta.exists() else ""
    return re.sub(r"<!--.*?-->", "", texto, flags=re.S).strip()


def sistema_gerente() -> str:
    global _sistema
    if _sistema is None:
        _sistema = (prompts.GERENTE + "\n\n===== MANUAL DEL GERENTE =====\n" + _texto_conocimiento("manual_asesor.md")
                    + "\n\n===== DICCIONARIO DE DATOS (para consulta_sql) =====\n"
                    + _texto_conocimiento("diccionario_datos.md"))
    return _sistema


# ---------------------------------------------------------------------------
# Ficha del negocio: lo que un gerente tiene en la cabeza antes de contestar
# ---------------------------------------------------------------------------
_cache_ficha: dict[tuple, dict] = {}


def _texto_costos(costos: dict, sesion: dict) -> tuple[str, dict]:
    gastos = {**{k: v for k, v in costos["gastos_fijos"].items() if v is not None},
              **(sesion.get("gastos_fijos") or {})}
    faltan = [GASTOS_FIJOS[k] for k in GASTOS_FIJOS if k not in gastos]
    lineas = []
    for canal, (pct, sup) in costos["comisiones"].items():
        pct = (sesion.get("comisiones") or {}).get(canal, pct)
        lineas.append(f"- Comisión de {canal}: {pct * 100:g} %" + (" (SUPUESTO, sin confirmar)" if sup else " (dato del dueño)"))
    pct, sup = costos["margen_pan"]
    lineas.append(f"- Margen de seguridad al comprar pan: {pct * 100:g} %" + (" (SUPUESTO)" if sup else ""))
    ref = set(fin.gastos_de_referencia(gastos))
    propios = {k: v for k, v in gastos.items() if k not in ref}
    lineas.append("- Gastos fijos mensuales que dio el dueño: " + (", ".join(f"{GASTOS_FIJOS[k]} ${formato_numero(v)}"
                                                                         for k, v in propios.items()) or "ninguno todavía"))
    if ref:
        lineas.append(f"- Gastos fijos de REFERENCIA de un local pequeño de comida en {costos.get('referencia_lugar')} "
                      "(SUPUESTO: no son los del negocio; úsalos para estimar, dilo en la respuesta y pide los reales): "
                      + ", ".join(f"{GASTOS_FIJOS[k]} ${formato_numero(gastos[k])}" for k in GASTOS_FIJOS if k in ref))
    if faltan:
        lineas.append("- Gastos fijos que NO conozco (pídelos si hacen falta): " + ", ".join(faltan))
    precios = {**costos.get("precios_insumos_dueno", {}), **(sesion.get("precios_insumos") or {})}
    if precios:
        lineas.append("- Lo que el dueño dijo que paga: " + ", ".join(
            f"{INSUMOS.get(k, k)} ${formato_numero(v)}" + ("" if k.startswith("pan_") else " el kg") for k, v in precios.items()))
    fc, fc_sup = costos["food_cost_otros"]
    emp, emp_sup = costos["empaque_por_orden"]
    ref_insumos = [INSUMOS.get(k, k) for k in costos.get("precios_referencia", {}) if k not in precios]
    lineas += [f"- Costo de insumos: las tortas se costean con su receta (gramos por torta) × precios de referencia de "
               f"Chedraui Ciudad del Carmen al menudeo"
               + (f" ({', '.join(ref_insumos)}: precio de referencia local, SUPUESTO)" if ref_insumos else "")
               + f"; lo demás con {fc * 100:g} % del precio"
               + (" (SUPUESTO)" if fc_sup else ""),
               f"- Empaque: ${formato_numero(emp)} por orden para llevar o de app" + (" (SUPUESTO)" if emp_sup else "")]
    return "\n".join(lineas), gastos


def ficha_negocio(ruta_db: str, sesion: dict | None = None) -> dict:
    """Texto de la ficha y las tablas de donde salen sus cifras (para verificarlas)."""
    from ..herramientas.detectar_alertas import detectar_alertas
    from .orquestador import NEGOCIOS
    sesion = sesion or {}
    costos = cargar_costos()
    try:
        mtime = Path(ruta_db).stat().st_mtime
    except OSError:
        mtime = 0
    clave = (ruta_db, mtime, hoy_local().isoformat(), json.dumps([costos["gastos_fijos"], costos["comisiones"],
                                                                   costos.get("precios_insumos_dueno"), sesion],
                                                                  sort_keys=True, default=str))
    if clave in _cache_ficha:
        return _cache_ficha[clave]
    registro: list[str] = []
    ind = fin.indicadores_negocio(ruta_db, dias=30)
    ten = fin.tendencia_mensual(ruta_db, meses=6)
    menu = _consulta("""SELECT categoria, producto, precio FROM productos
                        WHERE activo AND categoria <> 'Interno' AND precio > 0 ORDER BY categoria, precio DESC""",
                     ruta_db, registro)
    try:
        promos = _consulta("""SELECT promocion, MAX(precio_promocional) AS precio FROM promociones WHERE activa
                              GROUP BY promocion ORDER BY promocion LIMIT 30""", ruta_db, registro)
    except ErrorAnalisis:
        promos = None
    try:
        alertas = [a["mensaje"] for a in detectar_alertas(ruta_db)][:5]
    except Exception:
        alertas = []
    rango = _consulta("SELECT MIN(fecha) AS d, MAX(fecha) AS h, COUNT(*) AS n FROM ordenes", ruta_db, registro).iloc[0]
    texto_costos, gastos = _texto_costos(costos, sesion)
    reglas = _texto_conocimiento("reglas_negocio.md")
    reglas = reglas[reglas.find("## "):] if "## " in reglas else reglas
    lineas_menu = []
    for cat, g in menu.groupby("categoria", sort=False):
        lineas_menu.append(f"- {cat}: " + ", ".join(f"{neutralizar(p)} ${formato_numero(x)}" for p, x in zip(g.producto, g.precio)))
    partes = [
        f"Negocio: {NEGOCIOS['jaibo'][1]}. Está en Ciudad del Carmen, Campeche.",
        f"Datos del POS: del {rango['d']} al {rango['h']} ({int(rango['n'])} órdenes). Las cifras de venta son sin IVA.",
        "Menú actual (precio de mostrador):\n" + "\n".join(lineas_menu),
        ("Promociones activas: " + "; ".join(f"{neutralizar(r.promocion)} (${formato_numero(r.precio)})"
                                             for r in promos.itertuples())) if promos is not None and len(promos) else
        "Promociones activas: ninguna registrada.",
        "Últimos 30 días contra los 30 anteriores y contra hace un año:\n" + tabla_markdown(ind["columnas"], ind["filas"], 15),
        "Venta por canal en los últimos 30 días:\n" + tabla_markdown(ind["apoyo"][0]["columnas"], ind["apoyo"][0]["filas"], 8),
        "Tendencia de los últimos meses:\n" + tabla_markdown(ten["columnas"], ten["filas"], 8),
        "Costos y supuestos que conozco:\n" + texto_costos,
        "Alertas automáticas: " + (" ".join(alertas) if alertas else "ninguna."),
        "Reglas y conocimiento del negocio:\n" + reglas,
    ]
    tablas = [ind, *ind["apoyo"], ten, *ten["apoyo"],
              {"columnas": ["categoria", "producto", "precio"], "filas": menu.values.tolist()}]
    if promos is not None and len(promos):
        tablas.append({"columnas": ["promocion", "precio"], "filas": promos.values.tolist()})
    ficha = {"texto": "\n\n".join(partes), "tablas": tablas, "gastos": gastos}
    if len(_cache_ficha) > 20:
        _cache_ficha.clear()
    _cache_ficha[clave] = ficha
    return ficha


# ---------------------------------------------------------------------------
# Validación de las llamadas que propone el LLM (las reglas mandan)
# ---------------------------------------------------------------------------
HERRAMIENTAS = ("indicadores_negocio", "tendencia_mensual", "costeo_menu", "estado_resultados", "punto_equilibrio",
                "simular_precio", "rendimiento_por_dia", "rentabilidad_canales", "combinaciones_frecuentes",
                "simular_promocion", "pronosticar_pan", "lista_de_compras", "consulta_sql", "calcular")


def _entero(v, minimo: int, maximo: int, defecto=None):
    x = _numero(v)
    return int(x) if x is not None and minimo <= x <= maximo else defecto


def _periodo(p: dict, dias_defecto: int, minimo: int = 1) -> dict:
    mes, anio = _entero(p.get("mes"), 1, 12), _entero(p.get("anio"), 2020, 2100)
    return {"dias": None if mes else _entero(p.get("dias"), minimo, 730, dias_defecto), "mes": mes, "anio": anio}


def validar_llamada(nombre: str, p, ctx: dict) -> dict:
    """Parámetros válidos para la herramienta (o ValueError con el motivo)."""
    if nombre not in HERRAMIENTAS:
        raise ValueError(f"herramienta desconocida: {nombre}")
    p = p if isinstance(p, dict) else {}
    gastos = ctx.get("gastos") or None
    if nombre in ("indicadores_negocio",):
        return _periodo(p, 30)
    if nombre == "estado_resultados":
        return {**_periodo(p, 30, 7), "gastos_fijos": gastos}
    if nombre == "tendencia_mensual":
        return {"meses": _entero(p.get("meses"), 3, 36, 12)}
    if nombre == "costeo_menu":
        return {"dias": _entero(p.get("dias"), 7, 730, 90)}
    if nombre == "punto_equilibrio":
        return {"dias": _entero(p.get("dias"), 14, 730, 90), "gastos_fijos": gastos}
    if nombre == "rendimiento_por_dia":
        return {"semanas": _entero(p.get("semanas"), 4, 104, 26), "gastos_fijos": gastos}
    if nombre == "simular_precio":
        productos = [str(x) for x in p.get("productos") or []] if isinstance(p.get("productos"), list) else []
        grupo = str(p.get("grupo") or "").lower() or None
        grupo = grupo if grupo in fin.GRUPOS_PRECIO else None
        aumento, nuevo = _numero(p.get("aumento_pct")), _numero(p.get("nuevo_precio"))
        pesos = _numero(p.get("aumento_pesos"))
        if nuevo is not None and not 1 <= nuevo <= 2000:
            nuevo = None
        if pesos is not None and (pesos == 0 or not -200 <= pesos <= 500):
            pesos = None
        return {"productos": productos or None, "grupo": grupo if not productos else None,
                "aumento_pct": None if pesos is not None else aumento, "aumento_pesos": pesos,
                "nuevo_precio": None if pesos is not None else nuevo, "dias": _entero(p.get("dias"), 14, 365, 90)}
    if nombre == "rentabilidad_canales":
        comisiones = {}
        for canal, v in (p.get("comisiones") or {}).items() if isinstance(p.get("comisiones"), dict) else []:
            canal = str(canal).capitalize()
            if canal in CANALES_APP and (x := _fraccion(v, 0.6)) is not None:
                comisiones[canal] = x
        comisiones = comisiones or (ctx.get("sesion") or {}).get("comisiones") or None
        return {**_periodo(p, 90, 7), "comisiones": comisiones}
    if nombre == "combinaciones_frecuentes":
        return {"dias": _entero(p.get("dias"), 14, 730, 180)}
    if nombre == "simular_promocion":
        combo = {}
        crudo = p.get("productos")
        pares = crudo.items() if isinstance(crudo, dict) else [
            (i.get("producto"), i.get("cantidad")) for i in crudo if isinstance(i, dict)] if isinstance(crudo, list) else []
        for nombre_p, cantidad in pares:
            exacto = resolver_producto(str(nombre_p or ""), ctx["productos"])
            if exacto:
                combo[exacto] = combo.get(exacto, 0) + max(1, min(int(_numero(cantidad) or 1), 10))
        precio = _numero(p.get("precio_promocional"))
        if not combo or not precio or precio <= 0:
            raise ValueError("para simular una promoción hacen falta los productos del menú y el precio")
        return {"productos": combo, "precio_promocional": precio, "dias": _entero(p.get("dias"), 14, 365, 90)}
    if nombre in ("pronosticar_pan", "lista_de_compras"):
        hoy = ctx["hoy"]
        fechas = fechas_de_pregunta(ctx["original"], hoy)
        if not fechas and isinstance(p.get("fechas"), list):
            for f in p["fechas"][:14]:
                try:
                    d = date.fromisoformat(str(f))
                except ValueError:
                    continue
                if 0 <= (d - hoy).days <= 31:
                    fechas.append(d)
        args = {"fechas": [f.isoformat() for f in fechas] or None, "hoy": hoy.isoformat()}
        if nombre == "lista_de_compras":
            pedidos = [k for k in (p.get("insumos") or []) if k in INSUMOS] if isinstance(p.get("insumos"), list) else []
            args["insumos"] = pedidos or insumos_de_pregunta(ctx["original"]) or None
        return args
    if nombre == "consulta_sql":
        sql = str(p.get("sql") or "").strip().rstrip(";")
        if not sql:
            raise ValueError("falta el SQL")
        return {"sql": sql, "proposito": str(p.get("proposito") or "consulta de apoyo")[:140]}
    # calcular
    ops = p.get("operaciones")
    if not isinstance(ops, dict) or not ops:
        raise ValueError("faltan las operaciones a calcular")
    return {"operaciones": {str(k)[:60]: str(v)[:200] for k, v in list(ops.items())[:12]}}


def ejecutar_llamada(nombre: str, args: dict, ctx: dict) -> dict:
    """Corre una herramienta (solo lectura) y devuelve la observación para el LLM y el verificador."""
    ruta = ctx["ruta_db"]
    try:
        if nombre == "consulta_sql":
            motivo = revisar_semantica(args["sql"], ctx.get("tablas"))
            r = ejecutar_select(args["sql"], ruta)
            if not r.ok:
                raise ErrorAnalisis(f"la consulta falló: {r.error}")
            res = {"titulo": args["proposito"], "columnas": r.columnas, "filas": r.filas[:200], "n_filas": r.n_filas,
                   "apoyo": [], "supuestos": [f"revisión: {motivo}"] if motivo else [],
                   "explicacion": f"Consulta SELECT de solo lectura: {args['proposito']}.", "grafica": None,
                   "sql_ejecutadas": [r.sql], "parametros": {"proposito": args["proposito"]}}
        elif nombre == "calcular":
            res = HERRAMIENTAS_FINANZAS["calcular"].invoke({"operaciones": args["operaciones"]})
        else:
            herramienta = HERRAMIENTAS_FINANZAS.get(nombre) or HERRAMIENTAS_NEGOCIO[nombre]
            res = herramienta.invoke({"ruta_db": ruta, **{k: v for k, v in args.items() if v is not None}})
        return {"herramienta": nombre, "args": args, "ok": True, **res}
    except Exception as e:  # el error se le muestra al Gerente para que siga sin ese cálculo
        return {"herramienta": nombre, "args": args, "ok": False, "error": str(e)[:300]}


def observacion_texto(o: dict, i: int) -> str:
    args = {k: v for k, v in (o.get("args") or {}).items() if v is not None and k not in ("hoy", "gastos_fijos")}
    if not o["ok"]:
        return f"[{i}] {o['herramienta']} {json.dumps(args, ensure_ascii=False, default=str)} → NO SE PUDO: {o['error']}"
    partes = [f"[{i}] {o['herramienta']} · {o.get('titulo')} · parámetros {json.dumps(args, ensure_ascii=False, default=str)}",
              f"Qué calcula: {' '.join(str(o.get('explicacion') or '').split())[:1200]}",
              tabla_markdown(o.get("columnas") or [], o.get("filas") or [], 32)]
    for a in (o.get("apoyo") or [])[:4]:
        partes += [f"Apoyo · {a.get('proposito')}:", tabla_markdown(a.get("columnas") or [], a.get("filas") or [], 15)]
    return "\n".join(partes)


# ---------------------------------------------------------------------------
# Datos que da el dueño en el chat (solo si el número aparece de verdad en su mensaje)
# ---------------------------------------------------------------------------
def validar_datos_dueno(propuesta, mensaje: str) -> dict:
    propuesta = propuesta if isinstance(propuesta, dict) else {}
    dichos = [n["valor"] for n in extraer_numeros(mensaje)]

    def dicho(v, porcentaje: bool = False) -> bool:
        x = _numero(v)
        return x is not None and any(abs(x - d) < 0.01 or (porcentaje and abs(x * 100 - d) < 0.01) for d in dichos)

    salida = {}
    gastos = {k: round(float(_numero(v)), 2) for k, v in (propuesta.get("gastos_fijos") or {}).items()
              if k in GASTOS_FIJOS and dicho(v)} if isinstance(propuesta.get("gastos_fijos"), dict) else {}
    comisiones = {}
    for canal, v in (propuesta.get("comisiones") or {}).items() if isinstance(propuesta.get("comisiones"), dict) else []:
        canal = str(canal).capitalize()
        if canal in CANALES_APP and dicho(v, porcentaje=True) and (x := _fraccion(v, 0.6)) is not None:
            comisiones[canal] = x
    precios = {k: round(float(_numero(v)), 2) for k, v in (propuesta.get("precios_insumos") or {}).items()
               if k in INSUMOS and dicho(v)} if isinstance(propuesta.get("precios_insumos"), dict) else {}
    for clave, valor in (("gastos_fijos", gastos), ("comisiones", comisiones), ("precios_insumos", precios)):
        if valor:
            salida[clave] = valor
    return salida


def _texto_anotado(datos: dict) -> str:
    partes = [f"{GASTOS_FIJOS[k]} ${formato_numero(v)} al mes" for k, v in (datos.get("gastos_fijos") or {}).items()]
    partes += [f"comisión de {c} {v * 100:g} %" for c, v in (datos.get("comisiones") or {}).items()]
    partes += [f"{INSUMOS[k]} ${formato_numero(v)}" + ("" if k.startswith("pan_") else " el kg")
               for k, v in (datos.get("precios_insumos") or {}).items()]
    return ", ".join(partes)


# ---------------------------------------------------------------------------
# Respaldos sin LLM
# ---------------------------------------------------------------------------
_REGLAS_PLAN = [
    (r"equilibrio|cuanto (tengo|necesito) que vender", ["punto_equilibrio"]),
    (r"gano|ganancia|utilidad|resultados|rentable|me queda", ["estado_resultados"]),
    (r"precio", ["costeo_menu"]),
    (r"menu|platillo|quitar|costo|food cost", ["costeo_menu"]),
    (r"lunes|martes|miercoles|jueves|viernes|sabado|domingo|abrir|cerrar", ["rendimiento_por_dia"]),
]


def plan_por_reglas(pregunta: str) -> list[dict]:
    t = normalizar(pregunta)
    for patron, herramientas in _REGLAS_PLAN:
        if re.search(patron, t):
            return [{"herramienta": h, "parametros": {}} for h in herramientas]
    return [{"herramienta": "indicadores_negocio", "parametros": {}},
            {"herramienta": "tendencia_mensual", "parametros": {}}]


def respuesta_de_respaldo(observaciones: list[dict]) -> str:
    lineas = ["No pude consultar al modelo de lenguaje en este momento; estos son los números que calculé:"]
    for o in [o for o in observaciones if o["ok"]][:3]:
        lineas.append(f"- {o.get('titulo')}:")
        for f in (o.get("filas") or [])[:4]:
            lineas.append("  " + ", ".join(formato_numero(v) if isinstance(v, (int, float)) else str(v)
                                            for v in f[:6] if v is not None))
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# El nodo
# ---------------------------------------------------------------------------
def _grafica(observaciones: list[dict], preferida: str | None, pregunta: str) -> tuple[dict | None, dict | None]:
    from .visualizador import propuesta_heuristica, validar_spec
    ok = [o for o in observaciones if o["ok"] and o.get("filas") and o["herramienta"] != "calcular"]
    # primero la que pidió el Gerente; luego una gráfica de verdad (tendencia, productos, días) antes que una tabla,
    # que casi siempre repite las cifras que ya dice la respuesta
    candidatas = [o for o in ok if o["herramienta"] == preferida] + [
        o for o in ok if (o.get("grafica") or {}).get("tipo") in GRAFICABLES and o["grafica"]["tipo"] != "tabla"] + [
        o for o in ok if (o.get("grafica") or {}).get("tipo") == "tabla"]
    principal = next((o for o in candidatas if (o.get("grafica") or {}).get("tipo") in GRAFICABLES), None)
    if principal is None:
        return (ok[0] if ok else None), None
    spec = validar_spec(dict(principal["grafica"]), principal["columnas"],
                        propuesta_heuristica(principal["columnas"], principal["filas"], pregunta))
    filas = principal["filas"]
    if spec.get("tipo") == "barras_horizontales" and len(filas) > 12:
        filas = filas[:12]
    return principal, generar_grafica_tool.invoke({"columnas": principal["columnas"], "filas": filas, "spec": spec})


def _parametros_como_hechos(resultados: list[dict]) -> list[dict]:
    """Los parámetros con que se corrió cada cálculo («últimos 90 días», «+5 pesos», «26 semanas») también respaldan
    una cifra de la respuesta."""
    hechos = []
    for o in resultados:
        for clave, v in (o.get("args") or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                hechos.append({"descripcion": f"parámetro {clave} de {o['herramienta']}", "valor": float(v)})
    return hechos


def _textos_a_ignorar(tablas: list[dict]) -> list[str]:
    textos = set()
    for r in tablas:
        for fila in r.get("filas") or []:
            for v in fila:
                if isinstance(v, str) and any(ch.isdigit() for ch in v) and len(v) > 3:
                    textos.add(v)
    return list(textos)


@nodo("Gerente", "razonar_y_decidir")
def gerente(estado: EstadoDataVoz) -> dict:
    datos = estado.get("datos") or {}
    ruta_db = datos.get("ruta_db") or str(obtener_config().ruta_db)
    original = estado.get("pregunta") or ""
    pregunta = estado.get("pregunta_completa") or original
    hoy = hoy_local()
    contexto = estado.get("contexto") or {}
    sesion = dict(contexto.get("datos_dueno") or {})
    try:
        productos = productos_de(ruta_db)
        ficha = ficha_negocio(ruta_db, sesion)
    except ErrorAnalisis as e:
        return {"decision_supervisor": "aclarar", "respuesta_directa": f"No pude leer los datos del negocio: {e}",
                "_detalle": {"error": str(e)}}
    from .orquestador import fecha_de_hoy
    ctx = {"ruta_db": ruta_db, "hoy": hoy, "original": original, "productos": productos, "tablas": datos.get("tablas"),
           "gastos": dict(ficha["gastos"]), "sesion": sesion}
    encabezado = (f"{fecha_de_hoy()}\n\n===== FICHA DEL NEGOCIO =====\n{ficha['texto']}\n\n"
                  f"===== CONVERSACIÓN PREVIA =====\n{historial_para_prompt(estado.get('historial') or [], 4)}\n\n"
                  f"===== MENSAJE DEL DUEÑO =====\n{original}"
                  + (f"\n(El Orquestador lo interpretó como: {pregunta})" if pregunta != original else ""))
    llamadas_llm, errores_llm = 0, []

    def llm(fase: str, extra: str = "") -> dict | None:
        nonlocal llamadas_llm
        if llamadas_llm >= MAX_LLAMADAS:
            return None
        llamadas_llm += 1
        try:
            r = invocar_llm("gerente", sistema_gerente(), f"FASE: {fase}\n\n{encabezado}{extra}")
            return r if isinstance(r, dict) else None
        except ErrorLLM as e:
            errores_llm.append(str(e))
            return None

    # 1) Planear
    plan = llm("planear") or {}
    pedidas = plan.get("herramientas") if isinstance(plan.get("herramientas"), list) else None
    if pedidas is None:
        pedidas = plan_por_reglas(pregunta) if not plan else []
    anotados = validar_datos_dueno(plan.get("datos_del_dueno"), original)
    if anotados:
        guardar_datos_dueno(anotados.get("gastos_fijos"), anotados.get("comisiones"), anotados.get("precios_insumos"))
        for clave, valor in anotados.items():
            sesion[clave] = {**(sesion.get(clave) or {}), **valor}
        ctx["gastos"].update(anotados.get("gastos_fijos") or {})
        ctx["sesion"] = sesion

    # 2) Ejecutar → 3) Responder (con una ronda extra de herramientas si hace falta) → 4) Verificar
    observaciones: list[dict] = []
    hechas: set[str] = set()
    descartadas: list[dict] = []
    pasos: list[dict] = []

    def ejecutar(lista) -> None:
        for item in (lista or [])[:MAX_HERRAMIENTAS]:
            if not isinstance(item, dict):
                continue
            nombre = str(item.get("herramienta") or "")
            try:
                args = validar_llamada(nombre, item.get("parametros"), ctx)
            except ValueError as e:
                descartadas.append({"herramienta": nombre, "motivo": str(e)})
                continue
            firma = nombre + json.dumps(args, sort_keys=True, default=str)
            if firma in hechas:
                continue
            hechas.add(firma)
            o = ejecutar_llamada(nombre, args, ctx)
            o["para_que"] = str(item.get("para_que") or "")[:200]
            observaciones.append(o)
            pasos.append({"herramienta": nombre, "para_que": o["para_que"], "ok": o["ok"],
                          "parametros": {k: v for k, v in args.items() if v is not None and k != "hoy"},
                          **({"error": o["error"]} if not o["ok"] else {})})

    ejecutar(pedidas)
    nota_anotados = (f"\n\nDATOS QUE ANOTÉ DE LO QUE DIJO EL DUEÑO (ya se usan en los cálculos; menciónalo en una frase): "
                     f"{_texto_anotado(anotados)}" if anotados else "")
    respuesta, sugerencias, verif, correccion, rondas, respaldo = None, [], None, "", 0, False
    tablas_base = list(ficha["tablas"])
    numeros_texto = [{"descripcion": "cifra de la ficha, del manual o de la pregunta", "valor": n["valor"]}
                     for n in extraer_numeros(ficha["texto"] + "\n" + _texto_conocimiento("manual_asesor.md"))]
    numeros_texto += [{"descripcion": "fecha de hoy", "valor": float(x)} for x in (hoy.day, hoy.month, hoy.year)]
    while True:
        resultados = [o for o in observaciones if o["ok"]]
        bloque = "\n\n".join(observacion_texto(o, i) for i, o in enumerate(observaciones, 1)) or "(no usaste herramientas)"
        r = llm("responder", f"\n\n===== PLAN =====\n{plan.get('entendi') or ''} {plan.get('plan') or ''}"
                             f"\n\n===== RESULTADOS DE LAS HERRAMIENTAS =====\n{bloque}{nota_anotados}{correccion}")
        if r is None:
            respuesta = respuesta or respuesta_de_respaldo(observaciones)
            respaldo = True
            break
        faltan = r.get("faltan_herramientas") if isinstance(r.get("faltan_herramientas"), list) else []
        if faltan and rondas < MAX_RONDAS_EXTRA:
            rondas += 1
            antes = len(observaciones)
            ejecutar(faltan[:2])
            if len(observaciones) > antes:
                continue
        respuesta = str(r.get("respuesta") or "").strip() or respuesta
        sugerencias = [str(s)[:90] for s in (r.get("sugerencias") or []) if isinstance(s, str)][:3] or sugerencias
        if not respuesta:
            respuesta = respuesta_de_respaldo(observaciones)
            respaldo = True
            break
        tablas = tablas_base + [x for o in resultados for x in [o, *(o.get("apoyo") or [])]]
        hechos = [h for t in tablas for h in calcular_hechos(t)] + numeros_texto + _parametros_como_hechos(resultados)
        verif = verificar_texto(respuesta, tablas, hechos, original + " " + pregunta, _textos_a_ignorar(tablas))
        sin_cifras = not verif["total_cifras"] and any(o.get("filas") for o in resultados)
        sin_formato = sin_cifras or "recomendacion" not in normalizar(respuesta)
        if (verif["ok"] and not sin_formato) or correccion:
            break
        if not verif["ok"]:
            correccion = ("\n\n===== CORRIGE =====\nTu respuesta anterior mencionó cifras que NO están en la ficha, los "
                          f"resultados ni el manual: {', '.join(verif['no_verificadas'])}. Reescríbela usando solo "
                          "cifras respaldadas (puedes omitir esas). Si necesitas una cuenta, pídela con «calcular» en "
                          f"faltan_herramientas.\nTu respuesta anterior fue:\n{respuesta}")
        else:  # contestó sin cifras de los resultados, solo pidió datos o le faltó la recomendación
            correccion = ("\n\n===== CORRIGE =====\nTu respuesta anterior quedó incompleta: no siguió el formato "
                          "(le faltaron las cifras de los resultados o la recomendación). Reescríbela completa: "
                          "respuesta directa, «Lo que dicen tus números:» con "
                          "las cifras clave de los resultados, «Ojo:» si faltan datos y «Recomendación:». Si faltan "
                          f"datos del dueño, pídelos al final.\nTu respuesta anterior fue:\n{respuesta}")
        rondas = min(rondas, MAX_RONDAS_EXTRA - 1)  # puede pedir una cuenta para corregir
    resultados = [o for o in observaciones if o["ok"]]
    tablas = tablas_base + [x for o in resultados for x in [o, *(o.get("apoyo") or [])]]
    if verif is None:
        hechos = [h for t in tablas for h in calcular_hechos(t)] + numeros_texto + _parametros_como_hechos(resultados)
        # en la respuesta de respaldo los títulos de los cálculos («… en los últimos 90 días») son texto, no cifras
        titulos = [str(o.get("titulo") or "") for o in resultados] if respaldo else []
        verif = verificar_texto(respuesta, tablas, hechos, original + " " + pregunta,
                                _textos_a_ignorar(tablas) + titulos)
    elif not verif["ok"]:
        respuesta += ("\n\n_Nota: algunas cifras de esta respuesta no se pudieron verificar contra tus datos; revisa el "
                      "detalle de los cálculos._")
    if anotados:
        respuesta += f"\n\n_Anoté: {_texto_anotado(anotados)}. Si algo no es así, dímelo y lo corrijo._"

    principal, grafica = _grafica(observaciones, plan.get("grafica_de"), pregunta)
    supuestos = list(dict.fromkeys(s for o in resultados for s in (o.get("supuestos") or [])))
    apoyo = []
    for o in resultados:
        if o is not principal:
            apoyo.append({"proposito": o.get("titulo"), "columnas": o.get("columnas"), "filas": o.get("filas"),
                          "n_filas": len(o.get("filas") or []), "error": None, "ejecutada": True})
        for a in (o.get("apoyo") or [])[:3]:
            apoyo.append({"proposito": a.get("proposito"), "columnas": a.get("columnas"), "filas": a.get("filas"),
                          "n_filas": len(a.get("filas") or []), "error": None, "ejecutada": True})
    resultado = ({"columnas": principal["columnas"], "filas": principal["filas"], "n_filas": len(principal["filas"]),
                  "error": None, "ejecutada": True, "herramienta": principal["herramienta"],
                  "titulo": principal.get("titulo"), "grafica_sugerida": principal.get("grafica")}
                 if principal else None)
    razonamiento = {"entendi": str(plan.get("entendi") or "")[:300], "plan": str(plan.get("plan") or "")[:400]}
    contexto_turno = {**(estado.get("contexto_turno") or {}), "datos_dueno": sesion} if sesion else (
        estado.get("contexto_turno") or {})
    return {
        "respuesta": respuesta,
        "verificacion": verif,
        "resultado": resultado,
        "consultas_apoyo": apoyo[:10],
        "grafica": grafica,
        "explicacion_sql": " ".join(x for x in razonamiento.values() if x),
        "sql": None,
        "decision_supervisor": "continuar",
        "contexto_turno": contexto_turno,
        "herramienta_negocio": {"nombre": "gerente", "titulo": "Análisis del Gerente",
                                "parametros": {"herramientas": pasos}, "supuestos": supuestos,
                                "sugerencias": sugerencias, "razonamiento": razonamiento,
                                "datos_anotados": anotados},
        "sql_ejecutadas": list(estado.get("sql_ejecutadas") or []) + [s for o in resultados
                                                                      for s in (o.get("sql_ejecutadas") or [])],
        "_detalle": {"razonamiento": razonamiento, "herramientas": pasos, "descartadas": descartadas,
                     "rondas_extra": rondas, "llamadas_llm_gerente": llamadas_llm, "datos_anotados": anotados,
                     "datos_que_parecen_instruccion": valores_sospechosos(*resultados),
                     "verificacion": verif, "error_llm": errores_llm or None},
    }

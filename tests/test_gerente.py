"""Gerente de Tortas Jaibo: herramientas financieras, calculadora segura, datos del dueño, ruteo y el nodo en el grafo.

Todo sin red: la tienda de precios se simula y el LLM también (establecer_simulador).
"""

import json
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

from datavoz.agentes import gerente as g
from datavoz.agentes.orquestador import es_pregunta_de_gerente
from datavoz.basedatos import escribir_tablas
from datavoz.conectores import jaibo, precios
from datavoz.herramientas import finanzas_jaibo as fin
from datavoz.herramientas import negocio_jaibo as nj

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
from generar_datos_jaibo import generar  # noqa: E402

GASTOS = {"renta": 6000, "sueldos": 18000}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    crudo = generar(inicio=date(2026, 1, 5), fin=date(2026, 4, 30))
    ruta = tmp_path_factory.mktemp("gerente") / "jaibo.duckdb"
    escribir_tablas(ruta, jaibo.transformar({k: crudo[k] for k in jaibo.VISTAS}), reemplazar_archivo=True)
    return str(ruta)


@pytest.fixture(autouse=True)
def sin_red(monkeypatch, tmp_path):
    """Precios de la tienda simulados y datos del dueño en una carpeta temporal (nunca el archivo real)."""
    monkeypatch.setattr(precios, "RUTA_PRECIOS", tmp_path / "precios.json")

    def tienda(nombres, codigo_postal="24180"):
        return {n: {"producto": n, "sku": "1", "url": "", "disponible": True, "regional": True,
                    **({"precio": 2.5, "unidad": "pieza"} if n.startswith("Telera") else {"precio": 120.0, "unidad": "kg"})}
                for n in nombres}
    monkeypatch.setattr(precios, "precios_chedraui", tienda)
    monkeypatch.setenv("JAIBO_DATOS_DUENO", str(tmp_path / "datos_dueno.yaml"))
    monkeypatch.setenv("JAIBO_SIN_REFERENCIA", "1")   # sin costos de referencia salvo en sus pruebas
    g._cache_ficha.clear()


# ------------------------------------------------------- herramientas financieras
def _fila(r, concepto):
    return next(f for f in r["filas"] if f[0] == concepto)


def test_indicadores_comparan_contra_el_periodo_anterior(db):
    r = fin.indicadores_negocio(db, dias=30)
    venta = _fila(r, "Venta cobrada")
    assert venta[1] > 0 and venta[2] > 0
    assert venta[3] == pytest.approx((venta[1] - venta[2]) / venta[2] * 100, abs=0.11)
    assert [a["columnas"][0] for a in r["apoyo"]][:1] == ["canal"]


def test_tendencia_mensual_marca_el_mes_en_curso(db):
    r = fin.tendencia_mensual(db, meses=12)
    meses = [f[0] for f in r["filas"]]
    assert meses[0] == "ene 2026" and meses[-1].endswith("(en curso)")
    assert r["grafica"]["tipo"] == "lineas"


def test_costeo_menu_clasifica_con_kasavana_smith(db):
    r = fin.costeo_menu(db, dias=90)
    cols = r["columnas"]
    clases = {f[cols.index("clase")] for f in r["filas"]}
    assert clases <= set(fin.ACCION_CLASE) and len(clases) >= 2
    for f in r["filas"]:
        precio, costo, margen = f[cols.index("precio")], f[cols.index("costo_insumos")], f[cols.index("margen_por_pieza")]
        assert margen == pytest.approx(precio - costo, abs=0.02)


def test_estado_de_resultados_resta_los_gastos_fijos(db):
    sin = fin.estado_resultados(db, dias=30)
    con = fin.estado_resultados(db, dias=30, gastos_fijos=GASTOS)
    utilidad = [f for f in con["filas"] if "tilidad" in f[0]]
    assert utilidad, con["filas"]
    contribucion = next(f for f in con["filas"] if "ontribuci" in f[0])
    gastos = [f[1] for f in con["filas"] if f[0] in ("(−) Renta", "(−) Sueldos y pagos al personal")]
    assert len(gastos) == 2 and sum(gastos) == pytest.approx(sum(GASTOS.values()) * 30 / fin.DIAS_POR_MES, abs=1)
    assert utilidad[-1][1] == pytest.approx(contribucion[1] - sum(gastos), abs=1)   # prorrateados a 30 días
    assert any("gasto" in s.lower() for s in sin["supuestos"])     # sin gastos, lo dice


def test_punto_de_equilibrio_sube_con_los_gastos(db):
    r = fin.punto_equilibrio(db, gastos_fijos=GASTOS)
    necesarias = [f[2] for f in r["filas"]]
    assert r["filas"][0][1] == sum(GASTOS.values())
    escenarios = sorted(r["filas"][1:], key=lambda f: f[1])
    assert [f[2] for f in escenarios] == sorted(f[2] for f in escenarios) and all(x > 0 for x in necesarias)


def test_referencia_de_carmen_llena_los_gastos_que_faltan_y_se_avisa(db, monkeypatch):
    monkeypatch.delenv("JAIBO_SIN_REFERENCIA")
    ref = nj.leer_referencia()
    assert ref["gastos_fijos_mensuales"]["renta"] > 0 and ref["precios_insumos"]["carne_res"] > 0
    costos = nj.cargar_costos()
    assert costos["gastos_origen"]["renta"] == "referencia" and costos["gastos_fijos"]["otros"] is None
    r = fin.estado_resultados(db, dias=30)
    renglones = {f[0] for f in r["filas"]}
    assert "(−) Luz" in renglones and "(−) Renta" in renglones
    assert any("REFERENCIA" in s for s in r["supuestos"])
    texto, gastos = g._texto_costos(costos, {})
    assert "dio el dueño: ninguno" in texto and "REFERENCIA" in texto and "otros gastos fijos" in texto
    # la carne de res usa el precio de referencia local (no el de la tienda simulada, $120)
    assert fin._precios_insumos(costos)["carne_res"]["precio_kg"] == ref["precios_insumos"]["carne_res"]


def test_lo_que_dice_el_dueno_manda_sobre_la_referencia(db, monkeypatch):
    monkeypatch.delenv("JAIBO_SIN_REFERENCIA")
    nj.guardar_datos_dueno(gastos={"renta": 6500}, precios_insumos={"carne_res": 180})
    costos = nj.cargar_costos()
    assert costos["gastos_fijos"]["renta"] == 6500 and costos["gastos_origen"]["renta"] == "dueño"
    assert fin._precios_insumos(costos)["carne_res"]["precio_kg"] == 180
    assert "renta" not in fin.gastos_de_referencia(costos["gastos_fijos"])
    assert "sueldos" in fin.gastos_de_referencia(costos["gastos_fijos"])
    texto, _ = g._texto_costos(costos, {})
    assert "dio el dueño: renta $6,500" in texto


def test_simular_precio_da_la_perdida_de_ventas_tolerable(db):
    r = fin.simular_precio(db, grupo="tortas", aumento_pct=10)
    cols = r["columnas"]
    for f in r["filas"]:
        m0, m1 = f[cols.index("margen_actual")], f[cols.index("margen_nuevo")]
        tolerable = f[cols.index("ventas_que_puedes_perder_sin_perder_dinero_pct")]
        assert m1 > m0 and tolerable == pytest.approx((1 - m0 / m1) * 100, abs=0.2)


def test_simular_precio_en_pesos(db):
    r = fin.simular_precio(db, grupo="tortas", aumento_pesos=5)
    cols = r["columnas"]
    for f in r["filas"]:
        assert f[cols.index("precio_nuevo")] == pytest.approx(f[cols.index("precio_actual")] + 5, abs=0.01)
    assert r["parametros"]["aumento_pesos"] == 5 and r["parametros"]["aumento_pct"] is None


def test_simular_precio_con_un_precio_para_varios_productos_no_falla(db):
    with pytest.raises(nj.ErrorAnalisis):
        fin.simular_precio(db, productos=["Barda normal", "Mega barda"], nuevo_precio=120)


def test_rendimiento_por_dia(db):
    r = fin.rendimiento_por_dia(db, semanas=12)
    assert {f[0] for f in r["filas"]} <= {"lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"}
    assert all(f[2] > 0 for f in r["filas"])


# ------------------------------------------------- modelos saturados (llm.py)
def test_modelo_saturado_pasa_al_final_de_la_cadena(monkeypatch):
    from datavoz import llm
    monkeypatch.setattr(llm, "_pausados", {})
    assert llm._pausa_por_error(Exception("503 UNAVAILABLE high demand")) == llm.PAUSA_SATURADO_S
    assert llm._pausa_por_error(Exception("429 RESOURCE_EXHAUSTED")) == llm.PAUSA_SIN_CUOTA_S
    assert llm._pausa_por_error(TimeoutError("timed out")) == llm.PAUSA_SIN_RESPUESTA_S
    assert llm._pausa_por_error(ValueError("JSON inválido")) == 0
    llm._pausados["a"] = float("inf")
    cadena = [("gemini", "a", None), ("gemini", "b", None)]
    assert [c[1] for c in llm._cadena_disponible(cadena)] == ["b", "a"]     # el pausado, como último recurso


# ------------------------------------------------------------ calculadora segura
@pytest.mark.parametrize("expresion, esperado", [
    ("6000 + 18000", 24000), ("24,000 / 2", 12000), ("round(24000 / 0.4, 0)", 60000), ("max(3, 4) * 2", 8),
    ("(100 - 80) / 80 * 100", 25), ("$1,500 × 2", 3000),
])
def test_calcular_hace_cuentas(expresion, esperado):
    assert fin.evaluar_expresion(expresion) == pytest.approx(esperado)


@pytest.mark.parametrize("expresion", ['__import__("os").system("dir")', "(1).real", "open('x')", "9 ** 9 ** 9",
                                       "[1, 2]", "lambda: 1", "a + 1"])
def test_calcular_rechaza_lo_que_no_es_una_cuenta(expresion):
    r = fin.calcular({"x": expresion})
    assert r["filas"][0][2] is None and r["filas"][0][3]


# ------------------------------------------------------- validación de llamadas
def _ctx(db):
    return {"ruta_db": db, "hoy": date(2026, 5, 1), "original": "¿cómo va el negocio?", "productos": nj.productos_de(db),
            "tablas": None, "gastos": dict(GASTOS), "sesion": {}}


def test_validar_llamada_limita_rangos_e_inyecta_gastos(db):
    ctx = _ctx(db)
    assert g.validar_llamada("indicadores_negocio", {"dias": 99999}, ctx)["dias"] == 30
    assert g.validar_llamada("indicadores_negocio", {"mes": 3, "anio": 2026}, ctx) == {"dias": None, "mes": 3, "anio": 2026}
    assert g.validar_llamada("punto_equilibrio", {}, ctx)["gastos_fijos"] == GASTOS
    assert g.validar_llamada("simular_precio", {"grupo": "inventado", "aumento_pct": 10}, ctx)["grupo"] is None
    pesos = g.validar_llamada("simular_precio", {"grupo": "tortas", "aumento_pesos": 5, "aumento_pct": 5}, ctx)
    assert pesos["aumento_pesos"] == 5 and pesos["aumento_pct"] is None
    with pytest.raises(ValueError):
        g.validar_llamada("borrar_ventas", {}, ctx)
    with pytest.raises(ValueError):
        g.validar_llamada("calcular", {"operaciones": {}}, ctx)
    with pytest.raises(ValueError):
        g.validar_llamada("simular_promocion", {"productos": {"Torta de unicornio": 1}, "precio_promocional": 99}, ctx)


def test_consulta_sql_del_gerente_es_de_solo_lectura(db):
    o = g.ejecutar_llamada("consulta_sql", {"sql": "DELETE FROM ordenes", "proposito": "x"}, _ctx(db))
    assert not o["ok"]
    o = g.ejecutar_llamada("consulta_sql", {"sql": "SELECT COUNT(*) AS n FROM ordenes", "proposito": "conteo"}, _ctx(db))
    assert o["ok"] and o["filas"][0][0] > 0


# --------------------------------------------------------------- datos del dueño
def test_solo_se_anotan_numeros_que_dijo_el_dueno():
    mensaje = "Pago 6,000 de renta y 18 mil de sueldos, y Rappi me cobra 30%"
    propuesta = {"gastos_fijos": {"renta": 6000, "sueldos": 18000, "luz": 2500},
                 "comisiones": {"rappi": 0.30, "didi": 0.22}, "precios_insumos": {"carne_res": 230}}
    assert g.validar_datos_dueno(propuesta, mensaje) == {"gastos_fijos": {"renta": 6000.0, "sueldos": 18000.0},
                                                        "comisiones": {"Rappi": 0.3}}


def test_guardar_datos_del_dueno_y_usarlos_en_los_costos():
    guardado = nj.guardar_datos_dueno(gastos={"renta": 6000, "luz": -5}, comisiones={"Didi": 0.9},
                                      precios_insumos={"carne_res": 230}, fuente="prueba")
    assert guardado == {"renta": 6000.0, "precio_carne_res": 230.0}       # lo inválido no se guarda
    costos = nj.cargar_costos()
    assert costos["gastos_fijos"]["renta"] == 6000 and costos["precios_insumos_dueno"]["carne_res"] == 230
    escrito = yaml.safe_load(Path(nj._ruta_datos_dueno()).read_text(encoding="utf-8"))
    assert "prueba" in escrito["actualizado"]["renta"]


# ------------------------------------------------------------------------ ruteo
@pytest.mark.parametrize("pregunta, esperado", [
    ("¿Cómo va el negocio?", True), ("¿Cuánto gano de verdad?", True), ("¿Me conviene abrir los lunes?", True),
    ("¿Qué régimen fiscal me conviene?", True), ("¿Me conviene subir el precio de las tortas?", True),
    ("¿Qué promoción me recomiendas para vender más?", False), ("¿Cuánto pan compro mañana?", False),
    ("¿Me conviene vender en Rappi?", False), ("¿Cuánto vendí ayer?", False),
])
def test_preguntas_que_van_al_gerente(pregunta, esperado):
    assert es_pregunta_de_gerente(pregunta) is esperado


def test_las_preguntas_de_la_evaluacion_no_cambian_de_ruta():
    casos = yaml.safe_load((RAIZ / "evaluacion" / "casos_jaibo.yaml").read_text(encoding="utf-8"))
    casos = casos.get("casos", casos) if isinstance(casos, dict) else casos
    textos = [(c, c.get("pregunta") or c.get("texto_hablado") or "") for c in casos]   # los de voz traen texto_hablado
    assert all(t for _, t in textos)
    desviadas = [t for c, t in textos if c.get("categoria") != "gerente" and es_pregunta_de_gerente(t)]
    assert desviadas == []


# ----------------------------------------------------------- el nodo en el grafo
def _llm_gerente(respuestas, llamadas):
    """LLM simulado: el Orquestador no debería ni consultarse; el Gerente planea y responde."""
    def responder(rol, sistema, usuario):
        llamadas.append((rol, usuario.split("\n", 1)[0]))
        if rol == "orquestador":
            return json.dumps({"intencion": "consulta_datos", "analisis": "gerente", "es_seguimiento": False,
                               "pregunta_completa": usuario.split("Mensaje del usuario:")[-1].strip(), "contexto": {}})
        if rol == "gerente":
            fase = "planear" if usuario.startswith("FASE: planear") else "responder"
            r = respuestas[fase]
            return r.pop(0) if isinstance(r, list) else r
        return "{}"
    return responder


def _plan(*herramientas, datos=None):
    return json.dumps({"entendi": "quiere saber cuánto gana", "plan": "estado de resultados",
                       "herramientas": [{"herramienta": h, "parametros": {}, "para_que": "calcular"} for h in herramientas],
                       "grafica_de": None, "datos_del_dueno": datos or {}})


def _preguntar(db, pregunta, respuestas):
    from datavoz.llm import establecer_simulador
    from datavoz.sistema import SesionDataVoz
    llamadas = []
    establecer_simulador(_llm_gerente(respuestas, llamadas))
    try:
        return SesionDataVoz(ruta_db=db, dominio="jaibo", guardar_trazas=False).preguntar(pregunta), llamadas
    finally:
        establecer_simulador(None)


def test_el_gerente_anota_gastos_calcula_y_verifica(db):
    venta = fin.estado_resultados(db, dias=30, gastos_fijos=GASTOS)["filas"][0][1]
    respuesta = json.dumps({"respuesta": f"En los últimos 30 días vendiste ${venta:,.0f}.\n\nRecomendación: revisa tus "
                                         "costos cada mes.", "faltan_herramientas": [],
                            "sugerencias": ["¿Cuánto tengo que vender para no perder?"]})
    r, llamadas = _preguntar(db, "Pago 6,000 de renta y 18 mil de sueldos, ¿cuánto gano?",
                             {"planear": _plan("estado_resultados", datos={"gastos_fijos": GASTOS}),
                              "responder": respuesta})
    agentes = [p["agente"] for p in r["pasos"]]
    assert "Gerente" in agentes and "Narrador" not in agentes and "Analista SQL" not in agentes
    assert [x[0] for x in llamadas] == ["gerente", "gerente"]           # el Orquestador lo rutea por reglas
    hn = r["herramienta_negocio"]
    assert hn["nombre"] == "gerente" and hn["datos_anotados"]["gastos_fijos"] == {"renta": 6000.0, "sueldos": 18000.0}
    assert hn["parametros"]["herramientas"][0]["parametros"]["gastos_fijos"] == GASTOS
    assert r["verificacion"]["ok"] and "Anoté" in r["respuesta"]
    assert hn["sugerencias"] == ["¿Cuánto tengo que vender para no perder?"]
    assert yaml.safe_load(Path(nj._ruta_datos_dueno()).read_text(encoding="utf-8"))["gastos_fijos_mensuales"] == GASTOS


def test_cifra_inventada_pide_una_correccion(db):
    buena = json.dumps({"respuesta": "Tus ventas van estables.\n\nRecomendación: sigue midiendo.",
                        "faltan_herramientas": [], "sugerencias": []})
    mala = json.dumps({"respuesta": "Ganas $987,654 al mes.", "faltan_herramientas": [], "sugerencias": []})
    r, llamadas = _preguntar(db, "¿Cómo va el negocio?", {"planear": _plan("indicadores_negocio"),
                                                          "responder": [mala, buena]})
    assert len(llamadas) == 3 and r["verificacion"]["ok"] and "987" not in r["respuesta"]


def test_respuesta_sin_cifras_pide_el_formato_completo(db):
    vaga = json.dumps({"respuesta": "Dime tus gastos y te digo.", "faltan_herramientas": [], "sugerencias": []})
    venta = fin.indicadores_negocio(db, dias=30)["filas"][0][1]
    buena = json.dumps({"respuesta": f"Vendiste ${venta:,.0f} en 30 días.\n\nRecomendación: dime tu renta.",
                        "faltan_herramientas": [], "sugerencias": []})
    r, llamadas = _preguntar(db, "¿Cómo va el negocio?", {"planear": _plan("indicadores_negocio"),
                                                          "responder": [vaga, buena]})
    assert len(llamadas) == 3                                           # planear, responder y corregir
    assert r["respuesta"].startswith("Vendiste") and r["verificacion"]["ok"]


def test_sin_modelo_responde_con_los_numeros(db):
    r, _ = _preguntar(db, "¿Cómo va el negocio?", {"planear": "no es json", "responder": "tampoco"})
    assert r["respuesta"].startswith("No pude consultar al modelo") and r["verificacion"]["ok"]
    assert [h["herramienta"] for h in r["herramienta_negocio"]["parametros"]["herramientas"]] == [
        "indicadores_negocio", "tendencia_mensual"]                 # plan por reglas

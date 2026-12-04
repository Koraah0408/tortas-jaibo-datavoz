"""Herramientas financieras del Gerente de Tortas Jaibo (cálculos deterministas, sin LLM).

Lo que haría un asesor financiero o de negocios con las ventas del POS y los costos que da el dueño:

  * ``indicadores_negocio``  ¿cómo va el negocio? (periodo contra el anterior y contra hace un año)
  * ``tendencia_mensual``    ventas, órdenes y ticket mes a mes (venta por día abierto para comparar justo)
  * ``costeo_menu``          costo de insumos y margen de cada platillo + ingeniería de menú (Kasavana y Smith:
                             Estrella, Caballo de batalla, Rompecabezas, Perro)
  * ``estado_resultados``    ventas − insumos − comisiones − empaque − gastos fijos = utilidad estimada
  * ``punto_equilibrio``     cuánto hay que vender al mes y al día para no perder
  * ``simular_precio``       qué pasa si subo (o bajo) un precio: cuántas ventas puedo perder sin perder dinero
  * ``rendimiento_por_dia``  venta y contribución de cada día de la semana (¿abro los lunes? ¿qué día flojo?)
  * ``calcular``             calculadora segura: las cuentas del Gerente quedan hechas por Python y verificadas

Todas leen la copia local de solo lectura con el mismo guardia de SQL que el Analista, devuelven la forma que
esperan el Visualizador y el verificador de cifras (``columnas``/``filas`` + ``apoyo``) y declaran sus SUPUESTOS.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from datetime import date, timedelta

import pandas as pd

from .limpiar_datos import DIAS_SEMANA
from .negocio_jaibo import (CANALES_APP, GASTOS_FIJOS, INSUMOS, ErrorAnalisis, _consulta, _en, _r, _resultado, cargar_costos,
                            productos_de, productos_de_grupo, resolver_producto)

_MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
PLATILLOS = ("Principal", "Desayuno", "Del Dia")
DIAS_POR_MES = 30.4
FOOD_COST_REFERENCIA = (28, 35)  # rango típico de costo de insumos (% de la venta) en comida rápida y fondas


def _fecha_max(ruta_db: str, registro: list[str]) -> date:
    f = _consulta("SELECT MAX(fecha) AS f FROM ordenes", ruta_db, registro)["f"].iloc[0]
    if f is None or pd.isna(f):
        raise ErrorAnalisis("No hay órdenes en la copia del POS.")
    return pd.to_datetime(f).date()


def _periodo(ruta_db: str, registro: list[str], dias: int | None = 30, mes: int | None = None,
             anio: int | None = None) -> tuple[date, date, str]:
    """(desde, hasta, etiqueta) de los últimos ``dias`` hasta el último dato, o de un mes concreto."""
    ultimo = _fecha_max(ruta_db, registro)
    if mes:
        mes = int(mes)
        if not anio:
            a = _consulta(f"SELECT MAX(anio) AS a FROM ordenes WHERE mes = {mes}", ruta_db, registro)["a"].iloc[0]
            if a is None or pd.isna(a):
                raise ErrorAnalisis("No hay ventas en ese mes.")
            anio = int(a)
        desde = date(int(anio), mes, 1)
        hasta = (date(int(anio) + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1))
        return desde, min(hasta, ultimo), f"{_MESES[mes - 1]} {anio}"
    dias = max(1, min(int(dias or 30), 730))
    return ultimo - timedelta(days=dias - 1), ultimo, f"últimos {dias} días"


def _entre(desde: date, hasta: date, alias: str = "") -> str:
    c = f"{alias}.fecha" if alias else "fecha"
    return f"{c} BETWEEN DATE '{desde.isoformat()}' AND DATE '{hasta.isoformat()}'"


def _pct(a, b, d: int = 1):
    return _r(100 * (a - b) / b, d) if a is not None and b else None


def _gastos(gastos_fijos: dict | None) -> tuple[dict, list[str]]:
    """Gastos fijos mensuales conocidos (costos.yaml + datos del dueño + los que dijo en esta conversación)."""
    base = dict(cargar_costos()["gastos_fijos"])
    for k, v in (gastos_fijos or {}).items():
        if k in GASTOS_FIJOS and v is not None:
            base[k] = float(v)
    conocidos = {k: v for k, v in base.items() if v is not None}
    faltan = [GASTOS_FIJOS[k] for k in GASTOS_FIJOS if base.get(k) is None]
    return conocidos, faltan


def gastos_de_referencia(conocidos: dict) -> list[str]:
    """Claves de ``conocidos`` que son la referencia de Cd. del Carmen (no un dato del dueño)."""
    costos = cargar_costos()
    origen, base = costos.get("gastos_origen") or {}, costos["gastos_fijos"]
    return [k for k, v in conocidos.items()
            if origen.get(k) == "referencia" and v is not None and abs(float(v) - float(base.get(k) or 0)) < 0.01]


def _aviso_referencia(conocidos: dict) -> list[str]:
    ref = gastos_de_referencia(conocidos)
    if not ref:
        return []
    lugar = cargar_costos().get("referencia_lugar") or "Ciudad del Carmen"
    return [f"SUPUESTO: {', '.join(GASTOS_FIJOS[k] for k in ref)} son costos de REFERENCIA de un local pequeño de "
            f"comida en {lugar}, no los del negocio (dime los tuyos y los cambio)"]


# ---------------------------------------------------------------------------
# Costo de insumos por platillo (receta × precios de referencia, o lo que dijo el dueño)
# ---------------------------------------------------------------------------
def _precios_insumos(costos: dict) -> dict:
    """Precio por kg (o pieza, el pan) de cada insumo: precios guardados de Chedraui o, si no hay, se consultan."""
    from ..conectores.precios import ErrorPrecios, leer_guardados, precios_insumos
    productos = (leer_guardados() or {}).get("productos") or {}
    ingr = (costos["ingredientes"].get("productos") or {})
    faltan = {k: v["chedraui"] for k, v in ingr.items() if k not in productos and v.get("chedraui")}
    faltan.update({k: costos["compras"][k]["buscar"] for k in ("pan_normal", "pan_mega")
                   if k not in productos and costos["compras"][k]["precio_por_pieza"] is None})
    if faltan:
        try:
            productos = {**productos, **(precios_insumos(faltan, costos["compras"]["codigo_postal"]).get("productos") or {})}
        except (ErrorPrecios, OSError):
            pass
    salida = {}
    for k, p in productos.items():
        if p and (p.get("precio_kg") or p.get("precio")):
            salida[k] = {"precio_kg": p.get("precio_kg"), "precio": p.get("precio"), "unidad": p.get("unidad")}
    for k, v in (costos.get("precios_referencia") or {}).items():  # referencia local (mayoreo) sobre el menudeo
        salida[k] = {"precio": v, "unidad": "kg", "precio_kg": v, "referencia": True}
    for k in ("pan_normal", "pan_mega"):
        manual = costos["compras"][k]["precio_por_pieza"]
        if manual is not None:
            salida[k] = {"precio": manual, "unidad": "pieza", "precio_kg": None, "del_dueno": True}
    for k, v in costos.get("precios_insumos_dueno", {}).items():  # lo que el dueño dijo que paga
        salida[k] = ({"precio": v, "unidad": "pieza", "precio_kg": None, "del_dueno": True} if k.startswith("pan_")
                     else {"precio": v, "unidad": "kg", "precio_kg": v, "del_dueno": True})
    return salida


def costo_recetas(ruta_db: str, precios: dict | None = None) -> dict[str, dict]:
    """Costo de insumos de cada torta según su receta: {producto: {"costo", "pan", "detalle": {insumo: $}}}."""
    from .negocio_jaibo import _receta_de
    costos = cargar_costos()
    ingr = costos["ingredientes"]
    recetas = ingr.get("recetas") or {}
    if not recetas:
        return {}
    precios = precios if precios is not None else _precios_insumos(costos)
    factor = float(ingr.get("factor_mega") or 1.35)
    menu = productos_de(ruta_db)
    megas = set(productos_de_grupo("pan mega", menu))
    tortas = set(productos_de_grupo("pan normal", menu)) | megas
    salida = {}
    for producto in sorted(tortas):
        receta = recetas.get(_receta_de(producto) or "")
        if not receta:
            continue
        es_mega = producto in megas
        pan = (precios.get("pan_mega" if es_mega else "pan_normal") or {}).get("precio")
        detalle, completo = {}, pan is not None
        for clave, gramos in receta.items():
            kg = float(gramos) * (factor if es_mega else 1) / 1000
            precio_kg = (precios.get(clave) or {}).get("precio_kg")
            if precio_kg is None:
                completo = False
                continue
            detalle[clave] = round(kg * float(precio_kg), 2)
        if completo:
            salida[producto] = {"costo": round(float(pan) + sum(detalle.values()), 2), "pan": float(pan),
                                "detalle": detalle}
    return salida


def _ventas_productos(ruta_db: str, desde: date, hasta: date, registro: list[str]) -> pd.DataFrame:
    df = _consulta(f"""
        SELECT producto, categoria, SUM(cantidad) AS unidades, SUM(total) AS venta,
               SUM(total) FILTER (WHERE precio_unitario > 0) / NULLIF(SUM(cantidad) FILTER (WHERE precio_unitario > 0), 0)
                   AS precio_promedio
        FROM ventas WHERE {_entre(desde, hasta)} AND categoria <> 'Interno' AND producto <> '--'
        GROUP BY producto, categoria HAVING SUM(cantidad) > 0""", ruta_db, registro)
    if df.empty:
        raise ErrorAnalisis("No hay ventas de productos en ese periodo.")
    df["unidades"] = df["unidades"].astype(float)
    df["venta"] = df["venta"].astype(float)
    return df


def _costos_unitarios(ruta_db: str, df: pd.DataFrame, precios: dict | None = None) -> tuple[list, list, list[str]]:
    """(costo, origen) por renglón de ``df`` y los supuestos usados."""
    costos = cargar_costos()
    recetas = costo_recetas(ruta_db, precios)
    fc, fc_sup = costos["food_cost_otros"]
    unit, origen = [], []
    for r in df.itertuples():
        precio = float(r.precio_promedio) if r.precio_promedio is not None and not pd.isna(r.precio_promedio) else None
        if r.producto in costos["costos_producto"]:
            unit.append(costos["costos_producto"][r.producto]), origen.append("costo que dio el dueño")
        elif r.producto in recetas:
            unit.append(recetas[r.producto]["costo"]), origen.append("receta × precios de referencia")
        elif precio:
            unit.append(round(precio * fc, 2)), origen.append(f"{fc:.0%} del precio" + (" (SUPUESTO)" if fc_sup else ""))
        else:
            unit.append(None), origen.append("sin precio")
    supuestos = []
    if recetas:
        propios = sorted(costos.get("precios_insumos_dueno", {}))
        ref = sorted(k for k in costos.get("precios_referencia", {}) if k not in costos.get("precios_insumos_dueno", {}))
        supuestos.append("tortas costeadas con su receta (gramos de costos.yaml) y precios de referencia de Chedraui al "
                         "menudeo; con tu proveedor seguramente pagas menos (dime cuánto pagas el kilo de carne)"
                         + (f"; {', '.join(INSUMOS.get(k, k) for k in ref)} con precio de referencia de "
                            f"{costos.get('referencia_lugar') or 'Ciudad del Carmen'}" if ref else "")
                         + (f"; precios que diste tú: {', '.join(propios)}" if propios else "")
                         + (" (SUPUESTO: porciones estimadas)" if costos["ingredientes"].get("supuesto", True) else ""))
    if any("del precio" in o for o in origen):
        supuestos.append(f"lo que no tiene receta (tacos, gorditas, bebidas, desayunos, platillo del día) se costea con "
                         f"{fc:.0%} del precio" + (" (SUPUESTO: dame el costo real de esos productos)" if fc_sup else ""))
    return unit, origen, supuestos


# ---------------------------------------------------------------------------
# 1) Indicadores del negocio: periodo contra el anterior y contra hace un año
# ---------------------------------------------------------------------------
def _kpis(ruta_db: str, desde: date, hasta: date, registro: list[str]) -> dict:
    o = _consulta(f"""
        SELECT COUNT(*) FILTER (WHERE NOT cancelada) AS ordenes,
               SUM(monto_total) FILTER (WHERE NOT cancelada) AS cobrado,
               COUNT(DISTINCT fecha) AS dias_abiertos,
               SUM(descuento) FILTER (WHERE NOT cancelada) AS descuentos,
               COUNT(*) FILTER (WHERE cancelada) AS corregidas,
               SUM(monto_total) FILTER (WHERE NOT cancelada AND canal IN ('Didi', 'Rappi')) AS apps,
               SUM(monto_total) FILTER (WHERE NOT cancelada AND canal IN ('Legacy', 'Automatas')) AS credito
        FROM ordenes WHERE {_entre(desde, hasta)}""", ruta_db, registro).iloc[0]
    if not o["ordenes"]:
        return {}
    menu = productos_de(ruta_db)
    tortas = productos_de_grupo("pan normal", menu) + productos_de_grupo("pan mega", menu)
    t = _consulta(f"SELECT SUM(cantidad) AS t FROM ventas WHERE {_entre(desde, hasta)} AND {_en('producto', tortas)}",
                  ruta_db, registro)["t"].iloc[0]
    cobrado, ordenes, dias = float(o["cobrado"] or 0), int(o["ordenes"]), int(o["dias_abiertos"] or 0)
    return {"venta_cobrada": _r(cobrado), "ordenes": ordenes, "ticket_promedio": _r(cobrado / ordenes),
            "dias_abiertos": dias, "venta_por_dia_abierto": _r(cobrado / dias) if dias else None,
            "ordenes_por_dia_abierto": _r(ordenes / dias, 1) if dias else None,
            "tortas_vendidas": int(t or 0), "descuentos_por_promociones": _r(o["descuentos"] or 0),
            "pedidos_corregidos": int(o["corregidas"] or 0),
            "porcentaje_venta_en_apps": _r(100 * float(o["apps"] or 0) / cobrado, 1) if cobrado else None,
            "venta_a_credito_empresas": _r(o["credito"] or 0)}


ETIQUETAS_KPI = {"venta_cobrada": "Venta cobrada", "ordenes": "Órdenes", "ticket_promedio": "Ticket promedio",
                 "dias_abiertos": "Días que abrió", "venta_por_dia_abierto": "Venta por día abierto",
                 "ordenes_por_dia_abierto": "Órdenes por día abierto", "tortas_vendidas": "Tortas vendidas",
                 "descuentos_por_promociones": "Descuentos por promociones", "pedidos_corregidos": "Pedidos corregidos",
                 "porcentaje_venta_en_apps": "% de la venta en Didi y Rappi",
                 "venta_a_credito_empresas": "Venta a crédito (Legacy y Automatas)"}


def indicadores_negocio(ruta_db: str, dias: int | None = 30, mes: int | None = None, anio: int | None = None) -> dict:
    registro: list[str] = []
    desde, hasta, etiqueta = _periodo(ruta_db, registro, dias, mes, anio)
    largo = (hasta - desde).days + 1
    prev_hasta = desde - timedelta(days=1)
    prev_desde = prev_hasta - timedelta(days=largo - 1)
    if mes:  # el mes anterior completo
        prev_desde = date(prev_hasta.year, prev_hasta.month, 1)
    try:
        anio_desde, anio_hasta = desde.replace(year=desde.year - 1), hasta.replace(year=hasta.year - 1)
    except ValueError:  # 29 de febrero
        anio_desde, anio_hasta = desde - timedelta(days=365), hasta - timedelta(days=365)
    actual = _kpis(ruta_db, desde, hasta, registro)
    if not actual:
        raise ErrorAnalisis("No hay órdenes en ese periodo.")
    previo = _kpis(ruta_db, prev_desde, prev_hasta, registro)
    hace_anio = _kpis(ruta_db, anio_desde, anio_hasta, registro)
    filas = []
    for k, nombre in ETIQUETAS_KPI.items():
        a, p, h = actual.get(k), previo.get(k), hace_anio.get(k)
        filas.append([nombre, a, p, _pct(a, p) if k != "porcentaje_venta_en_apps" else None, h,
                      _pct(a, h) if k != "porcentaje_venta_en_apps" else None])
    canales = _consulta(f"""
        SELECT canal, COUNT(*) AS ordenes, ROUND(SUM(monto_total), 2) AS venta_cobrada,
               ROUND(100.0 * SUM(monto_total) / SUM(SUM(monto_total)) OVER (), 1) AS porcentaje
        FROM ordenes WHERE NOT cancelada AND {_entre(desde, hasta)} GROUP BY canal ORDER BY venta_cobrada DESC""",
                        ruta_db, registro)
    top = _consulta(f"""
        WITH a AS (SELECT producto, SUM(cantidad) AS u, SUM(total) AS v FROM ventas
                   WHERE {_entre(desde, hasta)} AND categoria <> 'Interno' AND producto <> '--' GROUP BY producto),
             p AS (SELECT producto, SUM(cantidad) AS u FROM ventas WHERE {_entre(prev_desde, prev_hasta)} GROUP BY producto)
        SELECT a.producto, CAST(a.u AS INTEGER) AS unidades, ROUND(a.v, 2) AS venta,
               CAST(p.u AS INTEGER) AS unidades_periodo_anterior,
               ROUND(100.0 * (a.u - p.u) / NULLIF(p.u, 0), 1) AS cambio_pct
        FROM a LEFT JOIN p USING (producto) ORDER BY a.v DESC LIMIT 8""", ruta_db, registro)
    dias_sem = _consulta(f"""
        WITH d AS (SELECT fecha, num_dia_semana, dia_semana, SUM(monto_total) AS v FROM ordenes
                   WHERE NOT cancelada AND {_entre(desde, hasta)} GROUP BY fecha, num_dia_semana, dia_semana)
        SELECT dia_semana, COUNT(*) AS dias_abiertos, ROUND(AVG(v), 2) AS venta_promedio_por_dia
        FROM d GROUP BY dia_semana, num_dia_semana ORDER BY num_dia_semana""", ruta_db, registro)
    explicacion = (f"Indicadores del negocio de {etiqueta} ({desde} a {hasta}) contra el periodo anterior de la misma "
                   f"duración ({prev_desde} a {prev_hasta}) y contra las mismas fechas de hace un año "
                   f"({anio_desde} a {anio_hasta}, si hay datos). La «venta por día abierto» compara justo aunque "
                   "un periodo haya tenido más días cerrados. Venta cobrada = órdenes no canceladas.")
    return _resultado(f"Cómo va el negocio · {etiqueta}",
                      ["indicador", "periodo_actual", "periodo_anterior", "cambio_pct", "hace_un_anio",
                       "cambio_vs_hace_un_anio_pct"], filas, explicacion,
                      ["la venta a crédito de Legacy y Automatas entra a la caja cuando paga la empresa"],
                      [{"proposito": "venta por canal en el periodo", "columnas": list(canales.columns),
                        "filas": canales.values.tolist()},
                       {"proposito": "productos que más dinero dejaron y su cambio contra el periodo anterior",
                        "columnas": list(top.columns), "filas": top.values.tolist()},
                       {"proposito": "venta promedio por día de la semana en el periodo",
                        "columnas": list(dias_sem.columns), "filas": dias_sem.values.tolist()}],
                      {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "dias": None if mes else dias,
                       "mes": mes, "anio": anio}, registro, {"tipo": "tabla", "titulo": f"Cómo va el negocio ({etiqueta})"})


# ---------------------------------------------------------------------------
# 2) Tendencia mes a mes
# ---------------------------------------------------------------------------
def tendencia_mensual(ruta_db: str, meses: int | None = 12) -> dict:
    registro: list[str] = []
    meses = max(3, min(int(meses or 12), 36))
    df = _consulta(f"""
        SELECT anio, mes, COUNT(DISTINCT fecha) AS dias_abiertos, COUNT(*) AS ordenes,
               ROUND(SUM(monto_total), 2) AS venta_cobrada, ROUND(AVG(monto_total), 2) AS ticket_promedio
        FROM ordenes WHERE NOT cancelada GROUP BY anio, mes ORDER BY anio DESC, mes DESC LIMIT {meses}""",
                   ruta_db, registro).iloc[::-1]
    if df.empty:
        raise ErrorAnalisis("No hay órdenes en la copia del POS.")
    ultimo = _fecha_max(ruta_db, registro)
    filas, previo = [], None
    for r in df.itertuples():
        por_dia = _r(r.venta_cobrada / r.dias_abiertos) if r.dias_abiertos else None
        en_curso = (int(r.anio), int(r.mes)) == (ultimo.year, ultimo.month)
        filas.append([f"{_MESES[int(r.mes) - 1]} {int(r.anio)}" + (" (en curso)" if en_curso else ""),
                      int(r.dias_abiertos), int(r.ordenes), float(r.venta_cobrada), float(r.ticket_promedio), por_dia,
                      _pct(por_dia, previo)])
        previo = por_dia
    completos = [f for f in filas if "(en curso)" not in f[0]]
    apoyo = []
    if len(completos) >= 2:
        mejor = max(completos, key=lambda f: f[5] or 0)
        peor = min(completos, key=lambda f: f[5] or 0)
        primero, ultimo_c = completos[0], completos[-1]
        apoyo.append({"proposito": "resumen de la tendencia (meses completos, venta por día abierto)",
                      "columnas": ["concepto", "mes", "venta_por_dia_abierto"],
                      "filas": [["mejor mes", mejor[0], mejor[5]], ["peor mes", peor[0], peor[5]],
                                ["primer mes de la serie", primero[0], primero[5]],
                                ["último mes completo", ultimo_c[0], ultimo_c[5]],
                                ["cambio del primer al último mes completo (%)", "", _pct(ultimo_c[5], primero[5])],
                                ["cambio del mejor mes al último mes completo (%)", "", _pct(ultimo_c[5], mejor[5])]]})
    explicacion = (f"Ventas de los últimos {len(filas)} meses: días que abrió, órdenes, venta cobrada, ticket promedio y "
                   "venta por día abierto (la forma justa de comparar meses con distinto número de días abiertos), con su "
                   "cambio contra el mes anterior. El mes en curso está incompleto.")
    return _resultado("Tendencia mes a mes", ["mes", "dias_abiertos", "ordenes", "venta_cobrada", "ticket_promedio",
                                              "venta_por_dia_abierto", "cambio_vs_mes_anterior_pct"],
                      filas, explicacion, ["si la venta cae de golpe, descarta primero que parte de la venta se esté "
                                           "registrando fuera del POS antes de sacar conclusiones"],
                      apoyo, {"meses": meses}, registro,
                      {"tipo": "lineas", "x": "mes", "y": ["venta_por_dia_abierto"],
                       "titulo": "Venta por día abierto, mes a mes"})


# ---------------------------------------------------------------------------
# 3) Costeo del menú e ingeniería de menú
# ---------------------------------------------------------------------------
ACCION_CLASE = {
    "Estrella": "cuídala: mantén porción y calidad, ponla a la vista y no la descuentes",
    "Caballo de batalla": "se vende mucho pero deja poco: sube un poco el precio o ajusta la porción o el costo",
    "Rompecabezas": "deja buen margen pero se vende poco: promuévela, recomiéndala o dale mejor lugar en el menú",
    "Perro": "se vende poco y deja poco: considera quitarla, cambiarla o venderla solo en combo",
}


def costeo_menu(ruta_db: str, dias: int | None = 90, precios: dict | None = None) -> dict:
    registro: list[str] = []
    desde, hasta, etiqueta = _periodo(ruta_db, registro, dias)
    df = _ventas_productos(ruta_db, desde, hasta, registro)
    df["costo"], df["origen"], supuestos = _costos_unitarios(ruta_db, df, precios)
    df = df.dropna(subset=["costo", "precio_promedio"])
    df = df[df["precio_promedio"] > 0]
    df["grupo"] = ["Bebidas" if c == "Bebidas" else "Platillos" for c in df["categoria"]]
    df["margen"] = df["precio_promedio"] - df["costo"]
    df["food_cost"] = 100 * df["costo"] / df["precio_promedio"]
    df["contribucion"] = df["margen"] * df["unidades"]
    filas = []
    for grupo, g in df.groupby("grupo"):
        n = len(g)
        total_u = g["unidades"].sum()
        margen_prom = (g["margen"] * g["unidades"]).sum() / total_u if total_u else 0
        for r in g.sort_values("contribucion", ascending=False).itertuples():
            popularidad = 100 * r.unidades / total_u if total_u else 0
            popular = popularidad >= 70 / n  # 70 % de la participación «justa» (Kasavana y Smith)
            rentable = r.margen >= margen_prom
            clase = ("Estrella" if popular and rentable else "Caballo de batalla" if popular else
                     "Rompecabezas" if rentable else "Perro")
            filas.append([r.producto, grupo, int(r.unidades), _r(r.precio_promedio), _r(r.costo), _r(r.margen),
                          _r(r.food_cost, 1), _r(r.contribucion), _r(popularidad, 1), clase, ACCION_CLASE[clase],
                          r.origen])
    filas.sort(key=lambda f: -(f[7] or 0))
    venta, costo = float((df["precio_promedio"] * df["unidades"]).sum()), float((df["costo"] * df["unidades"]).sum())
    resumen = [["food cost ponderado del periodo (%)", _r(100 * costo / venta, 1) if venta else None],
               ["rango de referencia de food cost (%)", f"{FOOD_COST_REFERENCIA[0]} a {FOOD_COST_REFERENCIA[1]}"],
               ["venta de productos del periodo", _r(venta)], ["costo de insumos estimado del periodo", _r(costo)],
               ["contribución de los productos (venta − insumos)", _r(venta - costo)]]
    recetas = costo_recetas(ruta_db, precios)
    detalle = []
    for producto, c in recetas.items():
        partes = sorted(c["detalle"].items(), key=lambda kv: -kv[1])[:3]
        detalle.append([producto, c["pan"], *(f"{k.replace('_', ' ')} ${v:,.2f}" for k, v in partes),
                        *([""] * (3 - len(partes))), c["costo"]])
    apoyo = [{"proposito": "resumen del costeo", "columnas": ["concepto", "valor"], "filas": resumen}]
    if detalle:
        apoyo.append({"proposito": "costo de cada torta según su receta (pan + insumos más caros)",
                      "columnas": ["torta", "pan", "insumo_1", "insumo_2", "insumo_3", "costo_total"], "filas": detalle})
    explicacion = (f"Costeo del menú con las ventas de {etiqueta} ({desde} a {hasta}): precio promedio cobrado, costo de "
                   "insumos por pieza, margen por pieza (precio − insumos), food cost (insumos ÷ precio) y contribución "
                   "total (margen × piezas). Ingeniería de menú de Kasavana y Smith, por separado en platillos y bebidas: "
                   "un producto es popular si vende al menos el 70 % de lo que le tocaría en partes iguales, y rentable "
                   "si su margen por pieza está arriba del margen promedio ponderado de su grupo. No incluye comisiones "
                   "de apps, empaque ni gastos fijos. Supuestos: " + "; ".join(supuestos) + ".")
    return _resultado("Costeo e ingeniería de menú",
                      ["producto", "grupo", "unidades", "precio", "costo_insumos", "margen_por_pieza", "food_cost_pct",
                       "contribucion_total", "popularidad_pct", "clase", "que_hacer", "costo_de"],
                      filas, explicacion, supuestos, apoyo, {"dias": dias}, registro,
                      {"tipo": "barras_horizontales", "x": "producto", "y": ["contribucion_total"],
                       "titulo": "Lo que te deja cada producto (venta − insumos)"})


# ---------------------------------------------------------------------------
# 4) Estado de resultados estimado
# ---------------------------------------------------------------------------
def _contribucion(ruta_db: str, desde: date, hasta: date, registro: list[str], precios: dict | None = None) -> dict:
    """Ventas, insumos, comisiones y empaque de un periodo (lo que cambia con lo que vendes)."""
    costos = cargar_costos()
    canal = _consulta(f"""SELECT canal, COUNT(*) AS ordenes, SUM(monto_total) AS venta,
                                 COUNT(*) FILTER (WHERE tipo_orden = 'Para Llevar' OR canal IN ('Didi', 'Rappi')) AS llevar
                          FROM ordenes WHERE NOT cancelada AND {_entre(desde, hasta)} GROUP BY canal""",
                      ruta_db, registro)
    if canal.empty:
        raise ErrorAnalisis("No hay órdenes en ese periodo.")
    venta = float(canal["venta"].sum())
    comisiones, sup_com = 0.0, []
    for r in canal.itertuples():
        if r.canal in CANALES_APP:
            pct, sup = costos["comisiones"].get(r.canal, (0.25, True))
            comisiones += float(r.venta) * pct
            sup_com.append(f"comisión de {r.canal} de {pct:.0%}" + (" (SUPUESTO)" if sup else ""))
    df = _ventas_productos(ruta_db, desde, hasta, registro)
    df["costo"], _, supuestos = _costos_unitarios(ruta_db, df, precios)
    insumos = float((df["costo"].fillna(0) * df["unidades"]).sum())
    emp, emp_sup = costos["empaque_por_orden"]
    empaque = emp * float(canal["llevar"].sum())
    supuestos = supuestos + sup_com + [f"empaque de ${emp:,.2f} por orden para llevar o de app"
                                       + (" (SUPUESTO)" if emp_sup else "")]
    return {"venta": venta, "insumos": insumos, "comisiones": comisiones, "empaque": empaque,
            "contribucion": venta - insumos - comisiones - empaque, "ordenes": int(canal["ordenes"].sum()),
            "dias_abiertos": int(_consulta(f"SELECT COUNT(DISTINCT fecha) AS n FROM ordenes WHERE {_entre(desde, hasta)}",
                                           ruta_db, registro)["n"].iloc[0]),
            "credito": float(canal[canal["canal"].isin(["Legacy", "Automatas"])]["venta"].sum()), "supuestos": supuestos}


def estado_resultados(ruta_db: str, dias: int | None = 30, mes: int | None = None, anio: int | None = None,
                      gastos_fijos: dict | None = None, precios: dict | None = None) -> dict:
    registro: list[str] = []
    desde, hasta, etiqueta = _periodo(ruta_db, registro, dias, mes, anio)
    c = _contribucion(ruta_db, desde, hasta, registro, precios)
    conocidos, faltan = _gastos(gastos_fijos)
    calendario = (hasta - desde).days + 1
    factor = 1.0 if mes and calendario >= 28 else calendario / DIAS_POR_MES
    fijos = sum(conocidos.values()) * factor
    v = c["venta"] or 1

    def fila(concepto, monto):
        return [concepto, _r(monto), _r(100 * monto / v, 1)]
    filas = [fila("Venta cobrada", c["venta"]), fila("(−) Insumos (food cost)", c["insumos"]),
             fila("(−) Comisiones de Didi y Rappi", c["comisiones"]), fila("(−) Empaque", c["empaque"]),
             fila("= Margen de contribución", c["contribucion"])]
    for k, monto in conocidos.items():
        filas.append(fila(f"(−) {GASTOS_FIJOS.get(k, k).capitalize()}", monto * factor))
    if conocidos:
        filas.append(fila("= Utilidad estimada" + (" (faltan gastos)" if faltan else ""), c["contribucion"] - fijos))
    supuestos = list(c["supuestos"]) + _aviso_referencia(conocidos)
    if faltan:
        supuestos.append("no conozco estos gastos fijos: " + ", ".join(faltan)
                         + (" (la utilidad real será menor)" if conocidos else
                            "; sin ellos solo puedo darte el margen de contribución, no la utilidad"))
    if factor != 1.0:
        supuestos.append(f"gastos fijos mensuales prorrateados a {calendario} días")
    apoyo = [{"proposito": "indicadores contra referencias de restaurantes", "columnas": ["indicador", "tu_negocio", "referencia"],
              "filas": [["food cost (% de la venta)", _r(100 * c["insumos"] / v, 1),
                         f"{FOOD_COST_REFERENCIA[0]} a {FOOD_COST_REFERENCIA[1]}"],
                        ["comisiones de apps (% de la venta total)", _r(100 * c["comisiones"] / v, 1), "—"],
                        ["margen de contribución (% de la venta)", _r(100 * c["contribucion"] / v, 1), "—"]]
              + ([["sueldos (% de la venta)", _r(100 * conocidos['sueldos'] * factor / v, 1), "25 a 35"],
                  ["prime cost: insumos + sueldos (% de la venta)",
                   _r(100 * (c["insumos"] + conocidos["sueldos"] * factor) / v, 1), "55 a 65"]]
                 if "sueldos" in conocidos else [])},
             {"proposito": "datos del periodo", "columnas": ["concepto", "valor"],
              "filas": [["órdenes", c["ordenes"]], ["días que abrió", c["dias_abiertos"]],
                        ["días calendario", calendario], ["venta a crédito por cobrar a empresas", _r(c["credito"])],
                        ["gastos fijos mensuales conocidos", _r(sum(conocidos.values()))]]}]
    explicacion = (f"Estado de resultados estimado de {etiqueta} ({desde} a {hasta}): venta cobrada menos lo que cambia "
                   "con lo que vendes (insumos según el costeo del menú, comisiones de las apps y empaque) = margen de "
                   "contribución; menos los gastos fijos que conozco = utilidad estimada. Es una estimación: el POS no "
                   "guarda costos. Supuestos: " + "; ".join(supuestos) + ".")
    return _resultado(f"Estado de resultados · {etiqueta}", ["concepto", "monto", "porcentaje_de_la_venta"], filas,
                      explicacion, supuestos, apoyo,
                      {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "gastos_fijos": conocidos}, registro,
                      # sin gráfica: son 5 a 8 cifras que la respuesta ya dice (un dato se muestra una vez); la tabla
                      # completa queda en «Ver cómo lo calculé»
                      {"tipo": "ninguna"})


# ---------------------------------------------------------------------------
# 5) Punto de equilibrio
# ---------------------------------------------------------------------------
def punto_equilibrio(ruta_db: str, dias: int | None = 90, gastos_fijos: dict | None = None,
                     precios: dict | None = None) -> dict:
    registro: list[str] = []
    desde, hasta, _ = _periodo(ruta_db, registro, dias)
    c = _contribucion(ruta_db, desde, hasta, registro, precios)
    if c["contribucion"] <= 0:
        raise ErrorAnalisis("Con los costos estimados el margen de contribución no es positivo: revisa los costos.")
    mc = c["contribucion"] / c["venta"]
    calendario = (hasta - desde).days + 1
    venta_mes = c["venta"] / calendario * DIAS_POR_MES
    dias_mes = c["dias_abiertos"] / calendario * DIAS_POR_MES
    ticket = c["venta"] / c["ordenes"]
    conocidos, faltan = _gastos(gastos_fijos)
    escenarios = []
    if conocidos:
        escenarios.append(("tus gastos fijos conocidos", sum(conocidos.values())))
    escenarios += [(f"si tus gastos fijos fueran ${g:,.0f}", g) for g in (10000, 20000, 30000, 40000)
                   if not conocidos or abs(g - sum(conocidos.values())) > 1]
    filas = []
    for nombre, g in escenarios:
        necesaria = g / mc
        filas.append([nombre, _r(g), _r(necesaria), _r(necesaria / dias_mes) if dias_mes else None,
                      _r(necesaria / dias_mes / ticket, 1) if dias_mes else None, _r(venta_mes),
                      _r(venta_mes - necesaria), _r(100 * (venta_mes - necesaria) / venta_mes, 1)])
    supuestos = list(c["supuestos"]) + _aviso_referencia(conocidos)
    if faltan:
        supuestos.append("faltan gastos fijos (" + ", ".join(faltan) + "): " +
                         ("el punto de equilibrio real es más alto" if conocidos else "por eso muestro escenarios"))
    explicacion = (f"Punto de equilibrio: venta mensual necesaria = gastos fijos ÷ margen de contribución. Con las ventas "
                   f"del {desde} al {hasta}, de cada peso que cobras quedan {mc * 100:.1f} centavos después de insumos, "
                   "comisiones y empaque para pagar los gastos fijos. Se compara con tu venta mensual actual (venta del "
                   "periodo llevada a un mes) y se traduce a venta y órdenes por día abierto con tu ticket promedio. "
                   "«Margen de seguridad» = cuánto puede caer la venta antes de perder. Supuestos: "
                   + "; ".join(supuestos) + ".")
    apoyo = [{"proposito": "datos base del cálculo", "columnas": ["concepto", "valor"],
              "filas": [["margen de contribución (% de la venta)", _r(100 * mc, 1)],
                        ["venta mensual actual (estimada)", _r(venta_mes)],
                        ["días que abres al mes (promedio)", _r(dias_mes, 1)], ["ticket promedio", _r(ticket)],
                        ["venta necesaria por cada $1,000 de gastos fijos", _r(1000 / mc)]]}]
    return _resultado("Punto de equilibrio", ["escenario", "gastos_fijos_mensuales", "venta_mensual_necesaria",
                                              "venta_por_dia_abierto_necesaria", "ordenes_por_dia_necesarias",
                                              "venta_mensual_actual", "diferencia_mensual", "margen_de_seguridad_pct"],
                      filas, explicacion, supuestos, apoyo, {"dias": dias, "gastos_fijos": conocidos}, registro,
                      {"tipo": "barras", "x": "escenario", "y": ["venta_mensual_necesaria", "venta_mensual_actual"],
                       "titulo": "Lo que necesitas vender al mes contra lo que vendes"})


# ---------------------------------------------------------------------------
# 6) Simular un cambio de precio
# ---------------------------------------------------------------------------
GRUPOS_PRECIO = {"tortas": None, "bebidas": "Bebidas", "todo": "*", "menu": "*", "platillos": "platillos"}


def _productos_para_precio(ruta_db: str, productos: list[str] | None, grupo: str | None) -> list[str]:
    menu = productos_de(ruta_db)
    if productos:
        elegidos = [p for p in (resolver_producto(str(x), menu) for x in productos) if p]
        if not elegidos:
            raise ErrorAnalisis("No encontré esos productos en el menú.")
        return list(dict.fromkeys(elegidos))
    g = (grupo or "tortas").lower()
    if g in ("tortas", "torta"):
        return productos_de_grupo("pan normal", menu) + productos_de_grupo("pan mega", menu)
    cats = _consulta("SELECT DISTINCT producto, categoria FROM productos", ruta_db, [])
    if g == "bebidas":
        return [p for p, c in cats.values if c == "Bebidas" and p in menu and p != "--"]
    if g == "platillos":
        return [p for p, c in cats.values if c in PLATILLOS and p in menu]
    return [p for p, c in cats.values if c != "Interno" and p in menu and p != "--"]


def simular_precio(ruta_db: str, productos: list[str] | None = None, grupo: str | None = None,
                   aumento_pct: float | None = None, nuevo_precio: float | None = None, dias: int | None = 90,
                   precios: dict | None = None, aumento_pesos: float | None = None) -> dict:
    """Cambio de precio en % (``aumento_pct``), en pesos para cada producto (``aumento_pesos``, «súbele 5 pesos») o un
    precio nuevo (``nuevo_precio``, un solo producto)."""
    registro: list[str] = []
    elegidos = _productos_para_precio(ruta_db, productos, grupo)
    if aumento_pesos is not None:
        aumento_pesos = float(aumento_pesos)
        if not -200 <= aumento_pesos <= 500 or aumento_pesos == 0:
            raise ErrorAnalisis("El cambio de precio en pesos debe estar entre −$200 y +$500.")
        aumento_pct = nuevo_precio = None
    elif aumento_pct is None and nuevo_precio is None:
        aumento_pct = 10.0
    if aumento_pct is not None:
        aumento_pct = float(aumento_pct)
        aumento_pct = aumento_pct * 100 if abs(aumento_pct) < 1 else aumento_pct
        if not -50 <= aumento_pct <= 100:
            raise ErrorAnalisis("El cambio de precio debe estar entre −50 % y +100 %.")
    desde, hasta, etiqueta = _periodo(ruta_db, registro, dias)
    df = _ventas_productos(ruta_db, desde, hasta, registro)
    df = df[df["producto"].isin(elegidos)].copy()
    if df.empty:
        raise ErrorAnalisis("Esos productos no tuvieron ventas en el periodo.")
    if nuevo_precio is not None and len(df) > 1:
        if aumento_pct is None and aumento_pesos is None:
            raise ErrorAnalisis("Para un precio nuevo en pesos dime un solo producto, o dime el % de aumento.")
        nuevo_precio = None
    df["costo"], df["origen"], supuestos = _costos_unitarios(ruta_db, df, precios)
    semanas = max(1.0, ((hasta - desde).days + 1) / 7)
    filas, extra_total, actual_total = [], 0.0, 0.0
    for r in df.sort_values("unidades", ascending=False).itertuples():
        if r.precio_promedio is None or pd.isna(r.precio_promedio) or r.costo is None:
            continue
        precio = round(float(r.precio_promedio), 2)
        if aumento_pesos is not None:
            nuevo = precio + aumento_pesos
        elif nuevo_precio is not None and len(df) == 1:
            nuevo = float(nuevo_precio)
        else:
            nuevo = round(precio * (1 + aumento_pct / 100))
        m0, m1 = precio - r.costo, nuevo - r.costo
        u = r.unidades / semanas
        extra = (m1 - m0) * u
        extra_total += extra
        actual_total += m0 * u
        perder = 100 * (1 - m0 / m1) if m1 > 0 and m1 > m0 else None
        necesita = 100 * (m0 / m1 - 1) if m1 > 0 and m1 < m0 else None
        filas.append([r.producto, precio, _r(nuevo), _r(r.costo), _r(m0), _r(m1), _r(u, 1), _r(extra),
                      _r(perder, 1), _r(u * m0 / m1, 1) if m1 > 0 else None, _r(necesita, 1)])
    if not filas:
        raise ErrorAnalisis("No pude calcular precios o costos de esos productos.")
    explicacion = (f"Simulación de precio con las ventas de {etiqueta} ({desde} a {hasta}). Para cada producto: margen por "
                   "pieza (precio − insumos) hoy y con el precio nuevo, piezas por semana, cuánto más dejaría por semana "
                   "si se vendiera lo mismo y el máximo de ventas que puedes perder sin ganar menos que hoy "
                   "(1 − margen actual ÷ margen nuevo). Si es una baja de precio, cuánto tendrían que subir las ventas "
                   "para no perder. No sabemos cuántos clientes dejarían de comprar: por eso conviene probarlo unas "
                   "semanas y medir. Supuestos: " + "; ".join(supuestos) + ".")
    apoyo = [{"proposito": "resumen de la simulación (por semana)", "columnas": ["concepto", "valor"],
              "filas": [["margen semanal de esos productos hoy", _r(actual_total)],
                        ["margen extra por semana si se vende lo mismo", _r(extra_total)],
                        ["margen extra por mes si se vende lo mismo", _r(extra_total * DIAS_POR_MES / 7)]]}]
    return _resultado("Simulación de precio",
                      ["producto", "precio_actual", "precio_nuevo", "costo_insumos", "margen_actual", "margen_nuevo",
                       "piezas_por_semana", "margen_extra_por_semana_si_se_vende_igual",
                       "ventas_que_puedes_perder_sin_perder_dinero_pct", "piezas_minimas_por_semana",
                       "ventas_que_tendrian_que_subir_pct"],
                      filas, explicacion, supuestos, apoyo,
                      {"productos": elegidos, "aumento_pct": aumento_pct, "aumento_pesos": aumento_pesos,
                       "nuevo_precio": nuevo_precio, "dias": dias},
                      registro, {"tipo": "barras_horizontales", "x": "producto",
                                 "y": ["margen_extra_por_semana_si_se_vende_igual"],
                                 "titulo": "Lo que ganarías de más por semana si se vende igual"})


# ---------------------------------------------------------------------------
# 7) Rendimiento por día de la semana (¿abro los lunes? ¿qué día reforzar?)
# ---------------------------------------------------------------------------
def rendimiento_por_dia(ruta_db: str, semanas: int | None = 26, gastos_fijos: dict | None = None,
                        precios: dict | None = None) -> dict:
    registro: list[str] = []
    semanas = max(4, min(int(semanas or 26), 104))
    desde, hasta, _ = _periodo(ruta_db, registro, semanas * 7)
    c = _contribucion(ruta_db, desde, hasta, registro, precios)
    mc = c["contribucion"] / c["venta"] if c["venta"] else 0
    df = _consulta(f"""
        WITH d AS (SELECT fecha, num_dia_semana, dia_semana, COUNT(*) AS o, SUM(monto_total) AS v FROM ordenes
                   WHERE NOT cancelada AND {_entre(desde, hasta)} GROUP BY fecha, num_dia_semana, dia_semana)
        SELECT num_dia_semana, dia_semana, COUNT(*) AS dias_abiertos, AVG(v) AS venta_promedio, AVG(o) AS ordenes,
               MAX(fecha) AS ultima_vez_abierto
        FROM d GROUP BY num_dia_semana, dia_semana ORDER BY num_dia_semana""", ruta_db, registro)
    abiertos = {int(r.num_dia_semana): r for r in df.itertuples()}
    filas = []
    for i, nombre in enumerate(DIAS_SEMANA, start=1):
        r = abiertos.get(i)
        if r is None:
            filas.append([nombre, 0, None, None, None, f"no abrió en las últimas {semanas} semanas"])
            continue
        filas.append([nombre, int(r.dias_abiertos), _r(r.venta_promedio), _r(r.ordenes, 1),
                      _r(r.venta_promedio * mc), str(r.ultima_vez_abierto)[:10]])
    conocidos, _ = _gastos(gastos_fijos)
    supuestos = (list(c["supuestos"]) + ["la contribución por día no resta sueldos ni gastos de abrir ese día"]
                 + _aviso_referencia({k: v for k, v in conocidos.items() if k == "sueldos"}))
    apoyo = [{"proposito": "datos base", "columnas": ["concepto", "valor"],
              "filas": [["margen de contribución (% de la venta)", _r(100 * mc, 1)], ["semanas analizadas", semanas]]
              + ([["sueldos al mes (" + ("referencia de Cd. del Carmen" if gastos_de_referencia(
                    {"sueldos": conocidos["sueldos"]}) else "dato del dueño") + ")", _r(conocidos["sueldos"])],
                  ["sueldos por día abierto (aprox.)", _r(conocidos["sueldos"] / max(1.0, c["dias_abiertos"] / ((hasta - desde).days + 1) * DIAS_POR_MES))]]
                 if "sueldos" in conocidos else [])}]
    explicacion = (f"Venta y órdenes promedio de cada día de la semana en las últimas {semanas} semanas (solo los días "
                   "que abrió) y la contribución estimada por día (venta × margen de contribución: lo que queda después "
                   "de insumos, comisiones y empaque). Para decidir si abrir un día que hoy cierras, compara su "
                   "contribución con lo que te cuesta abrirlo (sueldos del día, gas, luz). Supuestos: "
                   + "; ".join(supuestos) + ".")
    return _resultado("Rendimiento por día de la semana",
                      ["dia_semana", "dias_abiertos", "venta_promedio_por_dia", "ordenes_promedio_por_dia",
                       "contribucion_estimada_por_dia", "ultima_vez_abierto"],
                      filas, explicacion, supuestos, apoyo, {"semanas": semanas}, registro,
                      {"tipo": "barras", "x": "dia_semana", "y": ["venta_promedio_por_dia"],
                       "titulo": "Venta promedio por día de la semana"})


# ---------------------------------------------------------------------------
# 8) Calculadora segura (las cuentas del Gerente las hace Python)
# ---------------------------------------------------------------------------
_OPERADORES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
               ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Mod: operator.mod}
_FUNCIONES = {"round": round, "min": min, "max": max, "abs": abs, "ceil": math.ceil, "floor": math.floor}


def _evaluar(nodo):
    if isinstance(nodo, ast.Expression):
        return _evaluar(nodo.body)
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, (int, float)) and not isinstance(nodo.value, bool):
        return nodo.value
    if isinstance(nodo, ast.BinOp) and type(nodo.op) in _OPERADORES:
        izq, der = _evaluar(nodo.left), _evaluar(nodo.right)
        if isinstance(nodo.op, ast.Pow) and abs(der) > 10:
            raise ValueError("exponente demasiado grande")
        return _OPERADORES[type(nodo.op)](izq, der)
    if isinstance(nodo, ast.UnaryOp) and type(nodo.op) in _OPERADORES:
        return _OPERADORES[type(nodo.op)](_evaluar(nodo.operand))
    if (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name) and nodo.func.id in _FUNCIONES
            and not nodo.keywords and len(nodo.args) <= 4):
        return _FUNCIONES[nodo.func.id](*[_evaluar(a) for a in nodo.args])
    raise ValueError("solo se permiten números, + − × ÷, paréntesis y round/min/max/abs/ceil/floor")


def evaluar_expresion(expresion: str) -> float:
    texto = str(expresion).replace("$", "").replace("×", "*").replace("÷", "/").strip()
    if not re.search(r"[A-Za-z_]\s*\(", texto):  # sin funciones, la coma solo puede ser de miles («24,000»)
        texto = texto.replace(",", "")
    if len(texto) > 200:
        raise ValueError("expresión demasiado larga")
    return float(_evaluar(ast.parse(texto, mode="eval")))


def calcular(operaciones: dict) -> dict:
    """{"nombre": "expresión"} → tabla con cada resultado (o el error de esa cuenta)."""
    filas = []
    for nombre, expr in list((operaciones or {}).items())[:12]:
        try:
            filas.append([str(nombre).replace("_", " "), str(expr), _r(evaluar_expresion(expr), 2), None])
        except (ValueError, SyntaxError, ZeroDivisionError, TypeError, OverflowError) as e:
            filas.append([str(nombre).replace("_", " "), str(expr), None, str(e)])
    if not filas:
        raise ErrorAnalisis("No me pasaste ninguna cuenta.")
    return _resultado("Cuentas", ["cuenta", "expresion", "resultado", "error"], filas,
                      "Cuentas hechas por la calculadora a partir de cifras de los datos.", [], [], {}, [],
                      {"tipo": "ninguna"})

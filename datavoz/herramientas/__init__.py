"""Herramientas de los agentes de DataVoz, registradas como herramientas de LangChain.

| Herramienta         | Agente que la usa       |
|---------------------|-------------------------|
| limpiar_datos       | Limpiador               |
| ejecutar_sql        | Analista SQL            |
| buscar_diccionario  | Analista SQL, Narrador  |
| generar_grafica     | Visualizador            |
| transcribir_voz     | Orquestador             |
| exportar_reporte    | Narrador                |
| detectar_alertas    | Orquestador (ideal)     |
| pronosticar_pan     | Asesor de negocio       |
| rentabilidad_canales| Asesor de negocio       |
| combinaciones_frecuentes | Asesor de negocio  |
| simular_promocion   | Asesor de negocio       |
| indicadores_negocio, tendencia_mensual, costeo_menu, estado_resultados,  | Gerente |
| punto_equilibrio, simular_precio, rendimiento_por_dia, calcular          | Gerente |

Cada agente invoca sus herramientas con ``herramienta.invoke({...})`` dentro de su
nodo del grafo, de modo que cada uso queda registrado en la traza (y en
LangSmith si está activado).
"""

from __future__ import annotations

from langchain_core.tools import StructuredTool

from ..basedatos import ejecutar_select
from ..rag import obtener_base
from .detectar_alertas import detectar_alertas
from .exportar_reporte import exportar_reporte
from .generar_grafica import generar_grafica
from .limpiar_datos import limpiar_datos
from . import negocio_jaibo
from .transcribir_voz import transcribir_voz


def _ejecutar_sql(sql: str, ruta_db: str) -> dict:
    """Ejecuta UNA consulta SELECT de solo lectura (con límite de tiempo y filas) y devuelve el resultado."""
    return ejecutar_select(sql, ruta_db).a_dict()


def _buscar_diccionario(consulta: str, tipos: list[str] | None = None, k: int = 4,
                        dominio: str | None = None) -> list[dict]:
    """Busca en el diccionario de datos, reglas del negocio, catálogo y ejemplos pregunta–SQL del negocio activo (RAG)."""
    return obtener_base().buscar(consulta, tipos=tipos, k=k, dominio=dominio)


def _limpiar_datos(ruta_archivo: str, mapeo: dict | None = None, ruta_catalogo: str | None = None) -> dict:
    """Detecta y corrige nulos, duplicados, fechas, precios y nombres inconsistentes de un CSV/Excel de ventas."""
    import pandas as pd
    catalogo = pd.read_csv(ruta_catalogo) if ruta_catalogo else None
    r = limpiar_datos(ruta_archivo, mapeo=mapeo, catalogo=catalogo)
    return {"resumen": r.resumen(), "problemas": r.problemas}


def _generar_grafica(columnas: list[str], filas: list[list], spec: dict) -> dict:
    """Crea una gráfica Plotly (barras, líneas, pastel, mapa de calor, indicador) a partir de un resultado."""
    return generar_grafica(columnas, filas, spec)


def _transcribir_voz(ruta_audio: str) -> dict:
    """Convierte una nota de voz en texto con Whisper local."""
    return transcribir_voz(ruta_audio)


def _exportar_reporte(historial: list[dict], resumen_datos: dict | None = None, alertas: list[dict] | None = None) -> str:
    """Genera un PDF con las preguntas, gráficas y conclusiones de la sesión y devuelve su ruta."""
    return exportar_reporte(historial, resumen_datos, alertas)


def _detectar_alertas(ruta_db: str) -> list[dict]:
    """Detecta productos que llevan varias semanas bajando o con faltantes recientes."""
    return detectar_alertas(ruta_db)


ejecutar_sql_tool = StructuredTool.from_function(_ejecutar_sql, name="ejecutar_sql")
buscar_diccionario_tool = StructuredTool.from_function(_buscar_diccionario, name="buscar_diccionario")
limpiar_datos_tool = StructuredTool.from_function(_limpiar_datos, name="limpiar_datos")
generar_grafica_tool = StructuredTool.from_function(_generar_grafica, name="generar_grafica")
transcribir_voz_tool = StructuredTool.from_function(_transcribir_voz, name="transcribir_voz")
exportar_reporte_tool = StructuredTool.from_function(_exportar_reporte, name="exportar_reporte")
detectar_alertas_tool = StructuredTool.from_function(_detectar_alertas, name="detectar_alertas")

def _pronosticar_pan(ruta_db: str, fechas: list[str] | None = None, semanas: int = 8,
                     margen: float | None = None, hoy: str | None = None) -> dict:
    """Pronostica cuánto pan normal y Mega comprar por día (promedio del mismo día de la semana + margen) y mide
    el error que habría tenido el método en las últimas 8 semanas."""
    from datetime import date
    return negocio_jaibo.pronosticar_pan(ruta_db, fechas, semanas, margen, date.fromisoformat(hoy) if hoy else None)


def _rentabilidad_canales(ruta_db: str, dias: int | None = 90, comisiones: dict | None = None,
                          mes: int | None = None, anio: int | None = None) -> dict:
    """Ingreso por canal después de la comisión de las apps y la comisión máxima que cubre su sobreprecio
    (de los últimos ``dias`` o de un ``mes``/``anio`` concreto)."""
    return negocio_jaibo.rentabilidad_canales(ruta_db, dias, comisiones, mes, anio)


def _combinaciones_frecuentes(ruta_db: str, dias: int | None = 180) -> dict:
    """Pares de productos que se piden juntos (con su afinidad) y horarios flojos, para proponer promociones."""
    return negocio_jaibo.combinaciones_frecuentes(ruta_db, dias)


def _simular_promocion(ruta_db: str, productos: dict, precio_promocional: float, dias: int | None = 90,
                       margen_bruto: float | None = None) -> dict:
    """Cuántos combos adicionales por semana hacen falta para que una promoción no cueste dinero."""
    return negocio_jaibo.simular_promocion(ruta_db, productos, precio_promocional, dias, margen_bruto)


pronosticar_pan_tool = StructuredTool.from_function(_pronosticar_pan, name="pronosticar_pan")
rentabilidad_canales_tool = StructuredTool.from_function(_rentabilidad_canales, name="rentabilidad_canales")
combinaciones_frecuentes_tool = StructuredTool.from_function(_combinaciones_frecuentes, name="combinaciones_frecuentes")
simular_promocion_tool = StructuredTool.from_function(_simular_promocion, name="simular_promocion")


def _lista_de_compras(ruta_db: str, fechas: list[str] | None = None, margen: float | None = None,
                      hoy: str | None = None, insumos: list[str] | None = None) -> dict:
    """Pan a comprar y gasto estimado (precio de Chedraui Ciudad del Carmen o el del dueño) y bebidas por acabarse."""
    from datetime import date
    return negocio_jaibo.lista_de_compras(ruta_db, fechas, margen, date.fromisoformat(hoy) if hoy else None,
                                          insumos=insumos)


lista_de_compras_tool = StructuredTool.from_function(_lista_de_compras, name="lista_de_compras")


def _reporte_de_ventas(ruta_db: str, desde: str, hasta: str | None = None) -> dict:
    """Reporte de ventas de un día o periodo (cobrado, órdenes, ticket, pagos, canales, lo más vendido) y su PDF."""
    from .reporte_ventas import reporte_de_ventas
    return reporte_de_ventas(ruta_db, desde, hasta)


reporte_de_ventas_tool = StructuredTool.from_function(_reporte_de_ventas, name="reporte_de_ventas")
HERRAMIENTAS_NEGOCIO = {"pronosticar_pan": pronosticar_pan_tool, "rentabilidad_canales": rentabilidad_canales_tool,
                        "combinaciones_frecuentes": combinaciones_frecuentes_tool,
                        "simular_promocion": simular_promocion_tool, "lista_de_compras": lista_de_compras_tool,
                        "reporte_de_ventas": reporte_de_ventas_tool}

# --- Herramientas financieras del Gerente (finanzas_jaibo.py) ---
from . import finanzas_jaibo  # noqa: E402


def _indicadores_negocio(ruta_db: str, dias: int | None = 30, mes: int | None = None, anio: int | None = None) -> dict:
    """Cómo va el negocio: un periodo contra el anterior y contra hace un año (venta, órdenes, ticket, canales…)."""
    return finanzas_jaibo.indicadores_negocio(ruta_db, dias, mes, anio)


def _tendencia_mensual(ruta_db: str, meses: int | None = 12) -> dict:
    """Venta, órdenes, ticket y venta por día abierto mes a mes, con el mejor y el peor mes."""
    return finanzas_jaibo.tendencia_mensual(ruta_db, meses)


def _costeo_menu(ruta_db: str, dias: int | None = 90) -> dict:
    """Costo de insumos, margen y food cost de cada producto e ingeniería de menú (Kasavana y Smith)."""
    return finanzas_jaibo.costeo_menu(ruta_db, dias)


def _estado_resultados(ruta_db: str, dias: int | None = 30, mes: int | None = None, anio: int | None = None,
                       gastos_fijos: dict | None = None) -> dict:
    """Venta − insumos − comisiones − empaque − gastos fijos = utilidad estimada del periodo."""
    return finanzas_jaibo.estado_resultados(ruta_db, dias, mes, anio, gastos_fijos)


def _punto_equilibrio(ruta_db: str, dias: int | None = 90, gastos_fijos: dict | None = None) -> dict:
    """Venta mensual y por día abierto necesaria para cubrir los gastos fijos."""
    return finanzas_jaibo.punto_equilibrio(ruta_db, dias, gastos_fijos)


def _simular_precio(ruta_db: str, productos: list[str] | None = None, grupo: str | None = None,
                    aumento_pct: float | None = None, nuevo_precio: float | None = None, dias: int | None = 90,
                    aumento_pesos: float | None = None) -> dict:
    """Qué pasa si cambia un precio (en %, en pesos o un precio nuevo): margen nuevo y cuántas ventas se pueden
    perder sin perder dinero."""
    return finanzas_jaibo.simular_precio(ruta_db, productos, grupo, aumento_pct, nuevo_precio, dias,
                                         aumento_pesos=aumento_pesos)


def _rendimiento_por_dia(ruta_db: str, semanas: int | None = 26, gastos_fijos: dict | None = None) -> dict:
    """Venta, órdenes y contribución promedio de cada día de la semana."""
    return finanzas_jaibo.rendimiento_por_dia(ruta_db, semanas, gastos_fijos)


def _calcular(operaciones: dict) -> dict:
    """Calculadora segura: {"nombre": "expresión"} con números, + − × ÷, paréntesis y round/min/max."""
    return finanzas_jaibo.calcular(operaciones)


HERRAMIENTAS_FINANZAS = {
    nombre: StructuredTool.from_function(funcion, name=nombre) for nombre, funcion in (
        ("indicadores_negocio", _indicadores_negocio), ("tendencia_mensual", _tendencia_mensual),
        ("costeo_menu", _costeo_menu), ("estado_resultados", _estado_resultados),
        ("punto_equilibrio", _punto_equilibrio), ("simular_precio", _simular_precio),
        ("rendimiento_por_dia", _rendimiento_por_dia), ("calcular", _calcular))}

HERRAMIENTAS = [limpiar_datos_tool, ejecutar_sql_tool, buscar_diccionario_tool, generar_grafica_tool,
                transcribir_voz_tool, exportar_reporte_tool, detectar_alertas_tool, *HERRAMIENTAS_NEGOCIO.values(),
                *HERRAMIENTAS_FINANZAS.values()]

__all__ = ["HERRAMIENTAS", "HERRAMIENTAS_NEGOCIO", "HERRAMIENTAS_FINANZAS", "ejecutar_sql_tool", "buscar_diccionario_tool", "limpiar_datos_tool",
           "generar_grafica_tool", "transcribir_voz_tool", "exportar_reporte_tool", "detectar_alertas_tool",
           "limpiar_datos", "generar_grafica", "transcribir_voz", "exportar_reporte", "detectar_alertas"]

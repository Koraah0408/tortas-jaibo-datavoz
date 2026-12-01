"""Recordatorios para Google Calendar: fecha, hora, qué hacer y lo que hay que comprar."""

from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from datavoz.herramientas.recordatorio import crear_recordatorio, es_recordatorio

HOY = date(2026, 12, 1)  # martes
COMPRA = [{"analisis": "compras", "pregunta_completa": "¿Cuánto jamón para mañana?",
           "resultado": {"columnas": ["insumo", "cantidad", "unidad", "precio_unitario", "costo_estimado", "precio_de"],
                         "filas": [["Jamón de pierna", 0.42, "kg", 169, 70.98, "Chedraui"]]}}]


@pytest.mark.parametrize("pregunta, esperado", [
    ("Recuérdame en mi calendario hacer la compra", True), ("Prográmame en mi Google Calendar comprar pan", True),
    ("Agéndame pagar a Rappi el lunes", True), ("¿Cuánto vendí ayer?", False), ("¿Qué programa usas?", False)])
def test_detecta_recordatorios(pregunta, esperado):
    assert es_recordatorio(pregunta) == esperado


@pytest.mark.parametrize("pregunta, inicio, titulo", [
    ("Recuérdame hacer la compra", "2026-12-02T08:00", "Hacer la compra"),
    ("Prográmame comprar pan el sábado a las 7", "2026-12-05T07:00", "Comprar pan"),
    ("Agéndame pagar a Rappi el 15 de diciembre a las 4 de la tarde", "2026-12-15T16:00", "Pagar a Rappi")])
def test_fecha_hora_y_titulo(pregunta, inicio, titulo, tmp_path, monkeypatch):
    from datavoz.config import obtener_config
    monkeypatch.setattr(obtener_config(), "dir_reportes", tmp_path)
    r = crear_recordatorio(pregunta, HOY)
    assert (r["inicio"], r["titulo"]) == (inicio, titulo)


def test_lleva_la_lista_de_compras_y_el_enlace_de_google(tmp_path, monkeypatch):
    from datavoz.config import obtener_config
    monkeypatch.setattr(obtener_config(), "dir_reportes", tmp_path)
    r = crear_recordatorio("Recuérdame en mi calendario hacer la compra", HOY, COMPRA)
    assert "Jamón de pierna: 0.42 kg" in r["descripcion"]
    q = parse_qs(urlparse(r["url_google"]).query)
    assert q["action"] == ["TEMPLATE"] and q["dates"] == ["20261202T080000/20261202T083000"]
    assert "BEGIN:VEVENT" in open(r["ics"], encoding="utf-8").read()

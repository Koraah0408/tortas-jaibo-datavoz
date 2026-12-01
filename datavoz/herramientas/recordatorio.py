"""Herramienta ``crear_recordatorio``: arma un evento para Google Calendar a partir de lo que pide el dueño.

«Recuérdame en mi calendario hacer la compra el sábado a las 8» → evento con fecha, hora y, si la pregunta anterior
fue una lista de compras, lo que hay que comprar. No necesita permisos de Google: devuelve un enlace que abre Google
Calendar con el evento ya lleno (el dueño solo toca «Guardar») y un archivo .ics para cualquier otro calendario.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from ..config import obtener_config
from ..utilidades import normalizar
from .negocio_jaibo import fechas_de_pregunta

ZONA = "America/Merida"  # Ciudad del Carmen, Campeche (UTC-6)
_PATRON = re.compile(r"\b(recuerd\w*|recordatorio|agend\w*|program(ame|alo|ar)\b|calendario|alarma|avisam\w*)")


def es_recordatorio(pregunta: str) -> bool:
    return bool(_PATRON.search(normalizar(pregunta)))


def _hora(t: str) -> tuple[int, int]:
    m = re.search(r"\ba las (\d{1,2})(?::(\d{2}))?\s*(am|pm|de la manana|de la tarde|de la noche)?", t) or \
        re.search(r"\b(\d{1,2}):(\d{2})\s*(am|pm)?", t) or re.search(r"\b(\d{1,2})\s*(am|pm)\b", t)
    if not m:
        return 8, 0  # la compra se hace temprano
    grupos = list(m.groups()) + [None, None]
    h = int(grupos[0])
    minutos = int(grupos[1]) if grupos[1] and str(grupos[1]).isdigit() else 0
    sufijo = next((g for g in grupos[1:] if g and not str(g).isdigit()), "") or ""
    if ("pm" in sufijo or "tarde" in sufijo or "noche" in sufijo) and h < 12:
        h += 12
    return min(h, 23), min(minutos, 59)


def _que(t: str, compras_previas: bool) -> str:
    m = re.search(r"\b(?:para |que |de )?(comprar|hacer la compra|ir (?:a|al) \w+|pedir|pagar|llamar)\b(.*?)(?: el | para | a las | mañana| manana|$)", t)
    if m:
        texto = (m.group(1) + m.group(2)).strip(" ,.")
        for nombre in ("Rappi", "Didi", "Chedraui", "Jaibo"):
            texto = re.sub(rf"\b{nombre.lower()}\b", nombre, texto)
        return texto[0].upper() + texto[1:]
    return "Hacer la compra de Tortas Jaibo" if compras_previas or "compra" in t else "Recordatorio de Tortas Jaibo"


def _detalle_compras(historial: list[dict]) -> tuple[str, date | None]:
    """Lo último que se calculó en una lista de compras (para la descripción del evento) y el día que cubre."""
    for turno in reversed(historial or []):
        if turno.get("analisis") not in ("compras", "pronostico_pan"):
            continue
        res = turno.get("resultado") or {}
        cols, filas = res.get("columnas") or [], res.get("filas") or []
        lineas = []
        if "insumo" in cols:
            i, c, u = cols.index("insumo"), cols.index("cantidad"), cols.index("unidad")
            lineas = [f"- {f[i]}: {f[c]} {f[u]}" for f in filas]
        elif "comprar_pan_normal" in cols:
            i = {k: n for n, k in enumerate(cols)}
            lineas = [f"- {f[i['dia_compra']]}: {f[i['comprar_pan_normal']]} pan normal y {f[i['comprar_pan_mega']]} pan Mega"
                      for f in filas]
        dia = None
        m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", turno.get("pregunta_completa") or "")
        if m:
            dia = date.fromisoformat(m.group(1))
        if lineas:
            return "Lo que calculó el asistente:\n" + "\n".join(lineas), dia
    return "", None


def crear_recordatorio(pregunta: str, hoy: date, historial: list[dict] | None = None) -> dict:
    t = normalizar(pregunta)
    detalle, _ = _detalle_compras(historial or [])
    fechas = fechas_de_pregunta(pregunta, hoy)
    fecha = fechas[0] if fechas else hoy + timedelta(days=1)
    h, mi = _hora(t)
    inicio = datetime(fecha.year, fecha.month, fecha.day, h, mi)
    fin = inicio + timedelta(minutes=30)
    titulo = _que(t, bool(detalle))
    descripcion = (detalle + "\n\n" if detalle else "") + "Creado por el asistente de ventas de Tortas Jaibo (DataVoz)."
    fmt = "%Y%m%dT%H%M%S"
    url = ("https://calendar.google.com/calendar/render?action=TEMPLATE"
           f"&text={quote(titulo)}&dates={inicio:{fmt}}/{fin:{fmt}}&ctz={quote(ZONA)}&details={quote(descripcion)}")
    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DataVoz//Tortas Jaibo//ES", "BEGIN:VEVENT",
        f"UID:{inicio:{fmt}}-{abs(hash(titulo)) % 10**8}@datavoz", f"DTSTAMP:{datetime.utcnow():{fmt}}Z",
        f"DTSTART;TZID={ZONA}:{inicio:{fmt}}", f"DTEND;TZID={ZONA}:{fin:{fmt}}",
        "SUMMARY:" + titulo.replace(",", "\\,"), "DESCRIPTION:" + descripcion.replace("\n", "\\n").replace(",", "\\,"),
        "BEGIN:VALARM", "TRIGGER:-PT30M", "ACTION:DISPLAY", "DESCRIPTION:" + titulo.replace(",", "\\,"), "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", ""])
    carpeta = obtener_config().dir_reportes
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_ics = carpeta / f"recordatorio_{inicio:%Y%m%d_%H%M}.ics"
    ruta_ics.write_text(ics, encoding="utf-8")
    return {"titulo": titulo, "inicio": inicio.isoformat(timespec="minutes"), "fin": fin.isoformat(timespec="minutes"),
            "descripcion": descripcion, "url_google": url, "ics": str(ruta_ics), "zona": ZONA}


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def texto_recordatorio(r: dict) -> str:
    inicio = datetime.fromisoformat(r["inicio"])
    cuando = f"el {DIAS[inicio.weekday()]} {inicio.day} de {MESES[inicio.month - 1]} a las {inicio:%H:%M}"
    texto = (f"Listo: preparé el recordatorio **«{r['titulo']}»** para {cuando}, con un aviso 30 minutos antes. "
             "Toca **Agregar a Google Calendar** y luego *Guardar* (o descarga el evento para otro calendario).")
    if "Lo que calculó" in r["descripcion"]:
        texto += " En la descripción va lo que hay que comprar."
    return texto

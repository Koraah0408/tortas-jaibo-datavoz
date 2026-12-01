"""Prototipo de caja por voz (simulación): «dos mega barda y una coca para llevar» → ticket → cobrar.

Interpreta el pedido con el menú y los precios de la copia del POS y, solo cuando el usuario toca «Cobrar», lo
registra en una base de PRUEBA aparte (``data/jaibo/caja_prototipo.duckdb``). Nunca escribe en el POS real: es una
demostración de cómo se vería tomar pedidos por voz.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import duckdb

from .basedatos import ejecutar_select
from .config import RAIZ
from .utilidades import normalizar

RUTA_CAJA = RAIZ / "data" / "jaibo" / "caja_prototipo.duckdb"
FORMAS_DE_PAGO = ["Efectivo", "Tarjeta", "Transferencia"]

NUMEROS = {"un": 1, "una": 1, "uno": 1, "unos": 1, "unas": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
           "ocho": 8, "nueve": 9, "diez": 10, "media docena": 6, "docena": 12, "par": 2}
# Cómo se piden en el mostrador → nombre del menú (las tortas «de X» son la normal salvo que digan «mega»)
SINONIMOS = {
    "coca": "Coca cola", "coca cola": "Coca cola", "coca light": "Coca sin azucar", "coca sin azucar": "Coca sin azucar",
    "coca zero": "Coca sin azucar", "agua": "Agua natural", "agua natural": "Agua natural",
    "agua de jamaica": "Jamaica", "agua de horchata": "Horchata", "agua de tamarindo": "Tamarindo",
    "torta de barda": "Barda normal", "barda": "Barda normal", "torta de pierna": "Pierna normal",
    "pierna": "Pierna normal", "torta mixta": "Mixta normal", "mixta": "Mixta normal",
    "torta de barbacoa": "Barbacoa normal", "tacos": "Tacos de barbacoa", "taco": "Tacos de barbacoa",
    "tacos de barbacoa": "Tacos de barbacoa", "bocol": "Bocoles", "bocoles": "Bocoles", "consome": "Consome Barbacoa",
    "fuze": "Fuze tea", "sidral": "Sidral mundet", "delaware": "Delaware punch",
}


@dataclass
class Pedido:
    renglones: list[dict] = field(default_factory=list)  # {producto, cantidad, precio, importe}
    no_entendido: list[str] = field(default_factory=list)
    tipo_orden: str = "Para Aquí"
    metodo_pago: str | None = None

    @property
    def total(self) -> float:
        return round(sum(r["importe"] for r in self.renglones), 2)


def menu(ruta_db: str) -> dict[str, float]:
    """Productos que se venden hoy (activos y con precio), con su precio de la copia del POS."""
    r = ejecutar_select("SELECT producto, precio FROM productos WHERE COALESCE(activo, TRUE) AND precio > 0 "
                        "AND categoria <> 'Interno' ORDER BY producto", ruta_db, max_filas=500)
    return {p: float(precio) for p, precio in r.filas} if r.ok else {}


def _producto(fragmento: str, carta: dict[str, float]) -> str | None:
    t = fragmento.strip()
    mega = bool(re.search(r"\bmegas?\b", t))
    t = re.sub(r"\b(megas?|de la|del|la|el|los|las|unos|unas|orden(es)? de)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    nombres = {normalizar(p): p for p in carta}
    candidatos = []
    for clave, nombre in list(SINONIMOS.items()) + [(n, p) for n, p in nombres.items()]:
        if re.search(rf"\b{re.escape(clave)}\b", t) or re.search(rf"\b{re.escape(clave)}s\b", t):
            candidatos.append((len(clave), nombre))
    if not candidatos:
        return None
    nombre = max(candidatos)[1]
    if mega:  # «mega de barda», «barda mega» → «Mega barda»
        base = normalizar(nombre).replace(" normal", "")
        mega_nombre = next((p for p in carta if normalizar(p) == f"mega {base}"), None)
        nombre = mega_nombre or nombre
    return nombre if nombre in carta else None


def interpretar(texto: str, carta: dict[str, float]) -> Pedido:
    """«dos mega barda, una coca y unos tacos para llevar con tarjeta» → Pedido con renglones y precios."""
    t = normalizar(texto)
    pedido = Pedido()
    if re.search(r"\bpara llevar\b|\bllevar\b", t):
        pedido.tipo_orden = "Para Llevar"
    for forma in FORMAS_DE_PAGO:
        if re.search(rf"\b{normalizar(forma)}\b", t):
            pedido.metodo_pago = forma
    t = re.sub(r"\b(para llevar|para aqui|para comer aqui|con (efectivo|tarjeta|transferencia)|en (efectivo|tarjeta)|"
               r"por favor|quiero|me das|me da|dame|ponme|y tambien|tambien)\b", ",", t)
    numeros = "|".join(sorted(NUMEROS, key=len, reverse=True))
    # cada renglón empieza con una cantidad (número o palabra); «y»/«,» también separan
    partes = re.split(rf",|\by\b(?=\s*(?:\d+|{numeros})\b)", t)
    for parte in partes:
        parte = parte.strip(" .")
        if not parte:
            continue
        m = re.match(rf"^(\d+|{numeros})\s+(.*)$", parte)
        cantidad, resto = (int(m.group(1)) if m.group(1).isdigit() else NUMEROS[m.group(1)], m.group(2)) if m else (1, parte)
        producto = _producto(resto, carta)
        if producto:
            existente = next((r for r in pedido.renglones if r["producto"] == producto), None)
            if existente:
                existente["cantidad"] += cantidad
                existente["importe"] = round(existente["cantidad"] * existente["precio"], 2)
            else:
                pedido.renglones.append({"producto": producto, "cantidad": cantidad, "precio": carta[producto],
                                         "importe": round(cantidad * carta[producto], 2)})
        elif len(resto) > 2:
            pedido.no_entendido.append(resto)
    return pedido


def cobrar(pedido: Pedido, metodo_pago: str, ruta: Path = RUTA_CAJA) -> int:
    """Registra el pedido COBRADO en la caja de prueba (nunca en el POS). Devuelve el número de pedido."""
    if not pedido.renglones:
        raise ValueError("El pedido está vacío.")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(ruta)) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS pedidos_prototipo (
                         id_pedido INTEGER, fecha_hora TIMESTAMP, producto VARCHAR, cantidad INTEGER, precio DOUBLE,
                         importe DOUBLE, total DOUBLE, metodo_pago VARCHAR, tipo_orden VARCHAR)""")
        numero = (con.execute("SELECT MAX(id_pedido) FROM pedidos_prototipo").fetchone()[0] or 0) + 1
        ahora = datetime.now().replace(microsecond=0)
        con.executemany("INSERT INTO pedidos_prototipo VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [(numero, ahora, r["producto"], r["cantidad"], r["precio"], r["importe"], pedido.total,
                          metodo_pago, pedido.tipo_orden) for r in pedido.renglones])
    return numero


def pedidos_de_hoy(ruta: Path = RUTA_CAJA) -> list[dict]:
    if not ruta.exists():
        return []
    with duckdb.connect(str(ruta), read_only=True) as con:
        filas = con.execute("""SELECT id_pedido, strftime(MIN(fecha_hora), '%H:%M') AS hora,
                                      string_agg(cantidad || ' ' || producto, ', ') AS pedido,
                                      MAX(total) AS total, MAX(metodo_pago) AS pago, MAX(tipo_orden) AS tipo
                               FROM pedidos_prototipo WHERE CAST(fecha_hora AS DATE) = current_date
                               GROUP BY id_pedido ORDER BY id_pedido DESC""").fetchall()
    return [dict(zip(["pedido_no", "hora", "pedido", "total", "pago", "tipo"], f)) for f in filas]

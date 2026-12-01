"""Prototipo de caja por voz: interpretar el pedido y cobrarlo en la caja de PRUEBA (nunca en el POS)."""

import pytest

from datavoz.caja import cobrar, interpretar, pedidos_de_hoy

CARTA = {"Mega barda": 110.0, "Barda normal": 95.0, "Pierna normal": 95.0, "Mega pierna": 110.0, "Coca cola": 35.0,
         "Coca sin azucar": 35.0, "Tacos de barbacoa": 30.0, "Jamaica": 30.0, "Horchata": 30.0, "Bocoles": 22.0}


@pytest.mark.parametrize("texto, esperado, total", [
    ("dos mega barda, una coca y unos tacos para llevar",
     [(2, "Mega barda"), (1, "Coca cola"), (1, "Tacos de barbacoa")], 285.0),
    ("Me das una torta de pierna, una mega de barda y dos aguas de jamaica con tarjeta",
     [(1, "Pierna normal"), (1, "Mega barda"), (2, "Jamaica")], 265.0),
    ("3 bocoles y 2 horchatas", [(3, "Bocoles"), (2, "Horchata")], 126.0),
    ("una barda mega y una coca light", [(1, "Mega barda"), (1, "Coca sin azucar")], 145.0),
])
def test_interpreta_pedidos_de_mostrador(texto, esperado, total):
    p = interpretar(texto, CARTA)
    assert [(r["cantidad"], r["producto"]) for r in p.renglones] == esperado and p.total == total


def test_detecta_para_llevar_forma_de_pago_y_lo_que_no_entiende():
    p = interpretar("una pizza y dos coca para llevar con tarjeta", CARTA)
    assert p.tipo_orden == "Para Llevar" and p.metodo_pago == "Tarjeta"
    assert [(r["cantidad"], r["producto"]) for r in p.renglones] == [(2, "Coca cola")] and p.no_entendido == ["pizza"]


def test_cobrar_registra_solo_en_la_caja_de_prueba(tmp_path):
    caja = tmp_path / "caja.duckdb"
    p = interpretar("dos mega barda y una coca", CARTA)
    assert cobrar(p, "Efectivo", caja) == 1 and cobrar(p, "Tarjeta", caja) == 2
    hoy = pedidos_de_hoy(caja)
    assert [h["pedido_no"] for h in hoy] == [2, 1] and hoy[0]["total"] == 255.0
    with pytest.raises(ValueError):
        cobrar(interpretar("una pizza", CARTA), "Efectivo", caja)

"""Los parámetros de diseño viven en interfaz/tema.py: se revisa que nadie los duplique ni rompa el contraste."""

import re
import tomllib
from pathlib import Path

from interfaz import estilos, tema

RAIZ = Path(__file__).resolve().parents[1]


def _luminancia(hex_: str) -> float:
    canales = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contraste(a: str, b: str) -> float:
    la, lb = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_config_de_streamlit_coincide_con_el_tema():
    cfg = tomllib.loads((RAIZ / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]
    c = tema.COLOR
    assert cfg["primaryColor"] == c["rojo"]
    assert cfg["backgroundColor"] == c["fondo"]
    assert cfg["secondaryBackgroundColor"] == c["superficie_suave"]
    assert cfg["textColor"] == c["carbon"]
    assert cfg["linkColor"] == c["rojo_oscuro"]
    assert cfg["borderColor"] == c["borde"]
    assert cfg["baseRadius"] == tema.RADIO["md"]
    assert cfg["chartCategoricalColors"] == tema.GRAFICA["categorias"]
    assert cfg["sidebar"]["backgroundColor"] == c["mantequilla"]
    assert cfg["sidebar"]["borderColor"] == c["borde_fuerte"]


def test_contraste_del_texto():
    c = tema.COLOR
    for texto, fondo in [("carbon", "fondo"), ("texto_suave", "fondo"), ("texto_suave", "mantequilla"),
                         ("texto_seccion", "mantequilla"), ("rojo", "fondo"), ("rojo_oscuro", "aviso"),
                         ("verde", "superficie"), ("texto_suave", "superficie")]:
        assert contraste(c[texto], c[fondo]) >= 4.5, (texto, fondo)


def test_contraste_de_las_graficas():
    fondo = tema.COLOR["fondo"]
    for color in [tema.GRAFICA["serie"], tema.GRAFICA["comparacion"], *tema.GRAFICA["categorias"]]:
        assert contraste(color, fondo) >= 3, color


def test_la_hoja_de_estilos_no_tiene_colores_sueltos():
    sueltos = set(re.findall(r"#[0-9A-Fa-f]{6}", estilos._REGLAS)) - {"#FFFFFF"}  # blanco: ícono sobre rojo
    assert not sueltos, sueltos
    tamanos = set(re.findall(r"font-size:\s*([\d.]+rem)", estilos._REGLAS))
    assert not tamanos, f"usa la escala var(--t-*): {tamanos}"


def test_las_graficas_toman_sus_colores_del_tema():
    import importlib
    g = importlib.import_module("datavoz.herramientas.generar_grafica")
    assert g.PALETA == tema.GRAFICA["categorias"] and g.SERIE == tema.COLOR["rojo"]
    codigo = (RAIZ / "datavoz" / "herramientas" / "generar_grafica.py").read_text(encoding="utf-8")
    assert not re.findall(r"#[0-9A-Fa-f]{6}", codigo)
    assert not re.findall(r"#[0-9A-Fa-f]{6}", (RAIZ / "app.py").read_text(encoding="utf-8"))


def test_una_sola_serie_va_en_rojo():
    import pandas as pd
    from datavoz.herramientas.generar_grafica import generar_figura
    df = pd.DataFrame({"producto": ["Mega barda", "Cubana", "Tampiqueña"], "unidades": [30, 20, 10]})
    fig = generar_figura(df, {"tipo": "barras", "x": "producto", "y": ["unidades"], "titulo": "Lo más vendido"})
    assert {t.marker.color for t in fig.data} == {tema.COLOR["rojo"]}


def test_muchas_barras_sin_cifras_y_horizontales_crecen():
    import pandas as pd
    from datavoz.herramientas.generar_grafica import generar_figura
    df = pd.DataFrame({"producto": [f"Torta número {i}" for i in range(20)], "unidades": range(20, 0, -1)})
    fig = generar_figura(df, {"tipo": "barras_horizontales", "x": "producto", "y": ["unidades"], "titulo": "t"})
    assert all(t.texttemplate is None for t in fig.data)
    assert fig.layout.height >= 20 * tema.GRAFICA["alto_por_barra"]

"""Parámetros de diseño de la app de Tortas Jaibo: la ÚNICA fuente de colores, tipografía, espacios y reglas de
gráficas. La hoja de estilos (interfaz/estilos.py), las gráficas (datavoz/herramientas/generar_grafica.py) y el tema
de Streamlit (.streamlit/config.toml) toman sus valores de aquí. Guía completa: docs/DISENO.md.

Para cambiar el diseño, cambia este archivo (y config.toml si tocas un color del tema: tests/test_tema.py avisa si
quedan distintos). No escribas colores ni tamaños sueltos en otros archivos.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------------------------------------------
# Color · los colores del menú de Jaibo: mantequilla, rojo y carbón. Contraste medido (WCAG): texto ≥ 4.5:1 sobre
# su fondo, elementos de gráficas ≥ 3:1 sobre el fondo de la página.
# ---------------------------------------------------------------------------------------------------------------
COLOR = {
    # marca
    "rojo": "#C8102E",            # acción principal, acentos, serie principal de gráficas (5.6:1 sobre fondo)
    "rojo_oscuro": "#A00D25",     # texto rojo sobre claros, «baja» en indicadores (8.1:1)
    "carbon": "#2B2320",          # texto principal
    "mantequilla": "#F7E3A6",     # barra lateral, globo del usuario
    # superficies
    "fondo": "#FFF8EA",           # fondo de la página
    "superficie": "#FFFFFF",      # tarjetas, mensajes del asistente
    "superficie_suave": "#FCEFCB",  # íconos de indicadores, chips, encabezado de tablas
    "aviso": "#FFF4D6",           # recomendación, avisos (demostración, simulación)
    # líneas
    "borde": "#EAD7A4",           # bordes de tarjetas y campos
    "borde_fuerte": "#E3C67A",    # bordes sobre la barra lateral
    # texto
    "texto_suave": "#6E5F4E",     # texto secundario (5.8:1 sobre fondo, 4.8:1 sobre la barra lateral)
    "texto_seccion": "#6B4F1D",   # rótulos de sección en mayúsculas (6.0:1 sobre la barra lateral)
    # estado
    "verde": "#3F7F2C",           # «sube», cifras verificadas (4.9:1)
    "error_fondo": "#FDECEC",
    "error_borde": "#E8A0A8",
}

# ---------------------------------------------------------------------------------------------------------------
# Tipografía · Poppins. Escala de 6 tamaños (rem, base 16 px); no se usan tamaños fuera de la escala.
# ---------------------------------------------------------------------------------------------------------------
FUENTE = "Poppins, Segoe UI, sans-serif"
TEXTO = {
    "xs": "0.75rem",    # 12 px · rótulos de sección, «Tú / Asistente», notas al pie
    "sm": "0.8125rem",  # 13 px · texto secundario, chips de la barra lateral, captions
    "md": "0.875rem",   # 14 px · botones, sugerencias, descripciones de tarjetas
    "base": "1rem",     # 16 px · texto de las respuestas
    "lg": "1.25rem",    # 20 px · títulos de tarjeta y de sección
    "xl": "1.75rem",    # 28 px · saludo principal y valores de indicadores
}
PESO = {"normal": 400, "medio": 500, "semi": 600, "negrita": 700, "marca": 800}

# ---------------------------------------------------------------------------------------------------------------
# Espacio, esquinas y sombras · múltiplos de 4 px.
# ---------------------------------------------------------------------------------------------------------------
ESPACIO = {"1": "4px", "2": "8px", "3": "12px", "4": "16px", "5": "20px", "6": "24px", "8": "32px"}
RADIO = {"sm": "8px", "md": "12px", "lg": "16px", "pastilla": "999px"}
SOMBRA = {"suave": "0 1px 2px rgba(80,50,10,.06)", "elevada": "0 6px 18px rgba(80,50,10,.10)",
          "foco": "0 0 0 3px rgba(200,16,46,.18)"}
ANCHO_CONTENIDO = "1120px"

# ---------------------------------------------------------------------------------------------------------------
# Gráficas · el color dice algo; si no dice nada, es rojo.
# ---------------------------------------------------------------------------------------------------------------
GRAFICA = {
    "serie": COLOR["rojo"],               # una sola serie: siempre rojo Jaibo
    "comparacion": "#9C8758",             # «antes / la otra»: arena oscura (3.3:1 sobre fondo; contraste vs rojo)
    "categorias": ["#C8102E", "#2F6FA8", "#B07A12", "#7A4FA0", "#3F8F2F", "#C2577F"],  # 3+ series con nombre
    "calor": [[0, "#FDF1E3"], [0.5, "#E8737B"], [1, "#8E0B21"]],  # un solo tono, de claro a oscuro
    "texto": COLOR["carbon"], "cuadricula": "#F1E6CC", "eje": "#E2CFA0",
    "alto": 400,                          # alto normal (px)
    "alto_por_barra": 30,                 # barras horizontales: crecen con el número de renglones
    "max_barras_con_cifra": 12,           # más barras que esto (o agrupadas angostas): sin cifra encima
    "tamano_cifra": 12,                   # px de las cifras sobre las barras; nunca más chicas
}

# ---------------------------------------------------------------------------------------------------------------
# Movimiento
# ---------------------------------------------------------------------------------------------------------------
MOVIMIENTO = {"rapido": ".15s", "normal": ".3s", "entrada": ".45s cubic-bezier(.2,.8,.2,1)"}


def variables_css() -> str:
    """Variables CSS (:root) con todos los parámetros, para la hoja de estilos."""
    pares = [*(f"--c-{k.replace('_', '-')}:{v}" for k, v in COLOR.items()),
             *(f"--t-{k}:{v}" for k, v in TEXTO.items()),
             *(f"--e-{k}:{v}" for k, v in ESPACIO.items()),
             *(f"--r-{k}:{v}" for k, v in RADIO.items()),
             *(f"--s-{k}:{v}" for k, v in SOMBRA.items()),
             f"--fuente:{FUENTE}", f"--ancho:{ANCHO_CONTENIDO}"]
    return ":root{" + ";".join(pares) + "}"

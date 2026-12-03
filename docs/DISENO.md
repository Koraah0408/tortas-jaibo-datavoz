# Guía de diseño · Asistente de ventas de Tortas Jaibo

Esta guía y [`interfaz/tema.py`](../interfaz/tema.py) son la referencia para cualquier pantalla, componente o
gráfica nueva. Salió de la [auditoría de diseño](AUDITORIA_DISENO.md) del 3 de diciembre de 2026.

## Reglas de oro

1. **Ningún valor suelto.** Colores, tamaños de letra, espacios, esquinas y sombras salen de `interfaz/tema.py`.
   En CSS se usan como variables (`var(--c-rojo)`, `var(--t-md)`, `var(--e-4)`, `var(--r-lg)`, `var(--s-suave)`);
   en Python, `tema.COLOR[...]`, `tema.GRAFICA[...]`. Si falta un valor, se agrega al tema, no al archivo.
2. **Un dato se muestra una vez.** Si hay tabla, el texto no repite la lista y no hay gráfica de lo mismo.
   Un solo número va en tarjeta, no en gráfica.
3. **El color dice algo.** Rojo = la serie principal o la acción. Arena = «antes» o «la otra». Verde = sube o
   verificado. Rojo oscuro = baja. Si no dice nada, es rojo.
4. **Contraste medido.** Texto ≥ 4.5:1 sobre su fondo; barras, líneas y puntos ≥ 3:1 sobre el fondo de la página.
   `tests/test_tema.py` lo revisa.
5. **Pensado primero para el celular** (el dueño lo usa en el local): una columna, botones de 40 px o más de alto,
   nada de tablas con scroll interno si caben 20 renglones.
6. **La respuesta se ve al momento.** Cualquier acción que tarde enseña de inmediato qué se pidió y el avance.

## Parámetros

### Color

| Token | Valor | Uso |
|---|---|---|
| `rojo` | `#C8102E` | Acción principal, acentos, serie única de gráficas |
| `rojo_oscuro` | `#A00D25` | Texto rojo sobre claros, «baja», enlaces |
| `carbon` | `#2B2320` | Texto principal |
| `mantequilla` | `#F7E3A6` | Barra lateral, globo del usuario, etiquetas |
| `fondo` | `#FFF8EA` | Fondo de la página |
| `superficie` | `#FFFFFF` | Tarjetas y respuestas |
| `superficie_suave` | `#FCEFCB` | Fondo de íconos, chips de sugerencias, encabezado de tablas |
| `aviso` | `#FFF4D6` | Recomendación y avisos de demostración/simulación (borde punteado) |
| `borde` / `borde_fuerte` | `#EAD7A4` / `#E3C67A` | Bordes normales / sobre la barra lateral |
| `texto_suave` | `#6E5F4E` | Texto secundario (5.8:1) |
| `texto_seccion` | `#6B4F1D` | Rótulos en mayúsculas de la barra lateral (6.0:1) |
| `verde` | `#3F7F2C` | Sube, cifras verificadas |
| `error_fondo` / `error_borde` | `#FDECEC` / `#E8A0A8` | Errores |

### Tipografía

Poppins (respaldo: Segoe UI). Seis tamaños, ninguno más:

| Token | Tamaño | Uso |
|---|---|---|
| `xs` | 12 px | Rótulos de sección, «Tú / Asistente Jaibo», notas al pie, indicador |
| `sm` | 13 px | Texto secundario, chips de la barra lateral, descripciones de tarjetas |
| `md` | 14 px | Botones, sugerencias, subtítulos |
| `base` | 16 px | Texto de las respuestas, recomendación, campo del chat |
| `lg` | 20 px | Títulos de tarjeta, valores de indicadores, nombre de la marca |
| `xl` | 28 px | Saludo principal |

Pesos: 400 normal, 600 para énfasis, 700 para títulos, 800 solo en la marca. Cifras con
`font-variant-numeric: tabular-nums`.

### Espacio, esquinas y sombras

- Espacios en múltiplos de 4 px: `--e-1` 4 · `--e-2` 8 · `--e-3` 12 · `--e-4` 16 · `--e-5` 20 · `--e-6` 24 · `--e-8` 32.
- Esquinas: `sm` 8 px (íconos), `md` 12 px (campos, chips, avisos; también el `baseRadius` de Streamlit),
  `lg` 16 px (tarjetas y mensajes), `pastilla` para etiquetas y sugerencias.
- Sombras: `suave` en reposo, `elevada` al pasar el ratón, `foco` para el foco del teclado.
- Ancho máximo del contenido: 1120 px.

### Gráficas (`tema.GRAFICA`)

| Parámetro | Valor | Regla |
|---|---|---|
| `serie` | rojo | Una sola serie, siempre |
| `comparacion` | `#9C8758` | La segunda serie en comparaciones (semana anterior, la otra opción) |
| `categorias` | 6 colores | Solo con 3 o más series con nombre; validados para daltonismo |
| `calor` | rojo claro → oscuro | Mapas de calor, un solo tono |
| `alto` | 400 px | Alto normal |
| `alto_por_barra` | 30 px | Las barras horizontales crecen con los renglones |
| `max_barras_con_cifra` | 12 | Más barras (o agrupadas y angostas): sin cifra encima |
| `tamano_cifra` | 12 px | Nunca cifras más chicas |

Además: título a la izquierda en negritas, sin título de ejes, cuadrícula discreta, `$` en ejes de dinero,
días y meses con acento, horas como «14 h», etiquetas horizontales (nunca inclinadas), más de 8 categorías o
nombres largos → barras horizontales.

## Componentes (`interfaz/estilos.py`)

| Función | Para qué |
|---|---|
| `encabezado()` | Saludo con la fuente de datos a la derecha |
| `resumen_semana()` | Una línea con los indicadores de 7 días |
| `kpis()` | Tarjetas de indicadores (también la tarjeta de un solo número) |
| `accion()` | Tarjetas de la bienvenida (contenedor con `key="accion_N"`) |
| `chip()` | Avisos de la barra lateral; `demo=True` para simulaciones, `error=True` para errores |
| `seccion()` | Rótulo de sección de la barra lateral |
| `marca_mensaje()` | Distingue tus globos (derecha, mantequilla) de las respuestas (orilla roja) |
| `recomendacion()` | La recomendación de cada respuesta |
| `verificacion()` | «Cifras verificadas» |
| `seguir()` | Encabezado de las sugerencias para continuar |
| `paso()` / `titulo_tarjeta()` | Trazas y títulos de tarjeta |

Para un componente nuevo: escribe su CSS en `_REGLAS` solo con variables, crea una función que regrese el HTML
y agrégalo a esta tabla.

## Cómo cambiar el diseño

1. Cambia el valor en `interfaz/tema.py`.
2. Si es un color del tema de Streamlit, cópialo también en `.streamlit/config.toml`.
3. Corre `pytest tests/test_tema.py`: avisa si `config.toml` quedó distinto, si un color no da el contraste o si
   apareció un color o tamaño suelto.
4. Revisa la app en computadora y en celular (400 px de ancho).

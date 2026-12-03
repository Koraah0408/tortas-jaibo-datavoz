# Auditoría de diseño · Asistente de ventas de Tortas Jaibo

Fecha: 3 de diciembre de 2026 · App en modo demostración (ventas simuladas), revisada en computadora (1366 px) y
en celular (400 px), pantalla por pantalla: Preguntar (vacía y con respuesta), Mi semana, Reportes, Mi tablero y Caja.

**Resultado:** se encontraron 12 problemas y se corrigieron todos. Los parámetros de diseño quedaron en un solo
archivo, [`interfaz/tema.py`](../interfaz/tema.py), y las reglas para seguir construyendo la app están en
[`DISENO.md`](DISENO.md). La prueba [`tests/test_tema.py`](../tests/test_tema.py) revisa que nadie vuelva a meter
colores sueltos y que el contraste siga cumpliendo.

## Hallazgos y correcciones

| # | Hallazgo | Gravedad | Corrección |
|---|---|---|---|
| 1 | Parámetros regados: más de 15 colores escritos a mano, 13 tamaños de letra y 5 radios distintos entre la hoja de estilos, las gráficas, `app.py` y `config.toml`. | Alta | Todo sale de `interfaz/tema.py` (colores, escala de 6 tamaños, espacios de 4 px, 4 radios, sombras, reglas de gráficas). La hoja de estilos usa solo variables CSS. |
| 2 | La lista de compras salía **tres veces**: en el texto con viñetas, en una gráfica y en la tabla. | Alta | El texto da el total y el porqué; la tabla trae cada renglón; sin gráfica. |
| 3 | Cifras diminutas (≈ 6 px) sobre barras agrupadas o muy juntas («Ventas por día contra la semana anterior»). | Alta | Las cifras van a 12 px o no van: con más de 12 barras, o agrupadas y angostas, el valor queda en el eje y al tocar la barra. |
| 4 | Colores sin significado: cada gráfica de «Mi semana» en un color distinto (rojo, azul, dorado). | Media | Regla: una sola serie va en rojo Jaibo; dos series se comparan rojo contra arena; la paleta de 6 colores solo para 3 o más series con nombre. |
| 5 | «Semana anterior» en `#D8C49A`: contraste 1.55:1 contra el fondo (casi invisible). | Alta | Arena oscura `#9C8758` (3.3:1, cumple el mínimo de 3:1 para gráficas). |
| 6 | Rótulos de sección de la barra lateral («TUS VENTAS») en `#8A6A2E`: 3.94:1, no cumple 4.5:1. | Media | `#6B4F1D` (6.0:1). |
| 7 | El dorado de la paleta `#C08414` quedaba justo en 3.03:1. | Baja | `#B07A12` (3.5:1). |
| 8 | Al preguntar, la pregunta no aparecía hasta terminar y toda la página se atenuaba unos 20 s. | Alta | La pregunta aparece al instante como globo y el avance de los agentes se ve justo debajo, dentro de «Preguntar». |
| 9 | Celular: tarjetas de inicio muy altas (alto mínimo pensado para dos columnas) y el saludo tapado por la barra superior. | Media | En pantallas angostas: ícono al lado del título, sin alto mínimo y más espacio arriba. |
| 10 | Tabla de la lista de compras con desplazamiento interno y cantidades como `0.6500` y `11.0000`. | Media | La tabla muestra todos sus renglones; kilos con 2 decimales y piezas/paquetes enteros. |
| 11 | Caja: el campo del pedido y la grabadora desalineados. | Baja | Columnas alineadas abajo. |
| 12 | Aviso de demostración largo en la barra lateral (5 renglones con una ruta de archivo). | Baja | «Demostración: ventas simuladas del menú de Jaibo.» |

Barras horizontales: además, ahora crecen con el número de renglones (30 px por barra) para que los nombres no
se encimen.

## Antes y después

**Mi semana** · antes cada gráfica en un color distinto, «semana anterior» casi invisible y cifras ilegibles en
la primera gráfica; después todo en rojo Jaibo, la comparación en arena y sin cifras diminutas.

| Antes | Después |
|---|---|
| ![](img/auditoria/antes_pc_semana.png) | ![](img/auditoria/despues_pc_semana.png) |

**Respuesta de la lista de compras** · antes la lista se repetía en texto, gráfica y tabla con scroll; después
una sola tabla completa.

| Antes | Después |
|---|---|
| ![](img/auditoria/antes_pc_respuesta.png) | ![](img/auditoria/despues_pc_respuesta.png) |

**Inicio en celular** · saludo completo y tarjetas compactas.

| Antes | Después |
|---|---|
| ![](img/auditoria/antes_cel_inicio.png) | ![](img/auditoria/despues_cel_inicio.png) |

**Caja (prototipo)**

| Antes | Después |
|---|---|
| ![](img/auditoria/antes_pc_caja.png) | ![](img/auditoria/despues_pc_caja.png) |

## Cómo se verificó

- Capturas automáticas (Selenium, Chrome sin ventana) de cada pantalla antes y después, en 1366 px y 400 px.
- Contraste medido con la fórmula WCAG 2.1 (texto ≥ 4.5:1, elementos de gráficas ≥ 3:1); queda como prueba
  automática en `tests/test_tema.py` junto con: `config.toml` igual al tema, sin colores ni tamaños sueltos en la
  hoja de estilos, las gráficas ni `app.py`, una serie en rojo, y barras sin cifras cuando son muchas.
- Toda la batería de pruebas pasa (217).

## Pendiente (fuera de esta auditoría)

- La grabadora de la Caja es más alta que el campo de texto (es el control nativo de Streamlit); quedan alineados
  abajo, pero no a la misma altura.
- Los íconos SVG de `interfaz/iconos.py` (jaiba y avatares) conservan sus colores dentro del dibujo.

# DataVoz · Asistente de ventas de Tortas Jaibo

Responde y documenta en español.

## Diseño (obligatorio para cualquier cambio de interfaz o gráficas)

- Todos los parámetros de diseño viven en `interfaz/tema.py` (colores, escala de letra, espacios, esquinas,
  sombras y reglas de gráficas). La guía con las reglas está en `docs/DISENO.md`; la auditoría que la originó, en
  `docs/AUDITORIA_DISENO.md`.
- No escribas colores hexadecimales ni tamaños sueltos en `interfaz/estilos.py`, `app.py` ni
  `datavoz/herramientas/generar_grafica.py`: usa `var(--c-*)`, `var(--t-*)`, `var(--e-*)`, `var(--r-*)` en CSS y
  `tema.COLOR` / `tema.GRAFICA` en Python. Si falta un valor, agrégalo al tema.
- Gráficas: una serie va en rojo (`SERIE`), las comparaciones rojo contra arena (`COMPARACION`), la paleta de
  categorías solo con 3+ series. Un dato se muestra una vez (si hay tabla, no hay gráfica ni lista repetida).
- Si cambias un color del tema de Streamlit, cópialo en `.streamlit/config.toml`.
- Después de cambiar el diseño: `pytest tests/test_tema.py` y revisa la app en computadora y en celular (400 px).

## Seguridad del proyecto

- La base del POS de Jaibo es de solo lectura: nunca escribir en producción.
- No subir datos reales, costos, `.env`, tokens ni audios de voz.

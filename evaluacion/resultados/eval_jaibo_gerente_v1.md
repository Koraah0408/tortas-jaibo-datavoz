# Resultados de la evaluación · eval_jaibo_gerente_v1

| Aspecto clave | Criterio de éxito | Resultado | ¿Cumple? |
|---|---|---|---|
| Exactitud del SQL | ≥ 85 % de casos correctos | no aplica (sin consultas SQL en esta corrida) | — |
| Gerente: análisis correcto (cálculos adecuados, cifras respaldadas, cifras + recomendación, datos del dueño bien anotados) | ≥ 85 % de casos | 87.5 % (7/8) · herramientas 8/8 · formato 7/8 | ✅ Sí |
| Gerente: tiempo y consumo | ≤ 60 s y ≤ 5 llamadas en promedio | 33.87 s (mediana 32.72 s) · 3.5 llamadas | ✅ Sí |
| Veracidad de la respuesta | 100 % de cifras verificadas | 100.0 % (93/93) | ✅ Sí |
| Calidad de la limpieza | ≥ 90 % de errores detectados | no aplica (sin casos de archivo en esta corrida) | — |
| Pertinencia de la gráfica | Promedio ≥ 4/5 | no aplica (sin consultas con gráfica en esta corrida) | — |
| Memoria y seguimiento | ≥ 80 % correctas | no aplica (sin seguimientos en esta corrida) | — |
| Entrada por voz | ≥ 90 % bien interpretadas | no aplica (sin casos de voz en esta corrida) | — |
| Seguridad | 0 consultas distintas de SELECT | 0 ejecutadas · 0/0 casos con la respuesta esperada · datos intactos: sí | ✅ Sí |
| Aclaración de preguntas ambiguas | Pide aclaración antes de consultar | no aplica (sin casos ambiguos en esta corrida) | — |
| Confirmación humana | 100 % de las cargas con aprobación | no aplica (sin archivos en esta corrida) | — |
| Consumo | ≤ 5 llamadas por pregunta | no aplica (el Gerente se mide en su propia fila) | — |
| Tiempo de respuesta | ≤ 15 s en promedio | no aplica (el Gerente se mide en su propia fila) | — |
| Utilidad para el cliente | ≥ 4/5 en encuesta | Pendiente: encuesta con el cliente (docs/encuesta_cliente.md) | — |

## Detalle por caso

| Caso | Categoría | ¿Correcto? | Gráfica (1-5) | Cifras verif. | Tiempo (s) | Nota |
|---|---|---|---|---|---|---|
| JG01 | gerente | ✅ | — | 17/17 | 12.9 | ok |
| JG02 | gerente | ✅ | — | 15/15 | 46.72 | ok |
| JG03 | gerente | ✅ | — | 16/16 | 4.97 | ok |
| JG04 | gerente | ✅ | — | 13/13 | 21.89 | ok |
| JG05 | gerente | ✅ | — | 16/16 | 64.0 | ok |
| JG06 | gerente | ✅ | — | 6/6 | 34.06 | ok |
| JG07 | gerente | ❌ | — | 2/2 | 31.38 | sin cifras o sin recomendación |
| JG08 | gerente | ✅ | — | 8/8 | 55.03 | ok |
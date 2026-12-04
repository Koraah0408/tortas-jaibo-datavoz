# Hoja de contexto · DataVoz para Tortas Jaibo (03/12/2026)

Hoja para que alguien sin contexto entienda qué es el programa, para quién es, qué hace hoy, qué tan bien
funciona y qué le falta. Solo usa cifras que ya están en la documentación del repositorio.

## 1. Qué es y de dónde viene

- **DataVoz** es el proyecto final de Ingeniería en Sistemas Computacionales (TecNM, Instituto Tecnológico de Ciudad
  Madero) de un equipo de 2 estudiantes. Empezó como «háblale a tus datos» para una tienda de abarrotes ficticia
  (Excel de ventas) y se pivoteó a un **cliente real: Tortas Jaibo**, la tortería de la familia de un integrante.
- **Tortas Jaibo**: tortería estilo Tampico en Ciudad del Carmen, Campeche («Un pedacito de Tampico en Carmen»).
  Vende tortas (normal y Mega), tacos, gorditas, desayunos, platillo del día y bebidas. Canales: mostrador, Didi
  Food y Rappi (comisión del 25 %). Usa un **POS propio** (Java + Supabase/PostgreSQL) con ~7,300 órdenes
  registradas. Un solo local, negocio pequeño (del orden de decenas de órdenes al día).
- **El dueño**: no es técnico, prefiere escribir a hablar, no tiene tiempo para analizar el corte del POS ni hacer
  cuentas. No lleva contabilidad formal de costos: no sabe con exactitud su *food cost* ni su utilidad neta.

## 2. Qué hace hoy (app web en Streamlit, celular y computadora)

Chat en español (texto o voz) sobre una **copia de solo lectura** del POS (usuario de Supabase con permisos
mínimos → copia local en DuckDB; nunca escribe en producción).

| Pieza | Qué resuelve |
|---|---|
| **Analista SQL** | Preguntas del pasado: «¿cuánto vendí ayer?», «¿qué día vendo más?», reportes de un día o periodo con PDF |
| **Asesor de negocio** | Decisiones con herramienta determinista: cuánto pan comprar mañana (pronóstico con error medido), rentabilidad por canal (local vs. Didi/Rappi), combos que ya piden juntos, simulador de promociones, lista de compras con precios de Chedraui |
| **Gerente** (nuevo, 03/12) | Preguntas abiertas de finanzas y estrategia: «¿cómo va mi negocio?», «¿cuánto gano de verdad?», «¿subo 5 pesos las tortas?», «¿qué quito del menú?», «¿abro los lunes?», «¿pido un préstamo?». Planea cálculos, los corre (indicadores, tendencia, ingeniería de menú, estado de resultados, punto de equilibrio, simulación de precios, rendimiento por día, calculadora), responde con diagnóstico + cifras + supuestos + recomendación, y verifica cada cifra. Usa un manual con prácticas de asesores de restaurantes |
| Orquestador, Visualizador, Narrador | Rutea la pregunta, elige gráfica solo si ayuda, redacta en lenguaje sencillo; memoria de la conversación |
| Extras | «Mi semana» (4 gráficas y alertas), recordatorio de compras para Google Calendar, caja por voz (prototipo, base de prueba), reportes desde Gmail (opcional), revisión de archivos con aprobación humana |

**Modelos:** Google Gemini en **capa gratuita** (Flash-Lite para casi todo, 3.5 Flash con razonamiento bajo para el
Gerente), respaldo a Llama 3.3 (Groq) u Ollama. Límite de 10 peticiones por minuto; los modelos se saturan seguido
(errores 503/429) y la app cambia al respaldo.

## 3. Qué tan bien funciona (medido)

- **Evaluación automática** (casos escritos por el equipo, base sintética con el mismo menú): 29/30 SQL, 29/29
  decisiones, 279/279 cifras verificadas, 7/7 de seguridad; Gerente 8/8 y 111/111 cifras. Contra la **copia real**
  del POS: 29/30 SQL, 287/289 cifras, cero escrituras. 258 pruebas automáticas.
- **Tiempo:** ~7–15 s por consulta normal; el Gerente tarda **15–80 s** (promedio 27 s) porque planea, calcula y
  revisa.
- **Encuesta del dueño** (22/11, antes del Gerente): **4.0/5**. 5/5 respuestas correctas, 3/5 le sirvieron para
  decidir algo (ventas de ayer, compra de pan, apps de reparto). Lo más bajo (3/5): «es más rápido que revisar el
  corte del POS». Dijo que la usaría cada semana (4/5). Lo que más pidió: **que esté integrada al POS**.
- **Riesgo reconocido:** los casos los escribió el equipo y varias reglas se agregaron después de ver fallos; el
  100 % puede estar sobreajustado.

## 4. Hallazgo real que dio el Gerente

(Actualizado: desde el 03/12 los gastos que no dio el dueño se llenan con costos de referencia de un local de Cd. del
Carmen, con fuentes, en `conocimiento/jaibo/referencia_carmen.yaml`; con ellos el *food cost* sale en ~49 % y la
pérdida estimada en ~$11,000 al mes. El cálculo original fue este:)
Con renta de $6,000 y sueldos de $18,000 al mes (valores de prueba, no los del negocio), los últimos 30 días dan **pérdida
estimada**, y el *food cost* calculado sale en **~51 %** (referencia del sector: 28–35 %). Pero los costos de
insumos salen de precios de **Chedraui al menudeo**, no de lo que el dueño paga a su proveedor; faltan luz, gas,
agua e internet, y bebidas/tacos/desayunos se suponen al 35 % del precio. **Es una alerta, no un diagnóstico
confirmado.**

## 5. Limitaciones y pendientes

1. El dueño no ha capturado sus gastos reales (servicios) ni lo que paga por carne, jamón y pan.
2. No está publicada: corre en la computadora del equipo; falta subirla a Streamlit Cloud (con contraseña).
3. La copia del POS se actualiza a mano con un botón (no es en tiempo real).
4. Depende de la capa gratuita de Gemini (saturaciones, cuotas diarias, cambios de modelo sin aviso).
5. Mantenimiento: lo mantienen 2 estudiantes; no hay plan después de entregar el proyecto.
6. El Gerente no tiene encuesta con el dueño todavía (la de 4.0/5 es anterior).
7. Impuestos, préstamos y sucursal: responde con criterios generales y manda al contador; no sustituye asesoría
   profesional.

## 6. Lo que se quiere saber

¿Está **bien planteada** la aplicación (problema correcto, alcance, arquitectura, prioridades) y **sirve
realistamente** para que el dueño de una tortería pequeña tome mejores decisiones y gane más dinero, o es sobre
todo un proyecto escolar sofisticado? ¿Qué habría que cambiar, quitar o hacer primero para que sea útil de verdad?

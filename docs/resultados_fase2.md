# Resultados de fase 2 (entendimiento local)

> **AVISO: TODOS LOS DATOS DE ESTE INFORME SON SINTÉTICOS.** El entrenamiento y la evaluación
> se escribieron a mano para probar el código. Estas cifras **no son la precisión real del bot**.
> La aceptación real (95 % de aciertos en lo que el bot responde solo, y 0 precios o fechas
> incorrectos) se mide con **300 chats reales anonimizados**, que todavía no existen.

Fecha y hora de la corrida: 2026-12-23T23:03-05:00 (zona horaria de Lima).
Reproducir: `PYTHONPATH=src .venv/bin/python -m chatbot.nlu.evaluate`

## Hallazgos principales

- Sin umbral, el modelo acierta 82.7 % de los mensajes sintéticos de evaluación.
- Umbral 0.1 y margen 0.05, elegidos con validación cruzada sobre entrenamiento: en evaluación el bot respondería solo a 64.7 % de los mensajes, con error 7.1 %.
- En validación cruzada sobre entrenamiento, el punto elegido responde a 69.6 % con error 4.8 %. Sin margen, el mejor punto responde a 60.9 % con error 4.6 %.
- Intenciones con precisión o recall menor a 80 % (sin umbral): horario, modalidad, certificado, requisitos, asesor, otro.

## Resumen

| Medida | Valor |
|---|---|
| Mensajes de entrenamiento (sintéticos) | 601 |
| Mensajes de evaluación (sintéticos, frases distintas) | 283 |
| Hash del conjunto de evaluación | `37f32ea8704fd3ef` |
| Umbral de confianza (calibrado en entrenamiento) | 0.1 |
| Margen entre primera y segunda intención (calibrado en entrenamiento) | 0.05 |
| Objetivo de error entre respondidos | 5.0 % (cumplido en validación cruzada: sí) |
| Exactitud (sin umbral) | 82.7 % |
| Exactitud con umbral y margen ("no_seguro" cuenta como error) | 71.4 % |
| Share que el bot respondería solo (evaluación) | 64.7 % (183 de 283) |
| Error entre los respondidos solo (evaluación) | 7.1 % (13 errores) |
| Cobertura y error en validación cruzada sobre entrenamiento | 69.6 % y 4.8 % (418 de 601) |
| Línea base: siempre `precio` | 7.1 % |

Respondidos solos = intención distinta de "no_seguro", dentro de las intenciones respondibles
(todas salvo "asesor", "reclamo" y "otro") y con confianza y margen por encima de los elegidos.

## Umbral y margen: cómo se eligieron

Se usó validación cruzada de 5 pliegues SOBRE ENTRENAMIENTO. Se buscó el par (umbral, margen) con
mayor cobertura cuyo error entre respondidos no pasa de 5.0 %.
El conjunto de evaluación no participó en la elección; sus cifras son solo informativas.

Tabla de umbrales en validación cruzada (sin margen):

| Umbral | Margen | Respondidos (CV entrenamiento) | Error entre respondidos (CV) |
|---|---|---|---|
| 0.1 | 0.0 | 490 de 601 (81.5 %) | 10.2 % |
| 0.2 | 0.0 | 366 de 601 (60.9 %) | 4.6 % |
| 0.3 | 0.0 | 249 de 601 (41.4 %) | 2.8 % |
| 0.4 | 0.0 | 160 de 601 (26.6 %) | 3.1 % |
| 0.5 | 0.0 | 91 de 601 (15.1 %) | 2.2 % |
| 0.6 | 0.0 | 45 de 601 (7.5 %) | 2.2 % |

Tabla de umbrales sobre evaluación (diagnóstico, sin margen, no se usó para elegir):

| Umbral | Margen | Respondidos (evaluación) | Error entre respondidos (evaluación) |
|---|---|---|---|
| 0.1 | 0.0 | 225 de 283 (79.5 %) | 15.6 % |
| 0.2 | 0.0 | 154 de 283 (54.4 %) | 7.1 % |
| 0.3 | 0.0 | 95 de 283 (33.6 %) | 5.3 % |
| 0.4 | 0.0 | 43 de 283 (15.2 %) | 4.7 % |
| 0.5 | 0.0 | 26 de 283 (9.2 %) | 3.8 % |
| 0.6 | 0.0 | 5 de 283 (1.8 %) | 0.0 % |

## Por intención (sin umbral, conjunto sintético)

| Intención | Mensajes de evaluación | Precisión | Recall |
|---|---|---|---|
| precio | 20 | 89.5 % | 85.0 % |
| horario | 19 | 72.7 % | 84.2 % |
| modalidad | 20 | 86.7 % | 65.0 % |
| duracion | 20 | 81.8 % | 90.0 % |
| certificado | 16 | 80.0 % | 50.0 % |
| requisitos | 17 | 51.7 % | 88.2 % |
| inicio | 15 | 85.7 % | 80.0 % |
| inscripcion | 15 | 85.7 % | 80.0 % |
| brochure | 15 | 92.3 % | 80.0 % |
| video | 15 | 100.0 % | 93.3 % |
| ubicacion | 15 | 100.0 % | 86.7 % |
| pago | 16 | 84.2 % | 100.0 % |
| saludo | 15 | 93.3 % | 93.3 % |
| despedida | 15 | 100.0 % | 93.3 % |
| asesor | 15 | 77.8 % | 93.3 % |
| reclamo | 16 | 93.8 % | 93.8 % |
| otro | 19 | 68.8 % | 57.9 % |

## Validador de cifras

Plantillas con la ficha de prueba sintética (deben pasar sin violaciones):
- `precio`: sin violaciones
- `horario`: sin violaciones
- `modalidad`: sin violaciones
- `duracion`: sin violaciones
- `certificado`: sin violaciones
- `requisitos`: sin violaciones
- `inicio`: sin violaciones
- `ubicacion`: sin violaciones

Control negativo (un precio que no está en la ficha debe ser rechazado): `El precio de Curso de prueba (sintético) es S/ 260.` → rechazado (correcto).

Textos sin ficha (FAQ y respuestas fijas; no deben tener cifras):
- FAQ: ¿Cómo me inscribo en un curso?: sin cifras
- FAQ: ¿Dónde puedo hacer mis preguntas?: sin cifras
- FAQ: ¿Qué hace un asesor?: sin cifras
- FAQ: ¿Qué necesito para inscribirme?: sin cifras
- FAQ: ¿Cómo puedo pagar?: sin cifras
- FAQ: ¿Cómo recibo el brochure o el temario?: sin cifras
- FAQ: ¿Puedo ver un video del curso?: sin cifras
- FAQ: ¿Dónde queda el centro?: sin cifras
- FAQ: ¿Al terminar el curso me dan certificado?: sin cifras
- FAQ: ¿Puedo cambiar mi horario o reprogramar una clase?: sin cifras
- FAQ: ¿Qué pasa si tengo un reclamo?: sin cifras
- FAQ: ¿Puedo hablar con una persona?: sin cifras
- FAQ: ¿Hay promociones o descuentos?: sin cifras
- FAQ: ¿Qué pasa si escribo fuera del horario de atención?: sin cifras
- fija: saludo: sin cifras
- fija: despedida: sin cifras

## Qué NO prueba este informe

- No prueba la precisión con clientes reales. Los mensajes se escribieron para la prueba.
- No prueba el modelo local (Qwen3-4B con llama.cpp). Ese adaptador solo se probó con un transporte simulado.
- No prueba el envío de archivos (brochure, video): eso lo resuelven las reglas.
- Las frases de evaluación son sintéticas: el error con chats reales puede ser mayor o menor.
  Las intenciones con más confusiones aquí (ver Hallazgos) son las más frágiles.

## Siguiente paso

Tomar 300 chats reales anonimizados (ver `docs/SUPUESTOS.md`, fila 10), etiquetarlos con Luis
y volver a calibrar el umbral y el margen con esos datos antes de aceptar la fase.

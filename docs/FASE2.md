# Fase 2: entendimiento local

> **Todos los datos de entrenamiento y evaluación de esta fase son SINTÉTICOS.** Sirven para
> probar el código. No miden la precisión real del bot. La aceptación real (95 % de aciertos en
> lo que el bot responde solo, y 0 precios o fechas incorrectos) se mide con 300 chats reales
> anonimizados, que todavía no existen. Ver `docs/resultados_fase2.md`.

## Qué incluye

| Pieza | Archivo | Qué hace |
|---|---|---|
| Intenciones | `src/chatbot/nlu/intent.py` | TF-IDF de caracteres + regresión logística; línea base de mayoría |
| FAQ | `src/chatbot/nlu/faq.py` | Recuperación por coseno sobre las preguntas de `data/faq.json` |
| Validador | `src/chatbot/nlu/validator.py` | Revisa cifras, montos, fechas, horas y duraciones antes de enviar |
| LLM local | `src/chatbot/nlu/llm.py` | Cliente de llama-server (API tipo OpenAI); nunca lanza errores hacia el cliente |
| Motor | `src/chatbot/nlu/engine.py` | Implementa `Fallback` (contracts.py); decide el orden de las fuentes |
| Evaluación | `src/chatbot/nlu/evaluate.py` | `python -m chatbot.nlu.evaluate`; escribe `docs/resultados_fase2.md` |
| Compuerta | `src/chatbot/nlu/gate.py` | Decide si un modelo nuevo reemplaza al actual; registra en `models/history.jsonl` |
| Datos | `data/entrenamiento/intenciones.csv`, `data/evaluacion/intenciones_eval.csv`, `data/faq.json` | Sintéticos |
| Calibración | `src/chatbot/nlu/calibracion.py` | Elige umbral y margen con validación cruzada, solo sobre entrenamiento |
| Extracción | `src/chatbot/nlu/extraccion.py` | Número de personas y fecha de interés del cliente (funciones puras) |
| Reglas | `src/chatbot/rules.py` | Flujo del producto: saludo, curso, horario, brochure, asesor, lista de cursos, piloto nocturno |
| Frases | `config/frases.json`, `chatbot.config.Frases` | Todo texto que ve el cliente; se valida al arrancar |
| Ensamblado | `src/chatbot/bot.py` | `build_bot()`: configuración, catálogo, modelo, guardia de cifras y pipeline |
| Demo | `src/chatbot/demo.py` | `python -m chatbot.demo`: conversación por consola, sin red |

Comandos:

```bash
PYTHONPATH=src .venv/bin/python -m chatbot.nlu.evaluate          # evalúa y escribe el informe
PYTHONPATH=src .venv/bin/python -m chatbot.nlu.evaluate --sin-escribir
PYTHONPATH=src .venv/bin/python -m chatbot.demo --de-prueba      # demo de consola (escribe mensajes de cliente)
.venv/bin/pytest tests/nlu tests/integracion tests/demo -q
```

## Intenciones

Diecisiete intenciones: precio, horario, modalidad, duracion, certificado, requisitos,
inscripcion, brochure, video, ubicacion, pago, saludo, despedida, asesor, reclamo, otro e inicio (fecha de inicio).
`no_seguro` no es una intención: es lo que devuelve el modelo cuando la confianza queda bajo el umbral.

- Entrenamiento: 601 frases, al menos 32 por intención (inicio: 33). Incluye variantes con y sin tildes, jerga y faltas de ortografía.
- Evaluación: 283 frases escritas con otras palabras, al menos 15 por intención (inicio: 15). Ninguna frase de evaluación es igual a una de entrenamiento (la prueba lo verifica).
- `otro` incluye temas fuera de lugar (clima, chistes, recetas). Los saludos están en `saludo`, no en `otro`.
- El valor por defecto del constructor de `IntentModel` sigue siendo 0.6 (lo pide el encargo y lo prueban las pruebas). El bot usa el umbral y el margen calibrados, guardados en el modelo (ver Calibración).

Intenciones que el sistema puede responder solo (`RESPONDIBLES`): todas menos `asesor`, `reclamo` y `otro`.
`asesor` y `reclamo` se escalan a una persona (las reglas hacen el `Handoff`). `otro` no se responde.

## Motor de respuesta (orden)

1. Intención con confianza igual o mayor al umbral del motor:
   - `precio`, `horario`, `modalidad`, `duracion`, `certificado`, `requisitos`, `inicio`, `ubicacion`:
     plantilla armada solo con los datos de la ficha aprobada. Si no hay ficha aprobada, o el dato
     dice "por definir", se sigue al paso 2.
   - `saludo` y `despedida`: respuesta fija corta, sin cifras.
   - `asesor`, `reclamo` y `otro`: el motor no responde (devuelve `None`).
2. Entrada de la FAQ con similitud igual o mayor a 0.35.
3. LLM local, solo si se le pasó uno y devuelve texto.
4. `None`: el bot debe pedir el curso, escalar o reformular, según las reglas.

Reglas adicionales:
- Las intenciones que dependen del curso (precio, horario, modalidad, duracion, certificado, requisitos, inicio)
  no usan FAQ ni LLM si no hay una ficha aprobada. Así el bot pregunta de qué curso se trata en vez de
  responder algo genérico.
- Una ficha con `approved=False` cuenta como "sin ficha".
- Cada candidato pasa por el validador. Si tiene violaciones, se descarta y se prueba el siguiente.
- `FallbackAnswer.source` dice qué camino respondió: `"intent"`, `"faq"` o `"llm"`.
- `FallbackAnswer.confidence` es la confianza de la intención en `"intent"` y `"llm"`, y la similitud en `"faq"`.

Limitación: `FallbackAnswer` solo lleva texto. Brochure y video se responden con el texto de la FAQ;
el envío del archivo (`OutboundFile`) lo hacen las reglas. Hay que comprobarlo en la integración.

## Orden completo del bot (reglas)

`rules.decide` aplica, en este orden: pausa del asesor, caso abierto, saludo al inicio de la sesión,
palabras de traspaso ("asesor", "reclamo"), elección de curso (anuncio, lista numerada o nombre),
respuestas "no" y "después", pedido de información (ficha y brochure; el video si lo pide), adjuntos,
gracias y, para lo demás, el motor de entendimiento de esta fase. Si el motor no responde, el bot
repregunta una vez el curso o la aclaración; a la segunda respuesta no entendida pasa a un asesor
(motivo `sin_respuesta`).

## Validador de cifras

`validate_reply(body, course)` devuelve una lista de violaciones en español. Lista vacía = el cuerpo
puede enviarse en lo que toca a cifras.

Normalización (explícita):

| Entrada | Se normaliza a | Regla |
|---|---|---|
| `S/ 250`, `S/250`, `s/. 250` | `s/250` | sin espacios después de "S/", sin punto |
| `250.00`, `250` | `250` | ceros decimales sobrantes fuera |
| `250,5`, `250.5` | `250.5` | coma decimal |
| `1,000`, `1.000` | `1000` | grupos de tres dígitos son miles |
| `7:00 pm`, `7 pm`, `7 de la noche`, `19:00` | `19:00` | hora de 24 horas |
| `15 de enero de 2027`, `15/01/2027`, `15-01-2027`, `2027-01-15`, `quince de enero de 2027` | `2027-01-15` | fecha; sin año coincide con cualquier año |
| `doscientos cincuenta soles`, `3 meses` | `250 PEN`, `3 mes` | números en letras solo cuando van seguidos de unidad |
| `$ 100`, `100 USD`, `100 dólares` | `100 USD` | la moneda debe coincidir con la ficha |
| `20%`, `20 por ciento` | `20` | porcentaje |
| `1. Excel`, `2) Python` al inicio de línea | marcador | no cuenta como cifra |

Qué se compara contra qué:
- Montos, fechas, horas, porcentajes y duraciones se comparan por tipo. Un `S/ 250` no pasa solo
  porque el 250 aparezca como meses en la ficha.
- Cualquier otro número debe aparecer en el texto de la ficha (facts), en las promociones, en las
  fechas de vencimiento de las promociones, o en el nombre o alias del curso.
- Sin ficha aprobada, cualquier cifra es violación, salvo los marcadores de lista.
- En el bot, la guardia de respuestas (`construir_guardia`) también acepta las horas de atención
  configuradas, porque el aviso fuera de horario las menciona (SUPUESTOS #49).
- Marcador de lista: dígito del 1 al 9 seguido de "." o ")" al inicio de línea. `10.` no es marcador.

Limitaciones: "dos veces" o "un curso" no son cifras para el validador (no llevan unidad). Un número
de teléfono sí se marca. Es un criterio conservador: prefiere pedir un reemplazo antes que enviar un dato no verificado.

## Datos sintéticos: cómo se hicieron

- Las frases se escribieron a mano en español peruano, con y sin tildes, con jerga y faltas de ortografía.
- Las frases de evaluación se escribieron con otras palabras, sin copiar las de entrenamiento.
- Decisión de etiquetado: una queja por un cobro (por ejemplo "me cobraron doble") es `reclamo`, no `pago`.
  `pago` es para preguntas sobre cómo pagar o confirmar un pago. Esta decisión se tomó antes de la primera corrida.
- Después de la primera corrida se agregaron 2 frases de `pago` al conjunto de evaluación (de 14 a 16),
  porque el encargo pide al menos 15 por intención. No se cambió nada para mejorar los números.
- Después de la primera corrida se revisaron los errores. No se cambió el modelo ni los datos por eso.

## Modelo de intenciones

- `TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), lowercase=True, strip_accents="unicode")`
  + `LogisticRegression(max_iter=2000, class_weight="balanced")`.
- `predict_raw(text)`: intención más probable y su confianza.
- `predict(text)`: igual, pero si la confianza queda bajo el umbral devuelve `("no_seguro", confianza)`.
  Con margen mayor que cero, también devuelve `no_seguro` si la primera y la segunda intención quedan
  a menos del margen.
- `MajorityBaseline`: siempre predice la etiqueta más frecuente; desempate alfabético.
- `save` y `load` con joblib. Los modelos van a `models/`, que está en `.gitignore`.

## FAQ

- Índice sobre el campo `pregunta` de `data/faq.json`, con los mismos parámetros de caracteres.
- Umbral por defecto 0.35.
- Ninguna respuesta tiene cifras, montos, fechas ni horarios. Hay una prueba que lo verifica.
  Las respuestas remiten a la ficha del curso ("el horario de cada curso está en su ficha").

## LLM local

- `LocalLlm(base_url="http://127.0.0.1:8080", model="qwen3-4b", timeout=20, transport=None)`.
- Llama a `POST {base_url}/v1/chat/completions` con `temperature=0`, `max_tokens=300` y
  `chat_template_kwargs.enable_thinking=false`.
- El mensaje de sistema está en español: responde solo con los hechos dados; si no alcanzan, responde
  exactamente `NO_SE`; nunca inventa precios, fechas ni horarios; español peruano; menos de 600 caracteres.
- Devuelve `None` si el modelo dice `NO_SE` (en cualquier parte de la respuesta), si hay tiempo agotado,
  error de red o HTTP, respuesta mal formada, o si el texto pasa de 600 caracteres.
- Las pruebas usan `httpx.MockTransport`. No hay red ni modelo descargado en esta fase.

## Compuerta de promoción

`should_promote(candidate, current)`:
- sin modelo actual: promueve;
- conjuntos de evaluación distintos (hash distinto): no promueve;
- la tasa de error entre respondidos solos sube: no promueve;
- la exactitud baja: no promueve;
- en otro caso: promueve. Sin errores medibles, la tasa cuenta como 0.

`train_and_gate(models_dir)` entrena un candidato, lo compara con el actual sobre la misma evaluación,
guarda el candidato en `intent_candidato.joblib`, promueve solo si la regla lo permite
(`intent_actual.joblib`) y agrega una línea a `history.jsonl` con la decisión y las métricas.

## Calibración del umbral y del margen

- `calibrar_umbral` (`src/chatbot/nlu/calibracion.py`): validación cruzada de 5 pliegues (semilla 0)
  SOLO sobre `data/entrenamiento`. La evaluación no entra; una prueba lo verifica.
- Objetivo: error entre respondidos de 5 % o menos, con al menos 20 respondidos por punto. Entre los
  puntos que cumplen se elige la mayor cobertura; a igualdad, umbral más alto y margen menor.
- Margen: diferencia mínima entre la primera y la segunda intención. Se agregó porque, con el mismo
  objetivo de error, sube la cobertura. Sin margen, el mejor punto es umbral 0.20 (366 de 601 respondidos,
  60.9 %, error 4.64 %). Con margen 0.05 y umbral 0.10 son 418 (69.6 %), con error 4.78 %. La mejora es de
  8.7 puntos de cobertura.
- El modelo guarda umbral, margen, si cumple el objetivo, respondidos y error de la validación cruzada,
  el hash del archivo de entrenamiento y `origen_datos: sintetico`.
- `build_bot` carga `models/intent_actual.joblib` si existe; si no, calibra y entrena. Si cambian los
  datos de entrenamiento, avisa en el log. Para reentrenar hay que borrar `models/`.

## Extracción de datos del cliente

- `extraer_personas(texto)`: "somos 3", "somos tres", "2 personas" (de 1 a 50).
- `extraer_fecha_interes(texto, hoy)`: "hoy", "mañana", "pasado mañana", "el lunes" (próxima
  ocurrencia), "15 de enero [de 2027]" y mes solo ("en enero": el próximo año si ya pasó).
  "la mañana" no es una fecha.
- Estos datos van al resumen del caso para el asesor. No se guardan en el estado del chat (SUPUESTOS #53).

## Elección de curso en la lista

- `interpretar_eleccion(texto, catalogo)` es una función pura. Primero busca nombre o alias de un curso
  aprobado; después número, letra u ordinal de la lista ("1", "A", "el primero", "curso a"); luego "no",
  "después" y "sí" (incluye "dale"). Lo demás es `desconocido`.
- "sí" elige curso solo si hay un único curso aprobado.
- Si la respuesta no se entiende, el bot repregunta una vez. A la segunda vez pasa a un asesor.

## Anuncios de origen

- Un mensaje con anuncio (Click-to-WhatsApp) escribe una fila en `referrals` (chat_id, titular, URL,
  primera vez). Solo se guarda el primer anuncio de cada chat. La tabla existe aunque esté vacía.
- El titular también identifica el curso del anuncio.

## Material faltante

- Si el curso no tiene la clave del brochure o del video en el catálogo, el bot responde que un asesor
  lo enviará y abre un caso `material_faltante`. Nunca se envía un archivo que no existe.

## Piloto nocturno

- Fuera de horario (lunes a sábado, 09:00 a 19:00, hora de Lima) el bot solo avisa cuándo responderá un
  asesor: no da fichas, no envía archivos y no abre caso.
- Con `CHATBOT_PILOTO_NOCTURNO_ACTIVO=true` y `CHATBOT_PILOTO_CURSOS=excel-basico,gestion-proyectos`
  responde normal para esos cursos. Sin curso, de noche no responde. Desactivado por defecto.
- Función pura: `pilot_allows(now, course_id, settings)`.

## Banco de frases

- `config/frases.json` contiene todos los textos que ve el cliente. Cada frase admite solo sus
  placeholders (lista en `config.py`, `_FRASES_SIMPLES`). Al arrancar se valida: un placeholder
  desconocido, una cifra escrita a mano dentro de una frase o una clave que falta son error.
- La redacción es provisional. Luis debe aprobarla.

## Ensamblado y demo

- `build_bot(settings=None, *, text_sender, file_sender, uploader) -> Bot` (`src/chatbot/bot.py`).
  Sin remitentes, los envíos son simulados: imprimen lo que enviarían y lo guardan. Nada sale por red.
- `Bot` expone `settings`, `store`, `catalog`, `pipeline`, `modelo`, `start()`, `stop()`,
  `receive(msg)`, `esperar(ids)`, `pausar(chat)`, `reanudar(chat)` (cierra los casos abiertos, igual
  que el panel) y `close()`.
- Demo: `python -m chatbot.demo [--de-prueba]`. Lee mensajes de cliente desde stdin. Comandos:
  `/referido TITULAR`, `/hora HH:MM` o `/hora real`, `/pausar`, `/reanudar`, `/nuevo`, `/estado`,
  `/ayuda`, `/salir`. Sin `--de-prueba` usa `config/cursos.json`, que no tiene fichas aprobadas: el bot
  deriva a un asesor.
- Pruebas: `tests/integracion/` (flujo completo: saludo, anuncio con info y brochure, asesor y silencio;
  pausa; material faltante; horario; piloto), `tests/demo/` (la demo desde stdin) y
  `tests/nlu/test_extraccion.py`.

## Métricas

- Exactitud: aciertos del modelo sin umbral.
- Respondidos solos: intención distinta de `no_seguro` y dentro de `RESPONDIBLES`.
- Error entre respondidos solos: errores entre los respondidos solos, dividido entre los respondidos.
- Precisión y recall por intención: sin umbral.
- Línea base: exactitud de siempre predecir la etiqueta más frecuente del entrenamiento.

## Hallazgos de la primera corrida (sintética, sin calibrar)

- Con el umbral de 0.6, el bot respondería solo a unos 2 % de los mensajes de evaluación, y a 7 %
  de los de validación cruzada sobre entrenamiento. Las probabilidades se reparten entre 16 intenciones:
  la mediana de la confianza más alta es de 0.25. El umbral no está calibrado.
  Con 0.4 o 0.3 el número de respondidos sube, con error pequeño, pero ese umbral se debe elegir con
  validación cruzada o con chats reales, no con el conjunto de evaluación.
- Intenciones más débiles: `requisitos` (precisión 54 %; recibe mensajes de `certificado`, `brochure`,
  `modalidad` e `inscripcion`), `certificado` (recall 50 %; muchas veces cae en `requisitos`) y `otro`
  (recall 58 %; las preguntas fuera de tema sin palabras clave caen en intenciones del curso).

## Segunda corrida: con calibración e intención inicio

Generada por `python -m chatbot.nlu.evaluate` (detalle en `docs/resultados_fase2.md`). Datos sintéticos:
601 frases de entrenamiento y 283 de evaluación.

| Medida | Valor |
|---|---|
| Umbral y margen (calibrados en validación cruzada sobre entrenamiento) | 0.10 y 0.05 |
| Entrenamiento (CV): respondidos y error entre respondidos | 69.6 % y 4.8 % (cumple el 5 %) |
| Evaluación: exactitud sin umbral | 82.7 % |
| Evaluación: exactitud con umbral y margen ("no_seguro" cuenta como error) | 71.4 % |
| Evaluación: respondidos | 64.7 % (183 de 283) |
| Evaluación: error entre respondidos | 7.1 % (13 errores). NO cumple el 5 %. La calibración no se repitió con la evaluación |
| Línea base (siempre la intención más frecuente, precio) | 7.1 % |
| Intención `inicio` sin umbral | precisión 85.7 %, recall 80.0 % |
| Plantillas con cifras no verificadas | 0 de 8 |
| FAQ y respuestas fijas con cifras | 0 de 16 |

Comparación con la primera corrida: la exactitud sin umbral fue 84.0 % sobre 268 frases de evaluación.
Los conjuntos cambiaron (ahora 283 frases), así que las cifras no se comparan directamente. Con el umbral
de 0.6, la primera corrida respondía solo al 2.2 % de los mensajes.

## Pendiente antes de aceptar la fase

1. Conseguir 300 chats reales anonimizados, etiquetarlos con Luis y medir de nuevo. Sin eso no hay aceptación.
2. Elegir el umbral con validación cruzada sobre esos chats, no sobre el conjunto sintético.
3. Probar el LLM real (Qwen3-4B en llama-server): formato de respuesta, `enable_thinking`, tiempos y `NO_SE`.
4. Confirmar con Luis las fichas aprobadas (hoy ninguna lo está) y los datos de `ubicacion`.
5. Revisar que las reglas envíen el archivo del brochure y del video (el motor solo responde con texto). Hecho en las reglas; falta confirmarlo con chats reales.
6. Decidir con Luis las filas 49 a 60 de `docs/SUPUESTOS.md` (piloto, material faltante, redacción de frases, datos de la conversación, repetición de la ficha).
7. Recalibrar el umbral y el margen con chats reales. En la evaluación sintética el error entre respondidos es 7.1 % (objetivo 5 %).
8. Decidir si el brochure debe esperar al texto del curso (SUPUESTOS #8 y #34). Hoy puede llegar antes.

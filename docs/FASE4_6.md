# Fases 4 a 6: modo sombra, apagado, reportes, embudo, revisión, audio, respaldo, alertas y reentrenamiento

## Estado

El código y las pruebas están en `src/chatbot/ops/` y `tests/ops/`. No se modificó ningún archivo ajeno (`store.py`, `pipeline.py`, `rules.py`, `config.py`, `outbox.py`, `bot.py` ni `docs/SUPUESTOS.md`). El cableado en `bot.py`, `ops/guards.py` y `web/` ya está hecho (sección "Cableado"). Lo que falta es probarlo con el número real de WhatsApp.

## Qué hace cada pieza

- **Modo sombra** (`ops/shadow.py`). Las respuestas que el bot habría enviado quedan como sugerencias en `ops_sugerencias`. El asesor las aprueba, las corrige o las descarta. Cada corrección se guarda en `ops_correcciones` y en `runs/correcciones.jsonl`. Aprobar y corregir usan `BEGIN IMMEDIATE`: si el envío falla, la sugerencia sigue pendiente y se guarda el error.
- **Captura** (`CapturaSombra`). Toma las filas pendientes del outbox, las registra en la cola (idempotente por `outbox_id`) y las marca como enviadas con proveedor `sombra-N`, para que no vuelvan a salir.
- **Métrica de control** (`metricas`). Enviadas sin cambios sobre enviadas más editadas más descartadas. Cumple si hay al menos 200 conversaciones decididas y el porcentaje llega a 90 %. Ambas cifras son supuestos (`MUESTRA_CONVERSACIONES` y `META_SIN_CAMBIOS` en `shadow.py`).
- **Apagado** (`ops/guards.py`). `wrap_senders` envuelve los remitentes. Con el archivo `runs/APAGADO` o con `CHATBOT_APAGADO` (cualquier valor distinto de vacío, `0`, `false`, `no` u `off`; sin la variable no activa), los envíos esperan dentro del remitente y los pendientes quedan en cola sin marcarse como fallidos. Al quitar el interruptor, siguen.
- **Reporte de la mañana** (`ops/reportes.py`). Markdown en `runs/reporte-AAAA-MM-DD_a_AAAA-MM-DD.md`. Por defecto, el día anterior en hora de Lima.
- **Embudo** (`ops/funnel.py`). Por anuncio y curso: brochure enviado (no cuentan las filas de sombra), casos a asesor e inscritos marcados a mano.
- **Revisión semanal** (`ops/revision.py`). `runs/revision-semanal-AAAA-MM-DD.md`, con una fila por conversación y todos sus motivos.
- **Audio** (`ops/audio.py`). Sin transcriptor, el cliente recibe "Por ahora leo solo texto; ¿me lo escribes?". `faster-whisper` se importa solo al crear el transcriptor; si falta, el error dice qué instalar.
- **Respaldo** (`ops/respaldo.py`). Copia con la API de backup de sqlite3 en `runs/respaldos/chatbot-AAAAMMDD-HHMMSS.db`, verificada con `integrity_check` y con permisos 0600. No borra respaldos viejos.
- **Alertas** (`ops/alertas.py`). Envío fallido, cola atascada (pendientes de más de 15 min), apagado activo y silencio de más de 180 min dentro del horario. Cada incidente se escribe una vez en `runs/alertas.log`. Sale con código 1 si hay alertas nuevas. No envía notificaciones.
- **Reentrenamiento** (`ops/reentreno.py`). Llama a `nlu.gate.train_and_gate` sin cambiar su criterio y deja un resumen en `runs/reentrenos.log`. Avisa si los datos son los CSV sintéticos.

## Comandos

Todos aceptan `--db RUTA`, salvo `reentreno`. Por defecto usan `CHATBOT_DB_PATH` o `runs/chatbot.db`.

- `python -m chatbot.ops.shadow capturar [--cada SEGUNDOS]`
- `python -m chatbot.ops.shadow listar`
- `python -m chatbot.ops.shadow aprobar ID --remitentes modulo:funcion`
- `python -m chatbot.ops.shadow editar ID "texto" --remitentes modulo:funcion`
- `python -m chatbot.ops.shadow descartar ID`
- `python -m chatbot.ops.shadow metricas [--desde AAAA-MM-DD] [--hasta AAAA-MM-DD]`
- `python -m chatbot.ops.reportes [--desde AAAA-MM-DD] [--hasta AAAA-MM-DD] [--catalogo RUTA]`
- `python -m chatbot.ops.funnel` (embudo, es el comando por defecto)
- `python -m chatbot.ops.funnel marcar-inscrito CHAT_ID` y `desmarcar-inscrito CHAT_ID`
- `python -m chatbot.ops.revision [--dias 7] [--hasta AAAA-MM-DD]`
- `python -m chatbot.ops.alertas [--minutos-cola 15] [--minutos-silencio 180]`
- `python -m chatbot.ops.respaldo [--destino CARPETA]`
- `python -m chatbot.ops.reentreno [--modelos CARPETA] [--entrenamiento CSV] [--evaluacion CSV] [--runs CARPETA]`
- Pruebas: `.venv/bin/pytest -q tests/ops`

`aprobar` y `editar` necesitan `--remitentes modulo:funcion`, una función que devuelve el texto, el archivo y el subidor reales. Sin ella fallan con un aviso y no envían. `descartar` no envía, así que no la necesita.

## Puesta en marcha (orden sugerido)

1. Cablear `bot.py` (sección siguiente) y arrancar con `CHATBOT_MODE=shadow`.
2. Correr `capturar --cada 30`.
3. Revisar las sugerencias con `listar`, `aprobar`, `editar` o `descartar` hasta tener 200 conversaciones decididas.
4. Confirmar con `metricas` que el porcentaje llega a 90 %.
5. Vaciar la cola con `capturar` hasta que no queden pendientes en el outbox.
6. Cambiar a `CHATBOT_MODE=live`.

## Cableado (conectado en el código)

Revisado contra el código el 24 de diciembre de 2026.

1. `src/chatbot/bot.py`, `build_bot`: los remitentes pasan por `wrap_senders(...)` y el Pipeline recibe los que devuelve. Según `CHATBOT_MODE`: `off` no envía nada, `shadow` guarda las respuestas en la cola y `live` usa los remitentes de Meta protegidos por el apagado.
2. `src/chatbot/bot.py`, `Bot.stop()`: llama a `cerrar()` de los remitentes antes de detener la captura y el pipeline. Así ninguna espera del apagado queda colgada.
3. `Bot.start()`: reabre el apagado y arranca el bucle de captura solo en modo `shadow`.
4. `src/chatbot/ops/guards.py`: `apagado_activo` lee `CHATBOT_APAGADO` y `runs/APAGADO`. `wrap_senders` elige según el modo. `Remitentes.cerrar()` libera las esperas.
5. `src/chatbot/web/`: `GET /webhook` y `POST /webhook`, `GET /salud`, el panel bajo `/panel` con token de asesor, y el ciclo de vida (`lifespan`) que llama a `bot.start()` y `bot.stop()`.
6. Diseño de `outbox.py`: `OutboxRunner.can_send()` solo devuelve verdadero en `live` y sin `CHATBOT_KILL_SWITCH`. En `shadow` el outbox nunca llama a los remitentes, y la captura de `ops` cubre ese hueco. Si se decide que `can_send` deje pasar en shadow, el cambio es de diseño y lo debe decidir quien mantiene `outbox.py`.
7. Antes de pasar de shadow a live, vacíe la cola con `python -m chatbot.ops.shadow capturar`, hasta que no queden pendientes en el outbox. Así las respuestas pendientes no salen a clientes reales al cambiar de modo.

## Qué necesita datos reales

- Modo sombra: 200 conversaciones decididas por el asesor antes de pasar a live. Con menos, `metricas` no declara cumplimiento.
- Precisión del NLU: 300 chats reales anonimizados (SUPUESTOS #10). Los CSV del repositorio son sintéticos; el reentrenamiento y su compuerta no miden precisión real.
- Cursos: los tres de `config/cursos.json` tienen `aprobado: false`. Hasta que Luis apruebe cursos y materiales, el bot no envía brochure.

## Qué no se puede verificar sin el número de WhatsApp

- Envío y recepción reales por la API de Meta: webhook, firma, cuotas y reintentos.
- Descarga de audio y de archivos desde Meta (media_id y subidor reales).
- Transcripción con faster-whisper: no está instalada ni en `pyproject.toml`, y no se probó con un modelo real.
- Alertas de silencio y de cola sobre tráfico real.
- Horario de atención con la hora real: las pruebas usan reloj fijo, salvo los fallos descritos en "Pruebas".

## Decisiones pendientes para Luis

Propuestas de filas PENDIENTE para `docs/SUPUESTOS.md`. No se editó ese archivo porque no es parte de este encargo.

1. Meta de control: 90 % sin cambios y 200 conversaciones decididas antes de live.
2. Retención de `runs/respaldos`. Hoy no borra nada, y las copias contienen teléfonos y mensajes.
3. Si el audio entra en la versión 1 (instalar faster-whisper en el equipo real).
4. Canal de alertas. Hoy solo existe `runs/alertas.log`; ¿WhatsApp al asesor, correo u otro?
5. Horario de atención (lunes a sábado 09:00 a 19:00 en Lima es un supuesto) y si el piloto nocturno aplica.
6. Fuera de horario: ¿responder información o solo avisar? La prueba de `tests/test_rules.py` espera lo primero y `pilot_allows` lo bloquea.
7. Aprobación de cursos y materiales antes de que el bot envíe brochure.
8. Quién revisa las sugerencias del modo sombra y en qué horario.
9. Frecuencia del reentrenamiento y fecha de entrega de los 300 chats reales anonimizados.

## Supuestos en el código (ASSUMPTION)

- `META_SIN_CAMBIOS = 0.90` y `MUESTRA_CONVERSACIONES = 200` en `shadow.py`.
- Un lote es el par (chat, processed_at): sus respuestas y casos comparten created_at.
- El embudo toma el anuncio de la tabla `referrals` si existe; si no, de `messages.referral_headline`.
- Horario de atención según la configuración (lunes a sábado, 09:00 a 19:00, hora de Lima).

## Limitaciones

- Apagado: el outbox no tiene pausa; el envío espera dentro del remitente. Si el proceso termina con el apagado activo sin `cerrar()`, el hilo queda esperando.
- Entrega al menos una vez: si el proceso cae entre el envío y `mark_sent`, el mensaje puede repetirse.
- `datos_sinteticos` siempre es verdadero en el historial, porque así está escrito en `nlu/gate.py` (archivo ajeno).

## Pruebas

- `.venv/bin/pytest -q tests/ops`: 72 passed.
- Suite completa en el repositorio (24 de diciembre de 2026): 880 passed, 1 warning, 0 fallos, 0 xfail (EXIT 0, 116.50 s en la corrida final). El warning es de dependencia (`StarletteDeprecationWarning`); no es un fallo.
- Suite completa en una copia fuera del repositorio: 880 passed, 1 warning (144 s).
- `tests/auditoria/test_k_modo_no_live.py` espera código 1 al aprobar o editar fuera de `live`; ya no es xfail.
- Efecto ajeno: en la corrida del 24 de diciembre de 2026, la suite completa no modificó `models/intent_actual.joblib` (la misma fecha antes y después).

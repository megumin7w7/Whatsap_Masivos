# Fase 1: núcleo del bot en simulador

Esta fase construye el núcleo del chatbot de WhatsApp del centro de cursos: reglas, cola por chat,
envío en orden y persistencia. Todo corre en un simulador. No hay llamadas a Meta ni a ningún servicio
real. La conexión con la API oficial de Meta, la IA local y el panel quedan para otras fases.

## Qué hace

- Recibe mensajes de texto, audio, imagen, video o documento de un cliente, con su id de chat y el anuncio
  de origen si existe.
- Descarta duplicados por id de mensaje. Cada mensaje se procesa una sola vez.
- Junta los mensajes seguidos de un chat en un lote (espera de silencio y tope de espera). Los lotes de
  chats distintos corren en paralelo.
- Decide la respuesta con reglas puras: saludo, curso por anuncio o por texto, ficha del curso,
  brochure y video, lista de cursos, traspaso a asesor y respuestas a lo no entendido.
- Revisa cada texto con una guardia opcional (`reply_guard`). La fase 2 la conectará con el validador de cifras.
- Guarda estado, respuestas y casos en SQLite en una sola transacción por lote.
- Envía desde una cola persistente: un consumidor de textos y un pool de consumidores de archivos,
  con reintentos y backoff. Tras un reinicio, lo pendiente se envía.

## Archivos

| Archivo | Responsabilidad |
|---|---|
| `src/chatbot/config.py` | `Settings` con valores por defecto y sobreescritura con `CHATBOT_*`. Valida la configuración. |
| `src/chatbot/catalog.py` | Carga y valida `data/cursos.ejemplo.json` (o el real). Búsqueda sin acentos y render de la ficha. |
| `src/chatbot/rules.py` | `decide(batch, state, catalog, now_utc, settings, fallback)`. Función pura, sin I/O. |
| `src/chatbot/store.py` | SQLite (stdlib), WAL, una conexión con lock. Tablas: messages, chat_state, outbox, handoffs, media_cache. |
| `src/chatbot/lanes.py` | `LaneDispatcher`: un worker asíncrono por chat, creado al llegar y liberado al quedar inactivo. |
| `src/chatbot/outbox.py` | `OutboxRunner`: consumidor de textos, pool de archivos, reintentos y traspaso por envío fallido. |
| `src/chatbot/pipeline.py` | `Pipeline`: recibir, deduplicar, decidir, guardar y enviar. |
| `src/chatbot/simulator.py` | Simulador: clientes sintéticos, entregas desordenadas, reinicio y verificación de invariantes. |
| `src/chatbot/simulate.py` | Punto de entrada de `python -m chatbot.simulate`. |
| `tests/test_*.py`, `tests/fakes.py` | Pruebas de la fase 1 y ayudas compartidas. |

Contrato agregado: `ChatState.awaiting_course: bool = False` en `contracts.py`. Guarda que el bot pidió elegir
curso de una lista numerada. No cambia ningún nombre público.

## Cómo correr

Desde la raíz del repositorio:

```bash
# Pruebas (menos de 60 s)
.venv/bin/pytest -q

# Simulador: 50 clientes, semilla 7. Sale con 0 si todas las invariantes pasan, con 1 si alguna falla.
PYTHONPATH=src .venv/bin/python -m chatbot.simulate --chats 50 --seed 7
# Opciones: --chats N, --seed S, --scale K (segundos reales por segundo simulado, 0.1 por defecto)
```

El simulador escribe su base en un directorio temporal y lo borra al terminar.

## Reglas del bot

Dentro de un lote, las reglas se evalúan en este orden:

| # | Condición | Respuesta |
|---|---|---|
| 1 | `bot_paused` (un asesor tomó el chat) | Ningún texto ni archivo. Solo se registra el mensaje. |
| 2 | `handoff_open` (caso abierto) | Ningún texto. Se registra un `Handoff` con motivo `mensaje_con_caso_abierto`. |
| 3 | Palabra de traspaso: asesor, persona, humano, reclamo, queja, devolución | Texto de traspaso + `Handoff` con ese motivo. Marca `handoff_open`. |
| 4 | Curso por anuncio (titular), luego número elegido de la lista, luego curso nombrado en el texto | Fija el curso del chat. Gana el anuncio. |
| 5 | Pedido de información (palabras como info, precio, horario, brochure, video, inicio, o curso nombrado) | Con curso: ficha + brochure. Con `video`: también el video si existe, o un aviso si no. Sin curso: lista numerada de cursos aprobados y se recuerda la pregunta. |
| 6 | Saludo o agradecimiento | Menú corto o respuesta de agradecimiento. |
| 7 | Solo adjuntos sin texto | Pide texto. El segundo adjunto seguido pasa a asesor (`media_repetida`). |
| 8 | Texto no entendido | Si el fallback responde, se envía su texto. Si no, cuenta. El segundo seguido pasa a asesor (`sin_respuesta`). |

Reglas transversales:

- **Saludo:** según la hora de Lima. Buenos días 05:00 a 11:59, buenas tardes 12:00 a 18:59, buenas noches
  19:00 a 04:59. Se saluda en la primera respuesta de cada sesión; una sesión termina tras 180 min sin mensajes.
- **Horario de atención:** lunes a sábado de 09:00 a 19:00 (hora de Lima). Fuera de horario, el texto de
  traspaso dice cuándo responde el asesor, y la información de cursos sigue saliendo.
- **Solo fichas aprobadas:** un curso sin `aprobado: true` no se busca, no se lista y no se muestra. Un
  curso aprobado con "por definir" o sin brochure no carga.
- **Promociones:** se muestran solo las vigentes según la fecha de Lima. `vence` igual a hoy sigue vigente.
- **Cifras:** el texto del curso se arma solo con cadenas de la ficha y las promociones vigentes.
- **Invariante del lote:** cada lote produce al menos una acción (texto, archivo o traspaso), salvo chat en pausa.
- **Privacidad:** se guardan id de chat, texto, estado y el titular del anuncio. No se guardan nombres.

Modos (`CHATBOT_MODE`): `off` solo registra, `shadow` decide y guarda sin enviar, `live` envía.
`CHATBOT_KILL_SWITCH=true` no envía nada y pasa cada chat a un asesor.

## Invariantes del simulador

El simulador genera 50 clientes con 3 a 6 textos. Algunos mandan audio, otros llegan por anuncio o piden
video, algunos piden asesor y otros mandan mensajes no entendidos. Hay entregas desordenadas, un 15 % de
duplicados y un reinicio forzado a la mitad. El chat 1 pide un video pesado que tarda 2 s simulados en subir.

| # | Qué se verifica | Criterio |
|---|---|---|
| 1 | Procesado exactamente una vez | 0 mensajes procesados más de una vez y 0 sin procesar |
| 2 | Sin mensajes sin respuesta | Cada mensaje único tiene texto, archivo o traspaso |
| 3 | Sin fugas entre chats | `reply_to` de cada salida pertenece al mismo chat |
| 4 | Orden por chat | Dentro de cada chat, los envíos salen en el orden en que se crearon (también dentro de un lote), y cada respuesta corresponde a un mensaje igual o posterior al de la anterior |
| 5 | Latencia de texto | p95 de espera < 0.5 s simulados (otros chats) |
| 6 | Retraso por el video pesado | Espera máxima de los envíos de otros chats que esperaron durante la subida < 0.5 s simulados, y retraso máximo del bucle de eventos durante la subida < 0.5 s (un vigía lo mide) |
| 7 | Reinicio | Los pendientes se envían exactamente una vez; lo encolado = filas de la cola = envíos; nada pendiente ni fallido; todo lote con respuesta tiene su envío |

Cómo se mide la latencia (invariantes 5 y 6): se mide desde que el ítem puede salir hasta su primer intento.
Ese instante es la creación, o el envío del mensaje anterior del mismo chat. La espera detrás de un
reintento y el debounce no cuentan. El total con reintentos se muestra en el detalle de la invariante 5.

Por qué no se mide desde la llegada del cliente: el debounce es de 3 s por diseño, así que el texto
nunca saldría en menos de 0.5 s. La latencia de la invariante 5 mide la cola del bot, no la espera
intencional.

### Pruebas de sensibilidad del simulador

Para comprobar que las invariantes detectan fallos, se rompió a propósito el código (en un script aparte,
sin tocar el repositorio) y se corrió el simulador con 50 clientes y semilla 7:

| Fallo introducido | Invariantes que lo detectan |
|---|---|
| Deduplicación rota (el duplicado se procesa otra vez) | 0, 1 y 4 |
| Sin orden FIFO por chat (sale el pendiente más nuevo) | 4 |
| Respuesta dirigida a un mensaje de otro chat | 3 |
| Subida pesada que bloquea el bucle de eventos | 6 |
| Pendientes borrados al reiniciar | 7 |

Las mutaciones de deduplicación y de pendientes perdidos están en `tests/test_simulator.py`.

## Supuestos

Los supuestos están en `docs/SUPUESTOS.md`. Los que usa esta fase:

- #5 horario de atención, #6 nombre del centro, #7 debounce 3 s y tope 10 s.
- #8 texto y archivo: el texto no espera al archivo. Su consecuencia en el orden está en #34.
- #9 fichas: ninguna aprobada todavía; el bot no da datos de cursos sin ficha aprobada.
- #12 datos personales y #38 titular del anuncio.
- #29 a #39: los supuestos propios de esta fase (sesión, traspasos, no entendidos, latencia, modos, entrega).

Hay una tensión abierta (#30). La frase de traspaso fuera de horario dice "09:00", y esa hora sale de la
configuración, no de la ficha. Si Luis no acepta horas fuera de la ficha, hay que cambiar la frase.

## Límites conocidos

- **Entrega al menos una vez.** Si el proceso cae justo después de enviar y antes de guardar el envío, el
  ítem se reenvía al reiniciar. No hay acuse de lectura ni deduplicación en el lado de Meta. Ver #39.
- **Un solo proceso.** SQLite y los locks de hilo sirven para un proceso. Con varios procesos o servidores,
  se pasa a PostgreSQL (#4).
- **Latencia real.** El simulador usa tiempo escalado. Con escala 0.02 el tiempo de CPU del simulador pesa
  demasiado y la invariante 5 falla (p95 cerca de 0.6 s). Con 0.1 el ruido de CPU queda por debajo de 0.15 s.
  Las cifras de latencia reflejan la cola del bot, no el tiempo de red de WhatsApp.
- **Entendimiento.** Las reglas son por palabras clave. Frases con faltas de ortografía o con rodeos caen en
  "no entendido". La fase 2 agrega la IA local y el fallback.
- **Traspaso por error interno.** Si las reglas fallan para un lote, el chat pasa a asesor con motivo
  `error_interno`. El lote se marca como procesado; no se reintenta automáticamente.
- **Sin acuse de traspaso.** El asesor se entera por la tabla `handoffs`. El panel de asesores no existe aún.
- **Sin validación de cifras.** `reply_guard` es opcional y en la fase 1 no está conectado. La guardia
  real llega en la fase 2.
- **Datos sintéticos.** Las pruebas y el simulador usan fichas de prueba. Las fichas reales siguen pendientes (#9).

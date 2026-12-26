# Fase 3: API oficial de Meta y panel de asesores

Esta fase conecta el bot con la WhatsApp Cloud API de Meta (la API pública, sin librerías que simulan WhatsApp Web)
y agrega el panel de asesores. No hay credenciales reales: todas las pruebas usan `httpx.MockTransport` o un
servidor falso. Nada llama a Meta desde las pruebas.

## Archivos

| Archivo | Responsabilidad |
|---|---|
| `src/chatbot/meta/config.py` | Lee `CHATBOT_META_*`. Modo `real` con las cuatro credenciales; si falta alguna, `simulado` y aviso en el log. Los secretos no aparecen en `repr`. |
| `src/chatbot/meta/signature.py` | Verifica `X-Hub-Signature-256` (HMAC-SHA256 del cuerpo crudo con el App Secret, comparación en tiempo constante). |
| `src/chatbot/meta/parse.py` | JSON del webhook a `InboundMessage`. Tipos text, audio, image, video, document; el resto es `OTHER`. Cuenta estados y omitidos sin romper el lote. |
| `src/chatbot/meta/client.py` | `MetaClient` (httpx), `MetaTextSender` (TextSender) y `MetaFileSender` (FileSender). Clasifica los errores en reintentables y definitivos. |
| `src/chatbot/meta/media.py` | `MediaRegistry` (MediaUploader). Sube `materiales/<clave>.<ext>`, guarda el id en `media_cache` y lo renueva a los 25 días. |
| `src/chatbot/meta/simulado.py` | Emisores de texto, archivo y subida sin red, para el modo simulado. |
| `src/chatbot/web/app.py` | `create_app(bot, meta_config)`: `GET/POST /webhook`, `GET /salud`, y monta el panel. |
| `src/chatbot/web/panel.py` | Panel de asesores (`/panel/...`) y su página HTML sin recursos externos. |
| `src/chatbot/web/__main__.py` | `python -m chatbot.web`: arranca uvicorn. Sin credenciales, modo simulado con aviso en el log. |
| `tests/meta/`, `tests/web/` | 152 pruebas (`tests/meta/` 99, `tests/web/` 53). `tests/web/ayudas.py` tiene un bot de prueba con la forma acordada. |
| `tests/fixtures/meta/` | Ejemplos de webhooks y respuestas de Meta, inventados y marcados con `_ejemplo`. |
| `docs/SUPUESTOS.md` | Filas 40 a 48 (decisiones de esta fase) y 61 a 65 (versión de la API, envío fuera de 24 horas y arranque en vivo). Las filas existentes no cambiaron. |

`chatbot.bot.build_bot` arma el bot y `__main__` lo llama al arrancar. Las pruebas de `tests/integracion/` lo usan con envío simulado y sin red.

## Cómo correr

```bash
# Pruebas de esta fase (sin red)
.venv/bin/pytest -q tests/meta tests/web

# Suite completa
.venv/bin/pytest -q

# Arranque sin credenciales: modo simulado. No llama a Meta ni envía nada.
# Crea runs/chatbot.db y, si falta, models/intent_actual.joblib (ambos están en .gitignore).
# Para no tocar el repositorio: CHATBOT_DB_PATH=/ruta/temporal/chatbot.db
PYTHONPATH=src .venv/bin/python -m chatbot.web
```

Prueba de humo del 24 de diciembre de 2026, con el bot real y sin credenciales (modo simulado), en dos arranques.
`GET /salud` sin token responde 200 con `{"estado":"ok"}`; con el token del panel, además `"meta":"simulado"` y `salidas_pendientes` (verificado). `GET /panel/` y `GET /panel/casos` responden 403 sin token
configurado. Con `CHATBOT_PANEL_TOKEN`, `/panel/casos` responde 401 sin bearer o con otro, y 200 con el correcto.
`GET /webhook` con el verify token responde el challenge (200), y con otro token responde 403. Con
`CHATBOT_MODE=live` y credenciales incompletas el servidor no arranca (código de salida 2). El POST del webhook
con firma ausente o inválida (403) y con firma válida se prueba en `tests/web/test_produccion.py`.

Variables (todas con prefijo `CHATBOT_`; los secretos solo van en el entorno del servidor, nunca en el repositorio):

| Variable | Obligatoria | Para qué |
|---|---|---|
| `CHATBOT_META_APP_SECRET` | sí, para el modo real | App Secret de la app de Meta. Verifica la firma de cada webhook. |
| `CHATBOT_META_VERIFY_TOKEN` | sí, para el modo real | Texto que el centro elige; Meta lo manda al verificar el webhook. |
| `CHATBOT_META_ACCESS_TOKEN` | sí, para el modo real | Token de acceso para enviar mensajes. |
| `CHATBOT_META_PHONE_NUMBER_ID` | sí, para el modo real | Id del número de WhatsApp en la API (no es el número de teléfono). |
| `CHATBOT_META_GRAPH_VERSION` | no (`v26.0`) | Versión de la Graph API. Ver filas 40 y 61 de SUPUESTOS. |
| `CHATBOT_META_BASE_URL` | no (`https://graph.facebook.com`) | Solo para pruebas locales: acepta `http` en 127.0.0.1 o localhost. |
| `CHATBOT_META_MATERIALES_DIR` | no (`materiales`) | Carpeta de brochures y videos. |
| `CHATBOT_PANEL_TOKEN` | no | Token de los asesores. Sin él, el panel responde 403 en todas sus rutas. |
| `CHATBOT_WEB_HOST`, `CHATBOT_WEB_PORT` | no (`127.0.0.1`, `8000`) | Dónde escucha el servidor. |
| `CHATBOT_PROXIES_CONFIABLES` | no (`127.0.0.1,::1`) | IP de los proxies cuyo `X-Forwarded-For` se acepta (SUPUESTOS #71). |
| `CHATBOT_MODE` | `live` para enviar | Ya existe desde la fase 1. Con `shadow` o `off` el bot no envía. |

Generar un token de panel (en el servidor, fuera del repositorio): `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.

## Puesta en marcha (cuando haya credenciales)

1. Crear la app en Meta for Developers, agregar el producto WhatsApp y anotar App Secret e id del número de
   prueba o real. Crear un token de acceso con permisos de WhatsApp. Los pasos exactos cambian en el panel de
   Meta: seguir la documentación vigente.
2. Publicar el servidor con HTTPS (dominio y proxy inverso) hacia `127.0.0.1:8000`.
3. En WhatsApp del panel de Meta, configurar la URL de callback `https://<dominio>/webhook`, con el verify token
   de `CHATBOT_META_VERIFY_TOKEN`, y suscribir el campo `messages`.
4. Probar con el número de prueba: agregar un celular como destinatario y escribirle al número. Revisar `/salud`
   y el log. Con `CHATBOT_MODE=shadow` el bot decide pero no envía.
5. Poner los materiales en `materiales/`, con la clave de la ficha como nombre: por ejemplo `brochure-excel.pdf`
   y `video-excel.mp4`. Una sola coincidencia por clave.
6. Abrir el panel desde la red del centro (`http://<IP del servidor>:8000/panel/`, ver MANUAL.md, sección h) y
   entrar con el token de asesor. Por el dominio público responde 403.
7. Solo después de las pruebas: `CHATBOT_MODE=live`.

Agregar cursos no depende de Meta: se agregan en el catálogo (`CHATBOT_CATALOG_PATH`, por defecto
`config/cursos.json`) con `"aprobado": true` solo cuando Luis apruebe la ficha, y el brochure debe existir
en `materiales/`. `build_bot` carga el catálogo al arrancar: hay que reiniciar el servidor después de cambiarlo.

## Decisiones de esta fase

- **Modo real** solo con las cuatro credenciales. Con una sola que falte, el bot usa emisores simulados y no
  llama a Meta.
- **Firma del webhook:** sin App Secret no se verifica la firma y el arranque lo avisa. Antes de producción debe
  estar configurado.
- **Respuestas del webhook:** firma inválida, 403; JSON inválido, 200 (para que Meta no reintente sin fin);
  un mensaje que el bot no pudo registrar, 500, para que Meta reintente. La deduplicación por id de mensaje evita
  procesarlo dos veces. Responder 200 no espera a los envíos.
- **Errores de envío:** HTTP 429, 5xx, tiempo agotado y error de red son reintentables. Los 4xx son definitivos
  (la cola pasa el chat a asesor con `envio_fallido`), salvo los códigos de límite de Meta (fila 47).
- **Archivos:** el identificador de Meta vence a los 30 días. Se renueva cuando tiene más de 25 días. El límite de
  tamaño usa bytes decimales (16 MB video, 100 MB documentos). La ruta sale de la clave; la ficha no trae nombres.
- **Panel:** el texto manual solo sale con el chat tomado y dentro de 24 horas desde el último mensaje del cliente
  (fila 42). Devolver al bot cierra los casos abiertos del chat. El resumen del caso se muestra como texto, nunca
  como HTML, porque viene de lo que escribió el cliente.
- **Un solo store:** el registro de archivos usa la misma base que el bot (`media_cache`). Como `build_bot` necesita
  el uploader antes de crear el store, `__main__` lo conecta después.

## Fuentes verificadas el 24 de diciembre de 2026

| Tema | Fuente | Qué se verificó |
|---|---|---|
| Firma y verificación del webhook | https://developers.facebook.com/docs/graph-api/webhooks/getting-started (Validating Payloads, Verification Requests) | Encabezado `X-Hub-Signature-256` con prefijo `sha256=`, HMAC-SHA256 con el App Secret; GET con `hub.mode`, `hub.verify_token`, `hub.challenge`, que se responde en texto plano. |
| Componentes del webhook | https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/components | Estructura de `messages` y `statuses`; nota sobre BSUID. |
| Subida de media y tipos | https://developers.facebook.com/docs/whatsapp/cloud-api/reference/media | `POST /PHONE_NUMBER_ID/media` con `messaging_product=whatsapp` y el archivo con su tipo MIME; respuesta `{"id": ...}`; vigencia de 30 días; video MP4 y 3GP (16 MB), documentos PDF, DOCX, XLSX y PPTX (100 MB), imágenes (5 MB). |
| Envío de texto, video y documento | https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/video-messages y .../document-messages; https://developers.facebook.com/docs/whatsapp/cloud-api/guides/send-messages | `messaging_product`, `recipient_type`, `to`, `type` y el objeto con `id` y `caption`. El documento también admite `filename` (no se envía todavía). |
| Códigos de error | https://developers.facebook.com/docs/whatsapp/cloud-api/support/error-codes | 4 (límite de la app), 80007 y 130429 (límite de la cuenta o del throughput), 131056 (reintentar); 131047 (más de 24 horas desde la última respuesta del cliente); 131030 (destinatario fuera de la lista del número de prueba); 100 (parámetro inválido). |
| Versiones de la Graph API | https://developers.facebook.com/docs/graph-api/changelog/versions | v26.0 vigente desde el 29 de julio de 2026; v23.0 con vencimiento el 8 de octubre de 2027 en la tabla general. |

No se pudo verificar en la documentación accesible: los nombres de los campos del `referral` de anuncios
(`source_url`, `headline`, `ctwa_clid`). Se toman del encargo. Confirmar con un mensaje real de anuncio.

## Hallazgos de la documentación que afectan el diseño

- **BSUID (fila 46).** Meta identifica a algunos clientes por nombre de usuario y omite su teléfono. El parser
  omite esos mensajes porque el chat se identifica por teléfono. Hoy no hay forma de atenderlos.
- **Versión de la API (filas 40 y 61).** El código usa `v26.0`, la versión vigente en la tabla de Meta. `v23.0`
  sigue dentro de su vencimiento general (8 de octubre de 2027), pero ya no es la vigente.
- **Ventana de 24 horas (131047).** Un texto que sale después de 24 horas recibe error de Meta. El panel lo evita.
  La cola de salida no lo revisa antes de enviar, pero el 131047 ya no se reintenta: el chat pasa a asesor con el
  motivo `fuera_de_ventana` (fila 62).

## Pendiente sin credenciales reales

Lo que necesita a Luis o a la cuenta de Meta del centro (filas 44 y 45 de SUPUESTOS):

- Verificación del negocio en Meta.
- Número de prueba y app creada, con las cuatro credenciales en el entorno del servidor.
- Plantillas aprobadas por Meta para escribir fuera de las 24 horas (no hay ninguna todavía).

Lo que se confirma con una prueba real (no se pudo sin credenciales):

- Formato de `to`. El código envía `+` más los dígitos (`destino_de`; verificado con `+51999000001`). Falta confirmarlo con un envío real contra Meta.
- Campos del `referral` de anuncios (fila de la sección anterior).
- Subida real de un PDF y de un MP4, y el comportamiento del 429 y del 131047.
- Nombre que muestra WhatsApp para el documento sin `filename`.

Lo que falta en otras piezas (no se tocaron por la regla de propiedad):

- `Store.close_handoffs(chat_id, now)`. Hoy `web/panel.py` cierra los casos con una sola instrucción SQL sobre
  `store._conn` (función `_cerrar_casos`). Conviene un método público.
- `Store` para leer los mensajes de un chat. El panel solo muestra el resumen del caso, no el historial.
- Cola de salida: revisar la ventana de 24 horas antes de un reintento, y guardar en `messages` los textos del
  asesor (hoy solo quedan en `outbox`).
- En `materiales/` hay `video-curso-a.pdf`, `video-curso-b.pdf` y `video-curso-c.pdf`, que son PDF y no MP4. El registro
  los enviaría como documento. Si son videos, deben ser `.mp4` (o `.3gp`); si son marcadores, conviene reemplazarlos.
- Envíos reales a Meta: no se probaron. El flujo con el bot real y envío simulado está en `tests/integracion/`; el
  arranque del servidor se probó con el bot real, en modo simulado.

## Límites conocidos

- Sin webhook real y sin envíos reales: la integración se verificó con `MockTransport` contra el formato de la
  documentación, no contra Meta.
- Un solo token para el panel, sin usuarios por asesor ni auditoría. No hay límite de intentos de token: con HTTPS
  y un token largo el riesgo es bajo, pero conviene agregar un límite antes de producción.
- El texto del asesor no pasa por la guardia de cifras (lo escribe una persona).
- Un solo proceso, como en la fase 1. La entrega es al menos una vez: un reintento puede repetir un envío que
  Meta ya aceptó (fase 1, fila 39).
- Las pruebas muestran un aviso de deprecación de `starlette.testclient` por usar httpx. No afecta el resultado.

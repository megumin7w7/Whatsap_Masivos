# Manual del chatbot de WhatsApp

Este manual explica cómo instalar, configurar, operar y revisar el chatbot. Está escrito para Luis y para quien despliegue el sistema.

**Antes de empezar**

- Los valores entre `< >` son ejemplos: reemplácelos. Los secretos nunca van en archivos del repositorio: se pasan como variables de entorno.
- Ejecute los comandos desde la carpeta del proyecto.
- **Rutas.** Las rutas relativas de las variables `CHATBOT_*` (base, catálogo, frases, FAQ, entrenamiento, modelos y materiales) se cuelgan de la raíz del proyecto, no de la carpeta actual. La raíz es `CHATBOT_RAIZ` si está definida; si no, la del paquete que Python importa. Las excepciones son `--catalogo` y `--materiales` del admin: se leen tal como se escriben, desde la carpeta actual (sección c).
- **Antes de trabajar en una copia, exporte `CHATBOT_RAIZ` con la ruta de la copia.** La instalación es editable: sin esa variable, los comandos ejecutados desde una copia leen y escriben el catálogo del repositorio original. Esto se comprobó con `validar`, que solo lee; los comandos que escriben usan la misma ruta (sección d).
- Los comandos son para Linux o macOS. No se probaron en Windows.
- Verificación: los comandos de este manual se ejecutaron en una copia del proyecto, fuera del repositorio, con `CHATBOT_RAIZ` apuntando a esa copia. Lo que no se ejecutó está marcado como tal (sección "Lo que no está verificado").

## a) Requisitos e instalación

Requisito: Python 3.13 o superior (el proyecto declara `requires-python >=3.13`).

```bash
python3.13 --version
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```

- `python3.13 --version` debe mostrar 3.13.x. En la verificación: 3.13.18.
- La creación del entorno y `pip install -e ".[dev]"` se ejecutaron en Linux con Python 3.13.18 el 26 de diciembre de 2026 y funcionaron. El repositorio no incluye `.venv`: hay que crearlo en cada equipo.
- `pytest -q` debe terminar con `1017 passed`, sin fallos ni `xfail`. Muestra una advertencia de dependencia (`StarletteDeprecationWarning`) que no es un fallo. En la verificación tardó 144 s en la copia y 117 s en el repositorio.
- El proyecto no lee archivos `.env`. Las variables se exportan en la terminal o en el servicio que ejecuta el bot.

## b) Variables de entorno

Todas las variables empiezan con `CHATBOT_`. Ninguna trae un secreto por defecto.

Para generar un token (panel de asesores, verificación del webhook):

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Para ver la configuración del bot en este momento (los 22 ajustes; no incluye las credenciales de Meta):

```bash
python -c "from chatbot.config import load_settings; print(load_settings())"
```

Reglas de lectura:

- Booleanos: `1`, `true`, `si`, `sí`, `yes` y `on` son verdadero. `0`, `false`, `no`, `off` y vacío son falso. Cualquier otro valor impide arrancar.
- Listas: separadas por coma. Ejemplo: `CHATBOT_BUSINESS_DAYS=0,1,2,3,4,5`. Los días van de 0 (lunes) a 6 (domingo).
- Horas: formato `HH:MM`, hora de Lima.
- Un valor inválido impide arrancar y el mensaje indica la variable. Ejemplo verificado: `CHATBOT_KILL_SWITCH=quizas` produce `CHATBOT_KILL_SWITCH: booleano no válido: 'quizas'`.

### Configuración del bot (22 variables)

| Variable | Por defecto | Para qué sirve | Obligatoria |
|---|---|---|---|
| `CHATBOT_MODE` | `shadow` | Modo de operación: `off`, `shadow` o `live` (sección i). | No |
| `CHATBOT_KILL_SWITCH` | `false` | Interruptor de emergencia. No sale ningún texto: cada chat pasa a un asesor con el caso `apagado_emergencia`. | No |
| `CHATBOT_TIMEZONE` | `America/Lima` | Solo acepta `America/Lima`. Cualquier otro valor impide arrancar. El horario de atención es el de Lima. | No |
| `CHATBOT_CENTER_NAME` | `el centro` | Nombre del centro en los saludos. Es un marcador hasta tener el nombre real (SUPUESTOS, fila 6). | No |
| `CHATBOT_DEBOUNCE_SECONDS` | `3.0` | Segundos sin mensajes nuevos del cliente antes de responder. Junta los mensajes seguidos. | No |
| `CHATBOT_MAX_HOLD_SECONDS` | `10.0` | Espera máxima desde el primer mensaje, aunque el cliente siga escribiendo. | No |
| `CHATBOT_TEXT_RETRY_MAX` | `5` | Intentos totales de envío de un texto antes de abrir el caso `envio_fallido`. | No |
| `CHATBOT_FILE_WORKERS` | `2` | Hilos que suben y envían archivos. Un archivo lento no frena los textos de otros chats. | No |
| `CHATBOT_BUSINESS_DAYS` | `0,1,2,3,4,5` | Días de atención: lunes a sábado. | No |
| `CHATBOT_BUSINESS_OPEN` | `09:00` | Hora de apertura. | No |
| `CHATBOT_BUSINESS_CLOSE` | `19:00` | Hora de cierre. | No |
| `CHATBOT_SESSION_GAP_MINUTES` | `180` | Minutos sin mensajes del cliente. Después, el siguiente mensaje vuelve a saludar. | No |
| `CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS` | `30` | Un mensaje más viejo que esto queda `caducado` y no recibe respuesta automática. Si el chat no tiene caso abierto, abre el caso `mensaje_antiguo` (PENDIENTES, punto 10). | No |
| `CHATBOT_DB_PATH` | `runs/chatbot.db` | Base SQLite (en modo WAL). Una ruta relativa se cuelga de la raíz del proyecto. | No |
| `CHATBOT_CATALOG_PATH` | `config/cursos.json` | Catálogo de cursos. | No |
| `CHATBOT_FRASES_PATH` | `config/frases.json` | Todos los textos que ve el cliente. | No |
| `CHATBOT_FAQ_PATH` | `data/faq.json` | Preguntas frecuentes. | No |
| `CHATBOT_ENTRENAMIENTO_PATH` | `data/entrenamiento/intenciones.csv` | Datos de entrenamiento del modelo. Son sintéticos. | No |
| `CHATBOT_MODELS_DIR` | `models` | Carpeta de los modelos de intenciones. | No |
| `CHATBOT_LLM_URL` | vacío | Dirección del modelo local, por ejemplo `http://127.0.0.1:8080`. Vacío: el modelo local no se usa. | No |
| `CHATBOT_PILOTO_NOCTURNO_ACTIVO` | `false` | Responde fuera de horario solo a los cursos del piloto. Si es `true`, `CHATBOT_PILOTO_CURSOS` es obligatoria. | No |
| `CHATBOT_PILOTO_CURSOS` | vacío | Ids de los cursos del piloto, separados por coma. | Solo si el piloto está activo |

### Ruta del proyecto (1 variable)

| Variable | Por defecto | Para qué sirve | Obligatoria |
|---|---|---|---|
| `CHATBOT_RAIZ` | la del paquete que Python importa | Carpeta raíz del proyecto. Es la base de todas las rutas relativas. Para una copia de prueba, apúntela a la copia (sección d). | No |

### Credenciales, apagado y servidor (14 variables)

| Variable | Por defecto | Para qué sirve | Obligatoria |
|---|---|---|---|
| `CHATBOT_APAGADO` | sin valor (apagado inactivo) | Activa el apagado si tiene cualquier valor distinto de vacío, `0`, `false`, `no` u `off` (sin distinguir mayúsculas ni espacios). Un valor mal escrito activa el apagado: es fallo cerrado. Sin la variable, el apagado no se activa. Las reglas están en la sección i. | No |
| `CHATBOT_META_APP_SECRET` | sin valor | Secreto de la app de Meta. Verifica la firma de cada POST del webhook. Sin este valor, el webhook responde 503 (ver `CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA`). | En `live` |
| `CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA` | `false` | **Solo para pruebas locales.** Con `1`, `true`, `si`, `sí`, `yes` u `on`, el webhook acepta POST sin firma y registra un aviso. Sin App Secret y sin esta variable, el webhook responde 503 `webhook no disponible: falta CHATBOT_META_APP_SECRET`. No la use en producción. | No |
| `CHATBOT_META_VERIFY_TOKEN` | sin valor | Token de verificación del webhook. Debe ser igual al que se configure en Meta. | En `live` |
| `CHATBOT_META_ACCESS_TOKEN` | sin valor | Token del usuario del sistema de Meta, para enviar mensajes. | En `live` |
| `CHATBOT_META_PHONE_NUMBER_ID` | sin valor | Id del número de WhatsApp. Solo dígitos. | En `live` |
| `CHATBOT_META_GRAPH_VERSION` | `v26.0` | Versión de la API de Meta, con formato `vX.Y`. Revise la versión antes de salir (PENDIENTES, punto 8). | No |
| `CHATBOT_META_BASE_URL` | `https://graph.facebook.com` | Dirección de la API. Debe ser https. Solo se admite http en 127.0.0.1 o localhost, para pruebas. | No |
| `CHATBOT_META_MATERIALES_DIR` | `materiales` | Carpeta de los archivos que se suben a Meta. | No |
| `CHATBOT_PANEL_TOKEN` | sin valor | Token de los asesores para el panel y para `/salud` con detalle. Sin él, el panel responde 403. | Para usar el panel |
| `CHATBOT_WEB_HOST` | `127.0.0.1` | Dirección en la que escucha el servidor. | No |
| `CHATBOT_WEB_PORT` | `8000` | Puerto del servidor. | No |
| `CHATBOT_PROXIES_CONFIABLES` | `127.0.0.1,::1` | IP de los proxies cuyo `X-Forwarded-For` se acepta, separadas por coma (IPv4 o IPv6). Un proxy en otra máquina necesita su IP aquí. No acepta `*`, redes (CIDR) ni nombres de host: un valor así impide arrancar. | No |
| `CHATBOT_PANEL_REDES` | cualquier red privada | Redes que pueden abrir el panel, separadas por coma, por ejemplo `192.168.1.0/24`. Solo sirve para restringir más: una red pública impide arrancar. La PC del servidor siempre entra. | No |

Con credenciales de Meta incompletas, el servidor queda en modo simulado: no llama a Meta. Con `CHATBOT_MODE=live`, el servidor no arranca sin las cuatro credenciales.

## c) Archivos y carpetas

| Ruta | Qué contiene | Cómo se cambia |
|---|---|---|
| `config/cursos.json` | Catálogo real: cursos, fichas, promociones y archivos. Hoy trae tres cursos (`curso-a`, `curso-b` y `curso-c`), ninguno aprobado. | Con `python -m chatbot.admin` (sección d). |
| `config/cursos.demo.json` | Catálogo de prueba: dos cursos aprobados (`curso-a` y `curso-b`) con datos "DATOS DE PRUEBA" y materiales de prueba. El modo `live` lo rechaza. | No se edita. Lo usa la demo. |
| `config/frases.json` | Todos los textos que ve el cliente. Cada frase admite solo sus marcadores. | A mano, con cuidado. |
| `materiales/` | Brochures y videos, un archivo por clave, por ejemplo `brochure-curso-a.pdf`. Hoy son seis archivos de prueba (`brochure-curso-a/b/c.pdf` y `video-curso-a/b/c.pdf`). | Con `python -m chatbot.admin materiales agregar`. |
| `data/` | `faq.json`; `cursos.ejemplo.json` (catálogo de ejemplo que usa `demo-materiales`); `entrenamiento/` y `evaluacion/` con CSV sintéticos. | No se edita a mano. |
| `models/` | `intent_actual.joblib` (modelo en uso). El reentrenamiento escribe `intent_candidato.joblib` y anota en `history.jsonl`. | Lo genera el sistema. |
| `runs/` | Base `chatbot.db` (con sus archivos `-wal` y `-shm`), reportes, revisiones, `respaldos/`, `alertas.log`, `correcciones.jsonl` (sombra) y `reentrenos.log`. Si existe `runs/APAGADO`, se detienen los envíos. | Lo genera el sistema. |

**Rutas y carpeta de trabajo.** El bot, el servidor, la demo y los comandos `chatbot.ops.*` resuelven las rutas por defecto desde la raíz del proyecto, así que dan lo mismo desde cualquier carpeta (verificado). Hay tres excepciones:

- `--catalogo` y `--materiales` del admin se leen tal como se escriben. Son relativas a la carpeta actual. `validar --catalogo config/cursos.json` solo funciona desde la raíz del proyecto.
- `python -m chatbot.ops.shadow listar` crea una base vacía en `runs/` si la base no existe y la carpeta sí. No avisa. `metricas` sí falla si no existe (sección l).
- Sin `CHATBOT_RAIZ`, el admin de una copia opera sobre el repositorio original (ver "Antes de empezar").

**Datos personales.** `runs/` guarda teléfonos y mensajes (reportes, respaldos y `correcciones.jsonl`). No lo suba a ningún lugar que no controle el centro.

## d) Agregar cursos, promociones y materiales sin el número de WhatsApp

Se hace desde la pantalla **Cursos** del panel (sección h) o con `python -m chatbot.admin`. Las dos usan las mismas funciones y las mismas reglas. Ninguna necesita WhatsApp ni cuenta de Meta.

**Reinicie el servidor después de cambiar o aprobar un curso.** El bot lee el catálogo solo al arrancar: hasta entonces sigue usando la versión anterior, también si el curso quedó sin aprobar. No cambie cursos desde la consola y el panel al mismo tiempo.

Para probar sin tocar el catálogo real, copie el proyecto sin `.venv` ni `.git`, y **exporte `CHATBOT_RAIZ` antes de cualquier comando**:

```bash
mkdir -p /tmp/prueba && tar --exclude=.venv --exclude=.git -cf - . | tar -xf - -C /tmp/prueba
export CHATBOT_RAIZ=/tmp/prueba
cd /tmp/prueba
```

Secuencia habitual (los valores son ejemplos):

```bash
python -m chatbot.admin cursos listar
python -m chatbot.admin cursos agregar --id <id-del-curso> --nombre "<nombre que ve el cliente>"
python -m chatbot.admin cursos ficha <id-del-curso> --campo precio --valor "<precio tal como lo debe leer el cliente>"
python -m chatbot.admin cursos ficha <id-del-curso> --campo inicio --valor "<fecha de inicio>"
python -m chatbot.admin cursos ficha <id-del-curso> --campo horario --valor "<horario>"
python -m chatbot.admin cursos ficha <id-del-curso> --campo modalidad --valor "<modalidad>"
python -m chatbot.admin cursos ficha <id-del-curso> --campo duracion --valor "<duración>"
python -m chatbot.admin cursos ficha <id-del-curso> --campo certificado --valor "<certificado>"
python -m chatbot.admin cursos ficha <id-del-curso> --campo requisitos --valor "<requisitos>"
python -m chatbot.admin cursos promocion-agregar <id-del-curso> --texto "<texto de la promoción>" --vence AAAA-MM-DD
python -m chatbot.admin cursos promocion-quitar <id-del-curso> --texto "<texto exacto de la promoción>"
python -m chatbot.admin materiales agregar <id-del-curso> --rol brochure --archivo "<ruta al PDF real>"
python -m chatbot.admin materiales agregar <id-del-curso> --rol video --archivo "<ruta al MP4 real>"
python -m chatbot.admin validar
```

Reglas:

- `cursos agregar` crea el curso sin aprobar, con los siete campos de la ficha en `por definir`. El id usa solo minúsculas, números y guiones, por ejemplo `excel-basico`. `--alias` se puede repetir. Un id repetido o inválido sale con código 1.
- `cursos ficha --campo` acepta `precio`, `inicio`, `horario`, `modalidad`, `duracion`, `certificado`, `requisitos` y, opcional, `ubicacion`. Si no pone `ubicacion`, el bot responde la pregunta de dirección con la respuesta general de preguntas frecuentes.
- `cursos promocion-agregar --vence` indica el último día en que vale la promoción. Una fecha que ya pasó se rechaza.
- `materiales agregar --rol brochure` acepta solo `.pdf`. `--rol video` acepta `.mp4` o `.pdf`. Cualquier otro tipo sale con código 1. Las extensiones se comparan sin distinguir mayúsculas: `BROCHURE.PDF` se acepta y se guarda en minúsculas.
- Un video en PDF se acepta solo como prueba. `validar` lo marca como pendiente. Para enviarlo como video, cargue un MP4.
- `materiales agregar` reemplaza el archivo anterior del mismo rol, y el curso queda sin aprobar. No revisa la marca de prueba: eso lo revisa `cursos aprobar` (sección e).
- Si cambia la ficha, una promoción vigente o un archivo de un curso aprobado, el curso queda sin aprobar y el comando lo avisa (verificado con la ficha, la promoción y el video).
- `validar` sale con código 0 aunque haya pendientes. Su lista es la guía de lo que falta, y marca los archivos de prueba y los PDF usados como video.
- `demo-materiales` crea PDF de prueba para las claves del catálogo de ejemplo `data/cursos.ejemplo.json`. No reemplaza material real.
- `--catalogo` y `--materiales` van después del subcomando: `validar --catalogo RUTA`. Antes del subcomando, el comando sale con código 2.

Ejemplo de salida (resumida, verificada en la copia):

```
Curso excel-basico agregado SIN APROBAR. Complete los campos de la ficha con: ...
Ficha de excel-basico: precio guardado.
Material brochure de excel-basico guardado en <carpeta-del-proyecto>/materiales/brochure-excel-basico.pdf.
```

## e) Aprobar una ficha

```bash
python -m chatbot.admin cursos aprobar <id-del-curso>
python -m chatbot.admin cursos aprobar <id-del-curso> --confirmar
```

- El primer comando revisa el curso y muestra la ficha completa. Si hay problemas, los lista y sale con código 1. Si no hay problemas, pide repetir con `--confirmar` y también sale con código 1. Así no se aprueba por accidente.
- Con `--confirmar` aprueba el curso y sale con código 0. Desde ese momento el bot puede dar la ficha y enviar el brochure.
- `cursos aprobar` no mira el apagado: en la copia, aprobó con `runs/APAGADO` activo. Aprobar no envía nada por sí mismo; el envío lo hace el bot en modo `live`.

Lo que revisa:

1. Los siete datos de la ficha (precio, inicio, horario, modalidad, duración, certificado y requisitos) tienen valor, y ninguno dice "por definir".
2. El curso tiene un brochure declarado.
3. Cada archivo declarado existe en `materiales/`, con un solo archivo por clave.
4. Ningún archivo declarado tiene la marca "MATERIAL DE PRUEBA - NO USAR CON CLIENTES" en los primeros 64 KB.

Lo que no revisa:

- El formato y el tamaño del video. Por eso un PDF como video pasa la aprobación. Solo `validar` lo marca.
- La exactitud de los datos de la ficha. Eso es responsabilidad del centro.

## f) Demo por consola

La demo simula un chat de WhatsApp en la consola. Usa remitentes simulados: no envía nada a Meta, aunque `CHATBOT_MODE` sea `live` (verificado: corre sin credenciales y avisa que nada sale a WhatsApp).

```bash
python -m chatbot.demo --catalogo config/cursos.demo.json
python -m chatbot.demo --de-prueba
python -m chatbot.demo --db runs/demo.db --catalogo config/cursos.demo.json
```

- `--catalogo RUTA` usa ese catálogo (por defecto, `config/cursos.json`). Con `config/cursos.demo.json`, los cursos `curso-a` y `curso-b` están aprobados con datos "DATOS DE PRUEBA" y material de prueba.
- `--de-prueba` usa un catálogo sintético integrado, con tres fichas aprobadas. **Ignora `--catalogo`** (verificado: con ambas opciones, la demo muestra las tres fichas sintéticas).
- `--db RUTA` guarda la conversación en esa base. Sin esta opción, la base es temporal y se borra al salir.
- `--modelos CARPETA` usa otra carpeta de modelos.

Comandos dentro de la demo, en lugar de mensajes del cliente:

- `/referido TITULAR`: el siguiente mensaje llega desde un anuncio con ese titular. Por ejemplo, `/referido curso-a`.
- `/hora HH:MM`: fija la hora de Lima de hoy para la prueba. `/hora real` vuelve al reloj real.
- `/pausar` y `/reanudar`: un asesor toma el chat (el bot calla) o el bot vuelve a responder.
- `/nuevo`: otro cliente, en otro chat.
- `/estado`: muestra curso, si el chat está pausado y si hay caso abierto.
- `/ayuda` y `/salir`.

Ejemplo de sesión, verificado con `--catalogo config/cursos.demo.json`:

```
/hora 10:00
hola
/referido curso-a
quiero información
quiero hablar con un asesor
/estado
/salir
```

El bot saluda, envía la ficha y el brochure, y al pedir un asesor abre el caso `pidio_asesor`. Desde ese momento calla en ese chat hasta que se use `/reanudar`.

## g) Pruebas y simulador

```bash
pytest -q
pytest -q tests/ops
python -m chatbot.simulate --chats 50 --seed 7
```

- `pytest -q` ejecuta las 1017 pruebas. Debe terminar con `1017 passed`, sin `failed` ni `xfail`.
- `pytest -q tests/ops` ejecuta las 72 pruebas del modo sombra y la operación. Debe terminar con `72 passed`.
- `python -m chatbot.simulate --chats 50 --seed 7` simula 50 clientes sintéticos con la semilla 7, con reloj simulado. No envía nada y no escribe en el proyecto. Debe terminar con `RESULTADO: PASS`. Una línea extra `(0)` aparece solo si los duplicados rechazados no coinciden con los entregados; en la verificación no apareció.

Las siete verificaciones del simulador (todas en PASS en la verificación):

1. Mensajes únicos procesados exactamente una vez; duplicados procesados = 0.
2. Cada mensaje único tiene respuesta o traspaso a un asesor; sin respuesta = 0.
3. Fugas entre chats (respuesta que cita un mensaje de otro chat) = 0.
4. Orden por chat: las respuestas salen en el orden de sus mensajes; violaciones = 0.
5. Espera p95 de un texto en otros chats menor de 0.5 s simulados.
6. Retraso por una subida pesada en otros chats menor de 0.5 s simulados.
7. Reinicio: pendientes enviados exactamente una vez; nada perdido.

## h) Servidor y panel de asesores

Arranque (el servidor queda en primer plano):

```bash
export CHATBOT_MODE=shadow
export CHATBOT_PANEL_TOKEN="<token de asesor>"
export CHATBOT_META_VERIFY_TOKEN="<token de verificación del webhook>"
export CHATBOT_META_APP_SECRET="<App Secret de la app de Meta>"
python -m chatbot.web
```

El servidor escucha en `127.0.0.1:8000`, o en `CHATBOT_WEB_HOST` y `CHATBOT_WEB_PORT`. Ctrl+C lo cierra (verificado: código 0).

Estado del servidor, desde otra terminal:

```bash
curl -s -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/salud
```

Respuesta con el token: `{"estado":"ok","meta":"simulado","salidas_pendientes":0}`. El campo `meta` dice `real` solo con las cuatro credenciales de Meta. `salidas_pendientes` cuenta los textos y archivos que faltan por salir. Sin token, `/salud` responde solo `{"estado":"ok"}`.

Verificación del webhook (Meta la hace al registrar la URL):

```bash
curl -s "http://127.0.0.1:8000/webhook?hub.mode=subscribe&hub.verify_token=$CHATBOT_META_VERIFY_TOKEN&hub.challenge=12345"
```

Debe responder `12345`. Con otro token, responde 403 `verificación rechazada`.

Mensaje de prueba firmado (sin Meta), ejecutado desde la raíz del proyecto. El número `51999000002` es ficticio:

```bash
python3 -c "
import json, time
d = json.load(open('tests/fixtures/meta/webhook_texto_anuncio.json'))
m = d['entry'][0]['changes'][0]['value']['messages'][0]
m['id'] = 'wamid.PRUEBA_1'; m['from'] = '51999000002'; m['timestamp'] = str(int(time.time()))
json.dump(d, open('/tmp/cuerpo.json', 'w'), ensure_ascii=False)
"
FIRMA=$(openssl dgst -sha256 -hmac "$CHATBOT_META_APP_SECRET" < /tmp/cuerpo.json | awk '{print $NF}')
curl -s -w " HTTP %{http_code}\n" -H "Content-Type: application/json" -H "X-Hub-Signature-256: sha256=$FIRMA" --data-binary @/tmp/cuerpo.json http://127.0.0.1:8000/webhook
```

Debe responder `HTTP 200`. Sin firma, o con otra firma, responde 403 `firma inválida`. Si Meta repite el mismo `id`, el mensaje no se vuelve a procesar. El `timestamp` debe ser reciente: un mensaje con más de 30 minutos (`CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS`) queda `caducado` y no recibe respuesta automática. Los stickers y las reacciones no reciben respuesta ni abren caso (verificado).

El bot procesa cada mensaje cuando el cliente lleva 3 segundos sin escribir (`CHATBOT_DEBOUNCE_SECONDS`), como máximo 10 segundos (`CHATBOT_MAX_HOLD_SECONDS`). **Espere unos segundos antes de usar el panel con un cliente que acaba de escribir por primera vez.** Hasta que el bot procesa el mensaje, el chat no tiene la fecha del último mensaje del cliente, y el panel responde 409 `Pasaron más de 24 horas...` aunque el mensaje sea reciente (verificado con un chat nuevo).

**Panel de asesores.** Abra `http://127.0.0.1:8000/panel/` en el navegador, pegue el token en el campo "Token de asesor" y pulse **Cargar**. La lista de casos se actualiza cada 20 segundos. La página también muestra los chats tomados por un asesor.

**Desde dónde se abre el panel.** Solo desde la red del centro (decisión de Luis, 26 de diciembre de 2026). Desde internet responde 403 aunque el token sea correcto, también a través del dominio o túnel del webhook. El webhook sigue abierto para Meta.

- Por defecto el servidor escucha solo en su propia PC. Para entrar desde otras PC del local, arranque con `CHATBOT_WEB_HOST=0.0.0.0` y abra `http://<IP de la PC del servidor>:8000/panel/`. El firewall de esa PC debe permitir el puerto 8000.
- Use la IP, `localhost` o el nombre de la PC. Con un dominio público no abre.
- Una red de invitados que comparta el mismo rango también cuenta como red del centro. Para dejarla fuera, limite con `CHATBOT_PANEL_REDES`.
- Dentro del local la página va por http, sin cifrar: quien controle la red podría ver el token. Use una red wifi con clave que no compartan los clientes.

**Pantalla Cursos.** Botón **Cursos** del panel. Permite agregar un curso, completar la ficha, agregar o quitar promociones, cargar el brochure o el video y aprobar. Reglas, iguales a las de la consola:

- Un curso nuevo queda sin aprobar. Si cambia algo que ve el cliente en un curso aprobado, queda sin aprobar y la pantalla lo avisa.
- El brochure es PDF (hasta 100 MB). El video es MP4 (hasta 16 MB); un PDF solo como prueba. La promoción necesita una fecha de hoy en adelante.
- **Revisar para aprobar** muestra la ficha completa y lo que falta. Si todo está bien, aparece **Está correcta, aprobar**. Si alguien cambia la ficha entre las dos cosas, responde 409 y hay que revisarla otra vez.
- Un recuadro amarillo indica que el bot usa otra versión del curso y falta reiniciar el servidor.
- Todos los que tienen el token de asesor pueden cambiar y aprobar cursos. El registro del servidor anota qué se cambió, pero no quién.
- No envía nada a Meta ni a clientes.

Equivalente por línea de comandos:

```bash
curl -s -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/panel/casos
curl -s -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/panel/pausados
curl -s -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/panel/chats/<id-del-chat>/mensajes
curl -s -X POST -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/panel/chats/<id-del-chat>/tomar
curl -s -X POST -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" -H "Content-Type: application/json" -d '{"texto":"<mensaje para el cliente>"}' http://127.0.0.1:8000/panel/chats/<id-del-chat>/mensaje
curl -s -X POST -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/panel/chats/<id-del-chat>/devolver
```

Reglas del panel:

- El asesor toma el chat antes de escribir. Sin tomarlo, responde 409.
- Solo puede escribir dentro de las 24 horas desde el último mensaje del cliente. Después, responde 409. Hoy no hay plantillas de Meta implementadas para ese caso.
- El texto debe tener entre 1 y 1000 caracteres. Un texto vacío responde 422 (error de validación). Un texto solo con espacios responde 422 `El texto está vacío.` (verificado).
- Si el texto tiene cifras (precios, fechas, horas, cupos), responde 422 con `"codigo":"cifras_sin_confirmar"`. Revise el dato contra la ficha y repita la petición con `"confirmar_cifras": true`.
- `mensaje` responde `encolado`. El texto sale por la API de Meta solo con `CHATBOT_MODE=live`.
- `GET .../mensajes` devuelve los últimos 200 mensajes del chat, también si el chat está pausado.
- `devolver` regresa el chat al bot y cierra los casos abiertos de ese chat.

Respuestas de error:

| Respuesta | Significado |
|---|---|
| 403 `Panel cerrado: falta CHATBOT_PANEL_TOKEN.` | El servidor no tiene token de panel. También cierra la página `/panel/`. |
| 403 `El panel solo se abre desde la red del centro.` | La petición viene de internet, pasó por el dominio público o usa una red que no está en `CHATBOT_PANEL_REDES`. |
| 409 `La ficha cambió después de revisarla...` | Pulse otra vez **Revisar para aprobar**. |
| 413 al cargar un material | El archivo pasa el límite (100 MB brochure, 16 MB video). |
| 401 `Token de asesor inválido.` | Falta el token o es incorrecto. |
| 429 `Demasiados intentos fallidos desde esta conexión. Espere un minuto.` | Diez intentos fallidos de token en 60 segundos desde la misma IP. Responde con `Retry-After: 60`. |
| 403 `verificación rechazada` | El verify token del GET del webhook no coincide. |
| 403 `firma inválida` | El POST no tiene firma o la firma es de otro secreto. |
| 503 `webhook no disponible: falta CHATBOT_META_APP_SECRET` | No hay App Secret ni `CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA=1`. |
| 413 | El cuerpo del POST pasa de 5 MB. |
| 200 con JSON inválido | El servidor responde 200 para que Meta no reintente, y registra el error en el log. |
| 500 `reintentar` | El bot falló al procesar el mensaje. Meta puede reenviarlo. |
| 409 `Tome el chat antes de escribirle al cliente.` | El asesor no tomó el chat. |
| 409 `Pasaron más de 24 horas...` | La ventana de 24 horas está cerrada. |
| 409 `Este cliente no tiene teléfono visible...` | El chat se identificó solo por BSUID. No se le puede escribir desde el panel (PENDIENTES, punto 7). |
| 422 texto vacío, solo espacios (`El texto está vacío.`) o de más de 1000 caracteres | Corrija el texto. |
| 422 `cifras_sin_confirmar` | Revise las cifras y repita con `"confirmar_cifras": true`. |
| 422 (id de chat) | El id no tiene 5 a 20 dígitos, ni forma de BSUID, ni de `sin-identificador-<16 hex>`. Verificado con `12`. |

## i) Modos, apagado y paso a envío real

### Modos

| Modo | Qué hace | ¿Envía a Meta? |
|---|---|---|
| `off` | Solo guarda los mensajes que llegan. No responde ni genera sugerencias. (Verificado.) | No |
| `shadow` (por defecto) | Decide la respuesta y la guarda en la cola `ops_sugerencias` para revisión. | No |
| `live` | Envía las respuestas por la API de Meta. | Sí |

El modo `live` exige:

- Las cuatro variables `CHATBOT_META_*` (App Secret, verify token, access token y Phone number ID). Sin ellas, el servidor sale con código 2.
- `CHATBOT_META_BASE_URL` con https. Solo se admite http en 127.0.0.1 o localhost.
- Ningún curso aprobado con material de prueba. Si lo hay, el servidor sale con código 2.

Un catálogo sin cursos aprobados sí arranca en `live` (verificado).

**Por qué `live` exige credenciales.** En `live` las respuestas salen de verdad. Por eso el servidor no arranca sin credenciales, sin https o con material de prueba aprobado. Así no sale ningún mensaje sin firma de Meta ni un archivo que diga "NO USAR CON CLIENTES".

### Apagado

Hay tres mecanismos:

- **Archivo `runs/APAGADO`.** Con cualquier contenido, activa el apagado. Crear: `touch runs/APAGADO`. Quitar: `rm runs/APAGADO`.
- **Variable `CHATBOT_APAGADO`.** Activa el apagado con cualquier valor distinto de vacío, `0`, `false`, `no` u `off`, sin distinguir mayúsculas ni espacios. Un valor mal escrito también lo activa (fallo cerrado). **Sin la variable, el apagado no está activo**: no es "cerrado por defecto".
- **Variable `CHATBOT_KILL_SWITCH=true`.** El bot no envía texto y cada chat pasa a un asesor con el caso `apagado_emergencia` (verificado en la demo).

Con el apagado por archivo o por variable, los envíos del modo `live` esperan dentro del remitente: quedan en cola, no se marcan como fallidos y salen cuando el apagado se quita. En `shadow`, `aprobar` y `editar` de la cola de sombra salen con código 1 y no envían. `alertas` avisa de un apagado activo (sección k).

### Paso de shadow a live, en orden

1. Revise la cola: `python -m chatbot.ops.shadow listar` y `python -m chatbot.ops.shadow metricas`. `metricas` solo informa: el código no impide cambiar de modo aunque diga `NO CUMPLE`. La decisión es de Luis (PENDIENTES, punto 5).
2. Vacíe la cola de salida: `python -m chatbot.ops.shadow capturar`. Repita hasta que la respuesta sea `Respuestas capturadas: 0`. `capturar` pasa las respuestas pendientes del outbox a `ops_sugerencias` y las marca como enviadas por `sombra-N`, para que no salgan al cambiar de modo.
3. Tenga listas las credenciales de Meta (sección j) y los cursos aprobados con material real.
4. Cambie el modo y las credenciales:

   ```bash
   export CHATBOT_MODE=live
   export CHATBOT_META_APP_SECRET="<App Secret>"
   export CHATBOT_META_VERIFY_TOKEN="<verify token>"
   export CHATBOT_META_ACCESS_TOKEN="<token del usuario del sistema>"
   export CHATBOT_META_PHONE_NUMBER_ID="<Phone number ID>"
   ```

5. Arranque con `python -m chatbot.web` y revise `curl -s -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/salud`. Debe decir `"meta":"real"`.

Pruebe primero con un número de prueba de Meta, con el destinatario agregado en API Setup (sección j, punto 11).

## j) Puesta en marcha con Meta

**Estado de las referencias.** Los puntos de esta sección citan la documentación pública de Meta. **Esas URL no se volvieron a consultar en la sesión de verificación del 24 de diciembre de 2026: el acceso a developers.facebook.com fue bloqueado.** Confírmelas antes de desplegar. Los puntos marcados como "proyecto" describen lo que hace este sistema, y esos sí se verificaron en el código.

1. **Crear la app** con el caso de uso de WhatsApp y un portafolio de negocio.
   https://developers.facebook.com/documentation/development/create-an-app
2. **Configurar WhatsApp**: cuenta de WhatsApp Business (WABA), número y Phone number ID, desde API Setup.
   https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started
3. **Verificación del negocio**: Meta puede pedirla cuando la app necesita acceso avanzado.
   https://developers.facebook.com/documentation/development/release/business-verification
4. **Token permanente**: cree un usuario del sistema en Business Settings, asígnele la app y la cuenta de WhatsApp, y genere el token con los permisos de WhatsApp. Ese token va a `CHATBOT_META_ACCESS_TOKEN`.
   https://developers.facebook.com/documentation/business-messaging/whatsapp/access-tokens
5. **Webhook por HTTPS**: Meta exige una URL pública con HTTPS y certificado válido. No acepta certificados autofirmados. Meta llama con `hub.verify_token`, que debe ser igual a `CHATBOT_META_VERIFY_TOKEN`. Proyecto: cada POST se verifica con `X-Hub-Signature-256` y el App Secret. El servidor escucha en `127.0.0.1:8000`; hace falta un dominio y un proxy o hosting que lo publique por HTTPS (PENDIENTES, punto 2). El proxy debe enviar `X-Forwarded-For`; si corre en otra máquina, ponga su IP en `CHATBOT_PROXIES_CONFIABLES`. Sin eso, el panel ve la IP del proxy y todos los asesores comparten el límite de intentos.
   https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint
6. **Suscribir el campo `messages`** después de verificar la URL. Proyecto: el sistema descarta los duplicados por id, así que los reintentos de Meta no generan respuestas dobles.
   https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview
7. **Ventana de atención de 24 horas**: dentro de 24 horas desde el último mensaje del cliente se puede escribir libremente. Fuera de ella solo se envían plantillas aprobadas.
   https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages#customer-service-windows
8. **Plantillas**: Meta las revisa, solo se envían las aprobadas y la revisión puede tardar. Proyecto: hoy no hay plantillas redactadas (PENDIENTES, punto 9).
   https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview
9. **Medios**: Meta fija límites de tamaño y tipos de archivo. No se volvieron a verificar. Proyecto: el admin usa 100 MB para brochures y 16 MB para videos, como límites supuestos que hay que confirmar, y acepta PDF para brochure y MP4 o PDF para video (sección d).
   https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media
10. **Versión de la API**: `CHATBOT_META_GRAPH_VERSION` vale `v26.0` por defecto. Confirme en la tabla de versiones la versión vigente el día de la salida (PENDIENTES, punto 8).
    https://developers.facebook.com/docs/graph-api/changelog/versions
11. **Códigos de error**: 131047 (más de 24 horas; no se reintenta y el caso pasa a asesor como `fuera_de_ventana`), 131056, 130429 y 80007 (límites; se reintenta), 131030 (destinatario no permitido en el número de prueba: agréguelo en API Setup). Proyecto: el número de destino se envía como `+` más los dígitos.
    https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes
12. **Números de teléfono**: un número de prueba de Meta no se puede eliminar desde WhatsApp Manager. El Phone number ID está en los detalles del número.
    https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/phone-numbers
13. **Revocar el token de prueba** cuando termine las pruebas, según la guía de inicio.
    https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started

Después, en este proyecto: genere y exporte las variables (sección b), use `CHATBOT_MODE=live` (sección i) y compruebe `curl -s -H "Authorization: Bearer $CHATBOT_PANEL_TOKEN" http://127.0.0.1:8000/salud`, que debe decir `"meta":"real"`.

## k) Operación diaria

| Cuándo | Tarea | Comando | Resultado |
|---|---|---|---|
| Cada mañana | Reporte del día anterior, en hora de Lima | `python -m chatbot.ops.reportes` | `runs/reporte-AAAA-MM-DD_a_AAAA-MM-DD.md` |
| Cada mañana (modo shadow) | Revisar la cola de sugerencias | `python -m chatbot.ops.shadow listar` | En pantalla |
| Cada semana | Revisión de los últimos 7 días, hasta ayer | `python -m chatbot.ops.revision --dias 7` | `runs/revision-semanal-AAAA-MM-DD.md` |
| Cada semana | Embudo por anuncio y curso | `python -m chatbot.ops.funnel --desde AAAA-MM-DD --hasta AAAA-MM-DD` | En pantalla |
| Cada día | Respaldo de la base | `python -m chatbot.ops.respaldo` | `runs/respaldos/chatbot-AAAAMMDD-HHMMSS.db` |
| Cada 15 minutos (recomendado) | Alertas | `python -m chatbot.ops.alertas` | `runs/alertas.log`. Sale con código 1 si hay alertas nuevas |
| Cada mes (recomendado) | Reentrenamiento del modelo | `python -m chatbot.ops.reentreno` | `runs/reentrenos.log`. Puede reemplazar `models/intent_actual.joblib` |

Notas:

- El repositorio no programa estas tareas. Hay que programarlas con el programador de tareas del equipo.
- Las alertas cubren: envío fallido; mensaje de cliente pendiente más de 10 minutos; cola de salida atascada (pendientes de más de 15 minutos, `--minutos-cola`); apagado activo; y silencio de más de 180 minutos dentro del horario de atención (`--minutos-silencio`). Cada incidente se escribe una vez en `runs/alertas.log`. El apagado y el silencio se avisan una vez por hora. No envía notificaciones: hoy el único canal es `runs/alertas.log`.
- El respaldo no borra copias viejas.
- `revision` cubre por defecto hasta ayer, en hora de Lima.
- El reentrenamiento usa datos sintéticos y lo avisa. Su criterio no mide la precisión real del bot (PENDIENTES, punto 11). El modelo candidato siempre queda en `models/intent_candidato.joblib`. Solo reemplaza `models/intent_actual.joblib` si la compuerta lo promueve.

**Cola del modo shadow:**

```bash
python -m chatbot.ops.shadow listar
python -m chatbot.ops.shadow metricas
python -m chatbot.ops.shadow descartar <id>
python -m chatbot.ops.shadow editar <id> "<texto corregido>" --remitentes <modulo>:<funcion>
python -m chatbot.ops.shadow aprobar <id> --remitentes <modulo>:<funcion>
```

Advertencias:

- Hoy el repositorio no trae ninguna función de envío real para `--remitentes`. Sin ella, `aprobar` y `editar` no envían y salen con código 1 (verificado).
- `aprobar` y `editar` **no envían en `shadow` ni en `off`**: salen con código 1 y el mensaje `no se envía: el modo es shadow`, aunque se pase `--remitentes` (verificado). Solo envían con `CHATBOT_MODE=live`, con las cuatro credenciales de Meta, remitentes y sin apagado. Sin las credenciales, en `live` salen con código 1 y `no se envía: faltan CHATBOT_META_...` (verificado). Con remitentes de prueba, en `live` envían y la sugerencia queda `enviada` (verificado). En `shadow` no se envía nada, aunque exista una función de envío real (PENDIENTES, punto 5).
- `--db RUTA` va antes o después del subcomando: `python -m chatbot.ops.shadow listar --db RUTA` y `python -m chatbot.ops.shadow --db RUTA listar` funcionan igual (verificado).
- `capturar` solo funciona con `CHATBOT_MODE=shadow`. Con otro modo sale con código 1.
- `metricas` acepta `--desde` y `--hasta`, en formato `AAAA-MM-DD`. Siempre sale con código 0 y dice `CUMPLE` o `NO CUMPLE`.

**Embudo y alumnos inscritos:**

```bash
python -m chatbot.ops.funnel
python -m chatbot.ops.funnel marcar-inscrito <teléfono sin +>
python -m chatbot.ops.funnel desmarcar-inscrito <teléfono sin +>
```

`python -m chatbot.ops.funnel` imprime el embudo por defecto (el subcomando `embudo` es el valor por defecto, así que `--desde` y `--hasta` también funcionan sin escribirlo). El teléfono se muestra enmascarado (`***0001`).

**Respaldo, alertas y revisión con parámetros:**

```bash
python -m chatbot.ops.respaldo --destino <carpeta>
python -m chatbot.ops.alertas --minutos-cola 15 --minutos-silencio 180
python -m chatbot.ops.revision --dias 7 --hasta AAAA-MM-DD
python -m chatbot.ops.reportes --desde AAAA-MM-DD --hasta AAAA-MM-DD
```

`--destino` del respaldo se resuelve desde la raíz del proyecto (verificado).

## l) Solución de problemas

| Síntoma o mensaje | Causa probable | Qué hacer |
|---|---|---|
| `CHATBOT_MODE=live pero faltan CHATBOT_META_...` (código 2) | Faltan credenciales de Meta. | Defina las cuatro variables (sección b). |
| `CHATBOT_META_BASE_URL debe usar https` (código 2) | URL http fuera de localhost. | Use una URL https. |
| `el bot no arranca: el curso X usa Y, que es material de PRUEBA` (código 2) | Un curso aprobado usa material de prueba. | Cargue el material real con `materiales agregar` y apruebe otra vez. |
| `mode debe ser uno de ('off', 'shadow', 'live')` (código 2) | Valor incorrecto en `CHATBOT_MODE`. | Corrija la variable. El mensaje indica cuál es. |
| `piloto_nocturno_activo=true necesita piloto_cursos` (código 2) | El piloto está activo sin cursos. | Defina `CHATBOT_PILOTO_CURSOS` o desactive el piloto. |
| `CHATBOT_TIMEZONE no se puede cambiar: el horario del centro es America/Lima` | Se definió otra zona horaria. | Quite la variable o déjela en `America/Lima`. |
| `No se pudo arrancar el bot: ...` (código 2, demo) | Ajuste inválido o catálogo que no existe. | Corrija el mensaje indicado. |
| `Panel cerrado: falta CHATBOT_PANEL_TOKEN.` (403) | No hay token de panel. | Defina `CHATBOT_PANEL_TOKEN` y reinicie. |
| `El panel solo se abre desde la red del centro.` (403) | Se abrió desde internet o con el dominio público. | Entre desde una PC del local con la IP del servidor (sección h). |
| Cambié o aprobé un curso y el bot responde lo anterior | El bot lee el catálogo al arrancar. | Reinicie el servidor. |
| `CHATBOT_PANEL_REDES: ...` (código 2) | Red mal escrita o pública. | Use una red privada, por ejemplo `192.168.1.0/24`. |
| `Token de asesor inválido.` (401) | Token ausente o incorrecto. | Pegue el token correcto. |
| `Demasiados intentos fallidos...` (429) | Diez intentos fallidos en un minuto desde la misma IP. | Espere un minuto. |
| `firma inválida` (403) | El App Secret no coincide, o el cuerpo cambió. | Revise `CHATBOT_META_APP_SECRET`. |
| `verificación rechazada` (403) | El verify token no coincide. | Iguale `CHATBOT_META_VERIFY_TOKEN` con el de Meta. |
| `webhook no disponible: falta CHATBOT_META_APP_SECRET` (503) | Falta el App Secret. | Defínalo, o use `CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA=1` solo en pruebas locales. |
| `Tome el chat antes de escribirle al cliente.` (409) | El asesor no tomó el chat. | Llame primero a `tomar`. |
| `Pasaron más de 24 horas...` (409) | La ventana de 24 horas está cerrada, o el cliente acaba de escribir y el bot todavía no procesó su mensaje. | Si el mensaje es reciente, espere unos segundos y repita. Si no, no escriba libremente. Vea PENDIENTES, punto 9. |
| `Este cliente no tiene teléfono visible...` (409) | El chat se identificó solo por BSUID. | Atienda el caso `sin_telefono` por otro medio. Vea PENDIENTES, punto 7. |
| `no se envía: el modo es shadow` (código 1) | `aprobar` o `editar` fuera de `live`. | Es lo esperado en `shadow` y `off`. |
| `no hay remitentes reales configurados; use --remitentes modulo:funcion` (código 1) | `aprobar` o `editar` en `live` sin función de envío. | Hoy el repositorio no trae esa función (PENDIENTES, punto 5). |
| `error: el apagado está activo; la sugerencia sigue pendiente` (código 1) | Hay apagado activo. Se ve con las cuatro credenciales de Meta cargadas (verificado con valores ficticios en la copia). Si faltan credenciales, sale antes el error `faltan CHATBOT_META_...`. | Quite `runs/APAGADO` o `CHATBOT_APAGADO`. |
| `error: no se envía: faltan CHATBOT_META_...` (código 1) | `aprobar` o `editar` en `live` sin las cuatro credenciales de Meta. | Defínalas, o use `shadow` para revisar. |
| `capturar solo corre con CHATBOT_MODE=shadow` (código 1) | Modo distinto de shadow. | Use `CHATBOT_MODE=shadow` para capturar. |
| `error: no existe la base de datos: RUTA` (código 1, `metricas` o `alertas`) | Carpeta equivocada, o el bot nunca corrió. | Vaya a la carpeta del proyecto, revise `CHATBOT_RAIZ`, o use `--db`. |
| `error: no existe la base de datos en RUTA` (código 1, `funnel`, `reportes`, `revision` o `respaldo`) | Igual que la fila anterior. | Igual que la fila anterior. |
| `sqlite3.OperationalError: no such table: messages` (código 1) | La base existe pero está vacía, por ejemplo un archivo creado por error. | Use la base del bot (`runs/chatbot.db` del proyecto). |
| `[apagado] El apagado está activo` (alerta) | Hay un apagado activo. | Confirme si es intencional. Si no, quítelo. |
| `ERROR: ya existe un curso con id ...` o `ERROR: id no válido ...` (código 1) | Id repetido o con mayúsculas o espacios. | Use minúsculas, números y guiones. |
| `ERROR: no existe el curso ...` (código 1) | Id mal escrito. | Revise el id con `cursos listar`. |
| `ERROR: JSON inválido en RUTA` (código 1) | El archivo no es JSON válido: una coma o una llave de más, por ejemplo. | Corrija la sintaxis o restaure una copia. Avise al equipo técnico antes de editarlo a mano. |
| `ERROR DE ESQUEMA en RUTA` (código 1) | El JSON es válido, pero su estructura no cumple el esquema del catálogo. | Avise al equipo técnico. |
| `Todavía no se puede aprobar:` (código 1) | Faltan datos, el brochure, o hay material de prueba. | Corrija cada punto de la lista. |
| `ERROR: para brochure use un archivo .pdf` (código 1) | Tipo de archivo incorrecto para el rol. | Use PDF para brochure y MP4 o PDF para video. |
| `ERROR: clave de archivo no válida` (código 1) | La clave tiene mayúsculas, espacios o símbolos. | Use solo minúsculas, números y guiones. |
| El cliente no recibe respuesta | El chat está tomado por un asesor (`bot_paused`) o tiene un caso abierto. | En el panel, `devolver`. En la demo, `/reanudar`. |
| El cliente escribe y el bot no responde, con un caso `mensaje_antiguo` | El mensaje tiene más de 30 minutos (`CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS`). | Atienda el caso con un asesor. Vea PENDIENTES, punto 10. |
| Caso `sin_telefono` o `sin_identificador` | Meta no entregó un teléfono visible. | Atienda el caso con un asesor. Vea PENDIENTES, punto 7. |
| Caso `envio_fallido` | Se agotaron los intentos de envío (red o Meta). | Revise la red y el último error del caso. El sistema no lo reenvía solo. |
| Caso `fuera_de_ventana` | Meta respondió 131047 (más de 24 horas). | Espere a que el cliente escriba de nuevo y responda dentro de la ventana, luego `devolver`. Vea PENDIENTES, punto 9. |
| Meta entrega el mismo mensaje varias veces | Meta puede reintentar la entrega. El plazo de reintentos no se re-verificó. | No pasa nada: el sistema descarta los duplicados por id. |
| `validar` muestra pendientes y sale con código 0 | Es el comportamiento esperado. | Revise la lista. `validar` no bloquea nada. |
| `shadow listar` crea una base vacía en `runs/` | La base no existía y la carpeta sí. No avisa. | Use la base correcta con `--db` o desde la raíz del proyecto. |

## Lo que no está verificado

- Windows: no se probaron los comandos.
- Las URL de Meta de la sección j no se volvieron a consultar en la sesión de verificación del 24 de diciembre de 2026 (acceso bloqueado).
- El programador de tareas del equipo: las tareas de la sección k no están programadas.
- Panel desde otra PC del local: se probó en la misma máquina y con direcciones de red simuladas, no en la red del centro.
- Reemplazo de un brochure o video ya subido a Meta: se probó con un cliente simulado.
- Envío real por la API de Meta: no hay número de WhatsApp. Las pruebas usan un servidor local, sin salida a Meta.
- Función de envío real para `aprobar` y `editar` del modo sombra: no existe en el repositorio.
- Transcripción de audio (`faster-whisper`): no está instalada. Los audios no se transcriben: el bot pide texto.
- Modelo local Qwen3-4B: apagado por defecto (`CHATBOT_LLM_URL` vacío). No se probó en el equipo real.
- El reentrenamiento se ejecutó solo en la copia; no se corrió en el repositorio.

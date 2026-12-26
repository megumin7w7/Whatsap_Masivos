# Pendientes para Luis

Esta es la única lista de decisiones pendientes. Sale de las 28 filas marcadas PENDIENTE en [SUPUESTOS.md](SUPUESTOS.md), de la fila 68 (PENDIENTE) y de la fila 66 (supuesto de antigüedad). Cada punto indica la decisión en una frase, lo que usa hoy el sistema y qué se desbloquea al decidir.

Los puntos 1 a 7 bloquean producción, en ese orden. Del 8 al 15 no bloquean.

Filas cubiertas: 1, 2, 3, 4, 8, 9, 10, 11, 12, 30, 34, 40, 41, 42, 44, 45, 46, 48, 50, 51, 52, 53, 54, 57, 59, 61, 62, 63 y 68. Además, la 66 (punto 10) y la 5 (contexto del punto 4).

## Bloquean producción

### 1. Número de WhatsApp y cuenta de Meta (filas 1 y 45)

- **Decisión:** ¿Qué número de WhatsApp usa el centro y quién administra la cuenta de Meta (WABA y app)?
- **Lo que usa hoy el sistema:** sin las cuatro credenciales `CHATBOT_META_*` no hay envío real: el servidor queda en modo simulado y `live` no arranca. El manual recomienda probar primero con un número de prueba de Meta.
- **Se desbloquea:** las credenciales, la prueba con el número de prueba y el paso a `live` (manual, sección i).

### 2. Dominio HTTPS del webhook (fila 48)

- **Decisión:** ¿En qué dominio HTTPS se publica el webhook, y con qué proxy o hosting?
- **Lo que usa hoy el sistema:** el servidor escucha en `127.0.0.1:8000`. Meta exige una URL pública con HTTPS y certificado válido. El proyecto no incluye proxy ni hosting.
- **Se desbloquea:** la verificación de la URL en Meta y la recepción de mensajes reales.
- **Si el proxy está en otra máquina:** hace falta su IP para `CHATBOT_PROXIES_CONFIABLES`. Sin ella, todos los asesores comparten el límite de intentos del panel.

### 3. Fichas y brochures de los tres cursos (filas 9 y 41)

- **Decisión:** ¿Luis aprueba la ficha y el brochure de cada curso, y en qué formato llegan los archivos?
- **Lo que usa hoy el sistema:** `config/cursos.json` tiene `curso-a`, `curso-b` y `curso-c` sin aprobar, y los archivos de `materiales/` son de prueba. El admin acepta brochure solo en PDF y video en MP4 o PDF (el PDF solo como prueba). Rechaza DOCX, XLSX, PPTX y 3GP.
- **Se desbloquea:** `cursos aprobar --confirmar` por cada curso. Entonces el bot da la ficha y envía el brochure.

### 4. Horario de atención y piloto nocturno (filas 30 y 50; contexto, fila 5)

- **Decisión:** ¿Cuál es el horario real del centro, y qué cursos atiende el bot fuera de horario?
- **Lo que usa hoy el sistema:** lunes a sábado de 09:00 a 19:00, hora de Lima (supuesto, fila 5). Fuera de horario, un mensaje normal solo recibe el aviso de cuándo responde un asesor, sin abrir caso. Si el cliente pide asesor fuera de horario, sí se abre caso. El piloto está apagado; cuando se active, responde fuera de horario solo a los cursos de `CHATBOT_PILOTO_CURSOS`.
- **Se desbloquea:** `CHATBOT_BUSINESS_*` con el horario real y, si se decide, `CHATBOT_PILOTO_NOCTURNO_ACTIVO=true` con `CHATBOT_PILOTO_CURSOS`.

### 5. Quién revisa el modo sombra y decide el paso a live (fila 63)

- **Decisión:** ¿Quién revisa la cola de sugerencias y las alertas, con qué frecuencia, y quién decide pasar de `shadow` a `live`?
- **Lo que usa hoy el sistema:** `shadow` guarda cada respuesta en `ops_sugerencias` y no envía nada. `metricas` mide el control (90 % sin cambios con 200 conversaciones decididas), pero solo informa: no impide cambiar de modo. `aprobar` y `editar` no envían en `shadow` ni en `off`. En `live` necesitan las cuatro credenciales de Meta y una función de remitentes reales (`--remitentes modulo:funcion`) que el repositorio no trae. Las alertas solo se escriben en `runs/alertas.log`, sin notificación. Los valores 90 % y 200 son fijos en `ops/shadow.py`.
- **Se desbloquea:** el paso a `live` (manual, sección i) y, si se decide, la función de envío real de la cola.

### 6. Ley 29733: aviso y retención de datos (fila 12)

- **Decisión:** ¿Qué aviso recibe el cliente sobre sus datos, y cuánto tiempo se guardan?
- **Lo que usa hoy el sistema:** se guardan en SQLite, en `runs/`, el id del chat, el texto, el estado y los casos. No hay texto de aviso en `config/frases.json` ni regla de retención. `respaldo` no borra copias viejas, y los respaldos y los reportes llevan teléfonos y mensajes. Se marca como bloqueo por precaución: es un tema legal, no técnico.
- **Se desbloquea:** el texto de aviso en `config/frases.json`, una regla de retención y la revisión legal.

### 7. Clientes sin teléfono visible (filas 46 y 68)

- **Decisión:** ¿Se acepta que los clientes que Meta identifica solo por BSUID no reciban respuesta automática, y qué hace el asesor con ellos?
- **Lo que usa hoy el sistema:** el mensaje se guarda y abre el caso `sin_telefono`, sin respuesta automática. El panel no les puede escribir (409). Si el mensaje no trae ningún identificador, el caso es `sin_identificador`.
- **Se desbloquea:** responderles exige enviar por BSUID, que el código no implementa. Mientras tanto, esos clientes no reciben respuesta automática.

## No bloquean producción

### 8. Versión de la API de Meta y quién la revisa (filas 11, 40 y 61)

- **Decisión:** ¿Quién confirma que `v26.0` sigue vigente el día de la salida, y cada cuánto se revisa?
- **Lo que usa hoy el sistema:** `CHATBOT_META_GRAPH_VERSION` vale `v26.0` por defecto, con formato `vX.Y`. La tabla de versiones de Graph API (fila 61) la muestra como vigente, pero esa URL no se pudo volver a consultar en la sesión de revisión del 24 de diciembre de 2026. Las filas 11 y 40 de SUPUESTOS todavía dicen v23.0; son historia y no se editaron.
- **Se desbloquea:** confirmar la versión el mismo día de la salida, y de nuevo cuando cambie la tabla. Es una variable, así que no bloquea el arranque.

### 9. Asesor, ventana de 24 horas y error 131047 (filas 42, 44 y 62)

- **Decisión:** ¿El asesor siempre toma el chat antes de escribir, quién redacta las plantillas de Meta, y qué hace el asesor cuando Meta responde 131047?
- **Lo que usa hoy el sistema:** el panel exige tomar el chat (409 si no) y no escribe pasadas 24 horas desde el último mensaje del cliente (409). Con 131047 el envío no se reintenta: el caso queda `fuera_de_ventana` y el bot calla en ese chat. El manual recomienda esperar a que el cliente vuelva a escribir (así se reabre la ventana), responder desde el panel y luego `devolver` el chat. No hay plantillas redactadas.
- **Se desbloquea:** el seguimiento fuera de 24 horas, con plantillas aprobadas por Meta.

### 10. Antigüedad máxima de un mensaje: 30 minutos (fila 66, supuesto)

- **Decisión:** ¿Se acepta que un mensaje de más de 30 minutos no reciba respuesta automática?
- **Lo que usa hoy el sistema:** `CHATBOT_ANTIGUEDAD_MAXIMA_MINUTOS=30`. Un mensaje más viejo queda `caducado`, y si el chat no tiene caso abierto, abre `mensaje_antiguo`. Es un supuesto de la fila 66, no una decisión tomada.
- **Se desbloquea:** cambiar la variable si el centro quiere otro límite. Un límite más alto responde más tarde a mensajes viejos.

### 11. Datos reales y umbral del modelo (filas 10 y 54)

- **Decisión:** ¿Se aceptan el umbral 0.10 y el margen 0.05 hasta tener conversaciones reales?
- **Lo que usa hoy el sistema:** umbral 0.10 y margen 0.05, calibrados con datos sintéticos. En la evaluación, el error entre respondidos es 7.1 % (13 errores), por encima del objetivo de 5 % de la fila 54. La validación cruzada da 4.8 %.
- **Se desbloquea:** 300 chats reales anonimizados para medir y recalibrar (fila 54). La fase sombra sirve para medirlo con casos reales.

### 12. Orden de salida y estado del chat (filas 8, 34, 53 y 59)

- **Decisión:** ¿Un texto puede salir antes de que termine de subir un archivo, y se guardan en el estado del chat la fecha de interés, el número de personas y lo ya enviado?
- **Lo que usa hoy el sistema:** textos y archivos salen cada uno en su orden, y un texto no espera a un archivo anterior. La fecha y el número de personas solo van al resumen del caso. Cada pedido de información repite la ficha y el brochure.
- **Se desbloquea:** cambiar el orden en la cola de salida. Guardar esos datos exige cambiar contratos y la tienda, y evitar envíos repetidos.

### 13. Equipo, modelo local y base de datos (filas 2, 3 y 4)

- **Decisión:** ¿Qué equipo usa el centro, se prueba el modelo local Qwen3-4B y se migra de SQLite a PostgreSQL?
- **Lo que usa hoy el sistema:** el supuesto es una PC de escritorio con 16 GB de RAM y sin GPU (fila 2). `CHATBOT_LLM_URL` está vacío, así que el modelo local no se usa. La base es SQLite en modo WAL.
- **Se desbloquea:** probar el modelo local en el equipo real, y migrar a PostgreSQL solo si el volumen lo pide.

### 14. Textos, material faltante, lista de cursos y audios (filas 51, 52 y 57)

- **Decisión:** ¿Luis aprueba la redacción de cada texto, y confirma las reglas de material faltante, de "sí", "no" y "después" cuando el bot pregunta por el curso, y de los audios?
- **Lo que usa hoy el sistema:** la redacción de `config/frases.json` es provisional; cada frase admite solo sus marcadores y no lleva cifras escritas a mano. Si falta un brochure o un video, el bot avisa que un asesor lo enviará, abre `material_faltante` y calla hasta que el asesor devuelva el chat. "Sí" elige curso solo si hay un único curso aprobado; lo que no se reconoce se repregunta una vez, y a la segunda pasa a asesor. Un audio o una imagen sin texto recibe la frase de "solo puedo leer mensajes de texto", y el segundo adjunto sin texto pasa a asesor. No hay transcripción de audio: `faster-whisper` no está instalado.
- **Se desbloquea:** los textos definitivos y, si se decide, cambiar estas reglas o instalar la transcripción.

### 15. "Cupo" y "cuota" en singular (sin fila de SUPUESTOS)

- **Decisión:** ¿Se acepta que el validador de cifras no revise "una cuota" ni "un cupo" (singular con artículo)?
- **Lo que usa hoy el sistema:** el validador compara un número seguido de cupos, cuotas, personas o alumnos con la ficha. "Una cuota" y "un cupo" no se revisan: es una limitación conocida de `src/chatbot/nlu/validator.py`.
- **Se desbloquea:** ampliar el validador si el centro lo pide. No bloquea producción.

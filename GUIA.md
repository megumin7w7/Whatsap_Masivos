# Envío de cursos para WhatsApp Web: guía

## Instalar (una vez por PC)
1. Descomprime el ZIP en una carpeta fija, por ejemplo `Documentos\envio-cursos`. No la borres ni la muevas después: Chrome lee la extensión desde ahí.
2. En Chrome abre `chrome://extensions` y activa **Modo de desarrollador** (arriba a la derecha). Déjalo activado: si lo apagas, Chrome desactiva la extensión.
3. Haz clic en **Cargar descomprimida** y elige la carpeta `extension`.
4. En el ícono de rompecabezas de Chrome, fija **Envío de cursos**. Al hacer clic se abre el panel al costado de WhatsApp Web.

Necesita Chrome 116 o más nuevo. Edge usa la misma base y debería funcionar desde `edge://extensions`, pero no está probado.

## Primera prueba (antes de usarla con clientes)
1. En **Administrar cursos** crea un curso y ponle speech, brochure, video y mensaje adicional.
2. Abre WhatsApp Web y entra a un chat contigo mismo o con un compañero.
3. Abre la extensión y, abajo, usa **Revisar compatibilidad**. No envía nada. Todo debe decir "reconocido".
4. Envía el curso. Comprueba en el celular que el video se reproduce y suena.

Si algo dice "no encontrado", usa **Copiar informe** y pégalo en el chat del proyecto. El informe no lleva mensajes ni nombres de clientes.

## Uso diario
1. Abre el chat del cliente.
2. Elige el curso en el panel. Verás el mensaje tal como va a salir.
3. Desmarca lo que no quieras enviar, o agrega un mensaje extra solo para ese cliente.
4. Haz clic en **Enviar**. Mientras envía, WhatsApp queda bloqueado para que no se cambie de chat. Puedes detenerlo.

Variables para los textos: `{nombre}`, `{saludo}`, `{curso}`, `{asesor}`, `{centro}`. Si no hay nombre, "Hola {nombre}," sale como "Hola,".

## Videos
Lo que se ve bien en todos los celulares es **MP4 con H.264 y sonido AAC, de hasta 16 MB**. Al subir un video la extensión lo revisa y, si no cumple, ofrece **Convertir para WhatsApp**. La conversión ocurre en tu PC y no sube nada a internet.

- Los videos de iPhone en HEVC se convierten solo si la PC puede leer ese formato. Si no puede, la extensión lo dice; conviértelo con HandBrake (gratis).
- AVI y WMV no se convierten aquí. Usa HandBrake.
- Un video muy largo no entra en 16 MB con buena calidad. Recórtalo o envíalo como documento.

## Qué pasa cuando algo falla
| Situación | Qué hace la extensión |
|---|---|
| Cambia el chat a mitad del envío | Se detiene. No envía nada al otro chat. |
| El chat abierto es un grupo | Te lo advierte antes de enviar. |
| Hay un mensaje tuyo a medio escribir | No lo toca y te avisa. |
| Se va el internet o el archivo no termina de subir | Se detiene y dice en qué paso quedó. |
| Se recarga o cierra WhatsApp Web | Muestra qué salió y permite seguir desde ahí. |
| WhatsApp rechaza el archivo | Muestra el motivo que dio WhatsApp. |
| Ya le enviaste ese curso al cliente | Te lo avisa antes de enviar. |
| No aparece el check de enviado | Marca "sin confirmar" y te pide mirar el chat. |
| WhatsApp cambia su página | Se detiene. "Revisar compatibilidad" dice qué pieza falta. Se corrige en `contenido/selectores.js`. |

Si no es seguro que un mensaje haya salido, la extensión te pregunta. Míralo en el chat y elige **Sí salió, continuar** o **No salió, reintentar**. Nunca reenvía por su cuenta.

## Tus cursos quedan guardados
Cargas cada curso una sola vez. Los videos, brochures y textos quedan guardados en este Chrome y siguen ahí al día siguiente. Se comprobó con 15 cursos y 237 MB: se conservan al cerrar Chrome, con un cierre brusco, al borrar el historial y las cookies, y al actualizar la extensión.

**Se pierden si quitas la extensión, borras el perfil de Chrome o cambias de PC.** Algunos programas de limpieza también pueden borrarlos. Por eso, después de cargar o cambiar cursos, usa **Guardar respaldo** y copia ese ZIP a una memoria USB o a la nube. La pantalla te avisa cuando hay cambios sin respaldar.

Con **Cargar respaldo** recuperas todo, o pasas los cursos a otra PC.

## Actualizar
Guarda un respaldo, reemplaza los archivos dentro de la misma carpeta, presiona la flecha de recarga en `chrome://extensions` y recarga WhatsApp Web. Los cursos se conservan.

## Riesgo que debes conocer
WhatsApp no autoriza extensiones que automaticen WhatsApp Web, así que puede limitar o bloquear el número. Para bajar ese riesgo, la extensión envía a un solo chat por vez, siempre con un clic tuyo, y no tiene envío masivo. Úsala solo con personas que escribieron primero. La vía autorizada es la API oficial, que es la del chatbot.

El historial guarda por 30 días el nombre del chat y el curso enviado, solo en este Chrome. Se borra en **Ajustes**.

# Envío de cursos para WhatsApp Web: guía

Versión 1.1.0, del 28 de diciembre de 2026.

**Lo nuevo:**
- El panel lee lo que escribió el cliente y te propone el curso que pide. Se envía con un clic.
- Cola: preparas a varios clientes y la extensión les envía uno tras otro mientras haces otra cosa.
- Cargas todos los cursos de una vez, desde una carpeta.
- Precios, fechas y textos se cambian en todos los cursos desde una sola pantalla.
- Un curso completo que antes tardaba 17 segundos ahora tarda 13, con la misma pausa entre mensajes.

## Actualizar desde la 1.0.1
1. En **Administrar cursos** usa **Guardar respaldo**, por seguridad.
2. Descomprime el ZIP nuevo y copia su contenido sobre la carpeta que ya usas, aceptando reemplazar los archivos. **No quites la extensión de Chrome**: eso sí borra los cursos.
3. En `chrome://extensions` presiona la flecha de recarga de **Envío de cursos**. Debe decir 1.1.0.
4. Recarga WhatsApp Web (F5).

Tus cursos y ajustes se conservan. Se comprobó con 15 cursos y 237 MB.

## Instalar en otra PC
1. Descomprime el ZIP en una carpeta fija, por ejemplo `Documentos\envio-cursos`. No la borres ni la muevas después: Chrome lee la extensión desde ahí.
2. En Chrome abre `chrome://extensions` y activa **Modo de desarrollador** (arriba a la derecha). Déjalo activado: si lo apagas, Chrome desactiva la extensión.
3. Haz clic en **Cargar descomprimida** y elige la carpeta `extension`.
4. En el ícono de rompecabezas de Chrome, fija **Envío de cursos**. Al hacer clic se abre el panel al costado de WhatsApp Web.

Necesita Chrome 116 o más nuevo. Edge usa la misma base y debería funcionar desde `edge://extensions`, pero no está probado.

## Primera prueba (antes de usarla con clientes)
1. Abre WhatsApp Web y entra al chat de un compañero o a uno contigo mismo. Escribe algo a mano, para que haya al menos un mensaje tuyo, y deja vacía la caja de mensaje.
2. En el panel, abajo, usa **Revisar compatibilidad**. No envía nada. Todo debe decir "reconocido".
3. Envía un curso. Comprueba en el celular que el brochure se abre y que el video se ve y suena.
4. Pon en la cola a dos compañeros y envíales, para ver cómo pasa de un chat al otro.

Esta prueba es importante. La extensión se probó con las piezas de la página pública de WhatsApp Web, sin iniciar sesión. **Con una cuenta real todavía no se ha probado.**

Si algo dice "no encontrado", usa **Copiar informe** y pégalo en el chat del proyecto. El informe no lleva mensajes ni nombres de clientes.

## Cargar todos los cursos de una vez
En **Administrar cursos** usa **Cargar carpeta**, o arrastra la carpeta a la página. Lo más simple es una carpeta por curso:

```
Cursos
├── Excel avanzado
│   ├── speech.txt
│   ├── brochure.pdf
│   ├── video.mp4
│   └── mensaje adicional.txt
└── Python para datos
    ├── speech.docx
    └── ...
```

También entiende:
- Cursos dentro de una categoría: `Ofimática / Excel avanzado / brochure.pdf`.
- Carpetas por tipo: `Videos / excel avanzado.mp4` y `Brochures / excel avanzado.pdf`.
- Todo junto, con el curso en el nombre: `brochure excel avanzado.pdf`, `video excel avanzado.mp4`.

Los textos van en `.txt` o en Word (`.docx`). Un Word se toma como mensaje si su nombre dice speech, guion, mensaje o algo parecido; si no, se envía como documento.

Antes de guardar te muestra qué encontró, y ahí puedes corregir los nombres. Si más adelante cambias un brochure o un video, carga otra vez la misma carpeta: actualiza solo lo distinto y no borra nada.

## Atender a un cliente
1. Abre su chat. Si escribió qué curso quiere, el panel lo muestra arriba con la frase donde lo pide.
2. Haz clic en **Enviar**. Tienes 2 segundos y medio para cancelar. Con **Ver** revisas antes el mensaje, quitas partes o agregas un texto solo para ese cliente.
3. Mientras envía, WhatsApp queda bloqueado para que no se cambie de chat. Puedes detenerlo.

Si ya le enviaste ese curso o el chat es un grupo, no sale de inmediato: te lo advierte primero.

**Si la gente pide un curso con otras palabras**, escríbelas en el curso, en **Otras formas en que lo piden**. Por ejemplo, para Excel: "hojas de cálculo, macros".

## Atender a varios: la cola
1. En cada chat, haz clic en **A la cola** en el curso que pide.
2. En la pestaña **Cola**, revisa la lista y envía.

La extensión abre cada chat, comprueba que sea el cliente correcto y le envía su curso. Puedes trabajar en otra pestaña, aunque así demora más. Te avisa al terminar o si se detuvo.

- Admite 10 clientes por vuelta y descansa entre 3 y 7 segundos entre uno y otro. Ese límite es a propósito, para cuidar tu número.
- Solo les escribe a los chats que tú abriste y agregaste.
- Si un chat tiene un mensaje tuyo a medio escribir o no aparece, lo salta y te lo muestra al final.
- Si WhatsApp rechaza un archivo, se va el internet o dos chats seguidos dan problemas, se detiene y te pregunta.

En **Hoy** ves a quiénes les enviaste y puedes descargar los últimos 30 días en Excel.

## Atajos de teclado
| Atajo | Qué hace |
|---|---|
| Alt + Shift + O | Abre el panel |
| Alt + Shift + E | Envía el curso sugerido al chat abierto |
| Alt + Shift + Q | Pone el chat abierto en la cola con el curso sugerido |

Si alguno no responde, otro programa lo está usando: cámbialo en **Ajustes**.

## Cambiar muchos cursos a la vez
- **Precios y fechas.** En los textos escribe `{precio}` o `{inicio}`, y en esta tabla pones el valor de cada curso. Puedes copiar una tabla de Excel y pegarla: si la primera columna tiene los nombres de los cursos, cada fila va al suyo. Puedes agregar otros datos, como `{horario}`.
- **Cambiar textos.** Busca una palabra en todos los cursos y la cambia. Muestra cada cambio antes de hacerlo.
- **Elegir varios.** En la lista, marca varios cursos para ocultarlos, ponerles categoría, guardarlos en un ZIP o eliminarlos. Lo eliminado se puede deshacer en el momento.

Las variables que ya tenías siguen igual: `{nombre}`, `{saludo}`, `{curso}`, `{asesor}` y `{centro}`. Hay un cambio: `{saludo}` lleva mayúscula solo al empezar la frase, así que "Hola {nombre}, {saludo}" sale como "Hola Rosa, buenas tardes".

Si a un curso le falta un dato que su texto usa, no se envía y te dice cuál es.

## Videos
Lo que se ve bien en todos los celulares es **MP4 con H.264 y sonido AAC, de hasta 16 MB**. Ese es también el límite con el que viene WhatsApp Web. Al subir un video la extensión lo revisa y, si no cumple, ofrece convertirlo. La conversión ocurre en tu PC y no sube nada a internet. Al cargar una carpeta puede convertir todos los que lo necesiten, uno tras otro.

- Los videos de iPhone en HEVC se convierten solo si la PC puede leer ese formato. Si no puede, la extensión lo dice; conviértelo con HandBrake (gratis).
- AVI y WMV no se convierten aquí. Usa HandBrake.
- Un video muy largo no entra en 16 MB con buena calidad. Recórtalo o envíalo como documento.

## Qué pasa cuando algo falla
| Situación | Qué hace la extensión |
|---|---|
| Cambia el chat a mitad del envío | Se detiene. No envía nada al otro chat. |
| Dos clientes tienen el mismo nombre | Compara también los mensajes del chat. Si no es el mismo, se detiene y te avisa. |
| Hay un mensaje tuyo a medio escribir | No lo toca y te avisa. |
| Se va el internet o el archivo no termina de subir | Se detiene y dice en qué paso quedó. |
| Se recarga o cierra WhatsApp Web | Muestra qué salió y permite seguir desde ahí. |
| WhatsApp rechaza el archivo | Muestra el motivo que dio WhatsApp. |
| Detienes el envío con un archivo abierto | Cierra la vista previa y no lo envía. |
| No aparece el check de enviado | Marca "sin confirmar" y te pide mirar el chat. |
| WhatsApp cambia su página | Se detiene. "Revisar compatibilidad" dice qué pieza falta. Se corrige en `contenido/selectores.js`. |

Si no es seguro que un mensaje haya salido, la extensión te pregunta. Míralo en el chat y elige **Sí salió, continuar** o **No salió, reintentar**. Nunca reenvía por su cuenta.

## Tus cursos quedan guardados
Cargas cada curso una sola vez. Los videos, brochures y textos quedan guardados en este Chrome y siguen ahí al día siguiente, aunque se cierre de golpe, borres el historial o actualices la extensión.

**Se pierden si quitas la extensión, borras el perfil de Chrome o cambias de PC.** Algunos programas de limpieza también pueden borrarlos. Por eso, después de cargar o cambiar cursos, usa **Guardar respaldo** y copia ese ZIP a una memoria USB o a la nube. La pantalla te avisa cuando hay cambios sin respaldar.

Con **Cargar respaldo** recuperas todo, o pasas los cursos a otra PC. Si ya tienes cursos con el mismo nombre, eliges entre actualizarlos, agregar los del respaldo aparte o reemplazar todo.

## Riesgo que debes conocer
WhatsApp no autoriza extensiones que automaticen WhatsApp Web, así que puede limitar o bloquear el número. La cola también cuenta como automatización: las pausas y el límite de 10 bajan el riesgo, no lo eliminan. Úsala solo con personas que te escribieron primero y evita hacer muchas vueltas seguidas. La vía autorizada es la API oficial, que es la del chatbot.

El historial guarda por 30 días el nombre del chat y el curso enviado, solo en este Chrome. Se borra en **Ajustes**.

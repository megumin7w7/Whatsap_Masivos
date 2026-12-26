# Administración de cursos y materiales

Con estos comandos agregas cursos, completas su ficha, cargas el brochure y el video,
apruebas cada curso y revisas qué falta. Todo ocurre en tu computadora, sobre
`config/cursos.json` y la carpeta `materiales/`.

**No necesitas el número de WhatsApp, ni credenciales, ni conexión a Meta.** Cuando el bot
esté conectado, usará lo que apruebes aquí; hasta entonces, todo se prueba sin enviar nada.

También puedes hacer todo esto desde la pantalla **Cursos** del panel de asesores (MANUAL.md, sección h),
con las mismas reglas. No uses la consola y el panel al mismo tiempo.

## Antes de empezar

Abre una terminal en la carpeta del proyecto (`chatbot-whatsapp-cursos`). En este documento,
`python -m chatbot.admin` significa el Python del proyecto:

- Linux o Mac: `.venv/bin/python -m chatbot.admin`
- Windows (no probado): `.venv\Scripts\python -m chatbot.admin`

Para ver la ayuda: `python -m chatbot.admin --help` o `python -m chatbot.admin cursos --help`.

Cada comando devuelve código 0 si salió bien y 1 si algo lo rechazó. Si algo falla, el mensaje
dice qué corregir y no se cambia nada.

## 1. Revisar la lista de pendientes

    python -m chatbot.admin validar

- Lee el catálogo y los archivos. No cambia nada.
- Muestra **una sola lista** numerada. Cada línea dice qué falta y el comando para resolverlo.
  Empieza por la primera.
- Si dice `No hay pendientes`, todos los cursos están aprobados y completos.
- Si dice `ERROR DE ESQUEMA`, el archivo `config/cursos.json` tiene un error de formato.
  Avisa al equipo técnico antes de editarlo a mano.

## 2. Agregar un curso nuevo

    python -m chatbot.admin cursos agregar --id curso-excel-avanzado --nombre "Excel Avanzado" --alias "excel avanzado"

- `--id`: en minúsculas, con guiones, sin acentos ni espacios, y único. Si escribes
  `Excel Básico`, el mensaje muestra un ejemplo válido: `excel-basico`.
- `--nombre`: el nombre que ve el cliente.
- `--alias`: la forma en que el cliente nombra el curso. Puedes repetirlo. Si no lo pones, se usa el nombre.
- El curso nace **sin aprobar**, con los 7 campos de la ficha en `por definir`. El bot no da
  datos de un curso hasta que lo apruebas.

Para ver todos los cursos y cuántos campos faltan:

    python -m chatbot.admin cursos listar

## 3. Completar la ficha

Un comando por campo. Los campos obligatorios son `precio`, `inicio`, `horario`, `modalidad`,
`duracion`, `certificado` y `requisitos`. El campo `ubicacion` es opcional: si no lo pones, el
bot responde la pregunta de dirección con su respuesta general de preguntas frecuentes.

    python -m chatbot.admin cursos ficha curso-excel-avanzado --campo precio --valor "<precio real>"

- Escribe el dato tal como debe leerlo el cliente, con los datos reales del centro.
  Reemplaza lo que va entre `< >` y no dejes textos de ejemplo.
- Para corregir un dato, vuelve a ejecutar el comando con el valor nuevo.

## 4. Promociones (opcional)

    python -m chatbot.admin cursos promocion-agregar curso-excel-avanzado --texto "<texto de la promoción>" --vence AAAA-MM-DD

- Toda promoción lleva fecha de vencimiento: vale hasta ese día inclusive (hora de Lima).
  No se acepta una fecha que ya pasó.
- Para quitar una promoción, usa el texto exacto:

      python -m chatbot.admin cursos promocion-quitar curso-excel-avanzado --texto "<texto exacto>"

- `validar` avisa cuando una promoción ya venció.

## 5. Cargar el brochure y el video

Formatos que acepta el admin:

- **Brochure:** solo PDF, máximo 100 MB.
- **Video:** MP4 o PDF, máximo 16 MB. Un PDF como video se acepta solo como prueba: `validar` lo marca como pendiente hasta que cargue un MP4.
- Las extensiones se comparan sin distinguir mayúsculas: `BROCHURE.PDF` se acepta y se guarda como `.pdf`.
- `docx`, `xlsx`, `pptx` y `3gp` no los acepta el admin.

Brochure (PDF, máximo 100 MB):

    python -m chatbot.admin materiales agregar curso-excel-avanzado --rol brochure --archivo "RUTA_DEL_PDF"

Video (MP4, máximo 16 MB):

    python -m chatbot.admin materiales agregar curso-excel-avanzado --rol video --archivo "RUTA_DEL_MP4"

- El archivo se copia a `materiales/` con un nombre seguro, por ejemplo
  `brochure-curso-excel-avanzado.pdf`. El original no se toca.
- Para reemplazar un archivo, vuelve a cargarlo. El anterior se cambia por el nuevo.
- El comando comprueba la extensión, el tamaño y que el archivo empiece como PDF o como MP4.
- En el rol `video`, un PDF se acepta solo como prueba: `validar` lo marca hasta que cargues un MP4.
- Los límites de 100 MB y 16 MB son supuestos que hay que confirmar con la documentación de
  Meta antes de producción. Si el video pesa más de 16 MB, comprímelo y vuelve a intentar.

## 6. Aprobar el curso

Primero revisa la ficha. Este paso no aprueba nada:

    python -m chatbot.admin cursos aprobar curso-excel-avanzado

Si todo está listo, aprueba con la opción de confirmación:

    python -m chatbot.admin cursos aprobar curso-excel-avanzado --confirmar

Solo aprueba si se cumplen las tres condiciones:

- ningún campo de la ficha dice `por definir`;
- el brochure está cargado y existe en `materiales/`, y lo mismo pasa con cualquier video que el curso declare;
- ningún archivo del curso es de prueba.

Si una condición falla, el comando lo dice y no escribe nada.

## 7. Cambios en un curso ya aprobado

Si cambias la ficha, una promoción vigente o un archivo, el curso
**vuelve a quedar sin aprobar** y el comando lo avisa. Revisa la ficha y apruébalo otra vez.
Si el servidor está corriendo, **reinícialo**: el bot lee el catálogo al arrancar y hasta entonces sigue
usando la versión anterior.

Quitar una promoción que ya venció no desaprueba el curso, porque el cliente ya no la ve.

## 8. Errores frecuentes

| Mensaje | Qué hacer |
|---|---|
| `ya existe un curso con id` | Usa otro id. |
| `id no válido` | Usa la sugerencia que aparece en el mensaje. |
| `no existe el curso` | Revisa el id con `cursos listar`. |
| `no es un campo de la ficha` | Usa uno de los campos de la sección 3. |
| `no lo es`, `no es un PDF válido`, `no es un MP4 válido` | El archivo no es del tipo que pide el rol. |
| `pesa ... MB; el límite` | El archivo es demasiado grande. |
| `clave de archivo no válida` | El catálogo tiene un nombre de archivo raro. Avisa al equipo técnico. |
| `ERROR: JSON inválido en` | `config/cursos.json` no es JSON válido (una coma o una llave de más, por ejemplo). Avisa al equipo técnico antes de editarlo a mano. |
| `ERROR DE ESQUEMA en` | El JSON es válido, pero su estructura no cumple el esquema del catálogo. Avisa al equipo técnico. |
| `material de prueba` | Carga el archivo real con `materiales agregar`. |

## 9. Material de prueba (solo para el equipo técnico)

    python -m chatbot.admin demo-materiales

Crea PDF de prueba para los cursos de ejemplo. Cada uno lleva la marca
`MATERIAL DE PRUEBA - NO USAR CON CLIENTES`. No reemplaza archivos reales. No los uses con
clientes: `validar` los marca como pendientes.

## 10. Lo que este módulo no hace

- No envía nada a WhatsApp y no cambia la configuración del bot.
- No deshace cambios. Antes de una edición grande, guarda una copia de `config/cursos.json`
  o usa el historial de git.
- No está pensado para dos personas que ejecutan comandos a la vez sobre el mismo catálogo.

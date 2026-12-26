# Avance del proyecto: chatbot de WhatsApp para cursos

Actualizado el 26 de diciembre de 2026 (hora de Lima). Versión del código: paquete `c5e0b02`.

## En resumen

- El bot está construido y probado en laboratorio. **Todavía no ha enviado ningún mensaje real por WhatsApp.**
- Ya se pueden cargar cursos, promociones, brochures y videos desde una pantalla web, sin usar la consola.
- Falta conectar Meta, cargar los datos reales y revisar las respuestas en modo sombra antes de atender clientes.
- La web pública en Cloudflare tiene un plan listo, pero no hay nada construido ni publicado.

## Lo que se hizo

| Fase | Qué incluye | Estado |
|---|---|---|
| 1. Núcleo | Varios chats en paralelo, mensajes en orden, reintentos y recuperación tras un reinicio | Construida y probada en simulador |
| 2. Entendimiento | 17 tipos de mensaje, preguntas frecuentes y revisión de cifras contra la ficha, sin IA de pago | Construida; falta medirla con chats reales |
| 3. WhatsApp y panel | Conexión con la API oficial de Meta, envío de texto, PDF y video, y panel de asesores | Construida; sin probar con Meta |
| 4 a 6. Sombra y operación | Revisión de respuestas sin enviarlas, apagado de emergencia, alertas, reportes, embudo, respaldos y reentrenamiento | Construida; las tareas periódicas no están programadas en ningún equipo |
| Auditorías | Dos revisiones: 19 hallazgos en la primera y verificación de las correcciones en la segunda | Apto con condiciones para modo sombra; no apto todavía para envío real |
| Pantalla de cursos | Alta de cursos, fichas, promociones, brochure, video y aprobación, solo desde la red del centro | Construida y recorrida en un navegador; falta probarla desde otra PC del local |

### Resultados medidos

- **Pruebas:** 1017 en total. El 26 de diciembre pasaron 1016 en una corrida en paralelo. La restante, `test_simulator_invariants_pass[1]`, falló en esa corrida y pasó tres veces seguidas al repetirla sola. La causa probable es la carga del equipo, porque mide tiempos.
- **Entendimiento, con frases inventadas:** el bot responde por su cuenta el 64.7 % de los mensajes y se equivoca en el 7.1 % de esas respuestas. La meta es 5 % o menos, así que aún no se cumple.

## Limitaciones conocidas

- Después de cambiar o aprobar un curso hay que reiniciar el servidor. La pantalla lo avisa.
- Cada curso admite un brochure en PDF y un video. No hay imágenes ni un voucher aparte.
- El bot no entiende audios: pide que el cliente escriba.
- No puede responder a clientes que Meta identifica sin teléfono; quedan como caso para el asesor.
- Aprobar una respuesta de la cola del modo sombra no la envía. El modo en vivo envía directo y no depende de esa cola.
- Todos los asesores usan la misma clave, y con ella también pueden cambiar precios y aprobar cursos.
- Una instalación atiende un solo número, un catálogo y un horario.
- No se ha probado en Windows.

## Decisiones tomadas

- Usar la API oficial de Meta, no librerías no oficiales, por el riesgo de bloqueo del número.
- No usar servicios de IA de pago.
- Abrir el panel solo desde la red del centro.
- Cobrar instalación, configuración y mantenimiento mensual.
- Probar Cloudflare para la web pública y el registro de clientes.

## Pendientes de Luis

### Bloquean la salida

El detalle está en `docs/PENDIENTES_LUIS.md`.

- [ ] 1. Número de WhatsApp y cuenta de Meta. El centro usa la app WhatsApp Business.
- [ ] 2. Dirección HTTPS para recibir los mensajes de Meta.
- [ ] 3. Fichas, brochures y videos reales de los tres cursos, aprobados.
- [ ] 4. Horario real de atención. Hoy se supone lunes a sábado, de 9:00 a 19:00.
- [ ] 5. Quién revisa el modo sombra y decide pasar a envío real.
- [ ] 6. Aviso de datos personales y plazo de conservación (Ley 29733), con revisión legal.
- [ ] 7. Qué hacer con los clientes sin teléfono visible.

Los puntos 8 a 15 de esa lista pueden esperar.

### Decisiones nuevas

- [ ] Con qué negocio registrarse como proveedor de Meta (Tech Provider): el centro o uno propio.
- [ ] Acordar por escrito con el centro quién es dueño del código.
- [ ] Si los asesores pueden cambiar precios o si eso lleva una clave aparte.
- [ ] Si el código será abierto. Hoy no trae licencia.

## Lo previsto

1. **Conectar Meta con un número de prueba** y hacer el primer envío real a un número propio.
2. **Piloto en modo sombra** con un curso real. Condición para avanzar: 200 conversaciones revisadas y 90 % de respuestas sin cambios.
3. **Envío real en el centro**, empezando con un curso.
4. **Coexistencia** (mismo número en la app y en el bot). Meta exige ser Tech Provider o Solution Partner. También hay que programar que el bot detecte lo que el asesor escribe desde el celular.
5. **Paquete instalable** para otros centros: instalador, Windows, usuarios por asesor, métricas y actualizaciones.
6. **Venta con mantenimiento**, con una copia por centro. Cada centro paga sus mensajes a Meta.

Las etapas 2 a 6 son una propuesta. No tienen fechas porque dependen de Meta y de los pendientes de arriba.

### También pedido

- Hacerlo universal, para que sirva a otros centros.
- Enviar fotos además de brochures y videos.
- Aplicar los cambios de precio sin reiniciar: es posible y no está programado.

## Web pública en Cloudflare

**Estado: plan terminado, nada construido.** No hay código, cuenta, dominio ni web publicada. Falta el visto bueno de Luis para empezar la fase 1. Plan completo: https://claude.ai/artifact/3NKTMYvp97YdGVYzAr9dVD

Lo que se propone:

- Página con precios, solicitud de cita, registro y aprobación manual de cada centro. Cabe en el plan gratuito de Cloudflare.
- Un apartado para que cada centro configure su bot. Los tokens de Meta se escriben solo en la PC del centro, no en la web.
- El bot corre en la PC de cada centro y recibe los mensajes por un túnel de Cloudflare. Esa PC debe estar siempre encendida.
- **Hay un gasto obligatorio:** el túnel fijo exige un dominio propio. Para las pruebas no hace falta.

| Fase | Qué se hace | Estado |
|---|---|---|
| 1. Web local | Precios, cita, registro y aprobación, sin cuentas ni gasto | Sin empezar |
| 2. Apartado y bot | Ajustes del centro en la web y descarga desde el bot, también en local | Sin empezar |
| 3. Publicación | Cuenta de Cloudflare de Luis y dirección gratuita | Sin empezar |
| 4. Bot en Windows | Instalación en una PC real con el número de prueba de Meta | Sin empezar |
| 5. Primer centro | Dominio propio, túnel fijo y número del centro, primero en modo sombra | Sin empezar |

Pendientes de Luis para la web:

- [ ] Dar el visto bueno a la fase 1.
- [ ] Definir las tarifas que mostrará.
- [ ] Comprar un dominio antes del primer centro que pague.
- [ ] Elegir la PC con Windows para la prueba.

## Dónde está cada cosa

| Archivo | Para qué sirve |
|---|---|
| `README.md` | Presentación y cómo probarlo |
| `docs/MANUAL.md` | Instalación, configuración, uso diario y conexión con Meta |
| `docs/PENDIENTES_LUIS.md` | Los 15 pendientes en detalle |
| `docs/SUPUESTOS.md` | Supuestos y decisiones técnicas |
| `docs/AUDITORIA.md` y `docs/AUDITORIA_2.md` | Las dos auditorías |

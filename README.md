# Chatbot de WhatsApp para cursos

Asistente que responde por WhatsApp a quien pregunta por los cursos del centro. Los clientes llegan desde anuncios de Facebook o Instagram. El bot toma el curso del texto del anuncio, envía la ficha y el brochure, y pasa el chat a un asesor cuando no sabe responder o cuando el cliente lo pide.

El bot no usa ningún servicio de IA de terceros. Un modelo local opcional (Qwen3-4B) está apagado por defecto.

> **Estado: no está conectado a WhatsApp.** Hoy solo corre en pruebas. No se ha enviado ningún mensaje real a Meta, no hay número de WhatsApp, los datos son sintéticos y ningún curso está aprobado.

## Qué hay en esta carpeta

| Ruta | Contenido |
|---|---|
| `AVANCE.md` | Qué está hecho, qué falta y qué sigue |
| `docs/` | Manual, pendientes, supuestos, auditorías y notas por fase |
| `src/chatbot/` | Código del bot |
| `src/chatbot/web/` | Webhook de Meta, panel de asesores y pantalla de cursos |
| `src/chatbot/meta/` | Conexión con la API oficial de WhatsApp |
| `src/chatbot/ops/` | Modo sombra, alertas, reportes y respaldos |
| `config/` | Cursos y frases (datos de ejemplo) |
| `materiales/` | Brochures y videos (archivos de prueba) |
| `data/` | Datos sintéticos de entrenamiento y evaluación |
| `tests/` | Pruebas automáticas |

La web pública en Cloudflare **todavía no existe**: solo hay un [plan](https://claude.ai/artifact/3NKTMYvp97YdGVYzAr9dVD). El [plan de producto](https://claude.ai/artifact/Bot1BtdrucQ4io31u5U8Y9) está aparte. Ambos enlaces son privados.

**No suba tokens ni datos de clientes.** `.gitignore` excluye `.env`, las bases de datos, `runs/`, `models/` y `.venv/`. Los tokens de Meta van en variables de entorno (manual, sección de configuración).

## Avisos importantes

- **Datos sintéticos.** Los CSV de `data/entrenamiento` y `data/evaluacion` se escribieron para probar el código. Las cifras de abajo no miden la precisión del bot con clientes reales.
- **Cero envíos reales a Meta.** El modo `live` exige las cuatro credenciales de Meta y el servidor no arranca sin ellas.
- **Sin número de WhatsApp.** Faltan el número, la cuenta de Meta, el dominio HTTPS del webhook y la verificación del negocio. Las decisiones pendientes están en [docs/PENDIENTES_LUIS.md](docs/PENDIENTES_LUIS.md).
- **Sin fichas aprobadas.** `config/cursos.json` trae tres cursos de ejemplo sin aprobar. Hasta que se aprueben, el bot no da datos de cursos ni envía brochure.
- **Materiales de prueba.** Los archivos de `materiales/` dicen "MATERIAL DE PRUEBA - NO USAR CON CLIENTES". El bot no los envía en modo `live`.
- **Audio.** `faster-whisper` no está instalado. Ante un audio, el bot pide que el cliente escriba.
- **Copias de prueba.** Antes de trabajar en una copia, exporte `CHATBOT_RAIZ` con su ruta. Si no, el admin opera sobre este repositorio (manual, sección d).

## Estado por fase

Las cifras son las que imprime cada comando, sin redondear.

| Fase | Qué incluye | Estado y cifras |
|---|---|---|
| 1. Núcleo en simulador | Reglas, colas por chat, SQLite, outbox con reintentos | `python -m chatbot.simulate --chats 50 --seed 7`: `RESULTADO: PASS`. 355 entregas, 285 mensajes únicos, 115 textos, 88 archivos, 8 casos abiertos. Las 7 invariantes pasan. |
| 2. Entendimiento local | Intenciones, FAQ, validador de cifras, calibración | Datos sintéticos: 601 de entrenamiento y 283 de evaluación. Exactitud sin umbral 82.7 %; con umbral 71.4 %. Responde 64.7 % (183 de 283). Error entre respondidos 7.1 % (13 errores): el objetivo de 5.0 % no se cumple en la evaluación. Validación cruzada: 69.6 % respondidos y 4.8 % de error. Detalle en [docs/resultados_fase2.md](docs/resultados_fase2.md). |
| 3. API de Meta y panel | Webhook con firma, cliente de Meta, panel de asesores | Pruebas sin red: 289 (meta 101, web 188). Probado con servidor local: firma, verificación, panel y casos. Sin credenciales reales, no se llama a Meta. |
| 4 a 6. Modo sombra y operación | Cola de revisión, apagado, reportes, embudo, revisión semanal, alertas, respaldo, reentrenamiento | Pruebas: 72. Verificado en copia: revisión de sugerencias, apagado, alertas, respaldo y reentrenamiento. |
| Admin de cursos | Alta de cursos, fichas, promociones, materiales y aprobación | Pruebas: 65. Detalle en [docs/ADMIN.md](docs/ADMIN.md). |
| Integración y demo | Flujos completos y demo por consola | Pruebas: 66 de integración y 6 de demo. |
| Auditoría | Pruebas de los hallazgos de la auditoría (`tests/auditoria/`) | Pruebas: 233. Detalle en [docs/AUDITORIA.md](docs/AUDITORIA.md). |

Total: **1017 pruebas pasan** (`pytest -q`, 0 fallos, 0 xfail; 1 advertencia de dependencia, que no es un fallo).

## Cómo probarlo en tu computadora

Requiere Python 3.13. Los comandos son para Linux o macOS.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
python -m chatbot.simulate --chats 50 --seed 7
python -m chatbot.demo --catalogo config/cursos.demo.json
```

La demo escribe en la consola como si fuera el cliente. Escriba `/salir` para cerrarla.

La instalación y las pruebas se verificaron en Linux con Python 3.13. En Windows no se ha probado. `test_simulator_invariants_pass` mide tiempos y puede fallar si el equipo está muy cargado; en ese caso, repítala sola.

## Documentación

- [AVANCE.md](AVANCE.md): estado del proyecto y próximos pasos.
- [docs/MANUAL.md](docs/MANUAL.md): instalación, variables de entorno, operación diaria, puesta en marcha con Meta y solución de problemas.
- [docs/PENDIENTES_LUIS.md](docs/PENDIENTES_LUIS.md): decisiones pendientes, por orden de prioridad.
- [docs/ADMIN.md](docs/ADMIN.md): cómo agregar cursos, promociones y materiales sin el número de WhatsApp.
- [docs/SUPUESTOS.md](docs/SUPUESTOS.md): supuestos y decisiones, con su estado.
- Por fase: [FASE1](docs/FASE1.md), [FASE2](docs/FASE2.md), [FASE3](docs/FASE3.md), [FASE4_6](docs/FASE4_6.md).
- [docs/resultados_fase2.md](docs/resultados_fase2.md): evaluación del entendimiento con datos sintéticos.
- [docs/AUDITORIA.md](docs/AUDITORIA.md): auditoría del proyecto (primera ronda). [docs/AUDITORIA_2.md](docs/AUDITORIA_2.md): segunda ronda.

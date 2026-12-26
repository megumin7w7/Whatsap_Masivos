# Auditoría 2: correcciones de H-01 a H-19

## Veredicto

- **Piloto en sombra (`CHATBOT_MODE=shadow`): APTO con condiciones.** No hay bloqueador técnico. Las condiciones están en la sección 5.
- **Envío real (`CHATBOT_MODE=live`): NO APTO todavía.** Bloquean H-08 (envío real sin verificar), H-09 (código sin versionar), H-06 y H-10 (parciales; la auditoría 1 exige cerrar H-01 a H-09 antes de live), H-16, H-18 y los huecos R-3 y R-4.
- **Hallazgos:** 12 de 19 corregidos y verificados. H-08 corregido en código, sin verificación en vivo. 4 parciales (H-06, H-10, H-15, H-16). 2 pendientes (H-09, H-18).
- **Regresión nueva:** RG-1 (P2), causada por el arreglo de H-10. Tras el proxy HTTPS todas las peticiones comparten IP: 10 fallos de token de cualquier origen bloquean el panel hasta 60 s para todos los asesores. Afecta solo disponibilidad.
- **Pruebas:** suite completa con 880 pasadas y 0 fallos, sin marcas xfail. Simulador `--chats 50 --seed 7`: PASS. 4 de 4 mutaciones detectadas. Un test de `tests/auditoria/` cambió durante la auditoría y ahora fija código de salida 1 donde antes se pedía 2: requiere confirmación (sección 7).

## 2. Verificación de H-01 a H-19

Convención: "v2 h01" es `v2_flujos.py h01`, con el comando base de la sección 9. Las rutas son relativas a la raíz del repo.

| ID | Prio. | Estado | Evidencia en el código | Verificación (comando y resultado) |
|---|---|---|---|---|
| H-01 | P0 | Corregido (residual R-1) | `src/chatbot/meta/parse.py:121-131` (`_identificador`: teléfono; si no, BSUID con motivo `sin_telefono`; si no, marcador `sin-identificador-<hash>`). `parse.py:85`: la omisión solo queda en el log | `v2 h01`: BSUID y mensaje sin identificador responden HTTP 200; filas `procesado`; casos `sin_telefono` y `sin_identificador`; 0 textos. |
| H-02 | P1 | Corregido | `src/chatbot/pipeline.py:49` (`REINTENTOS_LOTE = 3`), `:201-228` (`_guardar`, 4 intentos), `:230-240` (`_marcar_fallo`: `fallido` y caso `error_interno`), `:96-108` (al arrancar relanza lo no procesado) | `v2 h02`: 4 intentos; `fallido`; caso `error_interno`; alerta `mensaje_fallido`; tras reiniciar, `procesado` y 0 textos. `v7_referido.py`: 500 y luego 200, una fila, referido guardado, un texto. |
| H-03 | P1 | Corregido (con reloj fijo) | `src/chatbot/store.py:328-378` (`apply_batch`: los `caducados` pasan a `caducado`, `:364-374`). `src/chatbot/rules.py:177-180` (`mensajes_caducados`, 30 min según `config.py:76`). `pipeline.py:154-155` | `v2 h03`: 3 `caducado`, 0 textos, casos `mensaje_antiguo`. La sonda original S5 no sirve: en el repo da envíos falsos porque el reloj real es 2026-12-24 y los mensajes llevan fecha 25. |
| H-04 | P1 | Corregido | `src/chatbot/ops/shadow.py:287-293` (`_enviar`: apagado activo lanza `ApagadoActivo`; modo distinto de live lanza `ModoNoLive`, antes de llamar al remitente). `shadow.py:443-449` (`_remitentes_para_envio` devuelve `None` salvo en live). `src/chatbot/ops/guards.py:160-188` (`wrap_senders`; off rechaza con `SendError`, `:187-188`) | `v2 h04`: shadow y off rechazan con `ModoNoLive`; live con `runs/APAGADO` rechaza con `ApagadoActivo`; 0 llamadas reales en cada caso; control live: 1 llamada. Mutación M_modo_off: sección 6. |
| H-05 | P1 | Corregido (residual R-8) | `src/chatbot/rules.py:536-537` (`bot_paused`: sin texto, el mensaje queda guardado). `:549-551` (`handoff_open` lleva a caso `mensaje_con_caso_abierto`). `src/chatbot/store.py:267-280` (`mensajes_desde`, con `received_at >= desde` en `:273`) | `v2 h05`: `mensajes_desde_pausa: 2` (incluye el mensaje del mismo instante por el `>=`); el texto aparece en la lista del asesor. No hay evento ni alerta por mensaje en `panel.py` ni en `rules.py` (búsqueda por texto). |
| H-06 | P1 | Parcial | `src/chatbot/nlu/validator.py:425-441` (`validate_reply`), `:80-85` (`MONEDAS`, sin "pesos"), `:104` (`_RE_MONEDA_PREFIJO`), `:123` (`_COLA_MONEDA`) | `v1_validador.py`: 37 de 38 casos corregidos. Falla "250 pesos" (pasa). Además pasan "Queda un cupo." y "Puedes pagar en una cuota." (R-4) y "15 de enero" sin año (R-5). Falso positivo menor: "dos horas de clase" se bloquea. |
| H-07 | P1 | Corregido | `src/chatbot/ops/alertas.py:67` (`apagado:{hora}`), `:78` (`atascada:{hora}`), `:96` (`silencio:{hora}`), `:137-140` (`mensaje_pendiente`), `:149-151` (`mensaje_fallido:{external_id}`) | `p4_seguridad.py` (E15): un segundo apagado vuelve a generar alerta. Las claves con hora permiten una alerta nueva en cada hora. |
| H-08 | P1 | Corregido en código; no verificable en vivo | `src/chatbot/meta/client.py:124-132` (`destino_de` antepone "+"), `:139` y `:152` (`"to"` en texto y documento) | `p4_seguridad.py` (D): payloads con `"to":"+51999000111"`. Sin credenciales ni acceso a graph.facebook.com no hubo envío real. |
| H-09 | P1 | No corregido | `git ls-files src/chatbot/meta src/chatbot/web` (contar con `wc -l`) → 0 archivos. `git status --short` → 52 entradas sin contar `docs/AUDITORIA_2.md` (la auditoría 1 contó 41). HEAD `a242480` | `tests/auditoria/` aparece también como sin versionar (`??`). |
| H-10 | P2 | Parcial (R-2, R-7, RG-1) | `src/chatbot/web/panel.py:39-40` (10 intentos en 60 s). `:155-173` (`autorizar`: el 429 se comprueba antes del token, `:158-165`; un fallo se registra en `:166-167`). `:177-181` (`/panel/` sirve el HTML sin token). `src/chatbot/web/app.py:135-145` (`/salud` solo devuelve `{"estado":"ok"}`) | `p4_seguridad.py` C10: sin encabezado → 401; luego 500 intentos con token malo → 401 ×9 y 429 ×491. La petición sin encabezado también cuenta como fallo. Quedan: un solo token para todos los asesores (SUPUESTOS #43) y RG-1. |
| H-11 | P2 | Corregido | `src/chatbot/web/app.py:100-107` (sin App Secret → 503; firma inválida → 403 en `:107`). `src/chatbot/meta/signature.py:22-34` (HMAC sobre el cuerpo crudo; `compare_digest` en `:34`). `app.py:41-43` y `:73-79` (bandera de prueba) | `p4_seguridad.py` C9b: POST sin firma → 503 y 0 mensajes guardados. `h12_servidor.py`: POST sin firma con el secreto configurado → 403. Mutación M_firma: sección 6. |
| H-12 | P2 | Corregido | `src/chatbot/web/__main__.py:114-115` (`access_log=False`). `src/chatbot/pipeline.py:186-189` (chat enmascarado, sin texto en el log) | `h12_servidor.py`: arranca `python -m chatbot.web` real y revisa el log: sin token, sin chat_id completo, sin secreto, sin texto y sin línea `GET /webhook?`. |
| H-13 | P2 | Corregido | `src/chatbot/meta/media.py:113` (`resolve().is_relative_to(...)`). `src/chatbot/materiales.py:89` (`is_symlink`) | `p4_seguridad.py` C11: `file_for` de producción rechaza un symlink que apunta fuera de la carpeta. |
| H-14 | P2 | Corregido | `src/chatbot/rules.py:97` (`SIN_RESPUESTA`: stickers y reacciones no reciben respuesta). `:371-376` (`_tipo_adjunto` devuelve "mensaje" para tipos no soportados). `config/frases.json:14` | `p2_pipeline.py` S4b: "Recibí tu mensaje, pero por ahora solo puedo leer mensajes de texto." |
| H-15 | P2 | Parcial (R-3) | `src/chatbot/rules.py:51-58` (`MOTIVOS_TRASPASO`). `:103-108` (`NEGACIONES`, ventana de 6 palabras, separadores de cláusula). `:261-276` (`_negada`, `_motivo_traspaso`) | `v1_validador.py` (negación): 12 casos correctos. Fallan "no quiero que me pasen con una persona" y "en ningún caso quiero que me comuniquen con un asesor" (traspaso falso: la negación queda fuera de la ventana). "quiero reclamar" no abre traspaso (falso negativo; ya estaba en la versión base, `rules.py:52-55` de la auditoría 1). |
| H-16 | P2 | Parcial (no cerrado para live) | `src/chatbot/catalog.py:31-32` (`PLACEHOLDER`, `MARCA_DE_PRUEBA`), `:239` (`if not de_prueba`: el catálogo demo se salta las marcas), `:255-284` (`_revisar_marcas`). `config/cursos.demo.json:3` (`"de_prueba": true`). `src/chatbot/bot.py:228-243` (`_exigir_sin_material_de_prueba`, solo revisa PDFs con la marca) | `v3_apagado_piloto_meta.py` (sección catálogo): en catálogos no demo se rechazan "por definir" y "DATOS DE PRUEBA" (4 casos). `v2 h16`: `build_bot` en live con `cursos.demo.json` arranca, con curso-a y curso-b aprobados y con "DATOS DE PRUEBA". |
| H-17 | P2 | Corregido (residual R-7) | `src/chatbot/web/panel.py:80-85` (`trae_cifras`), `:42` (`CODIGO_CIFRAS`), `:258-271` (mensaje manual: sin `confirmar_cifras` → 422), `:274` (409 si el asesor no tomó el chat) | `v2 h05`: sin confirmación → 422 `cifras_sin_confirmar`; con `confirmar_cifras: true` → `encolado` y entregado al remitente de prueba. |
| H-18 | P2 | No resuelto (decisión de negocio) | `docs/SUPUESTOS.md:12` (#5: horario placeholder), `:37` (#30: horas del texto de traspaso, PENDIENTE). `src/chatbot/config.py:71-72` (`business_open` 09:00, `business_close` 19:00; configurables con `CHATBOT_BUSINESS_OPEN` y `CHATBOT_BUSINESS_CLOSE`). `src/chatbot/rules.py:155-157` (`en_horario`, cierre exclusivo) | El código lee bien la configuración: M_horario detectada por 1 prueba. El horario real no se puede verificar; depende de Luis. |
| H-19 | P2 | Corregido | `tests/integracion/test_produccion.py:296-297` (aserciones: brochure real y ficha del curso), `:285` (modo live verificado). `tests/conftest.py:40-41` (fixture `sin_red`, autouse: bloquea sockets que no son loopback; `:76` parchea `getaddrinfo`) | `.venv/bin/pytest tests/integracion/test_produccion.py` pasa, y la suite completa pasa con `sin_red` activo. No probé por separado que una conexión deliberada falle. |

**Resumen de la tabla.** Corregidos y verificados (12): H-01, H-02, H-03, H-04, H-05, H-07, H-11, H-12, H-13, H-14, H-17, H-19. Corregido en código sin verificación en vivo (1): H-08. Parciales (4): H-06, H-10, H-15, H-16. No corregido (1): H-09. No resuelto (1): H-18.

## 3. Regresiones nuevas

### RG-1 (P2): bloqueo del panel por IP compartida

- **Dónde:** `src/chatbot/web/panel.py:139-140` (`_ip` usa `request.client.host`) y `:158-165` (el 429 se comprueba antes del token).
- **Qué pasa:** detrás del proxy HTTPS (SUPUESTOS #48) todas las peticiones llegan con la misma IP. Diez fallos de cualquier origen bloquean el panel para todos durante hasta 60 s.
- **Cómo reproducir:** `v4_residuales.py`. Resultado: 10 intentos con token malo y `X-Forwarded-For` distinto dan `[401, 401, ..., 401]`; el asesor legítimo con el token correcto recibe HTTP 429. Salida en `/tmp/auditoria2/out/repo_v4_rg1.txt`.
- **Impacto:** disponibilidad. No expone datos. No bloquea el piloto. Antes de exponer el panel conviene confiar en `X-Forwarded-For` solo desde el proxy, o limitar por token y ruta.

### Decisiones a confirmar (no son defectos)

- **Caducidad tras una caída.** Si el bot se detiene más de 30 min, los mensajes pendientes caducan (`src/chatbot/rules.py:177-180`, `:555-558`), se abre un caso `mensaje_antiguo` y `handoff_open` queda activo (`:549-551`). El bot calla hasta que un asesor devuelve el chat. Sonda: `v2 h03`. Confirmar con el responsable que esa es la política deseada.
- **Código de salida al aprobar o editar fuera de live.** Ver sección 7.

### Revisado sin hallazgos

- **Firma** (`meta/signature.py`, `web/app.py`): firma correcta sobre el cuerpo crudo → 200; firma ausente o errada, cuerpo re-serializado u otro secreto → 403 (`p4_seguridad.py` C9); sin App Secret → 503.
- **Modos off y shadow:** ninguna llamada al remitente real, también con envíos pendientes y con la cola de sombra (`ops/shadow.py:443-449`; `v2 h04`; `v6_sombra_archivos.py`: 3 corridas, 0 llamadas reales, 0 fallidos, 0 alertas).
- **Apagado** (`ops/guards.py:37`, `:48-57`): `""`, `0`, `false`, `FALSE `, `no`, `off` y `  OFF  ` lo dejan inactivo. `1`, `si`, `true` y `disabled` lo activan, y cualquier valor no listado también (cerrado por defecto). `runs/APAGADO` prevalece sobre `CHATBOT_APAGADO=0` (`v3_apagado_piloto_meta.py`).
- **Pipeline y store:** dedup (`store.py:232`, `:467`), estados y reintentos. Migración de una base anterior sintética (`/tmp/auditoria2/mig/old.db`): `processed` pasa a `procesado`, lo no procesado a `pendiente`, y reabrir es idempotente.
- **Reglas:** `pilot_allows` (`rules.py:183-191`) responde el lunes a las 20:00 solo a curso-a cuando el piloto está activo; el piloto viene apagado (`config.py:89`); `validate` rechaza un piloto sin cursos (`config.py:155`).
- **Catálogo y admin:** `config/cursos.json` no tiene cursos aprobados. `admin.py` no tiene rutas de envío (solo catálogo y materiales).
- **Meta** (`meta/client.py:34-35`, `:158-185`): 131047 → `fuera_de_ventana`, no reintentable; 4, 130429 y 131056 reintentables; 131026 no reintentable; 429 y 500 reintentables.
- **Parser:** mensajes sin `from` (`meta/parse.py:121-131`).

## 4. Residuales y si bloquean el piloto

| ID | Residual | Dónde | ¿Bloquea el piloto en sombra? | ¿Bloquea live? |
|---|---|---|---|---|
| R-1 | Clientes que solo tienen BSUID: el caso se crea, pero el panel no les puede responder (409). El envío por BSUID no está implementado. | `panel.py:275-280` | No | Sí, si se promete responder a todos. |
| R-2 | `/panel/` sirve el HTML sin token. No contiene datos ni secretos. | `panel.py:177-181` | No | No. |
| R-3 | Negación fuera de los separadores o de la ventana de 6 palabras (dos falsos traspasos). "quiero reclamar" no abre traspaso. | `rules.py:103-108`, `:261-276` | No: el asesor revisa cada caso. | Sí: un reclamo puede no abrir caso. |
| R-4 | Singular sin cifra ("un cupo", "una cuota") y moneda "pesos" pasan la guardia. | `nlu/validator.py:80-85`, `:123` | No: nada sale solo. | Sí, si el texto sale del LLM local (`nlu/llm.py`) o de una FAQ sin revisar. |
| R-5 | Fecha sin año ("15 de enero") pasa la guardia. | `nlu/validator.py` | No | Revisar antes de live. |
| R-6 | Horario placeholder (H-18). | `config.py:71-72` | No: no hay envíos automáticos y el piloto nocturno viene apagado. | Sí, hasta que Luis confirme. |
| R-7 | Un solo token para todos los asesores; sin registro de quién envió cada mensaje manual. | `panel.py:257-271`; SUPUESTOS #43 | No | Decidir antes de live: usuario por asesor o riesgo aceptado. |
| R-8 | Sin evento ni alerta por mensaje pausado (H-05). | `rules.py:536-537` | No | No bloquea; es un hueco operativo. |
| R-9 | `CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA=1` abre el webhook sin firma cuando falta el secreto. Solo para pruebas. | `web/app.py:41-43`, `:73-79`, `:100` | No, si la variable no está definida. | Prohibida en producción. |
| RG-1 | Bloqueo del panel por IP compartida tras el proxy. | `panel.py:139-140`, `:158-165` | No: el bloqueo dura 60 s y se recupera solo. | Corregir antes de exponer el panel. |

Bloqueadores para live que no son residuales: H-08, H-09, H-06 (la compuerta de la auditoría 1 pide cerrar H-01 a H-09), H-10 (la misma compuerta pide cerrarlo si el webhook queda expuesto en internet, y el webhook necesita HTTPS público), H-16 y H-18. Además falta el envío real a un número propio que pide la auditoría 1.

## 5. Condiciones

**Piloto en sombra: APTO con condiciones**

1. `CHATBOT_META_APP_SECRET` definido, y `CHATBOT_PERMITIR_WEBHOOK_SIN_FIRMA` sin definir (R-9).
2. `CHATBOT_MODE=shadow`, con el piloto nocturno apagado (valor por defecto).
3. No usar `config/cursos.demo.json` (H-16). Con `config/cursos.json` no hay cursos aprobados, así que el bot no da datos de curso hasta que Luis apruebe las fichas (SUPUESTOS #9).
4. Un asesor revisa cada sugerencia antes de cualquier envío. Los clientes que solo tienen BSUID se atienden a mano (R-1).
5. Correr desde el árbol actual y guardar su manifiesto de hashes, porque H-09 sigue abierto.

**Antes de live (hoy NO APTO)**

1. Envío real a un número propio, con credenciales, y verificar el formato "+" (H-08).
2. Versionar el código y probar el commit que se despliega (H-09).
3. Rechazar en live los catálogos con `de_prueba` y los textos "por definir" o "DATOS DE PRUEBA" (H-16).
4. Cerrar H-06: "250 pesos", singulares sin cifra y fechas sin año (R-4, R-5).
5. Cerrar R-3: negación y "quiero reclamar".
6. Confirmar el horario y el texto de traspaso con Luis (H-18; SUPUESTOS #5 y #30).
7. Corregir RG-1 y decidir R-7 antes de exponer el panel (H-10).
8. Confirmar las dos decisiones de la sección 3.

## 6. Mutaciones

Cada mutación se aplicó a una copia en `/tmp/auditoria2/mutacion/`, nunca al repo. Las salidas están en `/tmp/auditoria2/out/mut_M_*.txt`.

| Mutación | Cambio | Resultado | Detectada |
|---|---|---|---|
| M_dedup | `src/chatbot/store.py:232`: `return cur.rowcount == 1` pasa a `return True` | 2 fallos (`tests/test_pipeline.py::test_receive_deduplicates_and_processes_each_message_once`, `tests/test_store.py::test_record_inbound_deduplicates`); 71 pasan | Sí |
| M_firma | `src/chatbot/meta/signature.py:34`: comparación HMAC pasa a `return True` | 12 fallos; 93 pasan | Sí |
| M_modo_off | `src/chatbot/ops/guards.py:188`: la rama off entrega los remitentes reales | 1 fallo (`tests/ops/test_guards.py::test_modo_segun_settings`, "DID NOT RAISE SendError"); 92 pasan | Sí, por una sola prueba: cobertura débil |
| M_horario | `src/chatbot/rules.py:157`: el cierre pasa a ser inclusivo | 1 fallo (`tests/test_rules.py::test_en_horario_es_lunes_a_sabado_de_9_a_19_en_lima`); 107 pasan | Sí, por una sola prueba: cobertura débil |

Notas: cada mutación corrió un subconjunto de pruebas (73, 105, 93 y 108). `aplicar.py` falla tal como está escrito para M_dedup, porque el texto aparece dos veces (`store.py:232` y `:467`); la mutación se aplicó solo a la línea 232, con contexto.

## 7. Pruebas, simulador, documentación y proceso

### Pruebas y simulador

- **Suite completa (estado final):** `.venv/bin/pytest` con `PYTHONDONTWRITEBYTECODE=1` y `-p no:cacheprovider`: **880 passed, 1 warning**, EXIT=0, 115.76 s. El warning es un `StarletteDeprecationWarning` de la librería (`fastapi/testclient.py`). Salida: `/tmp/auditoria2/out/pytest_final.txt`. Recuento por carpeta: 880 en total; `tests/meta` 99, `tests/web` 53, `tests/ops` 72.
- **xfail:** ninguna marca `xfail` en `tests/` en el estado final. Las corridas anteriores daban 879 pasadas y 1 xfail, con la versión anterior de `tests/auditoria/test_k_modo_no_live.py`.
- **Simulador:** `.venv/bin/python -m chatbot.simulate --chats 50 --seed 7` → **RESULTADO: PASS**, 7 de 7 comprobaciones. Entregas 355, mensajes únicos 285, textos 116, archivos 88, casos 8, duplicados rechazados 70. Reinicio forzado: pendientes enviados exactamente una vez (encolados 204, envíos únicos 204, pendientes al final 0). Salida: `/tmp/auditoria2/out/simulador.txt`.

### Documentación (solo se informa; no se modificó nada)

| Documento | Dice | Real | Estado |
|---|---|---|---|
| `docs/FASE3.md:20` | 145 pruebas (`tests/meta/` y `tests/web/`) | 152 (99 + 53) | Subestimado, no sobrestimado |
| `docs/FASE4_6.md:106` | `tests/ops`: 72 passed | 72 | Correcto |
| `docs/FASE4_6.md:107` | Suite completa: 4 failed, 606 passed, 1 warning | 880 passed, 0 failed | Obsoleto |
| `docs/FASE4_6.md:108-110` | Cuatro fallos (tres en `tests/test_pipeline.py` y uno en `tests/test_rules.py`) | Las tres de `test_pipeline.py` existen (líneas 48, 86 y 124) y pasan. La de `test_rules.py` ya no existe con ese nombre; hoy son `test_rules.py:99` y `:115` | Obsoleto |

### Cambio ajeno en `tests/auditoria/test_k_modo_no_live.py`

El archivo cambió a las 07:04:36, durante la auditoría. Pasó de 2662 a 2488 bytes. El `.pyc` cacheado de las 06:55 (`tests/auditoria/__pycache__/`) conserva la versión anterior: tenía un xfail estricto para el caso "aprobar fuera de live sale con código 2", con la nota de que el código 2 pedido choca con `tests/auditoria/test_f2_sombra.py`, que fija 1 (`test_f2_sombra.py:98` y `:112`). La versión actual fija el código 1 (`test_k_modo_no_live.py:50` y `:60`) y lo llama "decisión" en su docstring.

- H-04 sigue corregido: el CLI no envía y sale con 1, con un mensaje en español.
- El problema es de trazabilidad: una expectativa pedida (código 2) se reemplazó por 1 dentro de un test, en una carpeta sin versionar (`??`), sin registro en `docs/` ni en SUPUESTOS.md. No pude ver el diff completo porque no hay versión en git.
- Acción: confirmar la decisión con el responsable y registrarla en SUPUESTOS.md.

### Proceso

- `aplicar.py` falla en M_dedup (texto repetido); se aplicó solo en `store.py:232`, con contexto.
- Un comando `rm -rf` con expansión de variable fue bloqueado por el control de seguridad y no se ejecutó; no se borró nada. Los directorios de trabajo se crearon con `mkdir -p` y `cp -a`.
- `docs/MANUAL.md` cambió a las 07:24:16, después de la última corrida completa de pruebas (07:18). Es documentación sin versionar (`??`) y no tengo copia de su estado de las 07:06. Ninguna prueba lo lee: `tests/auditoria/test_f3_variables.py` lo menciona solo en un docstring, y ese archivo pasa 16/16 al repetirlo.
- Al cierre no quedan procesos de la auditoría en ejecución (búsqueda con `ps`).
- No hubo commit, push ni instalación. Esta auditoría no modificó ningún archivo existente; el único archivo nuevo es este documento.

## 8. Lo que no se pudo verificar

- Envío real a Meta y formato "+" (H-08): sin credenciales ni acceso a graph.facebook.com.
- Envío por BSUID: no implementado (R-1).
- Calidad de las respuestas y del LLM local (`nlu/llm.py`): no evaluadas.
- Horario real, fichas, precios, cupos y fechas de los cursos: dependen de Luis (SUPUESTOS #5, #9 y #30).
- Ventana de 24 h: solo lógica de código (131047 y `panel.py:283`), sin Meta real.
- HTTPS público y proxy: probados solo en loopback (SUPUESTOS #48).
- `ops/revision.py` y `ops/reportes.py`: no revisados. `ruff`: no ejecutado.
- Base real anterior: no disponible; solo la sintética.
- Sondas originales de `/tmp/auditoria/probes`: no corren tal cual. Dos dan resultados engañosos: `p2_pipeline.py` S5 (reloj) y S4d (inyecta en `record_referral`, que el pipeline ya no llama). `p3_modos.py` B6c aborta el script al lanzar `ModoNoLive` (comportamiento correcto), así que B7 y B8 no corrieron; se sustituyeron por `v2 h04` y `v3_apagado_piloto_meta.py`.
- Prueba deliberada de conexión para H-19: no hecha.
- Cobertura de M_modo_off y M_horario: cada una la detecta una sola prueba.

## 9. Método

- **Repo:** `/home/user/chatbot-whatsapp-cursos`, HEAD `a242480`, Python 3.13, `.venv`. Manifiesto sha256 de 196 archivos (sin `.venv`, `.git` ni `__pycache__`), tomado a las 07:06. Al cierre difiere en dos archivos: `docs/AUDITORIA_2.md` (nuevo, este documento) y `docs/MANUAL.md` (sin versionar; cambió a las 07:24:16 por una causa ajena a la auditoría; no lo toqué). Código, pruebas y configuración no cambiaron desde las 07:06.
- **Sondas:** copias en `/tmp/auditoria2/probes_repo` de las originales de `/tmp/auditoria/probes`. Las originales tienen rutas fijas a `/tmp/auditoria/base` (`ayudas.py:5`, `p3_modos.py:110-113`, `p5_final.py:31`) y no corren contra el repo. Las copias cambian solo esas rutas; las originales no se tocaron. Salidas en `/tmp/auditoria2/out/`. Esos directorios están fuera del repo y no se versionan.
- **Comando base de las sondas:** `cd /tmp/auditoria2/probes_repo && PYTHONDONTWRITEBYTECODE=1 /home/user/chatbot-whatsapp-cursos/.venv/bin/python -B <sonda> [argumentos]`.
- **Pruebas:** `.venv/bin/pytest` con `PYTHONDONTWRITEBYTECODE=1` y `-p no:cacheprovider`, para no escribir en el repo.
- **Clasificación:** corregido (verificado con sonda o prueba), parcial, no corregido, no resuelto (decisión de negocio), o corregido en código sin verificación en vivo.

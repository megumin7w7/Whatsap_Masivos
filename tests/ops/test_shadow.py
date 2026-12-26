"""Modo sombra (fase 4): captura sin envío, aprobar, editar, descartar, apagado, métricas y flujo completo."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import closing
from datetime import datetime, timezone

import pytest

from chatbot.contracts import ChatState, OutboundFile, OutboundText, SendError
from chatbot.ops.base import abrir
from chatbot.ops.guards import APAGADO_ARCHIVO, Guardia, wrap_senders
from chatbot.ops.shadow import (
    ApagadoActivo,
    CapturaSombra,
    ColaSombra,
    RemitenteNoConfigurado,
    SugerenciaYaAtendida,
    main,
    metricas_sombra,
)
from chatbot.pipeline import Pipeline
from chatbot.store import Store

from fakes import FakeUploader, ScriptedFile, ScriptedText, make_catalog, msg
from ops.ayudas import LUNES_10_LIMA, ajustes, lote, recibir

CHAT_A = "51999000001"
CHAT_B = "51999000002"
AHORA = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)


def _preparar(tmp_path, *, textos=("Hola, somos el centro",), archivos=("brochure-excel",), chat=CHAT_A, fallos=()):
    """Base con un lote de salidas pendientes y remitentes sombra listos."""
    settings = ajustes(tmp_path, mode="shadow")
    store = Store(settings.db_path)
    mensaje = recibir(store, f"m-{chat}", chat, "info")
    lote(store, chat, [mensaje], ahora=AHORA, outcome="respuesta", textos=textos, archivos=archivos)
    real_texto = ScriptedText(list(fallos))
    real_archivo = ScriptedFile()
    uploader = FakeUploader()
    rem = wrap_senders(real_texto, real_archivo, store, settings, uploader, guardia=Guardia(tmp_path / "runs", poll_seconds=0.01))
    return settings, store, rem, real_texto, real_archivo, uploader


def _capturar(rem, store):
    return rem.capturador(clock=lambda: AHORA).capturar()


def _cola_viva(tmp_path, real_texto, real_archivo, uploader):
    """Cola con los remitentes reales en modo live, sobre la misma base. Aprobar y editar solo envían en live (H-04)."""
    return ColaSombra(
        ajustes(tmp_path, mode="live"),
        text_sender=real_texto,
        file_sender=real_archivo,
        uploader=uploader,
        guardia=Guardia(tmp_path / "runs", poll_seconds=0.01),
    )


def test_captura_registra_sin_enviar_y_marca_la_salida(tmp_path):
    settings, store, rem, real_texto, real_archivo, _ = _preparar(tmp_path, textos=("uno", "dos"), archivos=("brochure-excel",))
    assert _capturar(rem, store) == 3
    assert real_texto.enviados == [] and real_archivo.enviados == []  # nada llegó al cliente
    assert store.pending_count() == 0
    assert all(fila["provider_message_id"].startswith("sombra-") for fila in store.outbox_rows())
    pendientes = rem.cola.listar_pendientes()
    assert [s.contenido for s in pendientes if s.tipo == "texto"] == ["uno", "dos"]
    assert [s.asset_key for s in pendientes if s.tipo == "archivo"] == ["brochure-excel"]
    assert _capturar(rem, store) == 0  # una segunda pasada no duplica nada
    store.close()


def test_captura_no_duplica_tras_un_corte(tmp_path):
    settings, store, rem, *_ = _preparar(tmp_path, textos=("uno",), archivos=())
    fila = store.outbox_rows()[0]
    # Simula un corte: la sugerencia se registró, pero la fila de outbox quedó pendiente.
    rem.cola.registrar_texto(OutboundText(CHAT_A, "uno", None), creado=AHORA, outbox_id=fila["id"])
    assert _capturar(rem, store) == 1
    with closing(abrir(settings.db_path)) as conexion:
        assert conexion.execute("SELECT COUNT(*) FROM ops_sugerencias").fetchone()[0] == 1
    store.close()


def test_la_captura_se_niega_en_live(tmp_path):
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    recibir(store, "m1", CHAT_A, "hola")
    lote(store, CHAT_A, [store.unprocessed_inbound()[0]], ahora=AHORA, outcome="respuesta", textos=("hola",))
    cola = ColaSombra(settings)
    with pytest.raises(RuntimeError):
        CapturaSombra(store, cola, clock=lambda: AHORA).capturar()
    assert store.pending_count() == 1  # en live nada se toca
    store.close()


def test_aprobar_envia_con_el_remitente_real_una_sola_vez(tmp_path):
    settings, store, rem, real_texto, real_archivo, uploader = _preparar(tmp_path, textos=("Hola",), archivos=())
    _capturar(rem, store)
    sugerencia = rem.cola.listar_pendientes()[0]
    viva = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    aprobada = viva.aprobar(sugerencia.id)
    assert aprobada.estado == "enviada" and aprobada.provider_message_id == "wa-1"
    assert [m.body for m in real_texto.enviados] == ["Hola"]
    with pytest.raises(SugerenciaYaAtendida):
        viva.aprobar(sugerencia.id)
    assert len(real_texto.enviados) == 1
    store.close()


def test_editar_envia_el_texto_corregido_y_registra_la_correccion(tmp_path, monkeypatch):
    settings, store, rem, real_texto, real_archivo, uploader = _preparar(tmp_path, textos=("Precio: S/ 350",), archivos=())
    _capturar(rem, store)
    sugerencia = rem.cola.listar_pendientes()[0]
    viva = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    editada = viva.editar(sugerencia.id, "  Precio: S/ 350 al contado  ")
    assert editada.estado == "editada"
    assert [m.body for m in real_texto.enviados] == ["Precio: S/ 350 al contado"]
    with closing(abrir(settings.db_path)) as conexion:
        fila = conexion.execute("SELECT texto_original, texto_final FROM ops_correcciones").fetchone()
    assert (fila["texto_original"], fila["texto_final"]) == ("Precio: S/ 350", "Precio: S/ 350 al contado")
    registro = (tmp_path / "runs" / "correcciones.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(registro[-1])["final"] == "Precio: S/ 350 al contado"
    store.close()


def test_editar_sin_cambios_cuenta_como_enviada_sin_correccion(tmp_path):
    settings, store, rem, real_texto, real_archivo, uploader = _preparar(tmp_path, textos=("Hola",), archivos=())
    _capturar(rem, store)
    sugerencia = rem.cola.listar_pendientes()[0]
    viva = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    assert viva.editar(sugerencia.id, "Hola").estado == "enviada"
    with closing(abrir(settings.db_path)) as conexion:
        assert conexion.execute("SELECT COUNT(*) FROM ops_correcciones").fetchone()[0] == 0
    store.close()


def test_descartar_no_envia_nada(tmp_path):
    settings, store, rem, real_texto, real_archivo, _ = _preparar(tmp_path, textos=("No enviar",), archivos=("brochure-excel",))
    _capturar(rem, store)
    for sugerencia in rem.cola.listar_pendientes():
        assert rem.cola.descartar(sugerencia.id).estado == "descartada"
    assert real_texto.enviados == [] and real_archivo.enviados == []
    assert rem.cola.listar_pendientes() == []
    store.close()


def test_aprobar_con_apagado_activo_queda_pendiente_y_reanuda(tmp_path):
    settings, store, rem, real_texto, real_archivo, uploader = _preparar(tmp_path, textos=("Hola",), archivos=())
    _capturar(rem, store)
    sugerencia = rem.cola.listar_pendientes()[0]
    viva = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    runs = tmp_path / "runs"
    (runs / APAGADO_ARCHIVO).write_text("", encoding="utf-8")
    with pytest.raises(ApagadoActivo):
        viva.aprobar(sugerencia.id)
    assert viva.ver(sugerencia.id).estado == "pendiente" and real_texto.enviados == []
    (runs / APAGADO_ARCHIVO).unlink()
    assert viva.aprobar(sugerencia.id).estado == "enviada"
    assert len(real_texto.enviados) == 1
    store.close()


def test_fallo_del_envio_real_deja_la_sugerencia_pendiente(tmp_path):
    settings, store, rem, real_texto, real_archivo, uploader = _preparar(tmp_path, textos=("Hola",), archivos=(), fallos=("fatal",))
    _capturar(rem, store)
    sugerencia = rem.cola.listar_pendientes()[0]
    viva = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    with pytest.raises(SendError):
        viva.aprobar(sugerencia.id)
    atendida = viva.ver(sugerencia.id)
    assert atendida.estado == "pendiente" and "SendError" in (atendida.ultimo_error or "")
    assert viva.aprobar(sugerencia.id).estado == "enviada"  # el segundo intento sale
    store.close()


def test_archivo_se_sube_y_se_envia_al_aprobar(tmp_path):
    settings, store, rem, real_texto, real_archivo, uploader = _preparar(tmp_path, textos=(), archivos=("brochure-excel",))
    _capturar(rem, store)
    sugerencia = rem.cola.listar_pendientes()[0]
    viva = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    viva.aprobar(sugerencia.id)
    assert uploader.llamadas == ["brochure-excel"]
    enviado, media = real_archivo.enviados[0]
    assert media == "media-brochure-excel" and isinstance(enviado, OutboundFile)
    with pytest.raises(ValueError):
        viva.editar(sugerencia.id, "otro")  # un archivo no se corrige
    store.close()


def test_sin_remitentes_reales_no_se_puede_aprobar(tmp_path):
    settings, store, rem, *_ = _preparar(tmp_path)
    _capturar(rem, store)
    sin_remitentes = ColaSombra(ajustes(tmp_path, mode="live"))  # en live, sin remitentes: RemitenteNoConfigurado
    with pytest.raises(RemitenteNoConfigurado):
        sin_remitentes.aprobar(sin_remitentes.listar_pendientes()[0].id)
    store.close()


def test_metricas_de_control(tmp_path):
    settings, store, rem, real_texto, real_archivo, uploader = _preparar(tmp_path, textos=("a", "b", "c", "d"), archivos=())
    _capturar(rem, store)
    cola = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    sugerencias = rem.cola.listar_pendientes()
    cola.aprobar(sugerencias[0].id)
    cola.aprobar(sugerencias[1].id)
    cola.aprobar(sugerencias[2].id)
    cola.editar(sugerencias[3].id, "d corregida")
    with closing(abrir(settings.db_path)) as conexion:
        metricas = metricas_sombra(conexion)
        con_muestra_chica = metricas_sombra(conexion, meta=0.7, muestra=1)
    assert (metricas.enviadas, metricas.editadas, metricas.descartadas, metricas.pendientes) == (3, 1, 0, 0)
    assert metricas.porcentaje_sin_cambios == pytest.approx(0.75)
    assert metricas.conversaciones == 1
    assert metricas.cumple_control is False  # faltan 199 conversaciones
    assert con_muestra_chica.cumple_control is True
    store.close()


def test_control_no_se_cumple_sin_decisiones(tmp_path):
    settings, store, rem, *_ = _preparar(tmp_path)
    with closing(abrir(settings.db_path)) as conexion:
        vacia = metricas_sombra(conexion)
    assert vacia.porcentaje_sin_cambios is None and vacia.cumple_control is False
    store.close()


def test_flujo_completo_con_el_pipeline_en_sombra(tmp_path):
    """Mensaje real -> pipeline -> captura -> asesor aprueba y corrige. Nada sale antes de la aprobación."""
    settings = ajustes(tmp_path, mode="shadow", debounce_seconds=0.05, max_hold_seconds=0.2)
    store = Store(settings.db_path)
    real_texto, real_archivo, uploader = ScriptedText(), ScriptedFile(), FakeUploader()
    rem = wrap_senders(real_texto, real_archivo, store, settings, uploader, guardia=Guardia(tmp_path / "runs", poll_seconds=0.01))

    async def escenario():
        # Reloj fijo dentro de horario: las reglas no responden fuera de horario sin piloto.
        pipeline = Pipeline(
            store, make_catalog(), settings, lambda: LUNES_10_LIMA,
            rem.text_sender, rem.file_sender, rem.uploader,
        )
        await pipeline.start()
        await pipeline.receive(msg("p1", "info del curso de excel basico", chat=CHAT_A))
        limite = time.monotonic() + 3
        while store.unprocessed_inbound() or store.pending_count() < 2:
            if time.monotonic() > limite:
                raise AssertionError("el pipeline no dejó las salidas pendientes")
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)  # los consumidores del outbox tendrían la oportunidad de enviar
        antes = (len(real_texto.enviados), len(real_archivo.enviados))
        rem.capturador().capturar()
        await pipeline.stop()
        return antes

    antes = asyncio.run(escenario())
    assert antes == (0, 0)
    assert real_texto.enviados == [] and real_archivo.enviados == []
    pendientes = rem.cola.listar_pendientes()
    assert {s.tipo for s in pendientes} == {"texto", "archivo"}
    texto = next(s for s in pendientes if s.tipo == "texto")
    archivo = next(s for s in pendientes if s.tipo == "archivo")
    viva = _cola_viva(tmp_path, real_texto, real_archivo, uploader)
    viva.editar(texto.id, texto.contenido + " (corregido)")
    viva.aprobar(archivo.id)
    assert real_texto.enviados[0].body.endswith("(corregido)")
    assert real_archivo.enviados[0][0].asset_key == "brochure-excel"
    store.close()


def test_cli_lista_descarta_y_muestra_metricas(tmp_path, capsys):
    settings, store, rem, *_ = _preparar(tmp_path, textos=("uno", "dos"), archivos=())
    _capturar(rem, store)
    db = settings.db_path
    assert main(["--db", db, "listar"]) == 0
    assert "Pendientes: 2" in capsys.readouterr().out
    primera = rem.cola.listar_pendientes()[0].id
    assert main(["--db", db, "descartar", str(primera)]) == 0
    assert main(["--db", db, "aprobar", str(primera)]) == 1  # ya no está pendiente
    assert main(["--db", db, "aprobar", "999"]) == 1
    capsys.readouterr()
    assert main(["--db", db, "aprobar", "2"]) == 1  # en shadow no se envía: el modo lo impide (H-04)
    assert "CHATBOT_MODE=live" in capsys.readouterr().err
    assert main(["--db", db, "metricas"]) == 0
    salida = capsys.readouterr().out
    assert "Control" in salida and "NO CUMPLE" in salida
    store.close()

"""Alertas (fase 5): envío fallido, cola atascada, apagado y silencio en horario; cada incidente se avisa una vez."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from chatbot.ops import alertas
from chatbot.ops.alertas import main, revisar
from chatbot.ops.guards import APAGADO_ARCHIVO
from chatbot.store import Store

from ops.ayudas import LUNES_10_LIMA, ajustes, lote, recibir

A = "51999000001"
DIA = LUNES_10_LIMA  # lunes 10:00 en Lima
SIN_ENTORNO: dict[str, str] = {}


def _base(tmp_path, *, con_respuesta: bool = True):
    """Un mensaje de A a las 10:00, ya procesado. Con respuesta, queda además un envío pendiente creado a esa hora.

    Desde H-07 un mensaje sin procesar más de 10 minutos es una alerta (mensaje_pendiente), así que el caso sin
    respuesta también se procesa, sin salidas, en vez de dejar el mensaje pendiente.
    """
    settings = ajustes(tmp_path, mode="live")
    store = Store(settings.db_path)
    mensaje = recibir(store, "a1", A, "hola", at=DIA)
    lote(store, A, [mensaje], ahora=DIA, outcome="respuesta", textos=("Hola",) if con_respuesta else ())
    return settings, store


def _tipos(encontradas):
    return sorted(alerta.tipo for alerta in encontradas)


def test_envio_fallido_se_avisa_una_sola_vez(tmp_path):
    settings, store = _base(tmp_path)
    fila = store.outbox_rows()[0]
    store.mark_failed(fila["id"], "número inválido (simulado)")
    store.close()
    primera = revisar(settings.db_path, settings, ahora=DIA + timedelta(hours=1), environ=SIN_ENTORNO)
    assert _tipos(primera) == ["envio_fallido"]
    assert "***0001" in primera[0].mensaje  # el chat se muestra enmascarado
    assert revisar(settings.db_path, settings, ahora=DIA + timedelta(hours=2), environ=SIN_ENTORNO) == []
    registro = (tmp_path / "runs" / "alertas.log").read_text(encoding="utf-8").splitlines()
    assert len(registro) == 1 and "[envio_fallido]" in registro[0]


def test_cola_atascada_y_apagado_no_se_confunden(tmp_path):
    settings, store = _base(tmp_path)
    store.close()
    ahora = DIA + timedelta(minutes=30)
    assert _tipos(revisar(settings.db_path, settings, ahora=ahora, environ=SIN_ENTORNO)) == ["cola_atascada"]

    (tmp_path / "runs" / APAGADO_ARCHIVO).write_text("", encoding="utf-8")
    apagado = revisar(settings.db_path, settings, ahora=ahora + timedelta(minutes=5), environ=SIN_ENTORNO)
    assert _tipos(apagado) == ["apagado"]  # con el apagado activo, la cola detenida es lo esperado


def test_silencio_solo_dentro_del_horario(tmp_path):
    settings, store = _base(tmp_path, con_respuesta=False)
    store.close()
    assert revisar(settings.db_path, settings, ahora=DIA + timedelta(hours=2), environ=SIN_ENTORNO) == []
    assert _tipos(revisar(settings.db_path, settings, ahora=DIA + timedelta(hours=4), environ=SIN_ENTORNO)) == ["silencio"]
    domingo_tarde = DIA - timedelta(days=1) + timedelta(hours=5)  # domingo 15:00 en Lima: fuera de horario
    assert revisar(settings.db_path, settings, ahora=domingo_tarde, environ=SIN_ENTORNO) == []


def test_sin_alertas_con_todo_en_orden(tmp_path):
    settings, store = _base(tmp_path, con_respuesta=False)
    store.close()
    ahora = datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc)  # 11:00 en Lima, con mensajes recientes
    assert revisar(settings.db_path, settings, ahora=ahora, environ=SIN_ENTORNO) == []
    assert not (tmp_path / "runs" / "alertas.log").exists()


def test_cli_sale_con_1_si_hay_alertas_nuevas(tmp_path, capsys, monkeypatch):
    settings, store = _base(tmp_path)
    store.close()
    for nombre in [n for n in os.environ if n.startswith("CHATBOT_")]:  # main() lee CHATBOT_* del entorno de la máquina
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setattr(alertas, "ahora_utc", lambda: DIA)  # reloj fijo: la prueba no depende de la hora real
    (tmp_path / "runs" / APAGADO_ARCHIVO).write_text("", encoding="utf-8")
    assert main(["--db", settings.db_path]) == 1
    assert "[apagado]" in capsys.readouterr().out
    assert main(["--db", settings.db_path]) == 0  # el mismo incidente no se vuelve a avisar
    assert main(["--db", str(tmp_path / "no_existe.db")]) == 1

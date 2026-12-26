"""Simulador: todas las invariantes pasan para las semillas 1, 7 y 42; el comando sale con 0 o 1."""

from __future__ import annotations

import pytest

from chatbot.simulator import main, run_simulation


@pytest.mark.parametrize("seed", [1, 7, 42])
def test_simulator_invariants_pass(seed):
    report = run_simulation(chats=50, seed=seed)
    fallos = [f"{nombre}: {detalle}" for nombre, ok, detalle in report.checks if not ok]
    assert report.ok, "invariantes fallidas: " + " | ".join(fallos)
    assert report.unicos > 0 and report.duplicados_rechazados == report.entregas - report.unicos
    assert report.reinicio_forzado is True


def test_cli_exit_code_follows_result():
    assert main(["--chats", "5", "--seed", "7"]) == 0


def _fallos(report):
    return [nombre[:3] for nombre, ok, _ in report.checks if not ok]


def test_simulator_detects_broken_deduplication(monkeypatch):
    from chatbot.store import Store

    original = Store.record_inbound

    def dedup_roto(self, msg, **kwargs):  # kwargs: caso y now (firma nueva de record_inbound, H-01/H-02)
        original(self, msg, **kwargs)  # la base guarda una sola fila, pero el pipeline ignora el duplicado
        return True

    monkeypatch.setattr(Store, "record_inbound", dedup_roto)
    report = run_simulation(chats=50, seed=7)
    assert not report.ok
    assert "(1)" in _fallos(report)


def test_simulator_detects_pending_items_lost_on_restart(monkeypatch):
    from chatbot.store import Store

    original_init = Store.__init__
    veces = {"n": 0}

    def init_que_pierde(self, path=":memory:"):
        original_init(self, path)
        veces["n"] += 1
        if veces["n"] >= 2:  # solo en el reinicio: se borran los pendientes
            with self._lock:
                self._conn.execute("DELETE FROM outbox WHERE status = 'pending'")

    monkeypatch.setattr(Store, "__init__", init_que_pierde)
    report = run_simulation(chats=50, seed=7)
    assert not report.ok
    assert "(7)" in _fallos(report)

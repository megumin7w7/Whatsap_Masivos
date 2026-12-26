"""Modelo de intenciones armado por build_bot: calibración solo con entrenamiento y metadatos guardados."""

from __future__ import annotations

from chatbot import bot as bot_mod
from chatbot.bot import build_bot
from chatbot.nlu.evaluate import ENTRENAMIENTO, hash_archivo
from chatbot.nlu.intent import leer_intenciones
from fakes import make_settings


def test_la_calibracion_recibe_solo_los_datos_de_entrenamiento(tmp_path, monkeypatch, catalogo_json):
    llamadas = []
    original = bot_mod.calibrar_umbral

    def espiar(textos, etiquetas, *args, **kwargs):
        llamadas.append((list(textos), list(etiquetas)))
        return original(textos, etiquetas, *args, **kwargs)

    monkeypatch.setattr(bot_mod, "calibrar_umbral", espiar)
    cfg = make_settings(db_path=":memory:", models_dir=str(tmp_path), catalog_path=str(catalogo_json))
    primero = build_bot(cfg, simulado=True)
    try:
        textos_tr, etiquetas_tr = leer_intenciones(ENTRENAMIENTO)
        assert len(llamadas) == 1
        assert llamadas[0] == (textos_tr, etiquetas_tr), "el umbral sale solo del entrenamiento"

        meta = primero.modelo.metadatos
        assert primero.modelo.threshold == meta["umbral"]
        assert primero.modelo.margen == meta["margen"]
        assert meta["hash_entrenamiento"] == hash_archivo(ENTRENAMIENTO)
        assert meta["origen_datos"] == "sintetico"
        assert meta["n_entrenamiento"] == len(textos_tr)
    finally:
        primero.close()

    segundo = build_bot(cfg, simulado=True)  # ahora carga el modelo guardado: no vuelve a calibrar
    try:
        assert len(llamadas) == 1, "con el modelo guardado no se calibra de nuevo"
        assert segundo.modelo.threshold == primero.modelo.threshold
        assert segundo.modelo.margen == primero.modelo.margen
    finally:
        segundo.close()

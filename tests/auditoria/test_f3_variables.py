"""F3 · D6: las variables CHATBOT_* documentadas hacen lo que dicen. Un valor que no se puede leer nombra la variable
(docs/MANUAL.md: «El mensaje indica la variable») y las rutas relativas cuelgan de la raíz del proyecto.
"""

from __future__ import annotations

import pytest

from chatbot.config import load_settings


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("CHATBOT_TEXT_RETRY_MAX", "tres"),
        ("CHATBOT_DEBOUNCE_SECONDS", "rapido"),
        ("CHATBOT_DEBOUNCE_SECONDS", "nan"),
        ("CHATBOT_FILE_WORKERS", "2.5"),
        ("CHATBOT_BUSINESS_OPEN", "9am"),
        ("CHATBOT_BUSINESS_DAYS", "0,x"),
        ("CHATBOT_SESSION_GAP_MINUTES", "media hora"),
    ],
)
def test_valor_que_no_se_lee_nombra_la_variable(variable, valor):
    with pytest.raises(ValueError, match=variable):
        load_settings({variable: valor})


def test_booleano_invalido_nombra_la_variable():
    with pytest.raises(ValueError, match="CHATBOT_KILL_SWITCH"):
        load_settings({"CHATBOT_KILL_SWITCH": "quizas"})


@pytest.mark.parametrize(
    ("variable", "valor", "campo"),
    [
        ("CHATBOT_CATALOG_PATH", "config/otro.json", "catalog_path"),
        ("CHATBOT_FRASES_PATH", "config/frases-nuevas.json", "frases_path"),
        ("CHATBOT_FAQ_PATH", "data/faq-nueva.json", "faq_path"),
        ("CHATBOT_ENTRENAMIENTO_PATH", "data/entrenamiento/nuevo.csv", "entrenamiento_path"),
        ("CHATBOT_MODELS_DIR", "modelos-nuevos", "models_dir"),
    ],
)
def test_rutas_relativas_de_la_configuracion_cuelgan_de_la_raiz(tmp_path, monkeypatch, variable, valor, campo):
    monkeypatch.setenv("CHATBOT_RAIZ", str(tmp_path))
    assert getattr(load_settings({variable: valor}), campo) == str(tmp_path.resolve() / valor)


def test_ruta_absoluta_de_la_configuracion_se_respeta(tmp_path):
    absoluta = tmp_path / "en-otro-lado" / "chatbot.db"
    assert load_settings({"CHATBOT_DB_PATH": str(absoluta)}).db_path == str(absoluta)


def test_ruta_vacia_falla_con_el_nombre_del_campo():
    with pytest.raises(ValueError, match="db_path no puede estar vacío"):
        load_settings({"CHATBOT_DB_PATH": "   "})


def test_centro_y_modelo_local_se_leen_de_la_configuracion():
    settings = load_settings({"CHATBOT_CENTER_NAME": "Academia Nova", "CHATBOT_LLM_URL": "http://127.0.0.1:8080"})
    assert settings.center_name == "Academia Nova"
    assert settings.llm_url == "http://127.0.0.1:8080"

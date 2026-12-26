"""Configuración de Meta: variables CHATBOT_META_*, modo real o simulado y validaciones."""

import logging
from pathlib import Path

import pytest

from chatbot.meta.config import MetaConfig, load_meta_config, validate_meta_config

COMPLETO = {
    "CHATBOT_META_APP_SECRET": "secreto-de-prueba",
    "CHATBOT_META_VERIFY_TOKEN": "verificar-de-prueba",
    "CHATBOT_META_ACCESS_TOKEN": "acceso-de-prueba",
    "CHATBOT_META_PHONE_NUMBER_ID": "111111111111111",
}
RAIZ_REPO = Path(__file__).resolve().parents[2]  # tests/meta/test_config.py -> raíz del repositorio


def test_sin_variables_es_simulado_con_valores_por_defecto(caplog, monkeypatch):
    monkeypatch.delenv("CHATBOT_RAIZ", raising=False)  # sin raíz explícita, el valor por defecto es el del repositorio
    with caplog.at_level(logging.WARNING, logger="chatbot.meta.config"):
        config = load_meta_config({})
    assert config.modo == "simulado"
    assert config.graph_version == "v26.0"
    assert config.base_url == "https://graph.facebook.com"
    assert config.materiales_dir == str(RAIZ_REPO / "materiales")
    assert "SIMULADO" in caplog.text
    assert "CHATBOT_META_ACCESS_TOKEN" in caplog.text


def test_materiales_por_defecto_sale_de_la_raiz_y_no_de_la_carpeta_de_trabajo(tmp_path, monkeypatch):
    otra = tmp_path / "otra"
    otra.mkdir()
    monkeypatch.setenv("CHATBOT_RAIZ", str(RAIZ_REPO))
    monkeypatch.chdir(otra)
    assert load_meta_config({}).materiales_dir == str(RAIZ_REPO / "materiales")
    assert MetaConfig().materiales_dir == str(RAIZ_REPO / "materiales")


def test_las_cuatro_credenciales_dan_modo_real_sin_aviso(caplog):
    with caplog.at_level(logging.WARNING, logger="chatbot.meta.config"):
        config = load_meta_config(COMPLETO)
    assert config.modo == "real"
    assert config.faltantes() == ()
    assert "SIMULADO" not in caplog.text


@pytest.mark.parametrize("nombre", sorted(COMPLETO))
def test_falta_una_credencial_es_simulado(nombre):
    entorno = {k: v for k, v in COMPLETO.items() if k != nombre}
    config = load_meta_config(entorno)
    assert config.modo == "simulado"
    assert config.faltantes() == (nombre,)


def test_valor_en_blanco_cuenta_como_falta():
    config = load_meta_config(dict(COMPLETO, CHATBOT_META_ACCESS_TOKEN="   "))
    assert config.modo == "simulado"
    assert config.faltantes() == ("CHATBOT_META_ACCESS_TOKEN",)


def test_repr_no_muestra_secretos():
    config = load_meta_config(COMPLETO)
    texto = repr(config)
    for secreto in ("secreto-de-prueba", "verificar-de-prueba", "acceso-de-prueba"):
        assert secreto not in texto


def test_variables_opcionales_cambian_version_y_materiales():
    config = load_meta_config(
        dict(COMPLETO, CHATBOT_META_GRAPH_VERSION="v24.0", CHATBOT_META_MATERIALES_DIR="/srv/materiales")
    )
    assert config.graph_version == "v24.0"
    assert config.materiales_dir == "/srv/materiales"


def test_raiz_de_graph_arma_la_url_sin_barra_doble():
    config = MetaConfig(base_url="https://graph.facebook.com/")
    assert config.raiz_graph == "https://graph.facebook.com/v26.0"


@pytest.mark.parametrize("version", ["23", "v23", "23.0", "v23.0.1", "latest"])
def test_version_invalida_falla(version):
    with pytest.raises(ValueError, match="GRAPH_VERSION"):
        load_meta_config(dict(COMPLETO, CHATBOT_META_GRAPH_VERSION=version))


@pytest.mark.parametrize(
    "url",
    [
        "http://graph.ejemplo.com",
        "http://localhost.ejemplo.com",
        "ftp://graph.facebook.com",
        "graph.facebook.com",
    ],
)
def test_url_insegura_falla(url):
    with pytest.raises(ValueError, match="BASE_URL"):
        load_meta_config(dict(COMPLETO, CHATBOT_META_BASE_URL=url))


@pytest.mark.parametrize("url", ["https://graph.facebook.com", "http://127.0.0.1:8080", "http://localhost:9000"])
def test_url_permitida(url):
    config = load_meta_config(dict(COMPLETO, CHATBOT_META_BASE_URL=url))
    assert config.base_url == url


def test_phone_number_id_con_letras_falla():
    with pytest.raises(ValueError, match="PHONE_NUMBER_ID"):
        validate_meta_config(MetaConfig(phone_number_id="abc123"))


def test_materiales_vacio_falla():
    with pytest.raises(ValueError, match="MATERIALES_DIR"):
        validate_meta_config(MetaConfig(materiales_dir=""))

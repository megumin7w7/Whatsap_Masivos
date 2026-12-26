"""F3 · D1: CHATBOT_TIMEZONE no cambia el horario. Solo se acepta America/Lima; otro valor falla al configurar."""

from __future__ import annotations

import pytest

from chatbot.config import Settings, load_settings, validate


def test_sin_variable_o_con_america_lima_la_configuracion_funciona():
    assert load_settings({}).timezone == "America/Lima"
    assert load_settings({"CHATBOT_TIMEZONE": "America/Lima"}).timezone == "America/Lima"
    assert load_settings({"CHATBOT_TIMEZONE": "  America/Lima  "}).timezone == "America/Lima"


@pytest.mark.parametrize("valor", ["UTC", "America/Bogota", "Mars/Olympus", "", "america/lima"])
def test_otro_valor_falla_con_un_mensaje_que_nombra_la_variable(valor):
    with pytest.raises(ValueError, match="CHATBOT_TIMEZONE no se puede cambiar") as error:
        load_settings({"CHATBOT_TIMEZONE": valor})
    assert "America/Lima" in str(error.value)


def test_validate_tambien_rechaza_otra_zona_aunque_no_venga_del_entorno():
    with pytest.raises(ValueError, match="CHATBOT_TIMEZONE"):
        validate(Settings(timezone="Europe/Madrid"))

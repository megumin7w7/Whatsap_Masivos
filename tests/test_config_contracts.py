"""Configuración por variables CHATBOT_* y contratos compartidos (valores por defecto y forma)."""

from __future__ import annotations

from datetime import time

import pytest

from chatbot.config import Settings, load_settings
from chatbot.contracts import (
    ChatState,
    Decision,
    FallbackAnswer,
    Handoff,
    InboundMessage,
    MessageKind,
    OutboundFile,
    OutboundText,
    Promotion,
    Referral,
    SendError,
)


def test_defaults_match_the_brief():
    s = Settings()
    assert s.timezone == "America/Lima"
    assert s.center_name == "el centro"
    assert s.debounce_seconds == 3.0 and s.max_hold_seconds == 10.0
    assert s.text_retry_max == 5 and s.file_workers == 2
    assert s.business_days == (0, 1, 2, 3, 4, 5)
    assert s.business_open == time(9, 0) and s.business_close == time(19, 0)
    assert s.mode == "shadow" and s.kill_switch is False


def test_environment_overrides_with_types():
    s = load_settings({
        "CHATBOT_DEBOUNCE_SECONDS": "2.5",
        "CHATBOT_MODE": "live",
        "CHATBOT_BUSINESS_DAYS": "0,1,2,3,4",
        "CHATBOT_BUSINESS_OPEN": "08:30",
        "CHATBOT_KILL_SWITCH": "true",
        "CHATBOT_TEXT_RETRY_MAX": "3",
    })
    assert s.debounce_seconds == 2.5
    assert s.mode == "live"
    assert s.business_days == (0, 1, 2, 3, 4)
    assert s.business_open == time(8, 30)
    assert s.kill_switch is True
    assert s.text_retry_max == 3


def test_explicit_overrides_win_over_environment():
    s = load_settings({"CHATBOT_MODE": "live"}, mode="off")
    assert s.mode == "off"


@pytest.mark.parametrize(
    "entorno",
    [
        {"CHATBOT_MODE": "produccion"},
        {"CHATBOT_KILL_SWITCH": "quizas"},
        {"CHATBOT_DEBOUNCE_SECONDS": "5", "CHATBOT_MAX_HOLD_SECONDS": "1"},
        {"CHATBOT_TIMEZONE": "Mars/Olympus"},
        {"CHATBOT_BUSINESS_DAYS": "9"},
        {"CHATBOT_BUSINESS_OPEN": "20:00"},
    ],
)
def test_invalid_configuration_fails_loudly(entorno):
    with pytest.raises(ValueError):
        load_settings(entorno)


def test_inbound_and_chat_state_contracts_have_defaults_and_equality():
    from datetime import datetime, timezone

    m = InboundMessage("wamid.1", "51999000001", MessageKind.TEXT, "hola", datetime(2026, 12, 21, 15, tzinfo=timezone.utc))
    assert m.referral is None and m.media_id is None
    assert ChatState(chat_id="51999000001").awaiting_course is False
    assert Referral(headline="x").ctwa_clid is None
    assert Promotion(text="x", expires_on=None).expires_on is None


def test_action_and_decision_shapes():
    texto = OutboundText("51999000001", "hola", "wamid.1")
    archivo = OutboundFile("51999000001", "brochure-excel", "b", "wamid.1")
    caso = Handoff("51999000001", "pidio_asesor", "resumen")
    decision = Decision((texto, archivo, caso), ChatState(chat_id="51999000001"))
    assert decision.actions == (texto, archivo, caso)
    assert FallbackAnswer(body="x", intent="i", confidence=0.5, source="intent").source == "intent"


def test_send_error_carries_retryable_flag():
    assert SendError("red", retryable=True).retryable is True
    assert SendError("número", retryable=False).retryable is False

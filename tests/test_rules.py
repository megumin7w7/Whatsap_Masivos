"""Reglas puras: saludo por hora de Lima, traspasos, horario, no entendidos, pausas, adjuntos y cursos."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from chatbot import rules
from chatbot.contracts import ChatState, Decision, Handoff, MessageKind, OutboundFile, OutboundText

from fakes import EN_HORARIO_UTC, FallbackStub, make_catalog, make_settings, msg

LIMA = ZoneInfo("America/Lima")
CHAT = "51999000001"
CATALOGO = make_catalog()
SETTINGS = make_settings()


def lima(anio, mes, dia, hora, minuto=0) -> datetime:
    return datetime(anio, mes, dia, hora, minuto, tzinfo=LIMA).astimezone(timezone.utc)


def correr(textos, *, estado=None, at=EN_HORARIO_UTC, fallback=None, anuncio=None, kinds=None, settings=SETTINGS):
    if estado is None:
        estado = ChatState(chat_id=CHAT, last_inbound_at=at - timedelta(minutes=1))  # sesión en curso: sin saludo
    kinds = kinds or [MessageKind.TEXT] * len(textos)
    batch = [
        msg(f"w{i}-{at.timestamp()}", t, chat=CHAT, kind=kinds[i], at=at, headline=anuncio if i == 0 else None)
        for i, t in enumerate(textos)
    ]
    return rules.decide(batch, estado, CATALOGO, at, settings, fallback)


def textos_de(decision: Decision) -> list[str]:
    return [a.body for a in decision.actions if isinstance(a, OutboundText)]


def archivos_de(decision: Decision) -> list[OutboundFile]:
    return [a for a in decision.actions if isinstance(a, OutboundFile)]


def casos_de(decision: Decision) -> list[Handoff]:
    return [a for a in decision.actions if isinstance(a, Handoff)]


@pytest.mark.parametrize(
    "hora, minuto, esperado",
    [
        (4, 59, "Buenas noches"),
        (5, 0, "Buenos días"),
        (11, 59, "Buenos días"),
        (12, 0, "Buenas tardes"),
        (18, 59, "Buenas tardes"),
        (19, 0, "Buenas noches"),
    ],
)
def test_greeting_depends_on_lima_hour_boundaries(hora, minuto, esperado):
    ahora = lima(2026, 12, 21, hora, minuto)  # lunes; el horario del saludo no depende del día
    assert rules.saludo(ahora) == esperado
    decision = correr(["hola"], estado=ChatState(chat_id=CHAT), at=ahora)
    assert textos_de(decision)[0].startswith(f"{esperado}, bienvenido al centro. Soy el asistente virtual del centro.")


def test_greeting_only_for_new_session():
    ahora = EN_HORARIO_UTC
    reciente = correr(["gracias"], estado=ChatState(chat_id=CHAT, last_inbound_at=ahora - timedelta(minutes=10)), at=ahora)
    assert "bienvenido" not in textos_de(reciente)[0]
    lejana = correr(["gracias"], estado=ChatState(chat_id=CHAT, last_inbound_at=ahora - timedelta(hours=4)), at=ahora)
    assert "bienvenido" in textos_de(lejana)[0]


@pytest.mark.parametrize(
    "texto, motivo",
    [
        ("quiero hablar con un asesor", "pidio_asesor"),
        ("me comunican con una persona", "pidio_asesor"),
        ("necesito un humano", "pidio_asesor"),
        ("tengo un reclamo", "reclamo"),
        ("¡QUEJA!, esto no sirve", "queja"),
        ("quiero una devolución", "devolucion"),
        ("quiero una devolucion", "devolucion"),
    ],
)
def test_handoff_keywords_accent_insensitive(texto, motivo):
    decision = correr([texto])
    casos = casos_de(decision)
    assert [c.reason for c in casos] == [motivo]
    assert "asesor" in textos_de(decision)[0]
    assert decision.state.handoff_open is True


def test_personalizado_does_not_trigger_persona_handoff():
    decision = correr(["quiero un curso personalizado"])
    assert casos_de(decision) == []


def test_outside_hours_without_pilot_says_when_advisor_replies_and_gives_no_info():
    sabado_noche = lima(2026, 12, 26, 19, 30)
    decision = correr(["quiero un asesor"], at=sabado_noche)
    assert "el lunes a las 09:00" in textos_de(decision)[0]
    domingo = lima(2026, 12, 27, 10, 0)
    tarde = correr(["quiero un asesor"], at=domingo)
    assert "mañana a las 09:00" in textos_de(tarde)[0]
    info = correr(["info del curso de excel basico"], at=domingo)
    assert "mañana a las 09:00" in textos_de(info)[0]
    assert "Excel básico" not in textos_de(info)[0]
    assert "S/ 350" not in textos_de(info)[0]
    assert archivos_de(info) == []
    assert casos_de(info) == []
    assert info.state.handoff_open is False


def test_outside_hours_with_pilot_answers_info_for_the_pilot_course():
    piloto = make_settings(piloto_nocturno_activo=True, piloto_cursos=("excel-basico",))
    domingo = lima(2026, 12, 27, 10, 0)
    info = correr(["info del curso de excel basico"], at=domingo, settings=piloto)
    assert "Excel básico" in textos_de(info)[0]
    assert "• Precio: S/ 350" in textos_de(info)[0]
    assert [f.asset_key for f in archivos_de(info)] == ["brochure-excel"]
    assert "mañana a las 09:00" not in textos_de(info)[0]


def test_pilot_covers_only_its_listed_courses_outside_hours():
    piloto_gestion = make_settings(piloto_nocturno_activo=True, piloto_cursos=("gestion-proyectos",))
    domingo = lima(2026, 12, 27, 10, 0)
    info = correr(["info del curso de excel basico"], at=domingo, settings=piloto_gestion)
    assert "mañana a las 09:00" in textos_de(info)[0]
    assert archivos_de(info) == []


def test_pilot_switched_off_does_not_answer_even_for_a_listed_course():
    apagado = make_settings(piloto_nocturno_activo=False, piloto_cursos=("excel-basico",))
    domingo = lima(2026, 12, 27, 10, 0)
    info = correr(["info del curso de excel basico"], at=domingo, settings=apagado)
    assert "mañana a las 09:00" in textos_de(info)[0]
    assert archivos_de(info) == []


def test_pilot_without_a_named_course_gives_only_advisor_time_outside_hours():
    piloto = make_settings(piloto_nocturno_activo=True, piloto_cursos=("excel-basico",))
    domingo = lima(2026, 12, 27, 10, 0)
    info = correr(["info"], at=domingo, settings=piloto)
    assert "mañana a las 09:00" in textos_de(info)[0]
    assert "Excel básico" not in textos_de(info)[0]  # sin curso, fuera de horario, no hay lista
    assert archivos_de(info) == []


def test_en_horario_es_lunes_a_sabado_de_9_a_19_en_lima():
    assert rules.en_horario(lima(2026, 12, 21, 8, 59), SETTINGS) is False
    assert rules.en_horario(lima(2026, 12, 21, 9, 0), SETTINGS) is True
    assert rules.en_horario(lima(2026, 12, 26, 18, 59), SETTINGS) is True
    assert rules.en_horario(lima(2026, 12, 26, 19, 0), SETTINGS) is False
    assert rules.en_horario(lima(2026, 12, 27, 10, 0), SETTINGS) is False


def test_inside_hours_handoff_text_has_no_schedule():
    decision = correr(["quiero un asesor"])
    assert "te responderá en breve" in textos_de(decision)[0]


def test_two_unknown_messages_create_sin_respuesta_handoff():
    primera = correr(["jajaja"])
    assert "No logré entender" in textos_de(primera)[0]
    assert casos_de(primera) == []
    segunda = correr(["xd"], estado=primera.state)
    assert [c.reason for c in casos_de(segunda)] == ["sin_respuesta"]
    assert segunda.state.handoff_open is True


def test_two_unknown_messages_in_one_batch_create_handoff():
    decision = correr(["jajaja", "xd"])
    assert [c.reason for c in casos_de(decision)] == ["sin_respuesta"]


def test_recognized_message_resets_unknown_count():
    primera = correr(["jajaja"])
    segunda = correr(["gracias"], estado=primera.state)
    assert segunda.state.unknown_count == 0
    tercera = correr(["xd"], estado=segunda.state)
    assert casos_de(tercera) == []


def test_paused_chat_sends_no_text_and_records_time():
    estado = ChatState(chat_id=CHAT, bot_paused=True)
    decision = correr(["info del curso de excel basico", "precio"], estado=estado)
    assert decision.actions == ()
    assert decision.state.last_inbound_at == EN_HORARIO_UTC


def test_open_case_sends_no_text_only_records_handoff():
    estado = ChatState(chat_id=CHAT, handoff_open=True)
    decision = correr(["info del curso de excel basico"], estado=estado)
    assert textos_de(decision) == []
    assert [c.reason for c in casos_de(decision)] == ["mensaje_con_caso_abierto"]


def test_info_request_sends_text_and_brochure_but_video_only_when_asked():
    sin_video = correr(["info del curso de excel basico"])
    assert "Excel básico" in textos_de(sin_video)[0]
    assert "• Precio: S/ 350" in textos_de(sin_video)[0]
    assert [f.asset_key for f in archivos_de(sin_video)] == ["brochure-excel"]
    con_video = correr(["video del curso de excel basico"])
    assert [f.asset_key for f in archivos_de(con_video)] == ["brochure-excel", "video-excel"]


def test_info_text_includes_only_active_promotions():
    decision = correr(["info del curso de excel basico"])
    texto = textos_de(decision)[0]
    assert "Promoción: 10% de descuento" in texto
    assert "Promoción: Promo sin fecha" in texto
    assert "Promo vencida" not in texto


def test_course_without_video_asset_says_so():
    decision = correr(["video de gestion de proyectos"])
    assert "no tengo un video disponible" in " ".join(textos_de(decision))
    assert [f.asset_key for f in archivos_de(decision)] == ["brochure-gestion"]


def test_info_without_course_lists_only_approved_courses_and_remembers_question():
    decision = correr(["cuánto cuesta el curso de python"])
    texto = textos_de(decision)[0]
    assert "1. Excel básico" in texto and "2. Gestión de proyectos" in texto
    assert "Python" not in texto
    assert decision.state.awaiting_course is True
    assert archivos_de(decision) == []


def test_numbered_reply_picks_course_from_remembered_list():
    lista = correr(["precio"])
    elegido = correr(["2"], estado=lista.state)
    assert "Gestión de proyectos" in textos_de(elegido)[0]
    assert [f.asset_key for f in archivos_de(elegido)] == ["brochure-gestion"]
    assert elegido.state.awaiting_course is False
    assert elegido.state.course_id == "gestion-proyectos"


def test_out_of_range_number_is_not_a_course_choice():
    lista = correr(["precio"])
    decision = correr(["9"], estado=lista.state)
    assert archivos_de(decision) == []
    assert "No logré entender" in textos_de(decision)[0]


def test_ambiguous_text_does_not_choose_course():
    decision = correr(["info de excel basico y gestion de proyectos"])
    assert decision.state.course_id is None
    assert decision.state.awaiting_course is True


def test_referral_selects_course_first_and_sends_info():
    decision = correr(["hola"], anuncio="Excel básico")
    assert "Excel básico" in textos_de(decision)[0]
    assert [f.asset_key for f in archivos_de(decision)] == ["brochure-excel"]
    assert decision.state.course_id == "excel-basico"


def test_media_without_text_asks_for_text_then_hands_off_on_repeat():
    primera = correr([""], kinds=[MessageKind.AUDIO])
    assert "Recibí tu audio" in textos_de(primera)[0]
    assert casos_de(primera) == []
    segunda = correr([""], kinds=[MessageKind.IMAGE], estado=primera.state)
    assert [c.reason for c in casos_de(segunda)] == ["media_repetida"]


def test_media_with_caption_is_read_as_text():
    decision = correr(["info del curso de excel basico"], kinds=[MessageKind.IMAGE])
    assert "Excel básico" in textos_de(decision)[0]


def test_thanks_and_greeting_answers():
    assert "Con gusto" in textos_de(correr(["ok gracias"]))[0]
    assert "Puedo darte la información" in textos_de(correr(["hola"]))[0]


def test_fallback_answer_is_used_for_unknown_text_and_resets_count():
    fallback = FallbackStub("Atendemos de lunes a sábado.")
    estado = ChatState(chat_id=CHAT, unknown_count=1, last_inbound_at=EN_HORARIO_UTC - timedelta(minutes=1))
    decision = correr(["a que hora atienden"], estado=estado, fallback=fallback)
    assert textos_de(decision) == ["Atendemos de lunes a sábado."]
    assert decision.state.unknown_count == 0
    assert fallback.llamadas[0][1] is None  # sin curso: nunca se pasa un curso no aprobado


def test_fallback_none_falls_back_to_counting():
    decision = correr(["a que hora atienden"], fallback=FallbackStub(None))
    assert decision.state.unknown_count == 1


def test_fallback_never_receives_unapproved_course():
    fallback = FallbackStub("x")
    correr(["python"], fallback=fallback)  # python no aprobado: no se usa en ningún caso
    assert all(course is None for _, course in fallback.llamadas)


@pytest.mark.parametrize(
    "textos",
    [
        ["hola"], ["info"], ["precio de python"], ["quiero un asesor"], ["jajaja"], ["gracias"],
        ["brochure"], ["video"], ["2"], ["programacion python"], ["ya pague"], ["mañana"],
    ],
)
def test_every_batch_produces_an_action_unless_paused(textos):
    decision = correr(textos)
    assert decision.actions, f"lote sin acción: {textos}"


def test_batch_from_two_chats_is_rejected():
    a = msg("a1", "hola", chat=CHAT)
    b = msg("b1", "hola", chat="51999000002")
    with pytest.raises(ValueError, match="varios chats"):
        rules.decide([a, b], ChatState(chat_id=CHAT), CATALOGO, EN_HORARIO_UTC, SETTINGS)


def test_empty_batch_is_rejected():
    with pytest.raises(ValueError, match="no tiene mensajes"):
        rules.decide([], ChatState(chat_id=CHAT), CATALOGO, EN_HORARIO_UTC, SETTINGS)


def test_naive_datetimes_are_rejected():
    naive = datetime(2026, 12, 21, 10, 0)
    with pytest.raises(ValueError):
        rules.decide([msg("x1", "hola", at=naive)], ChatState(chat_id=CHAT), CATALOGO, EN_HORARIO_UTC, SETTINGS)

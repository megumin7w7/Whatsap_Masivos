"""Flujo completo del bot: saludo, anuncio con curso, info con brochure, asesor y pausa.

Reloj fijo en lunes 10:00 (hora de Lima), dentro del horario de atención, salvo donde se indique.
"""

from __future__ import annotations

from datetime import UTC, datetime

from integracion.ayudas import CHAT, correr, recibir


def _textos(envio, chat: str = CHAT) -> list[str]:
    return [t.body for t in envio.textos if t.chat_id == chat]


def _archivos(envio, chat: str = CHAT) -> list[str]:
    return [f.asset_key for f, _ in envio.archivos if f.chat_id == chat]


def test_flujo_completo_saludo_anuncio_info_asesor_y_silencio(armar):
    bot, envio = armar()

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "f1", "hola")
            await recibir(bot, "f2", "vi su anuncio, quiero info", titular="Excel básico")
            await recibir(bot, "f3", "quiero hablar con un asesor")
            despues_del_asesor = len(_textos(envio)) + len(_archivos(envio))
            await recibir(bot, "f4", "gracias")
            return despues_del_asesor
        finally:
            await bot.stop()

    despues_del_asesor = correr(escenario)
    textos = _textos(envio)

    assert "bienvenido" in textos[0], "el primer mensaje debe saludar"
    assert any("Excel básico" in t and "S/ 350" in t for t in textos), "el anuncio debe dar la ficha del curso"
    assert _archivos(envio) == ["brochure-excel"], "el brochure del curso sale como archivo"
    assert any("asesor" in t for t in textos[1:]), "pedir asesor debe avisar que lo atenderá una persona"

    casos = [c["reason"] for c in bot.store.handoff_rows()]
    assert casos == ["pidio_asesor"], "pedir asesor abre un caso y solo ese"
    assert bot.estado(CHAT).handoff_open is True

    assert len(_textos(envio)) + len(_archivos(envio)) == despues_del_asesor, "con el caso abierto el bot calla"


def test_el_anuncio_se_guarda_una_sola_vez_por_chat(armar):
    bot, _ = armar()

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "r1", "hola", titular="Excel básico")
            await recibir(bot, "r2", "quiero info de otro curso", titular="Gestión de proyectos")
        finally:
            await bot.stop()

    correr(escenario)
    filas = bot.store.referral_rows()
    assert len(filas) == 1
    assert filas[0]["chat_id"] == CHAT
    assert filas[0]["headline"] == "Excel básico", "el primer anuncio queda; el segundo no sobrescribe"


def test_asesor_toma_el_chat_el_bot_calla_y_reanudar_lo_devuelve(armar):
    bot, envio = armar()

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "p1", "hola")
            bot.pausar(CHAT)
            antes = len(_textos(envio))
            await recibir(bot, "p2", "¿me ayudan con Excel?")
            assert len(_textos(envio)) == antes, "con el chat pausado el bot no responde"
            assert bot.reanudar(CHAT) == 0, "no había casos abiertos que cerrar"
            await recibir(bot, "p3", "hola otra vez")
            assert len(_textos(envio)) > antes, "al reanudar, el bot vuelve a responder"
        finally:
            await bot.stop()

    correr(escenario)


def test_reanudar_cierra_el_caso_abierto_y_el_bot_responde_de_nuevo(armar):
    bot, envio = armar()

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "c1", "quiero hablar con un asesor")
            assert bot.estado(CHAT).handoff_open is True
            cerrados = bot.reanudar(CHAT)
            assert cerrados == 1
            antes = len(_textos(envio))
            await recibir(bot, "c2", "hola")
            assert len(_textos(envio)) > antes
        finally:
            await bot.stop()

    correr(escenario)
    assert bot.store.open_handoffs() == []


def test_material_faltante_avisa_y_abre_caso(armar):
    # gestion-proyectos no tiene video en el catálogo de prueba
    bot, envio = armar()

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "m1", "tienes video del curso?", titular="Gestión de proyectos")
        finally:
            await bot.stop()

    correr(escenario)
    assert "material_faltante" in [c["reason"] for c in bot.store.handoff_rows()]
    assert any("video" in t.lower() for t in _textos(envio))
    assert not any(a.startswith("video") for a in _archivos(envio)), "no se envía un video que no existe"


def test_fuera_de_horario_sin_piloto_solo_avisa_cuando_responde_un_asesor(armar):
    # lunes 20:00 en Lima (martes 01:00 UTC): fuera de horario
    bot, envio = armar(reloj=datetime(2026, 12, 22, 1, 0, tzinfo=UTC))

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "o1", "quiero info", titular="Excel básico")
        finally:
            await bot.stop()

    correr(escenario)
    textos = _textos(envio)
    assert len(textos) == 1 and "fuera de horario" in textos[0] and "09:00" in textos[0]
    assert _archivos(envio) == [], "fuera de horario sin piloto no se envían archivos"
    assert bot.store.handoff_rows() == [], "avisar la hora no abre caso"


def test_piloto_nocturno_responde_solo_a_los_cursos_del_piloto(armar):
    bot, envio = armar(
        reloj=datetime(2026, 12, 22, 1, 0, tzinfo=UTC),
        piloto_nocturno_activo=True,
        piloto_cursos=("excel-basico",),
    )

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "pi1", "quiero info", chat="51999000011", titular="Excel básico")
            await recibir(bot, "pi2", "quiero info", chat="51999000012", titular="Gestión de proyectos")
        finally:
            await bot.stop()

    correr(escenario)
    info_excel = _textos(envio, "51999000011")
    info_gestion = _textos(envio, "51999000012")
    assert any("S/ 350" in t for t in info_excel), "el curso del piloto recibe la ficha de noche"
    assert _archivos(envio, "51999000011") == ["brochure-excel"]
    assert not any("S/ 500" in t for t in info_gestion), "un curso fuera del piloto no recibe ficha de noche"
    assert _archivos(envio, "51999000012") == []


def test_pedir_video_envia_el_archivo_del_curso(armar):
    bot, envio = armar()

    async def escenario():
        await bot.start()
        try:
            await recibir(bot, "v1", "tienes video del curso?", titular="Excel básico")
        finally:
            await bot.stop()

    correr(escenario)
    assert "video-excel" in _archivos(envio), "el video del curso sale como archivo, no como enlace"
    assert bot.store.handoff_rows() == [], "con material disponible no se abre caso"

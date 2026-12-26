"""Pruebas del motor de respuesta (orden de candidatos y descarte por validador)."""

from __future__ import annotations

from chatbot.contracts import CourseSheet, FallbackAnswer
from chatbot.nlu.engine import RESPUESTAS_FIJAS, NluFallback
from chatbot.nlu.evaluate import FAQ
from chatbot.nlu.faq import EntradaFaq, FaqIndex
from chatbot.nlu.validator import validate_reply


class IntencionFalsa:
    def __init__(self, intencion: str, confianza: float) -> None:
        self.intencion = intencion
        self.confianza = confianza

    def predict_raw(self, text: str) -> tuple[str, float]:
        return self.intencion, self.confianza


class LlmFalso:
    def __init__(self, respuesta: str | None) -> None:
        self.respuesta = respuesta
        self.llamadas: list[tuple[str, CourseSheet | None]] = []

    def answer(self, text: str, course: CourseSheet | None) -> str | None:
        self.llamadas.append((text, course))
        return self.respuesta


def _ficha(**overrides) -> CourseSheet:
    datos = dict(
        course_id="curso-excel",
        name="Curso de Excel",
        aliases=("excel",),
        facts={
            "precio": "S/ 250",
            "horario": "lunes a viernes de 7:00 pm a 9:00 pm",
            "modalidad": "presencial",
            "duracion": "3 meses",
            "certificado": "se entrega certificado",
            "requisitos": "ninguno",
        },
        promotions=(),
        approved=True,
    )
    datos.update(overrides)
    return CourseSheet(**datos)


FAQ_REAL = FaqIndex.from_file(FAQ)
FAQ_NO_COINCIDE = FaqIndex([EntradaFaq("¿Dónde queda el centro?", "La dirección está en la ficha.")])


def _motor(intencion: str, confianza: float, faq=FAQ_REAL, llm=None, validador=validate_reply) -> NluFallback:
    return NluFallback(IntencionFalsa(intencion, confianza), faq, llm=llm, validator=validador)


def test_precio_con_ficha_aprobada_usa_la_plantilla():
    respuesta = _motor("precio", 0.9).answer("cuanto cuesta", _ficha())
    assert respuesta == FallbackAnswer(
        body="El precio de Curso de Excel es S/ 250.",
        intent="precio",
        confidence=0.9,
        source="intent",
    )


def test_plantillas_de_cada_dato_del_curso():
    motor = _motor("horario", 0.9)
    assert motor.answer("a que hora", _ficha()).body == "El horario de Curso de Excel es lunes a viernes de 7:00 pm a 9:00 pm."
    assert _motor("duracion", 0.9).answer("cuanto dura", _ficha()).body == "La duración de Curso de Excel es 3 meses."
    assert _motor("requisitos", 0.9).answer("que piden", _ficha()).body == "Requisitos para Curso de Excel: ninguno."


def test_precio_sin_curso_no_responde_ni_usa_faq_ni_llm():
    llm = LlmFalso("Cuesta S/ 250.")
    assert _motor("precio", 0.9, llm=llm).answer("cuanto cuesta", None) is None
    assert llm.llamadas == []


def test_ficha_no_aprobada_se_trata_como_sin_curso():
    llm = LlmFalso("Cuesta S/ 250.")
    assert _motor("precio", 0.9, llm=llm).answer("cuanto cuesta", _ficha(approved=False)) is None
    assert llm.llamadas == []


def test_dato_por_definir_no_se_usa_como_respuesta():
    ficha = _ficha(facts={"precio": "por definir"})
    llm = LlmFalso("Te responde un asesor.")
    respuesta = _motor("precio", 0.9, faq=FAQ_NO_COINCIDE, llm=llm).answer("cuanto cuesta", ficha)
    assert respuesta is not None and respuesta.source == "llm"
    assert respuesta.body == "Te responde un asesor."


def test_saludo_y_despedida_tienen_respuesta_fija():
    saludo = _motor("saludo", 0.9).answer("hola buenas", None)
    assert saludo is not None and saludo.body == RESPUESTAS_FIJAS["saludo"]
    assert saludo.source == "intent"
    despedida = _motor("despedida", 0.9).answer("gracias chao", None)
    assert despedida is not None and despedida.body == RESPUESTAS_FIJAS["despedida"]


def test_asesor_reclamo_y_otro_no_se_responden_aunque_la_faq_coincida():
    for intencion in ("asesor", "reclamo", "otro"):
        llm = LlmFalso("Respuesta del modelo.")
        motor = _motor(intencion, 0.95, llm=llm)
        assert motor.answer("¿Puedo hablar con una persona?", _ficha()) is None, intencion
        assert llm.llamadas == [], intencion


def test_confianza_baja_pasa_a_la_faq():
    respuesta = _motor("precio", 0.2).answer("como me inscribo al curso", _ficha())
    assert respuesta is not None
    assert respuesta.source == "faq"
    assert respuesta.intent == "no_seguro"
    assert respuesta.body.startswith("Escríbenos el nombre del curso")
    assert 0.35 <= respuesta.confidence <= 1.0


def test_ubicacion_sin_curso_usa_la_faq_y_no_exige_ficha():
    respuesta = _motor("ubicacion", 0.9, faq=FAQ_NO_COINCIDE).answer("donde queda el local", None)
    assert respuesta is not None
    assert respuesta.source == "faq"
    assert respuesta.body == "La dirección está en la ficha."


def test_llm_no_se_llama_si_la_faq_ya_respondio():
    llm = LlmFalso("Respuesta del modelo.")
    respuesta = _motor("no_seguro", 0.1, llm=llm).answer("como me inscribo al curso", _ficha())
    assert respuesta is not None and respuesta.source == "faq"
    assert llm.llamadas == []


def test_llm_responde_cuando_faq_y_plantilla_no_alcanzan():
    llm = LlmFalso("Un asesor te confirma eso.")
    respuesta = _motor("no_seguro", 0.1, faq=FAQ_NO_COINCIDE, llm=llm).answer("pregunta muy rara", _ficha())
    assert respuesta == FallbackAnswer(
        body="Un asesor te confirma eso.",
        intent="no_seguro",
        confidence=0.1,
        source="llm",
    )
    assert llm.llamadas and llm.llamadas[0][0] == "pregunta muy rara"


def test_llm_que_inventa_un_precio_se_descarta():
    llm = LlmFalso("Cuesta S/ 999.")
    respuesta = _motor("no_seguro", 0.1, faq=FAQ_NO_COINCIDE, llm=llm).answer("cuanto sale", _ficha())
    assert respuesta is None


def test_llm_que_dice_no_se_devuelve_none():
    llm = LlmFalso(None)
    assert _motor("no_seguro", 0.1, faq=FAQ_NO_COINCIDE, llm=llm).answer("pregunta rara", _ficha()) is None


def test_sin_llm_ni_faq_ni_plantilla_devuelve_none():
    assert _motor("no_seguro", 0.1, faq=FAQ_NO_COINCIDE).answer("pregunta rara", _ficha()) is None


def test_validador_descarta_la_plantilla_y_pasa_al_siguiente_candidato():
    revisados: list[str] = []

    def validador(cuerpo: str, course):
        revisados.append(cuerpo)
        return ["descartado a propósito"] if cuerpo.startswith("El precio") else []

    llm = LlmFalso("Cuesta S/ 250.")
    respuesta = _motor("precio", 0.9, faq=FAQ_NO_COINCIDE, llm=llm, validador=validador).answer(
        "cuanto cuesta", _ficha()
    )
    assert revisados[0] == "El precio de Curso de Excel es S/ 250."
    assert respuesta is not None and respuesta.source == "llm"


def test_validador_recibe_la_ficha_aprobada_o_none():
    vistos: list[object] = []

    def validador(cuerpo: str, course):
        vistos.append(course)
        return []

    _motor("precio", 0.9, validador=validador).answer("cuanto cuesta", _ficha())
    _motor("saludo", 0.9, validador=validador).answer("hola", None)
    assert vistos[0] is not None and vistos[0].approved
    assert vistos[1] is None


def test_con_modelo_real_un_mensaje_fuera_de_tema_no_se_responde():
    from chatbot.nlu.evaluate import ENTRENAMIENTO
    from chatbot.nlu.intent import IntentModel, leer_intenciones

    textos, etiquetas = leer_intenciones(ENTRENAMIENTO)
    modelo = IntentModel().train(textos, etiquetas)
    motor = NluFallback(modelo, FAQ_REAL)
    assert motor.answer("cuentame un chiste de gatos", None) is None

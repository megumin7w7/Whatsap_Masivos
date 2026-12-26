"""Cursos desde el panel: mismas reglas que la consola, sin envíos y con acceso protegido."""

import json
import os
import re
import shutil
import time

import pytest
from admin.ayudas import (
    FECHA_FUTURA,
    FICHA_PRUEBA,
    archivo_origen,
    escribir_json,
    leer_json,
    mp4_minimo,
    pdf_sin_marca,
    preparar_curso_aprobado,
    preparar_curso_listo,
)
from fastapi.testclient import TestClient

from chatbot import admin
from chatbot.catalog import load_catalog
from chatbot.catalogo_escritura import poner_campo_ficha
from chatbot.materiales import MARCA_PRUEBA, SettingsMateriales, pdf_de_prueba
from chatbot.web import cursos as modulo
from chatbot.web.app import create_app
from chatbot.web.panel import PAGINA_PANEL

from .ayudas import CONFIG, LOCAL, TOKEN_PANEL

BEARER = {"Authorization": f"Bearer {TOKEN_PANEL}"}
CURSO = "curso-excel"
BASE = f"/panel/cursos/{CURSO}"


@pytest.fixture
def lugar(tmp_path):
    catalogo = tmp_path / "config" / "cursos.json"
    escribir_json(catalogo, {"_nota": "prueba", "cursos": []})
    carpeta = tmp_path / "materiales"
    carpeta.mkdir()
    return catalogo, carpeta


@pytest.fixture
def http(bot_grabador, lugar):
    app = create_app(bot_grabador, CONFIG, panel_token=TOKEN_PANEL, catalogo=lugar[0], materiales=lugar[1])
    return TestClient(app, client=LOCAL, headers=BEARER)


def curso_en_disco(lugar, i=0):
    return leer_json(lugar[0])["cursos"][i]


def subir(http, rol, nombre, contenido, base=BASE):
    return http.post(f"{base}/materiales/{rol}", params={"nombre": nombre}, content=contenido)


def aprobar(http, base=BASE):
    revision = http.get(f"{base}/revision").json()
    return http.post(f"{base}/aprobar", json={"huella": revision["huella"]})


# --- recorrido completo ------------------------------------------------------------------


def test_recorrido_completo_sin_enviar_nada(http, lugar, bot_grabador):
    alta = http.post("/panel/cursos", json={"id": CURSO, "nombre": "Excel Básico"})
    assert alta.status_code == 201
    assert alta.json()["curso"]["aprobado"] is False
    assert len(alta.json()["curso"]["por_definir"]) == 7
    assert aprobar(http).status_code == 422, "incompleto no se aprueba"
    for campo, valor in FICHA_PRUEBA.items():
        assert http.post(f"{BASE}/ficha", json={"campo": campo, "valor": valor}).status_code == 200
    assert subir(http, "brochure", "Mi Brochure.PDF", pdf_sin_marca()).status_code == 200
    assert (lugar[1] / f"brochure-{CURSO}.pdf").read_bytes() == pdf_sin_marca()
    revision = http.get(f"{BASE}/revision").json()
    assert revision["problemas"] == [] and "precio de prueba" in revision["ficha"]
    assert curso_en_disco(lugar)["aprobado"] is False, "revisar no aprueba"
    assert http.post(f"{BASE}/aprobar", json={"huella": revision["huella"]}).json()["curso"]["aprobado"] is True
    assert load_catalog(lugar[0]).approved_by_id(CURSO) is not None
    assert bot_grabador.store.outbox_rows() == []
    assert leer_json(lugar[0])["_nota"] == "prueba"


@pytest.mark.parametrize(
    "cambio",
    [
        lambda h: h.post(f"{BASE}/ficha", json={"campo": "precio", "valor": "otro precio"}),
        lambda h: h.post(f"{BASE}/promociones", json={"texto": "Promo", "vence": FECHA_FUTURA}),
        lambda h: subir(h, "brochure", "nuevo.pdf", pdf_sin_marca()),
        lambda h: subir(h, "video", "nuevo.mp4", mp4_minimo()),
    ],
)
def test_cambiar_un_curso_aprobado_lo_desaprueba(http, lugar, cambio):
    preparar_curso_aprobado(*lugar)
    respuesta = cambio(http)
    assert respuesta.status_code == 200
    assert respuesta.json()["quedo_sin_aprobar"] is True
    assert curso_en_disco(lugar)["aprobado"] is False


# --- igual que la consola ----------------------------------------------------------------

CASOS = {
    "alta": (["cursos", "agregar", "--id", "nuevo", "--nombre", "Nuevo"], "", {"id": "nuevo", "nombre": "Nuevo"}),
    "alta id inválido": (["cursos", "agregar", "--id", "Mal Id", "--nombre", "N"], "", {"id": "Mal Id", "nombre": "N"}),
    "alta repetida": (["cursos", "agregar", "--id", CURSO, "--nombre", "N"], "", {"id": CURSO, "nombre": "N"}),
    "alta sin nombre": (["cursos", "agregar", "--id", "x", "--nombre", " "], "", {"id": "x", "nombre": " "}),
    "alta con alias ajeno": (
        ["cursos", "agregar", "--id", "x", "--nombre", "X", "--alias", "Excel Básico"],
        "",
        {"id": "x", "nombre": "X", "alias": ["Excel Básico"]},
    ),
    "ficha": (["cursos", "ficha", CURSO, "--campo", "precio", "--valor", "p2"], "/ficha", {"campo": "precio", "valor": "p2"}),
    "ficha igual": (
        ["cursos", "ficha", CURSO, "--campo", "precio", "--valor", FICHA_PRUEBA["precio"]],
        "/ficha",
        {"campo": "precio", "valor": FICHA_PRUEBA["precio"]},
    ),
    "ficha vacía": (["cursos", "ficha", CURSO, "--campo", "precio", "--valor", " "], "/ficha", {"campo": "precio", "valor": " "}),
    "ficha dos renglones": (
        ["cursos", "ficha", CURSO, "--campo", "precio", "--valor", "a\nb"], "/ficha", {"campo": "precio", "valor": "a\nb"}
    ),
    "campo desconocido": (["cursos", "ficha", CURSO, "--campo", "id", "--valor", "x"], "/ficha", {"campo": "id", "valor": "x"}),
    "promo": (
        ["cursos", "promocion-agregar", CURSO, "--texto", "P", "--vence", FECHA_FUTURA],
        "/promociones",
        {"texto": "P", "vence": FECHA_FUTURA},
    ),
    "promo vencida": (
        ["cursos", "promocion-agregar", CURSO, "--texto", "P", "--vence", "2020-01-01"],
        "/promociones",
        {"texto": "P", "vence": "2020-01-01"},
    ),
    "promo fecha rara": (
        ["cursos", "promocion-agregar", CURSO, "--texto", "P", "--vence", "2099-02-31"],
        "/promociones",
        {"texto": "P", "vence": "2099-02-31"},
    ),
    "quitar promo que no hay": (["cursos", "promocion-quitar", CURSO, "--texto", "Z"], "/promociones/quitar", {"texto": "Z"}),
}


@pytest.mark.parametrize("nombre", CASOS)
def test_el_panel_y_la_consola_dejan_el_mismo_catalogo(http, lugar, tmp_path, nombre):
    argumentos, ruta, cuerpo = CASOS[nombre]
    preparar_curso_aprobado(*lugar)
    copia = tmp_path / "copia.json"
    shutil.copy(lugar[0], copia)
    codigo = admin.main([*argumentos, "--catalogo", str(copia), "--materiales", str(lugar[1])])
    respuesta = http.post((BASE if ruta else "/panel/cursos") + ruta, json=cuerpo)
    assert (codigo == 0) == (respuesta.status_code < 300), respuesta.text
    assert lugar[0].read_bytes() == copia.read_bytes()


ARCHIVOS = [
    ("brochure", "a.pdf", pdf_sin_marca()),
    ("brochure", "a.docx", b"PK"),
    ("brochure", "a.mp4", mp4_minimo()),
    ("brochure", "a.pdf", b"no es pdf"),
    ("brochure", "a.pdf", b""),
    ("video", "a.mp4", mp4_minimo()),
    ("video", "a.mp4", b"no es un mp4 de verdad"),
    ("video", "a.pdf", pdf_sin_marca()),
    ("video", "a.avi", b"RIFF"),
    ("foto", "a.pdf", pdf_sin_marca()),
]


@pytest.mark.parametrize("rol, nombre, contenido", ARCHIVOS)
def test_los_archivos_siguen_las_reglas_de_la_consola(http, lugar, tmp_path, rol, nombre, contenido):
    preparar_curso_aprobado(*lugar)
    copia, carpeta = tmp_path / "copia.json", tmp_path / "materiales-copia"
    shutil.copy(lugar[0], copia)
    shutil.copytree(lugar[1], carpeta)
    origen = archivo_origen(lugar[1], nombre, contenido)
    codigo = admin.main(
        ["materiales", "agregar", CURSO, "--rol", rol, "--archivo", str(origen),
         "--catalogo", str(copia), "--materiales", str(carpeta)]
    )
    respuesta = subir(http, rol, nombre, contenido)
    assert (codigo == 0) == (respuesta.status_code == 200), respuesta.text
    assert lugar[0].read_bytes() == copia.read_bytes()
    assert {p.name: p.read_bytes() for p in lugar[1].iterdir()} == {p.name: p.read_bytes() for p in carpeta.iterdir()}


# --- archivos ----------------------------------------------------------------------------


@pytest.mark.parametrize("nombre", ["../../fuera.pdf", "..\\..\\fuera.pdf", "/etc/x.pdf", "a\x00b.pdf", "x" * 280 + ".pdf"])
def test_el_nombre_del_archivo_no_decide_donde_se_guarda(http, lugar, tmp_path, nombre):
    preparar_curso_listo(*lugar)
    antes = {p for p in tmp_path.rglob("*")}
    assert subir(http, "brochure", nombre, pdf_sin_marca()).status_code == 200
    assert {p for p in tmp_path.rglob("*")} == antes


def test_un_archivo_que_pasa_el_limite_se_corta(http, lugar, monkeypatch):
    preparar_curso_listo(*lugar)
    antes = lugar[0].read_bytes()
    monkeypatch.setattr(modulo, "limite_de", lambda rol: SettingsMateriales(max_bytes_video=1000).max_bytes_video)
    respuesta = subir(http, "video", "a.mp4", mp4_minimo() + b"\0" * 2000)
    assert respuesta.status_code == 413
    assert lugar[0].read_bytes() == antes


def test_material_de_prueba_no_se_aprueba(http, lugar):
    preparar_curso_listo(*lugar)
    subir(http, "brochure", "a.pdf", pdf_de_prueba([MARCA_PRUEBA]))
    assert aprobar(http).status_code == 422
    assert curso_en_disco(lugar)["aprobado"] is False


def test_un_pdf_como_video_se_avisa(http, lugar):
    preparar_curso_listo(*lugar)
    datos = subir(http, "video", "a.pdf", pdf_sin_marca()).json()
    assert "solo sirve como prueba" in datos["curso"]["archivos"]["video"]["problema"]


# --- aprobación --------------------------------------------------------------------------


def test_no_se_aprueba_una_ficha_distinta_de_la_revisada(http, lugar):
    preparar_curso_listo(*lugar)
    huella = http.get(f"{BASE}/revision").json()["huella"]
    poner_campo_ficha(lugar[0], CURSO, "precio", "cambiado por otra persona")
    assert http.post(f"{BASE}/aprobar", json={"huella": huella}).status_code == 409
    assert curso_en_disco(lugar)["aprobado"] is False


def test_cambiar_solo_el_archivo_tambien_invalida_la_revision(http, lugar):
    preparar_curso_listo(*lugar)
    huella = http.get(f"{BASE}/revision").json()["huella"]
    subir(http, "brochure", "otro.pdf", pdf_sin_marca() + b"\n")
    assert http.post(f"{BASE}/aprobar", json={"huella": huella}).status_code == 409


def test_los_mensajes_no_piden_usar_la_consola(http, lugar):
    http.post("/panel/cursos", json={"id": CURSO, "nombre": "Excel"})
    texto = json.dumps(http.get("/panel/cursos").json()) + aprobar(http).text
    assert "falta el brochure" in texto
    assert "python -m" not in texto


# --- aviso de reinicio -------------------------------------------------------------------


def test_avisa_cuando_el_bot_todavia_usa_otra_version(http, lugar, bot_grabador):
    def aviso():
        return http.get("/panel/cursos").json()["cursos"][0]["pendiente_de_reinicio"]

    preparar_curso_aprobado(*lugar)
    archivo = lugar[1] / f"brochure-{CURSO}.pdf"
    os.utime(archivo, (time.time() - 100, time.time() - 100))
    assert "empiece a usar" in aviso()
    bot_grabador.catalog = load_catalog(lugar[0])  # como tras un reinicio
    assert aviso() is None
    http.post(f"{BASE}/ficha", json={"campo": "precio", "valor": "nuevo precio"})
    assert "ya aprobada" in aviso(), "sin aprobar en el archivo, pero el bot sigue usando la anterior"
    aprobar(http)
    assert "versión anterior" in aviso()
    bot_grabador.catalog = load_catalog(lugar[0])
    assert aviso() is None
    os.utime(archivo, (time.time() + 1, time.time() + 1))
    assert "versión anterior" in aviso(), "cambió solo el archivo"


# --- acceso ------------------------------------------------------------------------------


def test_todas_las_rutas_de_cursos_exigen_el_token(http):
    rutas = [r for r in http.app.openapi()["paths"].items() if r[0].startswith("/panel/cursos")]
    assert len(rutas) == 7
    for ruta, metodos in rutas:
        real = ruta.replace("{curso_id}", CURSO).replace("{rol}", "brochure")
        for metodo in metodos:
            respuesta = http.request(metodo, real, headers={"Authorization": "Bearer malo"}, params={"nombre": "a.pdf"}, json={})
            assert respuesta.status_code in (401, 429), (metodo, ruta)


def test_id_con_rutas_raras_no_llega_al_disco(http):
    assert http.get("/panel/cursos/..%2F..%2Fetc/revision").status_code in (404, 422)
    assert http.get("/panel/cursos/Mayus/revision").status_code == 422


def test_catalogo_danado_se_explica(http, lugar):
    lugar[0].write_text("{", encoding="utf-8")
    respuesta = http.get("/panel/cursos")
    assert respuesta.status_code == 422 and "JSON inválido" in respuesta.json()["detail"]


# --- página ------------------------------------------------------------------------------


def test_la_pagina_no_tiene_cadenas_de_javascript_cortadas():
    """Un \\n sin escapar parte una cadena en dos renglones y el navegador descarta todo el script."""
    (script,) = re.findall(r"<script>(.*?)</script>", PAGINA_PANEL, re.S)
    for renglon in script.splitlines():
        assert len(re.findall(r'(?<!\\)"', renglon)) % 2 == 0, renglon
    assert "@@" not in PAGINA_PANEL and "innerHTML" not in PAGINA_PANEL

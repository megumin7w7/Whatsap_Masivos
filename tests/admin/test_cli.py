"""Línea de comandos: python -m chatbot.admin. Cada prueba usa un catálogo y una carpeta temporales."""

from __future__ import annotations

from pathlib import Path

import pytest

from chatbot.admin import main
from chatbot.catalog import FICHA_CLAVES, load_catalog

from .ayudas import (
    FECHA_FUTURA,
    FICHA_PRUEBA,
    archivo_origen,
    escribir_json,
    leer_json,
    pdf_sin_marca,
    preparar_curso_aprobado,
    preparar_curso_listo,
)

RAIZ = Path(__file__).resolve().parents[2]
EJEMPLO = RAIZ / "data" / "cursos.ejemplo.json"


@pytest.fixture
def cli(entorno, capsys):
    """Ejecuta main() sobre el catálogo y la carpeta temporales. Devuelve (código, stdout, stderr)."""
    ruta, carpeta = entorno

    def correr(*args: str) -> tuple[int, str, str]:
        codigo = main([*args, "--catalogo", str(ruta), "--materiales", str(carpeta)])
        captura = capsys.readouterr()
        return codigo, captura.out, captura.err

    return correr


def test_agregar_y_validar_un_curso(cli):
    assert cli("cursos", "agregar", "--id", "curso-excel", "--nombre", "Excel Básico")[0] == 0
    codigo, out, _ = cli("validar")
    assert codigo == 0
    assert "PENDIENTES PARA LUIS" in out
    assert "ficha sin aprobar" in out and "campos por definir (7)" in out and "sin brochure" in out


def test_listar_muestra_la_tabla(cli):
    cli("cursos", "agregar", "--id", "curso-excel", "--nombre", "Excel")
    codigo, out, _ = cli("cursos", "listar")
    assert codigo == 0
    lineas = out.splitlines()
    assert lineas[0].split() == ["id", "nombre", "aprobado", "por", "definir"]
    assert lineas[1].split() == ["curso-excel", "Excel", "no", "7", "de", "7"]


def test_aprobar_sin_confirmar_muestra_la_ficha_y_no_escribe(cli, entorno):
    ruta, carpeta = entorno
    preparar_curso_listo(ruta, carpeta)
    antes = ruta.read_bytes()
    codigo, out, _ = cli("cursos", "aprobar", "curso-excel")
    assert codigo == 1
    assert "Ficha de curso-excel" in out and "--confirmar" in out
    assert ruta.read_bytes() == antes


def test_aprobar_con_confirmar_pero_con_por_definir_no_escribe(cli, entorno):
    ruta, _ = entorno
    cli("cursos", "agregar", "--id", "curso-excel", "--nombre", "Excel")
    antes = ruta.read_bytes()
    codigo, out, _ = cli("cursos", "aprobar", "curso-excel", "--confirmar")
    assert codigo == 1
    assert "por definir" in out
    assert ruta.read_bytes() == antes


def test_aprobar_con_confirmar_cuando_todo_esta_completo(cli, entorno):
    ruta, carpeta = entorno
    preparar_curso_listo(ruta, carpeta)
    codigo, out, _ = cli("cursos", "aprobar", "curso-excel", "--confirmar")
    assert codigo == 0 and "APROBADO" in out
    assert load_catalog(ruta).approved_by_id("curso-excel") is not None


def test_ids_repetidos_dan_codigo_1(cli):
    assert cli("cursos", "agregar", "--id", "curso-excel", "--nombre", "Excel")[0] == 0
    codigo, _, err = cli("cursos", "agregar", "--id", "curso-excel", "--nombre", "Excel")
    assert codigo == 1
    assert "ya existe" in err


def test_rutas_fuera_de_materiales_dan_codigo_1(cli, entorno):
    ruta, carpeta = entorno
    escribir_json(
        ruta,
        {
            "cursos": [
                {
                    "id": "curso-x",
                    "nombre": "X",
                    "alias": ["x"],
                    "ficha": {campo: "por definir" for campo in FICHA_CLAVES},
                    "promociones": [],
                    "archivos": {"brochure": "../fuera"},
                    "aprobado": False,
                }
            ]
        },
    )
    origen = archivo_origen(carpeta, "folleto.pdf", pdf_sin_marca())
    codigo, _, err = cli("materiales", "agregar", "curso-x", "--rol", "brochure", "--archivo", str(origen))
    assert codigo == 1
    assert "no válida" in err
    assert not (carpeta.parent / "fuera.pdf").exists()
    codigo, out, _ = cli("validar")  # la clave insegura queda como pendiente, no como error de esquema
    assert codigo == 0
    assert "no válida" in out


def test_validar_con_error_de_esquema_da_codigo_1(cli, entorno):
    ruta, _ = entorno
    escribir_json(
        ruta,
        {
            "cursos": [
                {
                    "id": "curso-x",
                    "nombre": "X",
                    "alias": ["x"],
                    "ficha": {campo: "por definir" for campo in FICHA_CLAVES},
                    "promociones": [],
                    "archivos": {"brochure": "brochure-curso-x"},
                    "aprobado": True,  # aprobado con "por definir": esquema inválido
                }
            ]
        },
    )
    codigo, out, _ = cli("validar")
    assert codigo == 1
    assert "ERROR DE ESQUEMA" in out


def test_promocion_vencida_aparece_en_validar_y_se_puede_quitar(cli, entorno):
    ruta, carpeta = entorno
    preparar_curso_aprobado(ruta, carpeta)
    data = leer_json(ruta)
    data["cursos"][0]["promociones"] = [{"texto": "Vieja", "vence": "2000-01-01"}]
    escribir_json(ruta, data)
    codigo, out, _ = cli("validar")
    assert codigo == 0
    assert "promoción vencida el 2000-01-01" in out
    codigo, out, _ = cli("cursos", "promocion-quitar", "curso-excel", "--texto", "Vieja")
    assert codigo == 0
    assert "AVISO" not in out  # quitar una promoción vencida no desaprueba el curso
    _, out_despues, _ = cli("validar")
    assert "promoción vencida" not in out_despues


def test_flujo_completo_por_linea_de_comandos_hasta_aprobar(cli, entorno):
    ruta, carpeta = entorno
    assert cli("cursos", "agregar", "--id", "curso-excel", "--nombre", "Excel Básico",
               "--alias", "excel", "--alias", "curso de excel")[0] == 0
    for campo, valor in FICHA_PRUEBA.items():
        assert cli("cursos", "ficha", "curso-excel", "--campo", campo, "--valor", valor)[0] == 0
    assert cli("cursos", "promocion-agregar", "curso-excel", "--texto", "Promo de prueba",
               "--vence", FECHA_FUTURA)[0] == 0
    origen = archivo_origen(carpeta, "folleto.pdf", pdf_sin_marca())
    assert cli("materiales", "agregar", "curso-excel", "--rol", "brochure", "--archivo", str(origen))[0] == 0

    codigo, out, _ = cli("cursos", "aprobar", "curso-excel")
    assert codigo == 1
    assert "Ficha de curso-excel" in out and "--confirmar" in out
    assert cli("cursos", "aprobar", "curso-excel", "--confirmar")[0] == 0

    curso = load_catalog(ruta).approved_by_id("curso-excel")
    assert curso is not None
    assert curso.aliases == ("excel", "curso de excel")
    codigo, out, _ = cli("validar")
    assert codigo == 0 and "No hay pendientes." in out


def test_demo_materiales_y_validar_lo_marca_como_prueba(cli, entorno):
    ruta, carpeta = entorno
    escribir_json(ruta, leer_json(EJEMPLO))
    codigo, out, _ = cli("demo-materiales")
    assert codigo == 0
    assert out.count("creado") == 6
    for clave in ("brochure-curso-a", "video-curso-a", "brochure-curso-b", "video-curso-b",
                  "brochure-curso-c", "video-curso-c"):
        assert (carpeta / f"{clave}.pdf").read_bytes().startswith(b"%PDF")
    codigo, out, _ = cli("validar")
    assert codigo == 0
    assert out.count("material de prueba") == 6


def test_catalogo_de_ejemplo_del_repo_valida_sin_errores(tmp_path, capsys):
    antes = EJEMPLO.read_bytes()
    codigo = main(["validar", "--catalogo", str(EJEMPLO), "--materiales", str(tmp_path / "materiales")])
    out = capsys.readouterr().out
    assert codigo == 0
    assert "Aprobados: 0" in out
    assert EJEMPLO.read_bytes() == antes  # validar no escribe nada


def test_validar_sin_catalogo_o_con_json_roto_da_codigo_1_y_no_dice_esquema(cli, entorno):
    ruta, _ = entorno
    ruta.unlink()
    codigo, out, _ = cli("validar")
    assert codigo == 1 and "no existe el catálogo" in out and "ESQUEMA" not in out
    ruta.write_text("{no es json", encoding="utf-8")
    codigo, out, _ = cli("validar")
    assert codigo == 1 and "JSON inválido" in out and "ESQUEMA" not in out


def test_ayuda_sale_con_codigo_0(capsys):
    assert main(["--help"]) == 0
    assert "cursos" in capsys.readouterr().out

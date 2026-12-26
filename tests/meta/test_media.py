"""Registro de archivos subidos: vigencia de 30 días, renovación a los 25 y reloj falso."""

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from chatbot.contracts import SendError
from chatbot.meta import media as media_mod
from chatbot.meta.media import MediaRegistry
from chatbot.store import Store

INICIO = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)


class RelojFalso:
    def __init__(self, ahora: datetime = INICIO) -> None:
        self.ahora = ahora

    def __call__(self) -> datetime:
        return self.ahora

    def avanzar(self, dias: int = 0, segundos: int = 0) -> None:
        self.ahora = self.ahora + timedelta(days=dias, seconds=segundos)


class SubidasFalsas:
    """Cliente falso: cuenta las subidas y devuelve un id nuevo en cada una."""

    def __init__(self, fallar: SendError | None = None, pausa: float = 0.0) -> None:
        self.llamadas: list[tuple[str, str]] = []
        self.fallar = fallar
        self.pausa = pausa
        self._lock = threading.Lock()

    def upload(self, path: Path, mime_type: str) -> str:
        if self.pausa:
            time.sleep(self.pausa)
        with self._lock:
            if self.fallar is not None:
                raise self.fallar
            self.llamadas.append((path.name, mime_type))
            return f"900000000{len(self.llamadas):06d}"


@pytest.fixture
def store():
    almacen = Store(":memory:")
    yield almacen
    almacen.close()


@pytest.fixture
def materiales(tmp_path: Path) -> Path:
    carpeta = tmp_path / "materiales"
    carpeta.mkdir()
    (carpeta / "brochure-excel.pdf").write_bytes(b"%PDF-1.4 ejemplo")
    (carpeta / "video-excel.mp4").write_bytes(b"ftyp-ejemplo")
    return carpeta


def registro_con(store, cliente, carpeta, reloj) -> MediaRegistry:
    return MediaRegistry(store, cliente, carpeta, reloj)


def test_primera_subida_guarda_el_id_y_la_vigencia(store, materiales):
    reloj = RelojFalso()
    cliente = SubidasFalsas()
    media_id = registro_con(store, cliente, materiales, reloj).ensure_uploaded("brochure-excel")
    assert media_id == "900000000000001"
    assert cliente.llamadas == [("brochure-excel.pdf", "application/pdf")]
    guardado = store.media_get("brochure-excel")
    assert guardado == (media_id, INICIO + timedelta(days=30))


def test_reutiliza_el_id_hasta_los_25_dias_inclusive(store, materiales):
    reloj = RelojFalso()
    cliente = SubidasFalsas()
    registro = registro_con(store, cliente, materiales, reloj)
    primero = registro.ensure_uploaded("brochure-excel")
    reloj.avanzar(dias=24)
    assert registro.ensure_uploaded("brochure-excel") == primero
    reloj.avanzar(dias=1)  # exactamente 25 días: todavía vigente
    assert registro.ensure_uploaded("brochure-excel") == primero
    assert len(cliente.llamadas) == 1


def test_renueva_cuando_pasan_mas_de_25_dias(store, materiales):
    reloj = RelojFalso()
    cliente = SubidasFalsas()
    registro = registro_con(store, cliente, materiales, reloj)
    primero = registro.ensure_uploaded("brochure-excel")
    reloj.avanzar(dias=25, segundos=1)
    nuevo = registro.ensure_uploaded("brochure-excel")
    assert nuevo != primero
    assert len(cliente.llamadas) == 2
    assert store.media_get("brochure-excel") == (nuevo, reloj.ahora + timedelta(days=30))


def test_renueva_a_los_26_dias_aunque_meta_diga_30(store, materiales):
    reloj = RelojFalso()
    cliente = SubidasFalsas()
    registro = registro_con(store, cliente, materiales, reloj)
    registro.ensure_uploaded("video-excel")
    reloj.avanzar(dias=26)
    registro.ensure_uploaded("video-excel")
    assert len(cliente.llamadas) == 2


def test_archivo_inexistente_es_definitivo_y_no_sube_nada(store, materiales):
    cliente = SubidasFalsas()
    with pytest.raises(SendError) as error:
        registro_con(store, cliente, materiales, RelojFalso()).ensure_uploaded("video-inexistente")
    assert error.value.retryable is False
    assert cliente.llamadas == []


@pytest.mark.parametrize("clave", ["../brochure-excel", "Brochure", "brochure excel", "", "a/b"])
def test_clave_no_valida_no_toca_el_disco(store, materiales, clave):
    with pytest.raises(SendError) as error:
        registro_con(store, SubidasFalsas(), materiales, RelojFalso()).file_for(clave)
    assert error.value.retryable is False


def test_formato_no_soportado_es_definitivo(store, materiales):
    (materiales / "brochure-x.exe").write_bytes(b"MZ")
    with pytest.raises(SendError) as error:
        registro_con(store, SubidasFalsas(), materiales, RelojFalso()).ensure_uploaded("brochure-x")
    assert error.value.retryable is False


def test_dos_archivos_con_la_misma_clave_son_ambiguos(store, materiales):
    (materiales / "brochure-excel.docx").write_bytes(b"PK ejemplo")
    with pytest.raises(SendError, match="más de un archivo") as error:
        registro_con(store, SubidasFalsas(), materiales, RelojFalso()).file_for("brochure-excel")
    assert error.value.retryable is False


def test_archivo_mas_grande_que_el_maximo_es_definitivo(store, materiales, monkeypatch):
    monkeypatch.setitem(media_mod.TAMANO_MAXIMO_BYTES, "video", 5)
    with pytest.raises(SendError, match="tamaño máximo") as error:
        registro_con(store, SubidasFalsas(), materiales, RelojFalso()).ensure_uploaded("video-excel")
    assert error.value.retryable is False


def test_tipo_de_archivo_video_o_documento(store, materiales):
    registro = registro_con(store, SubidasFalsas(), materiales, RelojFalso())
    assert registro.kind_of("video-excel") == "video"
    assert registro.kind_of("brochure-excel") == "document"


def test_falla_de_subida_no_guarda_nada(store, materiales):
    cliente = SubidasFalsas(fallar=SendError("sin red", retryable=True))
    with pytest.raises(SendError):
        registro_con(store, cliente, materiales, RelojFalso()).ensure_uploaded("brochure-excel")
    assert store.media_get("brochure-excel") is None


def test_carpeta_de_materiales_inexistente_es_definitivo(store, tmp_path):
    with pytest.raises(SendError, match="carpeta de materiales") as error:
        registro_con(store, SubidasFalsas(), tmp_path / "no-existe", RelojFalso()).ensure_uploaded("brochure-excel")
    assert error.value.retryable is False


def test_hilos_concurrentes_suben_el_archivo_una_sola_vez(store, materiales):
    cliente = SubidasFalsas(pausa=0.2)
    registro = registro_con(store, cliente, materiales, RelojFalso())
    barrera = threading.Barrier(3)  # tres hilos que piden el mismo archivo a la vez
    resultados: list[str] = []

    def pedir() -> None:
        barrera.wait()
        resultados.append(registro.ensure_uploaded("brochure-excel"))

    hilos = [threading.Thread(target=pedir) for _ in range(3)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join(timeout=5)
    assert len(cliente.llamadas) == 1
    assert len(set(resultados)) == 1


def test_sin_carpeta_usa_los_materiales_de_la_raiz(store, tmp_path, monkeypatch):
    raiz = tmp_path / "raiz"
    otra = tmp_path / "otra"
    for carpeta in (raiz / "materiales", otra / "materiales"):
        carpeta.mkdir(parents=True)
        (carpeta / "brochure-excel.pdf").write_bytes(b"%PDF-1.4 ejemplo")
    monkeypatch.setenv("CHATBOT_RAIZ", str(raiz))
    monkeypatch.chdir(otra)
    registro = registro_con(store, SubidasFalsas(), None, RelojFalso())
    assert registro.file_for("brochure-excel") == raiz.resolve() / "materiales" / "brochure-excel.pdf"


def test_un_archivo_reemplazado_se_sube_otra_vez_al_arrancar(store, materiales):
    """La clave no cambia al reemplazar un brochure: sin esto se enviaría el anterior hasta 25 días."""
    cliente = SubidasFalsas()
    registro = registro_con(store, cliente, materiales, RelojFalso())
    for clave in ("brochure-excel", "video-excel"):
        archivo = next(materiales.glob(f"{clave}.*"))
        os.utime(archivo, (INICIO.timestamp() - 60,) * 2)
        registro.ensure_uploaded(clave)
    assert registro.olvidar_reemplazados() == []
    os.utime(materiales / "brochure-excel.pdf", (INICIO.timestamp() + 60,) * 2)
    assert registro.olvidar_reemplazados() == ["brochure-excel"]
    registro.ensure_uploaded("brochure-excel")
    registro.ensure_uploaded("video-excel")
    assert [nombre for nombre, _ in cliente.llamadas] == ["brochure-excel.pdf", "video-excel.mp4", "brochure-excel.pdf"]


def test_un_archivo_borrado_no_impide_arrancar(store, materiales):
    registro = registro_con(store, SubidasFalsas(), materiales, RelojFalso())
    registro.ensure_uploaded("brochure-excel")
    (materiales / "brochure-excel.pdf").unlink()
    assert registro.olvidar_reemplazados() == []

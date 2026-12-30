"""Subir los archivos propios desde la página: solo en la computadora de cada uno."""

from base64 import b64encode
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from quien_pago.archivos import ArchivoRaro, leer_zip
from quien_pago.demo import repetir
from quien_pago.en_casa import app
from quien_pago.web import app as publica

EJEMPLO = Path(__file__).parents[2] / "web" / "public" / "ejemplo"


def subir(web: TestClient, *archivos: tuple[str, bytes]) -> Any:
    return web.post(
        "/api/mio", json={"archivos": [{"nombre": n, "contenido": b64encode(c).decode()} for n, c in archivos]}
    )


@pytest.fixture
def web(direccion: str, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("DATABASE_URL", direccion)
    return TestClient(app, raise_server_exceptions=False)


def los_del_ejemplo() -> list[tuple[str, bytes]]:
    return [(r.name, r.read_bytes()) for r in EJEMPLO.iterdir()]


def test_subir_los_del_ejemplo_da_lo_mismo(web: TestClient) -> None:
    r = subir(web, *los_del_ejemplo())
    assert r.status_code == 201, r.text
    assert r.json()["propio"]
    assert r.json()["cuentas"] == repetir(()).cuentas.model_dump()
    assert web.get(f"/api/libros/{r.json()['id']}").json()["cuentas"] == r.json()["cuentas"]


def test_la_publicada_no_tiene_donde_subirlos() -> None:
    web = TestClient(publica, raise_server_exceptions=False)
    assert subir(web, ("a.csv", b"x")).status_code == 404
    assert subir(web, *los_del_ejemplo()).status_code == 413  # ni siquiera se leen


@pytest.mark.parametrize(
    ("archivos", "dice"),
    [
        ([("a.csv", b"hola")], "a.csv: faltan las columnas"),
        ([("a.txt", b"hola")], "No hay facturas"),
        ([("x/a.csv", b"1"), ("y\\a.csv", b"2")], "dos archivos que se llaman a.csv"),
        ([("..", b"1")], "sin nombre"),
        ([("ñ" * 150 + ".csv", b"1")], "demasiado largo"),
        ([("a.zip", b"PK no")], "a.zip: no es un .zip sano"),
    ],
)
def test_lo_que_no_se_entiende_se_dice(web: TestClient, archivos: list[tuple[str, bytes]], dice: str) -> None:
    r = subir(web, *archivos)
    assert r.status_code == 422
    assert dice in r.json()["detail"]
    assert "/" not in r.json()["detail"].replace(".xlsx/", "")


def test_no_escribe_fuera_de_su_carpeta(web: TestClient) -> None:
    fuera = Path("/tmp/no-deberia-existir.csv")
    subir(web, ("../../../../../../../../tmp/no-deberia-existir.csv", b"x"), (str(fuera), b"y"))
    assert not fuera.exists()


def test_un_xml_enorme_dentro_de_un_zip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ruta = tmp_path / "f.zip"
    with ZipFile(ruta, "w") as zip_:
        zip_.writestr("f.xml", "x" * 200)
        zip_.writestr("leeme.txt", "no se mira")
    monkeypatch.setattr("quien_pago.archivos.TOPE_XML", 100)
    with pytest.raises(ArchivoRaro, match="demasiado grande"):
        list(leer_zip(ruta))

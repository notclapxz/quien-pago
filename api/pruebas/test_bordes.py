"""La demo la abre cualquiera: que nadie la llene, la tumbe ni le saque nada por dentro."""

import sys
from collections.abc import Iterator
from subprocess import run
from threading import Thread
from typing import Any

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from quien_pago import web as modulo
from quien_pago.base import conectar
from quien_pago.web import app, visitante


@pytest.fixture
def web(direccion: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATABASE_URL", direccion)
    with conectar(direccion) as c:
        c.execute("delete from visita")
        c.execute("delete from libro")
    with TestClient(app) as cliente:
        yield cliente


def orden(direccion: str, consulta: str, *datos: object) -> list[dict[str, Any]]:
    with conectar(direccion) as c:
        cursor = c.execute(consulta, datos)  # type: ignore[arg-type]
        return cursor.fetchall() if cursor.description else []


def test_muchas_visitas_a_la_vez_no_pasan_del_tope(
    web: TestClient, direccion: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(modulo, "TOPE_COPIAS", 5)
    codigos: list[int] = []
    hilos = [Thread(target=lambda: codigos.append(web.post("/api/libros").status_code)) for _ in range(15)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sorted(codigos) == [201] * 5 + [503] * 10
    assert orden(direccion, "select count(*) as n from libro") == [{"n": 5}]


def test_si_esta_llena_se_va_la_que_nadie_usa_y_nunca_un_libro_propio(
    web: TestClient, direccion: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(modulo, "TOPE_COPIAS", 2)
    propia = web.post("/api/libros").json()["id"]
    orden(direccion, "update libro set propio = true, usado = now() - interval '9 hours' where id = %s", propia)
    vieja, reciente = (web.post("/api/libros").json()["id"] for _ in range(2))
    orden(direccion, "update libro set usado = now() - interval '2 hours' where id = %s", vieja)
    nueva = web.post("/api/libros")
    assert nueva.status_code == 201
    assert web.get(f"/api/libros/{vieja}").status_code == 404
    assert web.get(f"/api/libros/{reciente}").status_code == 200
    assert web.get(f"/api/libros/{propia}").status_code == 200
    assert web.post("/api/libros").status_code == 503  # las dos que quedan se acaban de usar


def test_una_copia_de_ayer_ya_no_existe_aunque_nadie_la_borrara(web: TestClient, direccion: str) -> None:
    libro = web.post("/api/libros").json()["id"]
    orden(direccion, "update libro set creado = now() - interval '25 hours' where id = %s", libro)
    assert web.get(f"/api/libros/{libro}").status_code == 404
    web.post("/api/libros")
    assert orden(direccion, "select id from libro where id = %s", libro) == []


def test_decidir_y_deshacer_sin_parar_tiene_tope(
    web: TestClient, direccion: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(modulo, "TOPE_CAMBIOS", 6)
    libro = web.post("/api/libros").json()
    ruta = f"/api/libros/{libro['id']}/pagos/1/deshacer"
    assert [web.post(ruta).status_code for _ in range(8)] == [200] * 6 + [409] * 2
    assert "Empezar de nuevo" in web.post(ruta).json()["detail"]
    orden(direccion, "update libro set propio = true where id = %s", libro["id"])
    assert web.post(ruta).status_code == 200


def test_tope_por_visitante_y_se_levanta_con_el_tiempo(
    web: TestClient, direccion: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(modulo.TOPES, "copia", 3)
    assert [web.post("/api/libros").status_code for _ in range(5)] == [201, 201, 201, 429, 429]
    # Pedir sin crear va por otra cuenta, y lo que falla también se cuenta.
    monkeypatch.setitem(modulo.TOPES, "peticion", 2)
    nadie = "/api/libros/00000000-0000-0000-0000-000000000000"
    assert [web.get(nadie).status_code for _ in range(3)] == [404, 404, 429]
    orden(direccion, "update visita set desde = now() - interval '11 minutes'")
    assert web.post("/api/libros").status_code == 201


def peticion(ip: str, **cabeceras: str) -> Request:
    pares = [(k.replace("_", "-").encode(), v.encode()) for k, v in cabeceras.items()]
    return Request({"type": "http", "client": (ip, 1), "headers": pares})


def test_la_direccion_inventada_no_sirve_fuera_de_vercel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VERCEL", raising=False)
    assert visitante(peticion("9.9.9.9", x_vercel_forwarded_for="1.1.1.1")) == visitante(peticion("9.9.9.9"))
    monkeypatch.setenv("VERCEL", "1")
    assert visitante(peticion("9.9.9.9", x_vercel_forwarded_for="1.1.1.1")) == visitante(peticion("1.1.1.1"))
    # x-forwarded-for puede traerla quien pide si hay otro servidor delante: no se mira.
    assert visitante(peticion("9.9.9.9", x_forwarded_for="1.1.1.1")) == visitante(peticion("9.9.9.9"))
    assert visitante(peticion("2001:db8::1")) == visitante(peticion("2001:db8::ffff"))
    assert visitante(peticion("2001:db8::1")) != visitante(peticion("2001:db8:0:1::1"))


def test_la_base_no_guarda_direcciones(web: TestClient, direccion: str) -> None:
    web.post("/api/libros")
    (fila,) = orden(direccion, "select quien from visita")
    assert len(fila["quien"]) == 32
    assert "testclient" not in fila["quien"]


def test_sin_base_dice_algo_util_y_no_ensena_nada(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://usuario:clave-secreta@127.0.0.1:1/base")
    r = TestClient(app).post("/api/libros")
    assert r.status_code == 503
    assert r.json() == {"detail": "Ahora mismo no puedo guardar cambios. El ejemplo se puede leer igual."}
    assert "falla la base" in caplog.text
    assert "clave-secreta" not in caplog.text + r.text
    assert "127.0.0.1" not in r.text


def test_un_error_no_previsto_no_ensena_el_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    def rompe() -> None:
        raise RuntimeError("detalle interno")

    monkeypatch.setattr(modulo, "ejemplo_cruzado", rompe)
    r = TestClient(app, raise_server_exceptions=False).get("/api/ejemplo")
    assert (r.status_code, r.text) == (500, "Internal Server Error")


def test_no_hay_donde_subir_un_archivo() -> None:
    rutas = {(m, r.path) for r in app.routes for m in getattr(r, "methods", ()) if m != "HEAD"}  # type: ignore[attr-defined]
    assert rutas == {
        ("GET", "/api/ejemplo"),
        ("POST", "/api/libros"),
        ("GET", "/api/libros/{libro}"),
        ("POST", "/api/libros/{libro}/pagos"),
        ("POST", "/api/libros/{libro}/pagos/{pago}/decidir"),
        ("POST", "/api/libros/{libro}/pagos/{pago}/deshacer"),
    }
    cliente = TestClient(app)
    assert cliente.post("/api/libros", content=b"x" * 5000).status_code == 413
    assert cliente.post("/api/libros", content=iter([b"x" * 5000])).status_code == 413
    # El que lee archivos ni siquiera se carga en el servidor.
    codigo = "import sys, quien_pago.web; sys.exit('quien_pago.archivos' in sys.modules or 'openpyxl' in sys.modules)"
    assert run([sys.executable, "-c", codigo], check=False).returncode == 0


def test_cabeceras(web: TestClient) -> None:
    assert web.post("/api/libros").headers["cache-control"] == "no-store"
    ejemplo = web.get("/api/ejemplo")
    assert ejemplo.headers["cache-control"].startswith("public")
    assert ejemplo.headers["x-content-type-options"] == "nosniff"

"""La demo sin base: vuelve a hacer los pasos desde el principio, y tiene que dar lo mismo que guardándolos."""

from random import Random
from typing import Any

import pytest
from fastapi.testclient import TestClient

from quien_pago import demo as modulo
from quien_pago import web as con_base
from quien_pago.web import app

Vista = dict[str, Any]
Paso = dict[str, Any]


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    return TestClient(app, raise_server_exceptions=False)


def hacer(web: TestClient, *pasos: Paso) -> Vista:
    r = web.post("/api/demo", json={"pasos": pasos})
    assert r.status_code == 200, r.text
    vista: Vista = r.json()
    return vista


def pago(vista: Vista, texto: str) -> Vista:
    return next(p for p in vista["pagos"] if p["texto"] == texto)


def test_sin_pasos_es_el_ejemplo(web: TestClient) -> None:
    assert hacer(web) == web.get("/api/ejemplo").json()


def test_decidir_deshacer_y_un_pago_nuevo(web: TestClient) -> None:
    antes = hacer(web)
    p = pago(antes, "Juan Per*")
    clave = next(o["clave"] for o in p["opciones"] if o["facturas"] == ["F001-241"])
    decide = {"que": "decidir", "pago": p["id"], "opcion": clave}
    assert pago(hacer(web, decide), "Juan Per*")["decidido_por_ti"]
    vuelta = hacer(web, decide, {"que": "deshacer", "pago": p["id"]})
    assert (vuelta["cuentas"], vuelta["facturas"]) == (antes["cuentas"], antes["facturas"])
    llega = {"que": "llega", "nombre": "Colegio Los Nogales", "importe": 118000}
    dos = hacer(web, decide, llega, llega)
    assert [q["regla"] for q in dos["pagos"] if q["texto"] == "DE COLEGIO LOS NOGALES"] == ["unica", "repetido"]
    assert hacer(web) == antes  # lo que hizo una visita no lo ve la siguiente


def test_da_lo_mismo_con_la_memoria_vacia(web: TestClient) -> None:
    llega = {"que": "llega", "nombre": "Juan Pérez", "importe": 59000}
    con_memoria = hacer(web, llega, {"que": "deshacer", "pago": 1})
    modulo._estado.cache_clear()
    assert hacer(web, llega, {"que": "deshacer", "pago": 1}) == con_memoria


def al_azar(azar: Random, vista: Vista) -> Paso:
    p = azar.choice(vista["pagos"])
    suerte = azar.random()
    if suerte < 0.3:
        nombre = azar.choice(["Juan Pérez", "Colegio Los Nogales", "Rosa Quispe", "Restaurante El Farol", p["texto"]])
        return {"que": "llega", "nombre": nombre, "importe": azar.choice([118000, 59000, 35400, 76700, p["importe"]])}
    if suerte < 0.55:
        return {"que": "deshacer", "pago": p["id"]}
    p = azar.choice([q for q in vista["pagos"] if q["grupo"] in ("decide", "no_cuadra")] or vista["pagos"])
    paso: Paso = {"que": "decidir", "pago": p["id"]}
    if p["opciones"] and suerte < 0.85:
        paso["opcion"] = azar.choice(p["opciones"])["clave"]
    elif suerte < 0.95:
        paso["factura"] = azar.choice(vista["facturas"])["numero"]
    return paso


@pytest.mark.parametrize("semilla", range(6))
def test_da_lo_mismo_que_con_base(direccion: str, monkeypatch: pytest.MonkeyPatch, semilla: int) -> None:
    monkeypatch.setenv("DATABASE_URL", direccion)
    monkeypatch.setattr(con_base, "TOPES", {"copia": 10_000, "peticion": 10_000})
    web, azar = TestClient(app, raise_server_exceptions=False), Random(semilla)
    vista = web.post("/api/libros").json()
    libro, hechos = f"/api/libros/{vista['id']}", list[Paso]()
    for _ in range(14):
        paso = al_azar(azar, vista)
        cuerpo = {k: v for k, v in paso.items() if k not in ("que", "pago")}
        ruta = f"{libro}/pagos" if paso["que"] == "llega" else f"{libro}/pagos/{paso['pago']}/{paso['que']}"
        guardado = web.post(ruta, json=cuerpo)
        sin_base = web.post("/api/demo", json={"pasos": [*hechos, paso]})
        assert guardado.status_code < 500, (hechos, paso)
        assert sin_base.is_success == guardado.is_success, (hechos, paso)
        if not guardado.is_success:
            assert (sin_base.status_code, sin_base.json()) == (guardado.status_code, guardado.json())
            continue
        hechos.append(paso)
        vista = guardado.json()
        assert sin_base.json() == {**vista, "id": None}, hechos


def test_tope_de_pasos_y_de_tamano(web: TestClient) -> None:
    paso = {"que": "deshacer", "pago": 1}
    assert web.post("/api/demo", json={"pasos": [paso] * modulo.TOPE_PASOS}).status_code == 200
    r = web.post("/api/demo", json={"pasos": [paso] * (modulo.TOPE_PASOS + 1)})
    assert (r.status_code, "Empezar de nuevo" in r.json()["detail"]) == (409, True)
    assert web.post("/api/demo", content=b"x" * (con_base.TOPE_CUERPO_DEMO + 1)).status_code == 413
    # Los pasos más largos que se pueden escribir caben: el tope de tamaño no salta antes que el de pasos.
    largo = {"que": "llega", "nombre": "ñ" * 60, "importe": 100_000_000}
    assert web.post("/api/demo", json={"pasos": [largo] * modulo.TOPE_PASOS}).status_code == 200


@pytest.mark.parametrize(
    ("paso", "codigo"),
    [
        ({"que": "borrar", "pago": 1}, 422),
        ({"pago": 1}, 422),
        ({"que": "decidir", "pago": "uno"}, 422),
        ({"que": "llega", "nombre": "Ana", "importe": 0}, 422),
        ({"que": "llega", "nombre": "yape", "importe": 5}, 409),
        ({"que": "decidir", "pago": 999}, 404),
        ({"que": "deshacer", "pago": 10**30}, 404),
        ({"que": "deshacer", "pago": -1}, 404),
    ],
)
def test_un_paso_sin_sentido_se_rechaza(web: TestClient, paso: Paso, codigo: int) -> None:
    r = web.post("/api/demo", json={"pasos": [paso]})
    assert r.status_code == codigo
    assert isinstance(r.json()["detail"], str)


@pytest.mark.parametrize("cuerpo", [b"", b"{", b"[]", b'{"pasos":7}', b'{"pasos":[[]]}', b'{"pasos":[{"que":NaN}]}'])
def test_un_cuerpo_roto_se_rechaza(web: TestClient, cuerpo: bytes) -> None:
    r = web.post("/api/demo", content=cuerpo, headers={"Content-Type": "application/json"})
    assert r.status_code in (400, 422)
    assert isinstance(r.json()["detail"], str)

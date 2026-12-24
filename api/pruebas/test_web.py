from collections.abc import Iterator
from threading import Thread
from typing import Any

import pytest
from fastapi.testclient import TestClient

from quien_pago import web as modulo
from quien_pago.web import app

Vista = dict[str, Any]


@pytest.fixture
def web(direccion: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATABASE_URL", direccion)
    monkeypatch.setattr(modulo, "TOPES", {"copia": 10_000, "peticion": 10_000})  # se prueban en test_bordes
    with TestClient(app) as cliente:
        yield cliente


@pytest.fixture
def libro(web: TestClient) -> Vista:
    respuesta = web.post("/api/libros")
    assert respuesta.status_code == 201
    vista: Vista = respuesta.json()
    return vista


def pago(vista: Vista, texto: str) -> Vista:
    return next(p for p in vista["pagos"] if p["texto"] == texto)


def factura(vista: Vista, numero: str) -> Vista:
    return next(f for f in vista["facturas"] if f["numero"] == numero)


def sin_id(vista: Vista) -> Vista:
    return {**vista, "id": None}


def test_el_ejemplo_no_necesita_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    vista = TestClient(app).get("/api/ejemplo").json()
    c = vista["cuentas"]
    assert c["cuadran"] + c["decides"] + c["no_cuadran"] == c["pagos"]
    assert c["cuadran"] > 20
    assert TestClient(app).post("/api/libros").status_code == 503


def test_la_copia_guardada_se_ve_igual_que_el_ejemplo(web: TestClient, libro: Vista) -> None:
    assert sin_id(libro) == web.get("/api/ejemplo").json()
    assert web.get(f"/api/libros/{libro['id']}").json() == libro


def test_decidir_y_deshacer_deja_todo_como_estaba(web: TestClient, libro: Vista) -> None:
    p = pago(libro, "Juan Per*")
    ruta = f"/api/libros/{libro['id']}/pagos/{p['id']}"
    clave = next(o["clave"] for o in p["opciones"] if o["facturas"] == ["F001-241"])
    despues = web.post(f"{ruta}/decidir", json={"opcion": clave}).json()
    assert pago(despues, "Juan Per*")["grupo"] == "cuadra"
    assert factura(despues, "F001-241")["grupo"] == "pagada"
    assert factura(despues, "F001-233")["grupo"] == "sin_pagar"  # ya no hay duda de que fuera suyo
    assert despues["cuentas"]["cuadran"] == libro["cuentas"]["cuadran"] + 1
    # Un segundo clic, aunque sea en la otra opción, no cambia nada.
    otra = next(o["clave"] for o in p["opciones"] if o["clave"] != clave)
    assert web.post(f"{ruta}/decidir", json={"opcion": otra}).json() == despues
    vuelta = web.post(f"{ruta}/deshacer").json()
    assert vuelta["cuentas"] == libro["cuentas"]
    assert vuelta["facturas"] == libro["facturas"]


def test_dos_clics_a_la_vez_aplican_uno(web: TestClient, libro: Vista) -> None:
    p = pago(libro, "Juan Per*")
    ruta = f"/api/libros/{libro['id']}/pagos/{p['id']}/decidir"
    hilos = [Thread(target=web.post, args=(ruta,), kwargs={"json": {"opcion": o["clave"]}}) for o in p["opciones"]]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    vista = web.get(f"/api/libros/{libro['id']}").json()
    assert len(pago(vista, "Juan Per*")["partes"]) == 1
    assert sum(factura(vista, n)["grupo"] == "pagada" for n in ("F001-233", "F001-241")) == 1


def test_ninguna(web: TestClient, libro: Vista) -> None:
    p = pago(libro, "Rosa Qui*")
    vista = web.post(f"/api/libros/{libro['id']}/pagos/{p['id']}/decidir", json={}).json()
    assert pago(vista, "Rosa Qui*")["decidido_por_ti"]
    assert pago(vista, "Rosa Qui*")["grupo"] == "no_cuadra"
    vuelta = web.post(f"/api/libros/{libro['id']}/pagos/{p['id']}/deshacer").json()
    assert not pago(vuelta, "Rosa Qui*")["decidido_por_ti"]


def test_deshacer_un_cruce_del_programa_pregunta_y_no_vuelve_a_cruzar(web: TestClient, libro: Vista) -> None:
    p = pago(libro, "Milagros Sot*")
    vista = web.post(f"/api/libros/{libro['id']}/pagos/{p['id']}/deshacer").json()
    assert pago(vista, "Milagros Sot*")["grupo"] == "decide"
    assert web.get(f"/api/libros/{libro['id']}").json() == vista


@pytest.mark.parametrize("regla", ["devuelto", "no_es_cobro", "sin_nombre", "sin_pistas"])
def test_deshacer_lo_que_nadie_decidio_lo_dice(web: TestClient, libro: Vista, regla: str) -> None:
    p = next(p for p in libro["pagos"] if p["regla"] == regla)
    r = web.post(f"/api/libros/{libro['id']}/pagos/{p['id']}/deshacer")
    assert (r.status_code, r.json()) == (409, {"detail": "En ese pago no hay nada que deshacer"})
    assert web.get(f"/api/libros/{libro['id']}").json() == libro


def test_deshacer_un_repetido_y_un_doble_clic(web: TestClient, libro: Vista) -> None:
    p = next(p for p in libro["pagos"] if p["regla"] == "repetido")
    ruta = f"/api/libros/{libro['id']}/pagos/{p['id']}/deshacer"
    primera, segunda = web.post(ruta), web.post(ruta)
    assert (primera.status_code, segunda.status_code) == (200, 200)
    assert next(q for q in primera.json()["pagos"] if q["id"] == p["id"])["regla"] == "a_mano"
    assert segunda.json() == primera.json()


def test_recuerda_quien_paga_por_quien_y_lo_olvida_si_se_deshace(web: TestClient, libro: Vista) -> None:
    """Se dice una vez que Juan Pérez paga por el restaurante; su siguiente pago ya no se pregunta."""
    ruta = f"/api/libros/{libro['id']}/pagos"
    vista = web.post(ruta, json={"nombre": "Juan Pérez", "importe": 59000}).json()
    primero = pago(vista, "DE JUAN PEREZ")
    assert primero["grupo"] == "decide"
    clave = next(o["clave"] for o in primero["opciones"] if o["facturas"] == ["F001-233"])
    web.post(f"{ruta}/{primero['id']}/decidir", json={"opcion": clave})

    vista = web.post(ruta, json={"nombre": "Juan Pérez", "importe": 35400}).json()
    segundo = next(p for p in vista["pagos"] if p["importe"] == 35400)
    assert (segundo["grupo"], segundo["decidido_por_ti"]) == ("cuadra", False)

    vista = web.post(f"{ruta}/{primero['id']}/deshacer").json()
    assert next(p for p in vista["pagos"] if p["importe"] == 35400)["grupo"] == "decide"


def test_un_pago_de_quien_mira(web: TestClient, libro: Vista) -> None:
    ruta = f"/api/libros/{libro['id']}/pagos"
    vista = web.post(ruta, json={"nombre": "Colegio Los Nogales", "importe": 118000}).json()
    assert pago(vista, "DE COLEGIO LOS NOGALES")["grupo"] == "cuadra"
    assert factura(vista, "F001-236")["grupo"] == "pagada"
    otra_vez = web.post(ruta, json={"nombre": "Colegio Los Nogales", "importe": 118000}).json()
    assert [p["regla"] for p in otra_vez["pagos"] if p["texto"] == "DE COLEGIO LOS NOGALES"] == ["unica", "repetido"]


@pytest.mark.parametrize(
    "cuerpo", [{"nombre": "", "importe": 1}, {"nombre": "Ana", "importe": 0}, {"nombre": "yape", "importe": 5}]
)
def test_un_pago_sin_sentido_se_rechaza(web: TestClient, libro: Vista, cuerpo: Vista) -> None:
    assert web.post(f"/api/libros/{libro['id']}/pagos", json=cuerpo).status_code in (409, 422)


def test_lo_que_no_existe(web: TestClient, libro: Vista) -> None:
    nadie = "00000000-0000-0000-0000-000000000000"
    assert web.get(f"/api/libros/{nadie}").status_code == 404
    assert web.post(f"/api/libros/{libro['id']}/pagos/999/deshacer").status_code == 404
    p = pago(libro, "Juan Per*")
    ruta = f"/api/libros/{libro['id']}/pagos/{p['id']}/decidir"
    assert web.post(ruta, json={"opcion": "F001-236:1:0"}).status_code == 409
    assert web.post(ruta, json={"factura": "F001-231"}).status_code == 409  # ya está pagada
    assert web.get(f"/api/libros/{libro['id']}").json() == libro

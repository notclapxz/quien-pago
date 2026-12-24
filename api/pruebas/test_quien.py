from datetime import date

import pytest

from quien_pago.modelo import Abono, Conocido, Factura, Pago
from quien_pago.quien import Nombre, nombre_en, quien, se_puede_recordar

DIA = date(2026, 11, 10)


def factura(numero: str, cliente: str, doc: str) -> Factura:
    return Factura(numero, cliente, doc, DIA, DIA, 10000)


def banco(texto: str) -> Abono:
    return Abono("b1", "banco", DIA, 10000, texto)


def yape(origen: str, mensaje: str = "") -> Abono:
    return Abono("y1", "yape", DIA, 10000, origen, mensaje=mensaje)


@pytest.mark.parametrize(
    ("texto", "palabras", "cortado"),
    [
        ("DE CONSTRUCTORA LOS AL", ("CONSTRUCTORA", "LOS", "AL"), True),
        ("DE BOTICA SAN GABRIEL", ("BOTICA", "SAN", "GABRIEL"), False),
        ("EFECTIVOJUAN PEREZ QUI", ("JUAN", "PEREZ", "QUI"), True),
        ("EFECTIVO    JUAN PEREZ", ("JUAN", "PEREZ"), False),
        ("ABON PLIN-ROSA QUISPE", ("ROSA", "QUISPE"), False),
        ("Yape Rosa Qui", ("ROSA", "QUI"), False),
    ],
)
def test_nombre_de_la_glosa(texto: str, palabras: tuple[str, ...], cortado: bool) -> None:
    assert nombre_en(banco(texto)) == Nombre(palabras, cortado)


@pytest.mark.parametrize(
    "texto",
    [
        "TRANSF.BCO.INTERBANK",
        "TRANSF.BCO.BBVA",
        "ABON Transf Plin",
        "ABON YAPE",
        "Pago YAPE de 19345",
        "INTERES GANADO",
    ],
)
def test_glosas_que_no_dicen_quien(texto: str) -> None:
    assert nombre_en(banco(texto)) is None
    assert not se_puede_recordar(banco(texto))


@pytest.mark.parametrize(
    ("palabras", "cortado", "cliente", "cabe"),
    [
        (("JOSE", "LUIS", "FLORES"), False, "Jose Luis Torres", False),
        (("ROSA", "QUI"), True, "Quispe Mamani Rosa", True),  # en un RUC 10 los apellidos van primero
        (("ROSA", "QUI"), False, "Rosa Quispe", False),
        (("COMERCIAL", "ANDINA", "SAC"), False, "Comercial Andina E.I.R.L.", False),
        (("COMERCIAL", "ANDINA", "SAC"), False, "COMERCIAL ANDINA SOCIEDAD ANONIMA CERRADA", True),
        (("CONSTRUCTORA", "L"), True, "Constructora Lima S.A.C.", False),  # cabe en muchas
        (("JUAN",), False, "Juan Pérez", False),
        (("ANA", "ANA"), False, "Ana Torres", False),
    ],
)
def test_cabe_en_un_cliente(palabras: tuple[str, ...], cortado: bool, cliente: str, cabe: bool) -> None:
    assert Nombre(palabras, cortado).cabe_en(cliente) is cabe


FACTURAS = [
    factura("F001-231", "Rosa Quispe Mamani", "10990000012"),
    factura("F001-232", "Rosa Quintana Vega", "99000009"),
    factura("B001-231", "Pedro Rojas Luna", "99000002"),
]


def test_el_dni_va_dentro_del_ruc_de_una_persona() -> None:
    q = quien(Pago((banco("EFECTIVO00000099000001"),)), FACTURAS)
    assert q.clientes == {"10990000012"}


def test_un_nombre_que_cabe_en_dos_no_dice_quien() -> None:
    q = quien(Pago((yape("Rosa Qui*"),)), FACTURAS)
    assert len(q.clientes) == 2
    assert not q.seguro


@pytest.mark.parametrize("mensaje", ["pago F001-232", "fact 232", "FACTURA N° 232", "f001 - 00232"])
def test_la_factura_que_nombra_decide_entre_dos_nombres(mensaje: str) -> None:
    q = quien(Pago((yape("Rosa Qui*", mensaje),)), FACTURAS)
    assert q.citadas == {"F001-232"}
    assert q.seguro


def test_un_numero_con_dos_series_se_resuelve_con_el_nombre() -> None:
    assert quien(Pago((yape("Pedro Roj*", "fact 231"),)), FACTURAS).citadas == {"B001-231"}
    assert quien(Pago((yape("Otro Alg*", "fact 231"),)), FACTURAS).cita_perdida


def test_varias_facturas_en_un_mensaje() -> None:
    una = [factura(f"F001-{n}", "Rosa Quispe Mamani", "10990000012") for n in (231, 232, 240)]
    q = quien(Pago((yape("Rosa Qui*", "facturas 231, 232 y 240"),)), una)
    assert q.citadas == {"F001-231", "F001-232", "F001-240"}


@pytest.mark.parametrize("mensaje", ["231", "pago de 231 soles", "factura 15 de noviembre", "gracias"])
def test_un_numero_suelto_no_es_una_factura(mensaje: str) -> None:
    q = quien(Pago((yape("Pedro Roj*", mensaje),)), FACTURAS)
    assert not q.citadas
    assert not q.cita_perdida


def test_si_el_nombre_y_la_factura_se_contradicen_hay_conflicto() -> None:
    assert quien(Pago((yape("Pedro Roj*", "F001-232"),)), FACTURAS).conflicto


def test_lo_que_una_persona_ya_confirmo() -> None:
    q = quien(Pago((yape("Juan Per*"),)), FACTURAS, [Conocido("JUAN PER*", "99000002")])
    assert q.clientes == {"99000002"}


def test_una_pasarela_no_es_un_cliente() -> None:
    assert quien(Pago((banco("DE COMPANIA PERUANA DE"),)), FACTURAS).pasarela == "Niubiz"

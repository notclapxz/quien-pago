"""Lo que tiene que ser verdad con cualquier entrada, no solo con los casos que se me ocurrieron."""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from random import Random

from hypothesis import given, settings
from hypothesis import strategies as st

from quien_pago.modelo import Abono, Cuota, Estado, Factura, Resultado, Veredicto
from quien_pago.motor import cruzar

CORTE = date(2026, 11, 30)
CLIENTES = [
    ("Rosa Quispe Mamani", "99000001"),
    ("Rosa Quintana Vega", "99000002"),
    ("Hotel Mirador S.A.C.", "20999000021"),
]
TEXTOS = [
    "DE ROSA QUISPE",
    "DE ROSA QUINTANA",
    "DE HOTEL MIRADOR",
    "TRANSF.BCO.BBVA",
    "Pago YAPE de 19345",
    "DE JUAN SOTO",
]
ORIGENES = ["Rosa Qui*", "Hotel Mirador", "Juan Sot*"]
PRECIOS = st.sampled_from([5000, 10000, 15000, 20000, 25000, 30000, 38400, 88000, 97000, 100000, 123457])


@st.composite
def facturas(draw: st.DrawFn) -> list[Factura]:
    salen = []
    for i in range(draw(st.integers(1, 7))):
        cliente, doc = draw(st.sampled_from(CLIENTES))
        emision = CORTE - timedelta(days=draw(st.integers(0, 40)))
        total = draw(PRECIOS)
        clase = draw(
            st.sampled_from(["nada", "nada", "detraccion", "retencion", "cuotas", "nota", "anulada", "dolares"])
        )
        vence = emision + timedelta(days=15)
        salen.append(
            Factura(
                f"F001-{i + 1}",
                cliente,
                doc,
                emision,
                vence,
                total,
                moneda="USD" if clase == "dolares" else "PEN",
                detraccion=Decimal(12) if clase == "detraccion" else None,
                retencion=Decimal(3) if clase == "retencion" else None,
                nota_credito=5000 if clase == "nota" else 0,
                anulada=clase == "anulada",
                cuotas=(Cuota(emision, total // 2), Cuota(vence, total - total // 2)) if clase == "cuotas" else (),
            )
        )
    return salen


@st.composite
def abonos(draw: st.DrawFn) -> list[Abono]:
    salen = []
    for i in range(draw(st.integers(1, 8))):
        dia = CORTE - timedelta(days=draw(st.integers(0, 30)))
        if draw(st.booleans()):
            texto = draw(st.sampled_from([*TEXTOS, "EXTORNO"]))
            importe = -draw(PRECIOS) if texto == "EXTORNO" else draw(PRECIOS)
            salen.append(Abono(f"b{i}", "banco", dia, importe, texto))
        else:
            mensaje = draw(st.sampled_from(["", "", "fact 1", "facturas 1 y 2", "fact 99"]))
            salen.append(Abono(f"y{i}", "yape", dia, draw(PRECIOS), draw(st.sampled_from(ORIGENES)), mensaje=mensaje))
    return salen


def cuadra(r: Resultado) -> None:
    """Ningún céntimo está en dos sitios."""
    en_factura: Counter[str] = Counter()
    for d in r.pagos:
        assert sum(p.del_pago for p in d.partes) <= d.pago.importe
        assert all(p.del_pago > 0 and p.descontado >= 0 for p in d.partes)
        for o in d.opciones:
            assert sum(p.del_pago for p in o.partes) <= d.pago.importe
        for p in d.partes:
            en_factura[p.factura] += p.a_la_factura + p.descontado
    for f in r.facturas:
        debe = f.factura.total - f.factura.nota_credito
        assert en_factura[f.factura.numero] <= (0 if f.factura.anulada else debe)
        assert (f.estado is Estado.PAGADA) == (en_factura[f.factura.numero] == debe and not f.factura.anulada)


@given(facturas(), abonos(), st.randoms(use_true_random=False))
@settings(max_examples=400, deadline=None)
def test_el_orden_no_cambia_nada_y_todo_cuadra(fs: list[Factura], abs_: list[Abono], azar: Random) -> None:
    r = cruzar(fs, abs_, CORTE)
    cuadra(r)
    assert cruzar(azar.sample(fs, len(fs)), azar.sample(abs_, len(abs_)), CORTE) == r


@given(facturas(), abonos())
@settings(max_examples=400, deadline=None)
def test_cada_fila_que_entra_esta_en_un_pago_y_solo_en_uno(fs: list[Factura], abs_: list[Abono]) -> None:
    ids = Counter(f.id for d in cruzar(fs, abs_, CORTE).pagos for f in d.pago.filas)
    assert ids == Counter(a.id for a in abs_ if a.importe > 0)


@given(facturas(), abonos())
@settings(max_examples=400, deadline=None)
def test_otra_factura_que_tambien_encaja_nunca_convierte_una_pregunta_en_un_cruce(
    fs: list[Factura], abs_: list[Abono]
) -> None:
    """Con más donde elegir no se puede estar más seguro. Se añade una gemela de otro importe exacto del mismo pago."""
    antes = {d.pago.id: d for d in cruzar(fs, abs_, CORTE).pagos}
    for d in antes.values():
        if d.veredicto is Veredicto.PREGUNTA and d.regla == "varias":
            doc = next(f for f in fs if f.numero == d.opciones[0].partes[0].factura)
            nueva = Factura("F001-900", doc.cliente, doc.doc, date(2026, 9, 1), date(2026, 9, 2), d.pago.importe)
            despues = {x.pago.id: x for x in cruzar([*fs, nueva], abs_, CORTE).pagos}
            otra = despues[d.pago.id]
            assert otra.veredicto is not Veredicto.CRUZA or otra.partes != d.partes

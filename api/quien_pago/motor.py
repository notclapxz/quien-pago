"""Decide qué pago paga qué factura, y qué se le pregunta a una persona.

Cruza solo si se sabe quién paga, el importe es exacto y no hay otra explicación igual de buena. Se mira todo a la vez
antes de aplicar nada, así que el orden de los archivos no cambia el resultado.
"""

from collections.abc import Iterable
from datetime import date

from quien_pago.cruces import cruzar_lo_seguro
from quien_pago.esperado import Cuenta
from quien_pago.estados import estado_de
from quien_pago.mesa import Mesa
from quien_pago.modelo import Abono, Ajustes, Conocido, DecisionPago, Factura, Hecha, Resultado, Veredicto
from quien_pago.preguntas import cruzar_sin_nombre, marcar_repetidos, preguntar
from quien_pago.quien import quien
from quien_pago.unir import unir


def cruzar(
    facturas: Iterable[Factura],
    abonos: Iterable[Abono],
    corte: date,
    conocidos: Iterable[Conocido] = (),
    hechas: Iterable[Hecha] = (),
    a_mano: Iterable[str] = (),
    ajustes: Ajustes | None = None,
) -> Resultado:
    lista = sorted(facturas, key=lambda f: (f.vence, f.emision, f.numero))
    pagos = unir(abonos)
    conocidos = tuple(conocidos)
    mesa = Mesa(
        facturas={f.numero: f for f in lista},
        cuentas={f.numero: Cuenta(f) for f in lista},
        pagos=pagos,
        quienes={p.id: quien(p, lista, conocidos) for p in pagos},
        ajustes=ajustes or Ajustes(),
        corte=corte,
        a_mano=frozenset(a_mano),
    )
    por_id = {p.id: p for p in pagos}
    for h in hechas:
        veredicto = Veredicto.CRUZA if h.partes else Veredicto.SIN_FACTURA
        mesa.aplicar(DecisionPago(por_id[h.pago], veredicto, h.frase, "persona", h.partes))

    cruzar_lo_seguro(mesa)
    marcar_repetidos(mesa)
    if mesa.ajustes.sin_nombre_si_solo_encaja_una:
        cruzar_sin_nombre(mesa)
    preguntas = [preguntar(mesa, p) for p in mesa.sueltos]
    dudas = [d for d in preguntas if d.veredicto in (Veredicto.PREGUNTA, Veredicto.NO_COMPLETA)]
    decididos = {**mesa.hecho, **{d.pago.id: d for d in preguntas}}
    return Resultado(
        pagos=tuple(decididos[p.id] for p in pagos),
        facturas=tuple(estado_de(mesa, mesa.cuentas[f.numero], dudas) for f in lista),
    )

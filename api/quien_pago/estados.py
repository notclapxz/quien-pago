"""Cómo queda cada factura después de cruzar."""

from collections.abc import Sequence

from quien_pago.dinero import escribir
from quien_pago.esperado import Cuenta
from quien_pago.mesa import Mesa, descuento
from quien_pago.modelo import DecisionFactura, DecisionPago, Estado
from quien_pago.textos import dia


def _podria_ser_de(mesa: Mesa, decision: DecisionPago, cuenta: Cuenta) -> bool:
    """Si ese pago por decidir podría ser de esta factura."""
    f, pago = cuenta.factura, decision.pago
    if any(p.factura == f.numero for o in decision.opciones for p in o.partes):
        return True
    if f.emision > pago.fecha or f.moneda != pago.moneda:
        return False
    clientes = mesa.quienes[pago.id].clientes
    return f.doc in clientes if clientes else pago.importe <= cuenta.pendiente


def estado_de(mesa: Mesa, cuenta: Cuenta, dudas: Sequence[DecisionPago]) -> DecisionFactura:
    f = cuenta.factura
    if f.anulada:
        return DecisionFactura(f, Estado.ANULADA, 0, "Está anulada: no se cobra.")
    if cuenta.pendiente == 0:
        menos = f", menos {escribir(cuenta.descontado, f.moneda)} de {descuento(f)}" if cuenta.descontado else ""
        return DecisionFactura(f, Estado.PAGADA, 0, f"Pagada{menos}.")
    falta = cuenta.por_llegar
    posibles = [d for d in dudas if _podria_ser_de(mesa, d, cuenta)]
    if posibles:
        frase = "Hay un pago por aclarar que podría ser suyo: míralo antes de reclamarle."
        if len(posibles) > 1:
            frase = f"Hay {len(posibles)} pagos por aclarar que podrían ser suyos: míralos antes de reclamarle."
        return DecisionFactura(f, Estado.EN_DUDA, falta, frase)
    if cuenta.cobrado:
        return DecisionFactura(f, Estado.A_MEDIAS, falta, f"Faltan {escribir(falta, f.moneda)}.")
    dias = (mesa.corte - f.vence).days
    plazo = (
        f"Venció hace {dias} {'día' if dias == 1 else 'días'}"
        if dias > 0
        else "Vence hoy"
        if dias == 0
        else f"Vence el {dia(f.vence)}"
    )
    return DecisionFactura(f, Estado.SIN_PAGO, falta, f"{plazo} y no encontré su pago.")

"""Cómo queda cada factura después de cruzar."""

from collections.abc import Sequence
from datetime import date

from quien_pago.dinero import escribir
from quien_pago.esperado import Cuenta
from quien_pago.mesa import Mesa, descuento
from quien_pago.modelo import DecisionFactura, DecisionPago, Estado, Factura
from quien_pago.textos import dia


def _es_opcion(decision: DecisionPago, cuenta: Cuenta) -> bool:
    return any(p.factura == cuenta.factura.numero for o in decision.opciones for p in o.partes)


def _cabria(mesa: Mesa, decision: DecisionPago, cuenta: Cuenta) -> bool:
    """Si ese pago por aclarar podría ser de esta factura aunque no sea una de sus opciones."""
    f, pago = cuenta.factura, decision.pago
    if f.emision > pago.fecha or f.moneda != pago.moneda:
        return False
    clientes = mesa.quienes[pago.id].clientes
    # Sin saber quién paga puede ser suyo entero, una parte o junto con otras. Y hay quien paga por otro.
    return not clientes or f.doc in clientes or any(n.importe == pago.importe for n in cuenta.netos)


def _plazo(corte: date, factura: Factura) -> str:
    dias = (corte - factura.vence).days
    if dias > 0:
        return f"Venció hace {dias} {'día' if dias == 1 else 'días'}"
    return f"Vence el {dia(factura.vence)}" if dias else "Vence hoy"


def estado_de(mesa: Mesa, cuenta: Cuenta, dudas: Sequence[DecisionPago]) -> DecisionFactura:
    """«Sin pago» se afirma solo si no queda dinero por aclarar que pudiera ser suyo."""
    f = cuenta.factura
    if f.anulada:
        return DecisionFactura(f, Estado.ANULADA, 0, "Está anulada: no se cobra.")
    if cuenta.debe == 0:
        return DecisionFactura(f, Estado.PAGADA, 0, "La nota de crédito la dejó en cero.")
    if cuenta.pendiente == 0:
        menos = f", menos {escribir(cuenta.descontado, f.moneda)} de {descuento(f)}" if cuenta.descontado else ""
        return DecisionFactura(f, Estado.PAGADA, 0, f"Pagada{menos}.")
    falta = cuenta.por_llegar
    opciones = sum(_es_opcion(d, cuenta) for d in dudas)
    if opciones:
        frase = "Hay un pago por aclarar que podría ser suyo."
        if opciones > 1:
            frase = f"Hay {opciones} pagos por aclarar que podrían ser suyos."
        return DecisionFactura(f, Estado.EN_DUDA, falta, frase)
    queda = f"Faltan {escribir(falta, f.moneda)}"
    frase = f"{queda}. {_plazo(mesa.corte, f)}" if cuenta.cobrado else f"{_plazo(mesa.corte, f)} y no encontré su pago"
    if any(_cabria(mesa, d, cuenta) for d in dudas):
        return DecisionFactura(f, Estado.EN_DUDA, falta, f"{frase}. Antes de reclamarle, aclara el dinero sin dueño.")
    return DecisionFactura(f, Estado.A_MEDIAS if cuenta.cobrado else Estado.SIN_PAGO, falta, f"{frase}.")

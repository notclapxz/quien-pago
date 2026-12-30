"""Por qué se juntó un pago con su factura, dicho en las tres cosas que miraría una persona: nombre, monto y fecha."""

from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel

from quien_pago.dinero import escribir
from quien_pago.mesa import descuento
from quien_pago.modelo import DecisionPago, Factura, Pago, Parte
from quien_pago.quien import como_se_supo


class Porque(BaseModel):
    nombre: str
    monto: str
    fecha: str


def porque(d: DecisionPago, suyas: Sequence[Factura], todas: Sequence[Factura]) -> Porque | None:
    """Nada si no paga ninguna o si lo decidió una persona: ahí el motivo es suyo."""
    if not suyas or d.regla == "persona":
        return None
    return Porque(
        nombre=como_se_supo(d.pago, suyas[0], todas),
        monto=_monto(d.pago, d.partes, suyas),
        fecha=_fecha(d.pago.fecha, suyas),
    )


def _monto(pago: Pago, partes: Sequence[Parte], suyas: Sequence[Factura]) -> str:
    descontado = sum(p.descontado for p in partes)
    menos = f", menos {escribir(descontado, pago.moneda)} de {descuento(suyas[0])}" if descontado else ""
    if len(suyas) > 1:
        return " + ".join(escribir(p.a_la_factura + p.descontado, pago.moneda) for p in partes) + menos
    parte, f = partes[0], suyas[0]
    total = f.total - f.nota_credito
    if parte.a_la_factura + parte.descontado == total:
        if descontado:
            return f"{escribir(total, f.moneda)} de la factura{menos}"
        return "Igual que la factura, ya restada su nota de crédito" if f.nota_credito else "Igual que la factura"
    if any(c.importe == parte.a_la_factura for c in f.cuotas):
        return f"Justo una de sus {len(f.cuotas)} cuotas"
    return f"Una parte de los {escribir(total, f.moneda)}{menos}"


def _dias(n: int) -> str:
    return f"{n} {'día' if n == 1 else 'días'}"


def _fecha(llego: date, suyas: Sequence[Factura]) -> str:
    if len(suyas) > 1:
        return f"Después de emitir las {len(suyas)}"
    f = suyas[0]
    if llego == f.emision:
        return "El mismo día que la emitiste"
    tarde = (llego - f.vence).days
    plazo = f"{_dias(tarde)} tarde" if tarde > 0 else "a tiempo" if tarde else "el día que vencía"
    return f"{_dias((llego - f.emision).days)} después de emitirla, {plazo}"

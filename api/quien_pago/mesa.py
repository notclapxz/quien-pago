"""Lo que hay encima de la mesa mientras se decide: las facturas, los pagos y lo ya aplicado."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from quien_pago.esperado import Cuenta
from quien_pago.modelo import Ajustes, DecisionPago, Factura, Pago
from quien_pago.quien import Quien


@dataclass
class Mesa:
    facturas: dict[str, Factura]
    cuentas: dict[str, Cuenta]
    pagos: list[Pago]
    quienes: dict[str, Quien]
    ajustes: Ajustes
    corte: date
    hecho: dict[str, DecisionPago] = field(default_factory=dict)

    @property
    def sueltos(self) -> list[Pago]:
        return [p for p in self.pagos if p.id not in self.hecho]

    def abiertas(self, pago: Pago, clientes: Iterable[str] | None = None, moneda: str | None = None) -> list[Cuenta]:
        """Las facturas sin pagar que ya existían ese día, de esos clientes o de todos; la más antigua primero."""
        suyas = None if clientes is None else set(clientes)
        return sorted(
            (
                c
                for c in self.cuentas.values()
                if c.pendiente > 0
                and c.factura.moneda == (moneda or pago.moneda)
                and c.factura.emision <= pago.fecha
                and (suyas is None or c.factura.doc in suyas)
            ),
            key=lambda c: c.antiguedad,
        )

    def aplicar(self, decision: DecisionPago) -> None:
        self.hecho[decision.pago.id] = decision
        for parte in decision.partes:
            self.cuentas[parte.factura] = self.cuentas[parte.factura].aplicar(parte.a_la_factura, parte.descontado)

    def deshacer(self, decision: DecisionPago) -> None:
        del self.hecho[decision.pago.id]
        for parte in decision.partes:
            self.cuentas[parte.factura] = self.cuentas[parte.factura].aplicar(-parte.a_la_factura, -parte.descontado)


def apto(mesa: Mesa, pago: Pago) -> bool:
    return not (pago.devuelto or pago.quiza_devuelto or pago.quiza_repetida) and mesa.quienes[pago.id].seguro


def descuento(factura: Factura) -> str:
    return "detracción" if factura.detraccion else "retención"

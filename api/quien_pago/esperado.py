"""Cuánto debería llegar por una factura, según lo que ella misma declara."""

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from quien_pago.dinero import porcentaje, porcentaje_en_soles_enteros
from quien_pago.modelo import Factura


class Estilo(StrEnum):
    """Cómo paga. Quien paga varias juntas las paga todas igual."""

    NETO = "neto"  # menos lo que la factura dice que se descuenta
    NETO_REDONDO = "neto_redondo"  # lo mismo, con el depósito de la detracción en soles enteros
    CUOTA = "cuota"
    ENTERO = "entero"


@dataclass(frozen=True, slots=True)
class Neto:
    importe: int
    descontado: int
    estilo: Estilo


@dataclass(frozen=True, slots=True)
class Cuenta:
    """Una factura y lo que ya se le aplicó. Cada céntimo está en un sitio: llegó, se descontó o falta."""

    factura: Factura
    cobrado: int = 0
    descontado: int = 0

    @property
    def debe(self) -> int:
        return self.factura.total - self.factura.nota_credito

    @property
    def pendiente(self) -> int:
        return 0 if self.factura.anulada else self.debe - self.cobrado - self.descontado

    @property
    def descuento(self) -> int:
        """Lo que falta descontar. La detracción va entera una sola vez, aunque se pague por partes."""
        pct = self.factura.detraccion or self.factura.retencion
        return porcentaje(self.debe, pct) if pct and not self.descontado else 0

    @property
    def por_llegar(self) -> int:
        """Lo que falta ver en el banco si el cliente cumple."""
        return max(self.pendiente - self.descuento, 0)

    @property
    def netos(self) -> tuple[Neto, ...]:
        """Los importes que dicen algo exacto de esta factura, del más esperable al menos."""
        vistos: dict[int, Neto] = {}
        for neto in self._netos():
            if neto.importe > 0:
                vistos.setdefault(neto.importe, neto)
        return tuple(vistos.values())

    def _netos(self) -> Iterator[Neto]:
        f = self.factura
        if self.pendiente <= 0:
            return
        yield Neto(self.pendiente - self.descuento, self.descuento, Estilo.NETO)
        if f.detraccion and f.moneda == "PEN" and self.descuento:
            redondo = porcentaje_en_soles_enteros(self.debe, f.detraccion)
            yield Neto(self.pendiente - redondo, redondo, Estilo.NETO_REDONDO)
        suma = 0
        for cuota in sorted(f.cuotas, key=lambda c: c.vence):
            suma += cuota.importe
            llega = suma - self.cobrado
            if 0 < llega < self.pendiente - self.descuento:
                yield Neto(llega, 0, Estilo.CUOTA)
        yield Neto(self.pendiente, 0, Estilo.ENTERO)

    def neto(self, estilo: Estilo) -> Neto:
        """El importe con ese estilo. Una factura sin descuentos ni cuotas se paga igual de todas las maneras."""
        for neto in self._netos():
            if neto.estilo == estilo:
                return neto
        return Neto(self.pendiente - self.descuento, self.descuento, Estilo.NETO)

    def aplicar(self, a_la_factura: int, descontado: int) -> "Cuenta":
        return Cuenta(self.factura, self.cobrado + a_la_factura, self.descontado + descontado)

    @property
    def antiguedad(self) -> tuple[object, ...]:
        return self.factura.vence, self.factura.emision, self.factura.numero

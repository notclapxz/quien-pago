"""Qué facturas explican un importe, exacto al céntimo."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import combinations

from quien_pago.esperado import Cuenta, Estilo, Neto
from quien_pago.modelo import Pago, Parte

# Con pocas facturas se prueban grupos grandes. Con muchas, casi cualquier importe sale de alguna suma: buscar más solo
# encuentra casualidades.
POCAS = 12
GRUPO_CON_POCAS = 6
GRUPO_CON_MUCHAS = 3
PAGOS_JUNTOS = 4


@dataclass(frozen=True, slots=True)
class Explicacion:
    partes: tuple[Parte, ...]
    con_sentido: bool  # una sola, todas, todas las vencidas o las más antiguas: no es una suma cualquiera

    @property
    def facturas(self) -> frozenset[str]:
        return frozenset(p.factura for p in self.partes)


def poco_comun(importe: int) -> bool:
    """S/ 5,192.00 dice algo; S/ 1,500.00 sale de muchas sumas."""
    return len(str(importe).rstrip("0")) >= 4


def _iguales(cuenta: Cuenta) -> tuple[object, ...]:
    """Dos facturas con la misma huella son intercambiables: mismo cliente y mismos importes posibles."""
    # Una a medio pagar no es igual que una entera, aunque ahora les falte lo mismo.
    return cuenta.factura.doc, cuenta.factura.moneda, cuenta.cobrado > 0, cuenta.pendiente, cuenta.netos


def _parte(cuenta: Cuenta, neto: Neto) -> Parte:
    return Parte(cuenta.factura.numero, neto.importe, neto.importe, neto.descontado)


def _grupos(importe: int, cuentas: Sequence[Cuenta], estilo: Estilo, tope: int) -> Iterator[tuple[int, ...]]:
    netos = [c.neto(estilo).importe for c in cuentas]
    huellas = [_iguales(c) for c in cuentas]

    def seguir(desde: int, falta: int, elegidas: tuple[int, ...]) -> Iterator[tuple[int, ...]]:
        if falta == 0:
            if len(elegidas) > 1:
                yield elegidas
            return
        if len(elegidas) == tope:
            return
        saltadas = set()
        for i in range(desde, len(cuentas)):
            # Entre iguales se toma siempre la más antigua: saltarse una y coger su gemela es la misma explicación.
            if huellas[i] in saltadas:
                continue
            if netos[i] <= falta:
                yield from seguir(i + 1, falta - netos[i], (*elegidas, i))
            saltadas.add(huellas[i])

    yield from seguir(0, importe, ())


def explicaciones(
    importe: int, dia: date, abiertas: Sequence[Cuenta], solo: frozenset[str] = frozenset()
) -> list[Explicacion]:
    """Las facturas de un cliente que suman justo ese importe. «solo» son las que nombró quien paga."""
    cuentas = sorted((c for c in abiertas if c.pendiente > 0), key=lambda c: c.antiguedad)
    if solo:
        cuentas = [c for c in cuentas if c.factura.numero in solo]
    # Las mismas facturas con otro reparto de céntimos no son otra explicación: vale la primera, la más esperable.
    halladas: dict[frozenset[str], Explicacion] = {}

    def anotar(partes: Sequence[Parte], con_sentido: bool) -> None:
        nueva = Explicacion(tuple(partes), con_sentido)
        halladas.setdefault(nueva.facturas, nueva)

    vistas = set()
    for c in cuentas:
        if (huella := _iguales(c)) in vistas:
            continue
        vistas.add(huella)
        for neto in c.netos:
            if neto.importe == importe:
                anotar([_parte(c, neto)], True)

    if len(cuentas) > 1:
        vencidas = [i for i, c in enumerate(cuentas) if c.factura.vence <= dia]
        con_sentido = {tuple(range(k)) for k in range(2, len(cuentas) + 1)} | {tuple(vencidas)}
        tope = GRUPO_CON_POCAS if len(cuentas) <= POCAS else GRUPO_CON_MUCHAS
        for estilo in Estilo:
            netos = [c.neto(estilo) for c in cuentas]
            for grupo in con_sentido:
                if len(grupo) > 1 and sum(netos[i].importe for i in grupo) == importe:
                    anotar([_parte(cuentas[i], netos[i]) for i in grupo], True)
            for elegidas in _grupos(importe, cuentas, estilo, tope):
                anotar([_parte(cuentas[i], netos[i]) for i in elegidas], elegidas in con_sentido)
    if solo:
        # Nombró varias: valen las que las cubren todas, y si no hay, ninguna.
        return [e for e in halladas.values() if e.facturas == solo]
    return list(halladas.values())


def entre_varios(pagos: Sequence[Pago], cuenta: Cuenta) -> Iterator[tuple[Pago, ...]]:
    """Los grupos de pagos que juntos completan una factura."""
    netos = {n.importe for n in cuenta.netos if n.estilo is not Estilo.CUOTA}
    for cuantos in range(2, PAGOS_JUNTOS + 1):
        for grupo in combinations(pagos, cuantos):
            if sum(p.importe for p in grupo) in netos:
                yield grupo

"""Lo que se cruza sin preguntar: se sabe quién paga, el importe es exacto y no hay otra explicación."""

from collections import defaultdict
from dataclasses import dataclass

from quien_pago.dinero import escribir
from quien_pago.esperado import CASI, Cuenta
from quien_pago.explicar import Explicacion, entre_varios, explicaciones, poco_comun
from quien_pago.mesa import Mesa, apto, descuento
from quien_pago.modelo import (
    DecisionPago,
    Pago,
    Parte,
    Veredicto,
)
from quien_pago.textos import dia


@dataclass(frozen=True, slots=True)
class _Propuesta:
    pagos: tuple[Pago, ...]
    explicacion: Explicacion  # las partes de todos los pagos juntos
    regla: str


def _exactas(mesa: Mesa, pago: Pago) -> list[Explicacion]:
    """Las explicaciones exactas con el cliente que se sabe que paga."""
    q = mesa.quienes[pago.id]
    abiertas = mesa.abiertas(pago, q.clientes)
    if q.citadas:
        if nombradas := explicaciones(pago.importe, pago.fecha, abiertas, q.citadas):
            return nombradas
        return [e for e in explicaciones(pago.importe, pago.fecha, abiertas) if e.facturas > q.citadas]
    return explicaciones(pago.importe, pago.fecha, abiertas)


def _pudo_pagarla(mesa: Mesa, otro: Pago, cuenta: Cuenta, hay_gemela: bool) -> bool:
    """Si un pago sin aclarar pudo ir a esa factura: entera o, si es del mismo cliente, una parte."""
    q = mesa.quienes[otro.id]
    if any(mesa.cuentas[n].pendiente for n in q.citadas):
        return cuenta.factura.numero in q.citadas
    # El que nombra una factura anulada o ya pagada se queda sin aclarar aunque su importe calce con otra.
    if apto(mesa, otro) and _exactas(mesa, otro) and not q.citadas:
        return False
    if q.clientes == {cuenta.factura.doc}:
        return otro.importe <= cuenta.pendiente
    # Aunque el nombre sea de otro cliente: hay quien paga por otro.
    return cuenta.se_parece(otro.importe) or (hay_gemela and abs(cuenta.por_llegar - 2 * otro.importe) <= CASI)


def otra_lectura(mesa: Mesa, pago: Pago, facturas: frozenset[str]) -> str:
    """Por qué un importe exacto no basta para cruzar solo, aunque ninguna otra factura calce."""
    q = mesa.quienes[pago.id]
    if q.citadas:
        return ""
    for c in mesa.abiertas(pago, q.clientes):
        if c.factura.numero not in facturas and c.por_llegar == 2 * pago.importe:
            return f"Calza con una factura, pero también es justo la mitad de la {c.factura.numero}."
    for numero in facturas:
        cuenta = mesa.cuentas[numero]
        hay_gemela = any(
            c.netos == cuenta.netos and c.factura.numero not in facturas for c in mesa.abiertas(pago, q.clientes)
        )
        for otro in mesa.sueltos:
            if (
                otro.cuando < pago.cuando
                and not otro.devuelto
                and otro.moneda == pago.moneda
                and otro.fecha >= cuenta.factura.emision
                and _pudo_pagarla(mesa, otro, cuenta, hay_gemela)
            ):
                return (
                    f"Calza con la {numero}, pero el {dia(otro.fecha)} llegó otro pago sin aclarar que también "
                    "podría ser de esa factura."
                )
    return ""


def _hay_iguales(mesa: Mesa, pago: Pago, explicacion: Explicacion) -> bool:
    """Si la factura elegida tiene una gemela, y quien paga no dijo cuál."""
    if mesa.quienes[pago.id].citadas:
        return False
    abiertas = mesa.abiertas(pago, mesa.quienes[pago.id].clientes)
    elegidas = [c for c in abiertas if c.factura.numero in explicacion.facturas]
    otras = [c for c in abiertas if c.factura.numero not in explicacion.facturas]
    return any(a.netos == b.netos for a in elegidas for b in otras)


def _propuestas(mesa: Mesa) -> list[_Propuesta]:
    """Lo que hoy tiene una sola explicación, mirando cada pago por su cuenta."""
    salen: list[_Propuesta] = []
    sin_explicar: dict[str, list[Pago]] = defaultdict(list)
    for pago in mesa.sueltos:
        if not apto(mesa, pago):
            continue
        q = mesa.quienes[pago.id]
        exactas = _exactas(mesa, pago)
        if not exactas and (parecida := _por_centimos(mesa, pago)) is not None:
            salen.append(_Propuesta((pago,), parecida, "centimos"))
            continue
        if not exactas:
            if not q.citadas:
                sin_explicar[next(iter(q.clientes))].append(pago)
            elif (nombrada := _a_cuenta(mesa, pago)) is not None:
                salen.append(_Propuesta((pago,), nombrada, "a_cuenta"))
            continue
        if len(exactas) > 1:
            continue
        unica = exactas[0]
        if not (unica.con_sentido or poco_comun(pago.importe) or q.citadas):
            continue
        if otra_lectura(mesa, pago, unica.facturas):
            continue
        if not mesa.ajustes.entre_iguales_la_mas_antigua and _hay_iguales(mesa, pago, unica):
            continue
        salen.append(_Propuesta((pago,), unica, "factura_citada" if q.citadas else "unica"))
    for doc, pagos in sin_explicar.items():
        salen += _en_partes(mesa, doc, pagos)
    return salen


def _a_cuenta(mesa: Mesa, pago: Pago) -> Explicacion | None:
    """Nombró una factura y pagó menos: es un pago a cuenta de esa, porque lo dice quien paga (Código Civil, 1256)."""
    citadas = mesa.quienes[pago.id].citadas
    if len(citadas) != 1:
        return None
    cuenta = mesa.cuentas[next(iter(citadas))]
    f = cuenta.factura
    if f.moneda != pago.moneda or f.emision > pago.fecha or not 0 < pago.importe < cuenta.por_llegar:
        return None
    return Explicacion((Parte(f.numero, pago.importe, pago.importe),), True)


def _por_centimos(mesa: Mesa, pago: Pago) -> Explicacion | None:
    """Si quien usa el programa lo permite: una sola factura que se queda a unos céntimos."""
    tolerancia = mesa.ajustes.centimos_de_tolerancia
    if not tolerancia:
        return None
    cerca: dict[str, Parte] = {}
    for c in mesa.abiertas(pago, mesa.quienes[pago.id].clientes):
        for neto in c.netos:
            if abs(neto.importe - pago.importe) <= tolerancia:
                pone = min(neto.importe, pago.importe)
                cerca.setdefault(c.factura.numero, Parte(c.factura.numero, pone, pone, neto.descontado))
    return Explicacion(tuple(cerca.values()), True) if len(cerca) == 1 else None


def _en_partes(mesa: Mesa, doc: str, pagos: list[Pago]) -> list[_Propuesta]:
    """Varios pagos de un cliente que juntos completan una factura, si solo hay una manera."""
    halladas: list[tuple[tuple[Pago, ...], Cuenta]] = []
    vistas: set[tuple[object, ...]] = set()
    abiertas = [c for c in mesa.cuentas.values() if c.factura.doc == doc and c.pendiente > 0]
    for cuenta in sorted(abiertas, key=lambda c: c.antiguedad):
        if (huella := (cuenta.factura.moneda, cuenta.netos)) in vistas:
            continue
        vistas.add(huella)
        validos = [p for p in pagos if p.moneda == cuenta.factura.moneda and p.fecha >= cuenta.factura.emision]
        halladas += [(grupo, cuenta) for grupo in entre_varios(validos[:12], cuenta)]
    if len(halladas) != 1:
        return []
    grupo, cuenta = halladas[0]
    if not (poco_comun(sum(p.importe for p in grupo)) or (len(abiertas) == 1 and len(grupo) == len(pagos))):
        return []
    total = sum(p.importe for p in grupo)
    neto = next(n for n in cuenta.netos if n.importe == total)
    # El último pago, que es el que la completa, carga con lo descontado.
    partes = tuple(
        Parte(cuenta.factura.numero, p.importe, p.importe, neto.descontado if p is grupo[-1] else 0) for p in grupo
    )
    return [_Propuesta(grupo, Explicacion(partes, True), "en_partes")]


def _sin_choques(mesa: Mesa, propuestas: list[_Propuesta]) -> list[_Propuesta]:
    """Quita las que quieren la misma factura. Si son pagos iguales, o cuotas, el primero que llegó va delante."""
    quieren: dict[str, list[_Propuesta]] = defaultdict(list)
    for p in propuestas:
        for numero in p.explicacion.facturas:
            quieren[numero].append(p)

    def gana(p: _Propuesta) -> bool:
        for numero in p.explicacion.facturas:
            rivales = [r for r in quieren[numero] if r is not p]
            if not rivales:
                continue
            en_cuotas = bool(mesa.facturas[numero].cuotas)
            iguales = all(r.pagos[0].importe == p.pagos[0].importe for r in rivales)
            if any(len(r.pagos) != 1 for r in (p, *rivales)) or not (iguales or en_cuotas):
                return _caben_todas(mesa, numero, quieren[numero])
            # Quien nombró la factura va delante del que no dijo nada.
            orden = [(r.regla == "unica", r.pagos[0].cuando) for r in rivales]
            if (p.regla == "unica", p.pagos[0].cuando) > min(orden):
                return False
        return True

    return [p for p in propuestas if gana(p)]


def _caben_todas(mesa: Mesa, numero: str, propuestas: list[_Propuesta]) -> bool:
    """Varios pagos a cuenta de la misma factura no chocan mientras no pasen de lo que vale."""
    piden = sum(q.a_la_factura + q.descontado for p in propuestas for q in p.explicacion.partes if q.factura == numero)
    return all(p.regla == "a_cuenta" for p in propuestas) and piden <= mesa.cuentas[numero].pendiente


def cruzar_lo_seguro(mesa: Mesa) -> None:
    while True:
        # Primero lo que dice quien paga; lo deducido, con lo que quede.
        propuestas = _propuestas(mesa)
        dichas = [p for p in propuestas if p.regla in ("factura_citada", "a_cuenta")]
        elegidas = _sin_choques(mesa, dichas) or _sin_choques(mesa, [p for p in propuestas if p not in dichas])
        if not elegidas:
            return
        for propuesta in elegidas:
            for i, pago in enumerate(propuesta.pagos):
                partes = propuesta.explicacion.partes
                suyas = (partes[i],) if propuesta.regla == "en_partes" else partes
                frase = _frase_cruce(mesa, pago, propuesta)
                mesa.aplicar(DecisionPago(pago, Veredicto.CRUZA, frase, propuesta.regla, suyas))


def _frase_cruce(mesa: Mesa, pago: Pago, propuesta: _Propuesta) -> str:
    partes = propuesta.explicacion.partes
    moneda = pago.moneda
    descontado = sum(p.descontado for p in partes)
    factura = mesa.facturas[partes[0].factura]
    menos = f", menos {escribir(descontado, moneda)} de {descuento(factura)}" if descontado else ""
    if propuesta.regla == "a_cuenta":
        falta = mesa.cuentas[factura.numero].por_llegar - pago.importe
        return f"Pagó una parte de la {factura.numero}; faltan {escribir(falta, moneda)}."
    if propuesta.regla == "centimos":
        return f"El importe se queda a unos céntimos{menos}."
    if propuesta.regla == "en_partes":
        return f"Con {len(propuesta.pagos)} pagos completó la {factura.numero}{menos}."
    if len(partes) > 1:
        return f"Pagó {len(partes)} facturas juntas{menos}."
    cuenta = mesa.cuentas[factura.numero]
    if not descontado and cuenta.descuento and partes[0].a_la_factura == cuenta.pendiente:
        if factura.detraccion:
            return (
                f"Pagó el total sin descontar la detracción: los {escribir(cuenta.descuento, moneda)} "
                "te toca depositarlos a ti."
            )
        return "Pagó el total, sin descontar la retención."
    if not descontado and partes[0].a_la_factura < cuenta.pendiente:
        return f"Pagó una cuota; faltan {escribir(cuenta.por_llegar - partes[0].a_la_factura, moneda)}."
    dijo = "Nombró la factura y el" if propuesta.regla == "factura_citada" else "El"
    return f"{dijo} importe es exacto{menos}."

"""Lo que no se cruza solo: qué se le dice a la persona y qué opciones se le dan."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal

from quien_pago.cruces import otra_lectura
from quien_pago.dinero import SIMBOLO, escribir, porcentaje
from quien_pago.esperado import CASI, NO_DECLARADOS, Cuenta
from quien_pago.explicar import explicaciones, poco_comun
from quien_pago.mesa import Mesa, apto
from quien_pago.modelo import (
    DecisionPago,
    Opcion,
    Pago,
    Parte,
    Veredicto,
)
from quien_pago.quien import Quien
from quien_pago.textos import dia

DIAS_REPETIDO = 10
OPCIONES = 6
CAMBIO = (Decimal("3.0"), Decimal("4.5"))  # soles por dólar que se dan por posibles al proponer


def _opcion(partes: Sequence[Parte], nota: str = "") -> Opcion:
    return Opcion(tuple(partes), nota)


def _parciales(mesa: Mesa, pago: Pago, cuentas: Sequence[Cuenta]) -> list[Opcion]:
    """Cuando el importe no cierra: a la más antigua primero (Código Civil, 1259), o a una sola."""
    salen = []
    queda = pago.importe
    partes = []
    for c in cuentas:
        if queda <= 0:
            break
        pone = min(queda, c.por_llegar)
        if pone <= 0:
            continue
        partes.append(Parte(c.factura.numero, pone, pone, c.descuento if pone == c.por_llegar else 0))
        queda -= pone
    if partes:
        nota = f"sobran {escribir(queda, pago.moneda)}" if queda else "empezando por la más antigua"
        salen.append(_opcion(partes, nota if queda or len(partes) > 1 or len(cuentas) > 1 else "a cuenta"))
    for c in cuentas:
        if pago.importe < c.por_llegar:
            falta = escribir(c.por_llegar - pago.importe, pago.moneda)
            salen.append(_opcion([Parte(c.factura.numero, pago.importe, pago.importe)], f"faltarían {falta}"))
    return salen


def _casi(mesa: Mesa, pago: Pago, cuentas: Sequence[Cuenta]) -> list[Opcion]:
    """Lo que calza si se supone algo que la factura no dice: un descuento, unos céntimos u otra moneda."""
    salen = []
    tolerancia = max(CASI, mesa.ajustes.centimos_de_tolerancia)
    for c in cuentas:
        numero, debe = c.factura.numero, c.pendiente
        for neto in c.netos:
            if 0 < abs(neto.importe - pago.importe) <= tolerancia:
                pone = min(neto.importe, pago.importe)
                nota = f"{'faltan' if pago.importe < neto.importe else 'sobran'} " + escribir(
                    abs(neto.importe - pago.importe), pago.moneda
                )
                salen.append(_opcion([Parte(numero, pone, pone, neto.descontado)], nota))
                break
        if not c.descuento and not c.descontado:
            for pct, nombre in NO_DECLARADOS:
                if debe - porcentaje(debe, pct) == pago.importe:
                    parte = Parte(numero, pago.importe, pago.importe, debe - pago.importe)
                    salen.append(_opcion([parte], f"parece que descontó {pct} % de {nombre}"))
    return salen


def _otra_moneda(mesa: Mesa, pago: Pago, clientes: Iterable[str] | None) -> list[Opcion]:
    otra = "USD" if pago.moneda == "PEN" else "PEN"
    salen = []
    for c in mesa.abiertas(pago, clientes, otra):
        soles, dolares = (pago.importe, c.por_llegar) if otra == "USD" else (c.por_llegar, pago.importe)
        if dolares and CAMBIO[0] <= (cambio := Decimal(soles) / dolares) <= CAMBIO[1]:
            parte = Parte(c.factura.numero, pago.importe, c.por_llegar, c.descuento)
            salen.append(_opcion([parte], f"está en {SIMBOLO[otra]}; saldría a un cambio de {cambio:.3f}"))
    return salen


def _antes_de_emitir(mesa: Mesa, pago: Pago, clientes: Iterable[str] | None) -> list[Opcion]:
    suyas = None if clientes is None else set(clientes)
    return [
        _opcion([Parte(c.factura.numero, n.importe, n.importe, n.descontado)], "pagó antes de que la emitieras")
        for c in mesa.cuentas.values()
        if c.factura.emision > pago.fecha
        and c.factura.moneda == pago.moneda
        and (suyas is None or c.factura.doc in suyas)
        for n in c.netos
        if n.importe == pago.importe
    ]


def _opciones(mesa: Mesa, pago: Pago, de: frozenset[str]) -> tuple[list[Opcion], int]:
    """Lo que podría ser, de lo más a lo menos probable, y cuántas son exactas. «de» son los clientes; vacío, todos."""
    q = mesa.quienes[pago.id]
    grupos = [[d] for d in sorted(de)] or [[d] for d in sorted({f.doc for f in mesa.facturas.values()})]
    clientes = de or None
    exactas: list[Opcion] = []
    for doc in grupos:
        for e in explicaciones(pago.importe, pago.fecha, mesa.abiertas(pago, doc)):
            # Sin saber quién paga, una suma cualquiera es casualidad.
            if de or len(e.partes) == 1 or (e.con_sentido and poco_comun(pago.importe)):
                exactas.append(_opcion(e.partes))
    exactas.sort(key=lambda o: (not {p.factura for p in o.partes} & q.citadas, len(o.partes)))
    resto = _antes_de_emitir(mesa, pago, clientes)
    abiertas = mesa.abiertas(pago, clientes)
    resto += _casi(mesa, pago, abiertas) + _otra_moneda(mesa, pago, clientes)
    if de and not exactas:
        citadas = [c for c in abiertas if c.factura.numero in q.citadas]
        resto += _parciales(mesa, pago, citadas) if citadas else []
        for doc in grupos:
            resto += _parciales(mesa, pago, mesa.abiertas(pago, doc))
    unicas: dict[tuple[Parte, ...], Opcion] = {}
    for o in (*exactas, *resto):
        unicas.setdefault(tuple(sorted(o.partes, key=lambda p: p.factura)), o)
    return list(unicas.values())[:OPCIONES], len(exactas)


def _anterior_igual(mesa: Mesa, pago: Pago, clientes: Iterable[str] | None) -> DecisionPago | None:
    """Un pago cercano por el mismo importe que ya saldó una factura de esos clientes."""
    suyos = None if clientes is None else set(clientes)
    iguales = [
        d
        for d in mesa.hecho.values()
        if d.veredicto is Veredicto.CRUZA
        and d.partes
        and d.pago.importe == pago.importe
        and d.pago.moneda == pago.moneda
        and abs((d.pago.fecha - pago.fecha).days) <= DIAS_REPETIDO
        and (suyos is None or mesa.facturas[d.partes[0].factura].doc in suyos)
    ]
    return max(iguales, key=lambda d: d.pago.cuando, default=None)


def _es_repetido(mesa: Mesa, pago: Pago, anterior: DecisionPago) -> bool:
    """Solo se afirma si no puede ser otra cosa: ni otra factura abierta, ni una cuota, ni el pago del mes que viene."""
    q = mesa.quienes[pago.id]
    pagadas = {p.factura for p in anterior.partes}
    if any(mesa.facturas[n].cuotas or mesa.cuentas[n].pendiente for n in pagadas):
        return False
    if q.citadas:
        return q.citadas == pagadas
    doc = next(iter(q.clientes))
    suyas = [f for f in mesa.facturas.values() if f.doc == doc and not f.anulada]
    if any(mesa.cuentas[f.numero].pendiente for f in suyas):
        return False
    return not any(f.total == mesa.facturas[n].total and f.numero not in pagadas for f in suyas for n in pagadas)


def marcar_repetidos(mesa: Mesa) -> None:
    for pago in mesa.sueltos:
        if not apto(mesa, pago):
            continue
        anterior = _anterior_igual(mesa, pago, mesa.quienes[pago.id].clientes)
        if anterior is None or anterior.regla == "persona" or not _es_repetido(mesa, pago, anterior):
            continue
        if not mesa.quienes[pago.id].citadas and _opciones(mesa, pago, frozenset())[1]:
            continue  # el importe es justo el de una factura de otro cliente: quizá pagó por él
        repetido = pago
        if pago.cuando < anterior.pago.cuando:
            # El que sobra es el segundo, aunque el primero no dijera qué pagaba.
            mesa.deshacer(anterior)
            mesa.aplicar(replace(anterior, pago=pago))
            repetido = anterior.pago
        primero = min(pago.cuando, anterior.pago.cuando)[0]
        numeros = " y ".join(p.factura for p in anterior.partes)
        frase = f"Mira si pagó dos veces: la {numeros} ya la había pagado el {dia(primero)}, por el mismo importe."
        mesa.aplicar(DecisionPago(repetido, Veredicto.REPETIDO, frase, "repetido"))


def preguntar(mesa: Mesa, pago: Pago) -> DecisionPago:
    q = mesa.quienes[pago.id]
    if pago.devuelto:
        frase = f"El banco lo echó atrás el {dia(pago.devuelto.fecha)}: no cuenta como pago."
        return DecisionPago(pago, Veredicto.DEVUELTO, frase, "devuelto")
    if not q.clientes and (q.no_es_cobro or q.pasarela):
        que = f"Es lo que liquida {q.pasarela} por ventas con tarjeta" if q.pasarela else "Es un movimiento del banco"
        return DecisionPago(pago, Veredicto.SIN_FACTURA, f"{que}, no el pago de una factura.", "no_es_cobro")

    opciones, exactas = _opciones(mesa, pago, q.clientes)
    sin_deuda = q.seguro and not opciones
    if sin_deuda:
        opciones, exactas = _opciones(mesa, pago, frozenset())
    igual = _anterior_igual(mesa, pago, q.clientes or None)
    cola = f" Ojo: el {dia(igual.pago.fecha)} llegó otro pago igual." if igual else ""

    def decide(veredicto: Veredicto, frase: str, regla: str) -> DecisionPago:
        return DecisionPago(pago, veredicto, frase + cola, regla, opciones=tuple(opciones))

    if pago.id in mesa.a_mano:
        return decide(Veredicto.PREGUNTA, "Lo deshiciste: di tú qué pagó.", "a_mano")
    if pago.quiza_repetida:
        return decide(Veredicto.PREGUNTA, "Puede ser el mismo dinero que otra fila del otro archivo.", "quiza_repetida")
    if pago.quiza_devuelto:
        return decide(
            Veredicto.PREGUNTA, "El banco echó atrás uno de varios pagos iguales y no dice cuál.", "quiza_devuelto"
        )
    if q.conflicto:
        return decide(Veredicto.PREGUNTA, "Una pista dice un cliente y otra pista dice otro.", "conflicto")
    if q.cita_perdida:
        return decide(Veredicto.PREGUNTA, "Nombra una factura que no encuentro en la lista.", "cita_perdida")
    if q.seguro:
        cliente = next(f.cliente for f in mesa.facturas.values() if f.doc in q.clientes)
        if sin_deuda:
            frase = f"Parece de {cliente}, que no tenía nada por pagar."
            if opciones:
                frase += " Quizá pagó por otro." if exactas else " Lo que más se acerca es esto."
            return decide(Veredicto.PREGUNTA, frase, "sin_deuda")
        cerradas = [n for n in sorted(q.citadas) if mesa.cuentas[n].pendiente == 0]
        if cerradas:
            return decide(Veredicto.PREGUNTA, f"Nombra la {cerradas[0]}, que ya no debe nada.", "citada_cerrada")
        if exactas:
            frase = "El importe calza de más de una manera."
            if exactas == 1:
                numeros = frozenset(p.factura for p in opciones[0].partes)
                frase = otra_lectura(mesa, pago, numeros) or "El importe calza, pero puede ser casualidad."
            return decide(Veredicto.PREGUNTA, frase, "varias")
        if _antes_de_emitir(mesa, pago, q.clientes):
            return decide(Veredicto.PREGUNTA, f"Es de {cliente}, y pagó antes de que emitieras la factura.", "antes")
        return decide(Veredicto.NO_COMPLETA, f"Es de {cliente}, y el importe no cierra.", "no_completa")
    if q.clientes:
        return decide(Veredicto.PREGUNTA, "El nombre puede ser de más de un cliente.", "varios_clientes")
    de = f"«{q.nombre.title()}» no es ninguno de tus clientes" if q.nombre else "El banco no dice quién pagó"
    if opciones:
        cuantas = "una factura" if len(opciones) == 1 else f"{len(opciones)} facturas"
        importe = "el importe es justo el de" if exactas else "el importe se parece al de"
        return decide(Veredicto.PREGUNTA, f"{de}, y {importe} {cuantas}.", "sin_nombre")
    return decide(Veredicto.PREGUNTA, f"{de}, y no encontré una factura de ese importe.", "sin_pistas")


def cruzar_sin_nombre(mesa: Mesa) -> None:
    """Si quien usa el programa lo permite: un pago sin nombre cruza cuando su importe solo encaja con una factura."""
    quieren: dict[str, list[tuple[Pago, Opcion]]] = defaultdict(list)
    for pago in mesa.sueltos:
        q = mesa.quienes[pago.id]
        dudoso = pago.devuelto or pago.quiza_devuelto or pago.quiza_repetida or pago.id in mesa.a_mano
        if dudoso or q != Quien() or not poco_comun(pago.importe):
            continue
        opciones, exactas = _opciones(mesa, pago, frozenset())
        if exactas == 1 == len(opciones) and _anterior_igual(mesa, pago, None) is None:
            for parte in opciones[0].partes:
                quieren[parte.factura].append((pago, opciones[0]))
    for rivales in quieren.values():
        if len(rivales) == 1 and rivales[0][0].id not in mesa.hecho:
            pago, opcion = rivales[0]
            frase = "El banco no dice quién pagó, pero el importe solo encaja con esta factura."
            mesa.aplicar(DecisionPago(pago, Veredicto.CRUZA, frase, "sin_nombre", opcion.partes))

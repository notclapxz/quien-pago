"""De filas de dos archivos a dinero que entró una vez."""

import re
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, time, timedelta

from quien_pago.modelo import Abono, Pago
from quien_pago.quien import nombre_en
from quien_pago.textos import normalizar

DIAS = 3  # un Yape del viernes por la noche puede salir en el banco con fecha del lunes
MINUTOS = 10
DIAS_PARA_DEVOLVER = 15

_ES_BILLETERA = re.compile(r"\b(YAPE|PLIN)\b")
_ECHADO_ATRAS = re.compile(r"\b(EXTORNO|DEVOLUCION|REVERSION|ANULACION)\b")
_SIN_VALOR = {
    "EXTORNO",
    "DEVOLUCION",
    "REVERSION",
    "ANULACION",
    "DE",
    "ABONO",
    "ABON",
    "PAGO",
    "TRANSF",
    "TRANSFERENCIA",
}


def _segundos(hora: time) -> int:
    return hora.hour * 3600 + hora.minute * 60 + hora.second


def _siguiente_habil(dia: date) -> date:
    while dia.weekday() >= 5:
        dia += timedelta(days=1)
    return dia


def _se_contradicen(una: Abono, otra: Abono) -> bool:
    """Las dos filas traen nombre y no es el mismo."""
    a, b = nombre_en(una), nombre_en(otra)
    if a is None or b is None:
        return False
    # Las dos pueden venir cortadas, así que basta con que cada palabra de una empiece como alguna de la otra.
    corto, largo = sorted((a.palabras, b.palabras), key=len)
    return not all(any(x.startswith(y) or y.startswith(x) for y in largo) for x in corto)


def _distancia(yape: Abono, banco: Abono) -> tuple[int, int] | None:
    """Cuánto se separan si son el mismo dinero; None si no lo son."""
    dias = (banco.fecha - yape.fecha).days
    if yape.importe != banco.importe or yape.moneda != banco.moneda or not 0 <= dias <= DIAS:
        return None
    if _se_contradicen(yape, banco):
        return None
    if yape.hora is None or banco.hora is None:
        return (dias, MINUTOS * 60 + 1) if banco.fecha == _siguiente_habil(yape.fecha) else None
    segundos = abs(_segundos(yape.hora) - _segundos(banco.hora))
    return (dias, segundos) if segundos <= MINUTOS * 60 else None


def _devueltos(pagos: list[Pago], salidas: Iterable[Abono]) -> list[Pago]:
    por_id = {p.id: p for p in pagos}
    for salida in salidas:
        if not _ECHADO_ATRAS.search(normalizar(salida.texto)):
            continue
        posibles = [
            p
            for p in por_id.values()
            if p.importe == -salida.importe
            and p.moneda == salida.moneda
            and p.devuelto is None
            and 0 <= (salida.fecha - p.fecha).days <= DIAS_PARA_DEVOLVER
        ]
        misma_operacion = [
            p for p in posibles if salida.operacion and salida.operacion in {f.operacion for f in p.filas}
        ]
        pistas = [w for w in normalizar(salida.texto).split() if w not in _SIN_VALOR]
        mismo_texto = [
            p
            for p in posibles
            if pistas
            and all(any(v.startswith(w) for f in p.filas for v in normalizar(f.texto).split()) for w in pistas)
        ]
        posibles = misma_operacion or mismo_texto or posibles
        if len(posibles) == 1:
            por_id[posibles[0].id] = replace(posibles[0], devuelto=salida)
        else:
            for p in posibles:
                por_id[p.id] = replace(p, quiza_devuelto=True)
    return list(por_id.values())


def unir(abonos: Iterable[Abono]) -> list[Pago]:
    """Los pagos, en orden. El resultado no depende de cómo venga ordenado el archivo."""
    filas = sorted(abonos, key=lambda a: (a.fecha, a.hora or time.max, a.id))
    yapes = [a for a in filas if a.fuente == "yape" and a.importe > 0]
    bancos = [a for a in filas if a.fuente == "banco" and a.importe > 0]
    billeteras = [b for b in bancos if _ES_BILLETERA.search(normalizar(b.texto))]

    parejas = sorted(
        (
            (d, i, j)
            for i, y in enumerate(yapes)
            for j, b in enumerate(billeteras)
            if (d := _distancia(y, b)) is not None
        )
    )
    del_yape: dict[str, Abono] = {}
    usadas: set[str] = set()
    for _, i, j in parejas:
        if yapes[i].id not in del_yape and billeteras[j].id not in usadas:
            del_yape[yapes[i].id] = billeteras[j]
            usadas.add(billeteras[j].id)

    sueltas = [b for b in billeteras if b.id not in usadas]
    solos = [y for y in yapes if y.id not in del_yape]

    def dudosa(una: Abono, otras: list[Abono]) -> bool:
        return any(
            una.importe == o.importe
            and una.moneda == o.moneda
            and abs((una.fecha - o.fecha).days) <= DIAS
            and not _se_contradicen(una, o)
            for o in otras
        )

    pagos = [Pago((y, del_yape[y.id])) for y in yapes if y.id in del_yape]
    pagos += [Pago((y,), quiza_repetida=dudosa(y, sueltas)) for y in solos]
    pagos += [Pago((b,), quiza_repetida=b in sueltas and dudosa(b, solos)) for b in bancos if b.id not in usadas]
    return sorted(_devueltos(pagos, (a for a in filas if a.importe < 0)), key=lambda p: p.cuando)

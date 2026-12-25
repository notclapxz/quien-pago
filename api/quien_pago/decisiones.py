"""Lo que puede decir una persona sobre un pago. Vale igual si después se guarda en la base o si nadie lo guarda."""

import re
from collections.abc import Mapping
from datetime import date

from quien_pago.modelo import Abono, DecisionPago, Parte, Resultado, Veredicto
from quien_pago.textos import normalizar

NINGUNA = "Dijiste que no paga ninguna factura."
TUYA = "Lo decidiste tú."


class NoExiste(LookupError):
    pass


class NoSePuede(ValueError):
    pass


def por_decidir(d: DecisionPago) -> bool:
    return d.veredicto in (Veredicto.PREGUNTA, Veredicto.NO_COMPLETA)


def elegir(resultado: Resultado, d: DecisionPago, opcion: str | None, factura: str | None) -> tuple[Parte, ...]:
    """Las facturas que eligió la persona; vacío es «ninguna». La pantalla solo elige: las opciones salen del motor."""
    if factura is not None:
        # Una factura que el programa no proponía: se le pone lo que quepa.
        f = next((f for f in resultado.facturas if f.factura.numero == factura), None)
        if f is None or f.falta <= 0 or f.factura.moneda != d.pago.moneda:
            raise NoSePuede("Esa factura no admite este pago")
        pone = min(f.falta, d.pago.importe)
        return (Parte(f.factura.numero, pone, pone),)
    if opcion is None:
        return ()
    elegida = next((o for o in d.opciones if o.clave == opcion), None)
    if elegida is None:
        raise NoSePuede("Esa opción ya no vale: algo cambió mientras mirabas")
    return elegida.partes


def comprobar_que_se_deshace(d: DecisionPago) -> None:
    if d.veredicto not in (Veredicto.CRUZA, Veredicto.REPETIDO) and d.regla not in ("persona", "a_mano"):
        raise NoSePuede("En ese pago no hay nada que deshacer")


def numerar(de_fila: Mapping[str, int], resultado: Resultado) -> dict[str, int]:
    """El número de cada pago. El que ya tenía una de sus filas se conserva: la pantalla lo llama por él."""
    numeros: dict[str, int] = {}
    usados: set[int] = set()
    siguiente = max(de_fila.values(), default=0) + 1
    for d in resultado.pagos:
        suyos = [de_fila[f.id] for f in d.pago.filas if f.id in de_fila and de_fila[f.id] not in usados]
        if suyos:
            numero = suyos[0]
        else:
            numero, siguiente = siguiente, siguiente + 1
        numeros[d.pago.id] = numero
        usados.add(numero)
    return numeros


def fila_inventada(cuantas: int, tope: int, corte: date, nombre: str, importe: int) -> Abono:
    """Un pago inventado por quien mira, como lo escribiría el banco: recortado a 22 letras."""
    if cuantas >= tope:
        raise NoSePuede("Ya añadiste bastantes pagos a esta copia")
    nombre = re.sub(r"\b(YAPE|PLIN)\b", "", normalizar(nombre).replace("*", " ")).strip()
    if not nombre:
        raise NoSePuede("Escribe quién paga")
    return Abono(f"t{cuantas + 1}", "banco", corte, importe, f"DE {nombre}"[:22].rstrip())

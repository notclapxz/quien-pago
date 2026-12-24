"""Corre el motor sobre un banco de casos y cuenta: cuántos cruza solo, cuántos mal y cuántos deja a la persona.

python -m medicion.puntuar ../casos/propios    # las cifras y, uno por uno, lo que salió mal o preguntó
"""

import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from medicion.casos import Caso, leer
from medicion.casos import Pago as Verdad
from quien_pago.modelo import Abono, DecisionPago, Estado, Parte, Resultado, Veredicto
from quien_pago.motor import cruzar

Motor = Callable[[Caso], Resultado]


def motor(caso: Caso) -> Resultado:
    return cruzar(caso.facturas, caso.abonos, caso.corte, caso.conocidos)


@dataclass
class Cuenta:
    pagos: int = 0
    solos: int = 0  # cruces hechos sin preguntar, y buenos
    avisos: int = 0  # «pagó dos veces», «el banco lo echó atrás» o «no es de una factura», y es verdad
    preguntas: int = 0
    con_la_buena: int = 0  # de las preguntas sobre un pago que sí paga algo, en cuántas estaba la respuesta
    de_factura: int = 0  # preguntas sobre un pago que sí paga algo
    malos: list[str] = field(default_factory=list)
    detalle: list[str] = field(default_factory=list)

    def __iadd__(self, otra: "Cuenta") -> "Cuenta":
        for campo in ("pagos", "solos", "avisos", "preguntas", "con_la_buena", "de_factura"):
            setattr(self, campo, getattr(self, campo) + getattr(otra, campo))
        self.malos += otra.malos
        self.detalle += otra.detalle
        return self


def _reparto(partes: Iterable[Parte]) -> dict[str, int]:
    suma: Counter[str] = Counter()
    for p in partes:
        suma[p.factura] += p.del_pago
    return dict(suma)


def _huella(filas: Iterable[Abono]) -> tuple[object, ...]:
    """Dos filas del banco que dicen lo mismo son intercambiables: nadie puede distinguirlas."""
    return tuple(sorted((a.fuente, a.fecha, a.texto, a.mensaje, a.importe) for a in filas))


def _es_verdad(d: DecisionPago, verdad: Verdad) -> bool:
    if d.veredicto is Veredicto.CRUZA:
        return _reparto(d.partes) == verdad.paga
    if d.veredicto is Veredicto.REPETIDO:
        return verdad.que_es == "repetido"
    if d.veredicto is Veredicto.DEVUELTO:
        return verdad.que_es == "devuelto"
    return not verdad.paga


def _emparejar(caso: Caso, resultado: Resultado) -> tuple[list[tuple[DecisionPago, Verdad]], list[DecisionPago]]:
    """Cada decisión con la verdad de sus filas. Si no son exactamente las mismas filas, juntó o separó mal."""
    filas = {a.id: a for a in caso.abonos}

    def huella(verdad: Verdad) -> tuple[object, ...]:
        return _huella(filas[i] for i in verdad.filas if filas[i].importe > 0)

    quedan = list(caso.pagos)
    pares, sin_pareja = [], []
    # Primero las que coinciden fila por fila y además dicen la verdad; luego las demás.
    pendientes = list(resultado.pagos)
    for exige_verdad, mismas_filas in ((True, True), (True, False), (False, True), (False, False)):
        for d in list(pendientes):
            ids = {f.id for f in d.pago.filas}
            for v in quedan:
                iguales = (
                    ids == {i for i in v.filas if filas[i].importe > 0}
                    if mismas_filas
                    else _huella(d.pago.filas) == huella(v)
                )
                if iguales and (not exige_verdad or _es_verdad(d, v)):
                    pares.append((d, v))
                    quedan.remove(v)
                    pendientes.remove(d)
                    break
    sin_pareja = pendientes
    return pares, sin_pareja


def puntuar(caso: Caso, correr: Motor = motor) -> Cuenta:
    resultado = correr(caso)
    cuenta = Cuenta(pagos=len(caso.pagos))
    pares, sin_pareja = _emparejar(caso, resultado)

    def mal(que: str) -> None:
        cuenta.malos.append(f"{caso.nombre}: {que}")

    for d in sin_pareja:
        if d.veredicto in (Veredicto.PREGUNTA, Veredicto.NO_COMPLETA):
            cuenta.detalle.append(f"{caso.nombre}: {d.pago.id}: filas sin unir, y pregunta: {d.frase}")
        else:
            mal(f"{d.pago.id}: junta o separa mal las filas y afirma «{d.veredicto}»")
    for d, v in pares:
        firme = d.veredicto not in (Veredicto.PREGUNTA, Veredicto.NO_COMPLETA)
        if not firme:
            cuenta.preguntas += 1
            buena = any(_reparto(o.partes) == v.paga for o in d.opciones)
            if v.paga:
                cuenta.de_factura += 1
                cuenta.con_la_buena += buena
            nota = "" if v.ambiguo else " · ¿podía decidirlo?"
            nota += "" if buena or not v.paga else " · la buena no está entre las opciones"
            cuenta.detalle.append(f"{caso.nombre}: {d.pago.id}: {d.regla}: {d.frase}{nota}")
        elif not _es_verdad(d, v):
            mal(f"{d.pago.id}: dice {d.veredicto} {_reparto(d.partes)} y era {v.que_es or v.paga}")
        elif d.veredicto is Veredicto.CRUZA and v.ambiguo:
            mal(f"{d.pago.id}: cruza solo algo que había que preguntar ({d.regla})")
        elif d.veredicto is Veredicto.CRUZA:
            cuenta.solos += 1
        else:
            cuenta.avisos += 1

    con_pago = {numero for v in caso.pagos for numero in v.paga}
    cobrado: Counter[str] = Counter()
    for v in caso.pagos:
        for numero, importe in v.paga.items():
            cobrado[numero] += importe
    for f in resultado.facturas:
        numero = f.factura.numero
        if f.estado is Estado.SIN_PAGO and numero in con_pago:
            mal(f"{numero}: dice que no hay pago, y lo hay")
        if f.estado is Estado.A_MEDIAS and f.factura.total - f.factura.nota_credito <= cobrado[numero]:
            mal(f"{numero}: dice que falta dinero, y está pagada entera")
    return cuenta


def rival(caso: Caso, dias: int | None) -> Cuenta:
    """La regla que publican otros: mismo importe y pocos días de diferencia. Sin mirar quién paga ni unir filas."""
    cuenta = Cuenta(pagos=len(caso.pagos))
    filas = {a.id: a for a in caso.abonos}
    libres = sorted((f for f in caso.facturas if not f.anulada), key=lambda f: (f.vence, f.emision, f.numero))
    for v in sorted(caso.pagos, key=lambda v: min(filas[i].fecha for i in v.filas)):
        # Se le regala lo más difícil: ya sabe qué filas son el mismo dinero.
        entra = min((filas[i] for i in v.filas if filas[i].importe > 0), key=lambda a: a.fecha)
        for f in libres:
            cerca = dias is None or min(abs((entra.fecha - x).days) for x in (f.emision, f.vence)) <= dias
            if (f.total, f.moneda) == (entra.importe, entra.moneda) and f.emision <= entra.fecha and cerca:
                libres.remove(f)
                if v.paga == {f.numero: entra.importe} and not v.ambiguo:
                    cuenta.solos += 1
                else:
                    cuenta.malos.append(f"{caso.nombre}: {'+'.join(sorted(v.filas))}")
                break
        else:
            cuenta.preguntas += 1
    return cuenta


def resumen(cuenta: Cuenta) -> str:
    n = cuenta.pagos or 1
    return (
        f"{cuenta.pagos} pagos · solos y bien {cuenta.solos} ({cuenta.solos / n:.0%}) · avisos ciertos {cuenta.avisos}"
        f" · mal {len(cuenta.malos)} · a la persona {cuenta.preguntas} ({cuenta.preguntas / n:.0%}),"
        f" con la buena entre las opciones en {cuenta.con_la_buena} de {cuenta.de_factura}"
    )


def main(carpeta: str) -> int:
    total = Cuenta()
    for ruta in sorted(Path(carpeta).glob("*.toml")):
        total += puntuar(leer(ruta))
    print("\n".join([*(f"  pregunta  {d}" for d in total.detalle), *(f"  MAL       {m}" for m in total.malos)]))
    print(resumen(total))
    for nombre, dias in (("mismo importe y 2 días", 2), ("mismo importe, la más antigua", None)):
        otro = Cuenta()
        for ruta in sorted(Path(carpeta).glob("*.toml")):
            otro += rival(leer(ruta), dias)
        n = otro.pagos or 1
        print(f"Rival, {nombre}: solos y bien {otro.solos} ({otro.solos / n:.0%}) · mal {len(otro.malos)}")
    return 1 if total.malos else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

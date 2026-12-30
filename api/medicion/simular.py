"""Inventa el trabajo de un negocio durante tres meses y mide el motor mes a mes, con una persona que contesta.

python -m medicion.simular            # 40 negocios
python -m medicion.simular 200 7      # 200 negocios, desde la semilla 7

Las proporciones de cómo escribe el banco cada abono salen de contar los de un solo negocio de verdad, sin leer
nombres, y es uno con mucho efectivo. Todo lo demás (precios, cuántos se equivocan) es supuesto y está abajo.
"""

import sys
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from decimal import Decimal
from os import cpu_count
from random import Random

from quien_pago.dinero import porcentaje, porcentaje_en_soles_enteros
from quien_pago.modelo import (
    Abono,
    Ajustes,
    Conocido,
    DecisionPago,
    Estado,
    Factura,
    Hecha,
    Parte,
    Resultado,
    Veredicto,
)
from quien_pago.motor import cruzar
from quien_pago.quien import se_puede_recordar
from quien_pago.textos import normalizar

MESES = (date(2026, 9, 30), date(2026, 10, 31), date(2026, 11, 30))
NOMBRES = [
    "Ana",
    "Rosa",
    "Juan",
    "Luis",
    "Jose",
    "Maria",
    "Carmen",
    "Pedro",
    "Julio",
    "Elena",
    "Diego",
    "Karina",
    "Lucia",
    "Jorge",
    "Miguel",
    "Sofia",
]
APELLIDOS = [
    "Quispe",
    "Mamani",
    "Flores",
    "Torres",
    "Rojas",
    "Diaz",
    "Vargas",
    "Ramos",
    "Castro",
    "Mendoza",
    "Huaman",
    "Chavez",
    "Paredes",
    "Soto",
    "Salas",
]
GIROS = [
    "Constructora",
    "Inversiones",
    "Comercial",
    "Ferreteria",
    "Transportes",
    "Servicios",
    "Distribuidora",
    "Restaurante",
]
MARCAS = [
    "Andina",
    "Alamos",
    "Mirador",
    "Pacifico",
    "Condor",
    "Amauta",
    "Sipan",
    "Norte",
    "Lucero",
    "Misti",
    "Kantu",
    "Rimac",
    "Tumi",
    "Marina",
    "Cumbre",
]
FORMAS = ("S.A.C.", "S.A.C.", "E.I.R.L.", "S.R.L.")
# Precio de lista por cantidad: redondos, como los de verdad. Así las sumas casuales aparecen.
PRECIOS = (3500, 5000, 8000, 12000, 15000, 25000, 35000, 59000, 80000, 118000)

# Cómo llega un pago (peso): abonos contados, sin pasarelas. El Yape trae el nombre porque se junta con su reporte.
CANALES = {"efectivo_doc": 1326, "efectivo_nombre": 1466, "yape": 677, "transferencia": 170, "otro_banco": 127,
           "plin_mudo": 91, "plin_nombre": 56}  # fmt: skip
PAGA_OTRO = {"efectivo_doc": 0.15, "efectivo_nombre": 0.50, "yape": 0.35, "transferencia": 0.01, "plin_nombre": 0.50}

# Supuestos, sin medir.
COMO_PAGA = {"una": 78, "varias": 8, "en_partes": 5, "de_menos": 3, "no_paga": 6}
REPITE = 0.01
AJENO = 0.03
NOMBRA_LA_FACTURA = 0.10


@dataclass(frozen=True, slots=True)
class Cliente:
    nombre: str
    doc: str
    empresa: bool
    paga_por_el: str  # el nombre de quien paga cuando no paga el cliente


@dataclass
class Negocio:
    facturas: list[Factura] = field(default_factory=list)
    abonos: list[Abono] = field(default_factory=list)
    verdad: dict[str, dict[str, int]] = field(default_factory=dict)  # por fila del banco: cuánto a cada factura
    que_es: dict[str, str] = field(default_factory=dict)


def _persona(azar: Random) -> str:
    return " ".join((*azar.sample(NOMBRES, azar.choice((1, 2))), *azar.sample(APELLIDOS, 2)))


def _clientes(azar: Random, cuantos: int) -> list[Cliente]:
    salen = []
    for i in range(cuantos):
        empresa = azar.random() < 0.5
        nombre = (
            f"{azar.choice(GIROS)} {' '.join(azar.sample(MARCAS, azar.choice((1, 2))))} {azar.choice(FORMAS)}"
            if empresa
            else _persona(azar)
        )
        doc = f"20999{i:05d}1" if empresa else f"99{i:06d}"
        salen.append(Cliente(nombre, doc, empresa, _persona(azar)))
    return salen


def _elige(azar: Random, pesos: dict[str, int]) -> str:
    return azar.choices(list(pesos), list(pesos.values()))[0]


def _dias(corte: date) -> int:
    return corte.day


def inventar(azar: Random) -> Negocio:
    n = Negocio()
    clientes = _clientes(azar, azar.randint(12, 30))
    sin_pagar: set[tuple[str, int]] = set()
    folio = 0

    def factura(c: Cliente, emision: date) -> Factura:
        nonlocal folio
        folio += 1
        total = azar.choice(PRECIOS) * azar.randint(1, 4)
        if azar.random() < 0.4:
            total = porcentaje(total, Decimal(118))
        regimen: dict[str, Decimal] = {}
        if c.empresa and total > 70000 and azar.random() < 0.5:
            regimen = {"detraccion": Decimal(12)} if azar.random() < 0.7 else {"retencion": Decimal(3)}
        vence = emision + timedelta(days=azar.choice((0, 15, 30)))
        return Factura(f"F001-{folio}", c.nombre, c.doc, emision, vence, total, **regimen)  # type: ignore[arg-type]

    def llega(c: Cliente, dia: date, importe: int, paga: dict[str, int], que_es: str = "") -> None:
        """Escribe el abono como lo escribiría el banco."""
        if dia > MESES[-1]:
            return
        canal = _elige(azar, CANALES)
        otro = azar.random() < PAGA_OTRO.get(canal, 0)
        quien = c.paga_por_el if otro else c.nombre
        limpio = normalizar(quien)
        hora = time(azar.randint(7, 22), azar.randint(0, 59), azar.randint(0, 59))
        numero = len(n.verdad) + 1
        texto = {
            "efectivo_doc": f"EFECTIVO{(f'99{azar.randint(500000, 999999)}' if otro else c.doc).zfill(14)}",
            "efectivo_nombre": f"EFECTIVO{limpio[:14]:>14}",
            "yape": f"Pago YAPE de {azar.randint(19100, 19499)}",
            "transferencia": f"DE {limpio}"[:22],
            "otro_banco": f"TRANSF.BCO.{azar.choice(('BBVA', 'INTERBANK', 'SCOTIABANK'))}",
            "plin_mudo": "ABON Transf Plin",
            "plin_nombre": f"ABON PLIN-{limpio}"[:22],
        }[canal]
        n.abonos.append(Abono(f"b{numero}", "banco", dia, importe, texto, hora))
        if canal == "yape":
            palabras = limpio.split()
            origen = f"{palabras[0]} {palabras[1][:3]}*".title() if len(palabras) > 1 else palabras[0]
            citar = len(paga) == 1 and azar.random() < NOMBRA_LA_FACTURA
            mensaje = f"fact {next(iter(paga)).rpartition('-')[2]}" if citar else ""
            n.abonos.append(Abono(f"y{numero}", "yape", dia, importe, origen, hora, mensaje=mensaje))
        n.verdad[f"b{numero}"] = paga
        n.que_es[f"b{numero}"] = que_es

    def neto(f: Factura) -> int:
        if f.detraccion:
            quita = porcentaje_en_soles_enteros if azar.random() < 0.6 else porcentaje
            return f.total - quita(f.total, f.detraccion) if azar.random() < 0.95 else f.total
        return f.total - porcentaje(f.total, f.retencion) if f.retencion else f.total

    for corte in MESES:
        for c in clientes:
            suyas = [
                factura(c, corte.replace(day=azar.randint(1, _dias(corte))))
                for _ in range(azar.choice((0, 1, 1, 1, 2, 3)))
            ]
            suyas = [f for f in suyas if (c.doc, f.total) not in sin_pagar]
            suyas.sort(key=lambda f: (f.vence, f.emision, f.numero))
            n.facturas += suyas
            while suyas:
                como = _elige(azar, COMO_PAGA)
                f = suyas.pop(0)
                dia = f.vence + timedelta(days=azar.randint(0, 20))
                if como == "no_paga":
                    # Otra igual de ese cliente pagaría esta, que es más antigua: no se inventa ninguna más.
                    sin_pagar.add((c.doc, f.total))
                    fuera = {g.numero for g in suyas if g.total == f.total}
                    suyas = [g for g in suyas if g.numero not in fuera]
                    n.facturas = [g for g in n.facturas if g.numero not in fuera]
                elif como == "varias" and suyas:
                    g = suyas.pop(0)
                    paga = {x.numero: neto(x) for x in (f, g)}
                    llega(c, max(dia, g.emision), sum(paga.values()), paga)
                elif como == "en_partes":
                    total = neto(f)
                    primera = total // 200 * 100
                    llega(c, dia, primera, {f.numero: primera})
                    llega(c, dia + timedelta(days=azar.randint(3, 15)), total - primera, {f.numero: total - primera})
                elif como == "de_menos":
                    menos = neto(f) - azar.choice((10, 50, 100, 1000, 5000, porcentaje(f.total, Decimal(3))))
                    if menos > 0:
                        llega(c, dia, menos, {f.numero: menos})
                else:
                    importe = neto(f)
                    llega(c, dia, importe, {f.numero: importe})
                    if azar.random() < REPITE:
                        llega(c, dia + timedelta(days=azar.randint(1, 5)), importe, {}, "repetido")
            if azar.random() < AJENO:
                extrano = Cliente(_persona(azar), "99999999", False, _persona(azar))
                llega(extrano, corte.replace(day=azar.randint(1, 28)), azar.choice(PRECIOS), {}, "ajeno")
    _entre_iguales_la_mas_antigua(n)
    return n


def _entre_iguales_la_mas_antigua(n: Negocio) -> None:
    """Quien debe dos facturas iguales y no dice cuál paga, paga la más antigua (Código Civil, art. 1259).

    Se recorren los pagos por fecha. Si uno paga entera una factura y había otra igual más antigua sin tocar, desde ahí
    se cambian los papeles de las dos.
    """
    de = {f.numero: f for f in n.facturas}
    abonos = sorted((a for a in n.abonos if a.fuente == "banco"), key=lambda a: (a.fecha, a.hora or time.max))
    dicha = {next(iter(n.verdad[a.id.replace("y", "b")])) for a in n.abonos if a.mensaje}
    tocadas: set[str] = set()
    for i, a in enumerate(abonos):
        for numero in list(n.verdad[a.id]):
            f = de[numero]
            entera = numero not in tocadas and n.verdad[a.id][numero] > f.total * 0.8
            iguales = [
                g.numero
                for g in n.facturas
                if (g.doc, g.total, g.detraccion, g.retencion) == (f.doc, f.total, f.detraccion, f.retencion)
                and g.emision <= a.fecha
                and g.numero not in tocadas
                and g.numero not in n.verdad[a.id]
            ]
            primera = min([numero, *iguales], key=lambda x: (de[x].vence, de[x].emision, x))
            if entera and primera != numero and not {primera, numero} & dicha:
                cambia = {numero: primera, primera: numero}
                for b in abonos[i:]:
                    n.verdad[b.id] = {cambia.get(x, x): v for x, v in n.verdad[b.id].items()}
        tocadas |= n.verdad[a.id].keys()


# ── Medir ───────────────────────────────────────────────────────────────────────────────────────────────


def _fila_banco(d: DecisionPago) -> str:
    return next(f.id for f in d.pago.filas if f.fuente == "banco")


def _reparto(partes: tuple[Parte, ...]) -> dict[str, int]:
    return {p.factura: p.del_pago for p in partes}


def medir(n: Negocio, ajustes: Ajustes, recuerda: bool = True) -> list[Counter[str]]:
    """Por cada mes: cuántos cruza solo, mal o pregunta. La persona contesta bien, y eso se recuerda."""
    hechas: dict[str, Hecha] = {}
    conocidos: set[Conocido] = set()
    cliente = {f.numero: f.doc for f in n.facturas}
    meses = []
    for corte in MESES:
        facturas = [f for f in n.facturas if f.emision <= corte]
        abonos = [a for a in n.abonos if a.fecha <= corte]
        r: Resultado = cruzar(facturas, abonos, corte, conocidos if recuerda else (), hechas.values(), (), ajustes)
        c: Counter[str] = Counter()
        for d in r.pagos:
            if d.pago.id in hechas:
                continue
            fila = _fila_banco(d)
            verdad, que_es = n.verdad[fila], n.que_es[fila]
            c["pagos"] += 1
            if d.veredicto in (Veredicto.PREGUNTA, Veredicto.NO_COMPLETA):
                c["pregunta"] += 1
                c[f"pregunta: {d.regla}"] += 1
                if verdad:
                    c["pregunta con factura"] += 1
                    c["con la buena"] += any(_reparto(o.partes) == verdad for o in d.opciones)
                hechas[d.pago.id] = Hecha(d.pago.id, tuple(Parte(f, x, x) for f, x in verdad.items()))
                docs = {cliente[f] for f in verdad}
                conocidos |= {Conocido(f.texto, doc) for f in d.pago.filas for doc in docs if se_puede_recordar(f)}
                continue
            if d.veredicto is Veredicto.CRUZA:
                bien = _reparto(d.partes) == verdad
                c["solo y bien" if bien else "mal"] += 1
                if not bien:
                    c[f"mal: {d.regla}"] += 1
            else:
                bien = not verdad and (d.veredicto is not Veredicto.REPETIDO or que_es == "repetido")
                c["aviso cierto" if bien else "mal"] += 1
                if not bien:
                    c[f"mal: aviso {d.regla}"] += 1
            # Lo mal cruzado se corrige al verlo: si no, el error de un mes estropearía los siguientes.
            hechas[d.pago.id] = Hecha(d.pago.id, d.partes if bien else tuple(Parte(f, x, x) for f, x in verdad.items()))
        pagadas = {f for a in abonos if a.id in n.verdad for f in n.verdad[a.id]}
        for e in r.facturas:
            if e.estado is Estado.SIN_PAGO:
                c["sin pago"] += 1
                if e.factura.numero in pagadas:
                    c["mal"] += 1
                    c["mal: dice sin pago"] += 1
        meses.append(c)
    return meses


def rival(n: Negocio, dias: int | None) -> Counter[str]:
    """La regla que publican otros: mismo importe y pocos días de diferencia con la factura. Sin mirar quién paga."""
    c: Counter[str] = Counter()
    libres = sorted(n.facturas, key=lambda f: (f.vence, f.emision, f.numero))
    for a in sorted((a for a in n.abonos if a.fuente == "banco"), key=lambda a: (a.fecha, a.id)):
        c["pagos"] += 1
        for f in libres:
            cerca = dias is None or min(abs((a.fecha - f.vence).days), abs((a.fecha - f.emision).days)) <= dias
            if f.total == a.importe and f.emision <= a.fecha and cerca:
                c["solo y bien" if n.verdad[a.id] == {f.numero: a.importe} else "mal"] += 1
                libres.remove(f)
                break
        else:
            c["pregunta"] += 1
    return c


def linea(nombre: str, c: Counter[str]) -> str:
    total = c["pagos"] or 1
    solos = c["solo y bien"]
    return (
        f"{nombre:<44}{c['pagos']:>7}{solos / total:>9.1%}{c['mal']:>7}{c['mal'] / total:>8.2%}"
        f"{c['pregunta'] / total:>10.1%}"
    )


VARIANTES: dict[str, Callable[[Negocio], list[Counter[str]]]] = {
    "Este programa": lambda n: medir(n, Ajustes()),
    "  sin recordar lo que confirmas": lambda n: medir(n, Ajustes(), recuerda=False),
    "  + sin nombre, si solo encaja una": lambda n: medir(n, Ajustes(sin_nombre_si_solo_encaja_una=True)),
    "  + hasta 10 céntimos de diferencia": lambda n: medir(n, Ajustes(centimos_de_tolerancia=10)),
    "  + hasta S/ 1 de diferencia": lambda n: medir(n, Ajustes(centimos_de_tolerancia=100)),
    "  + pregunta entre dos facturas iguales": lambda n: medir(n, Ajustes(entre_iguales_la_mas_antigua=False)),
    "Rival: mismo importe, 2 días": lambda n: [rival(n, 2)],
    "Rival: mismo importe, la más antigua": lambda n: [rival(n, None)],
}


def _un_negocio(semilla: int) -> dict[str, list[Counter[str]]]:
    n = inventar(Random(semilla))
    return {nombre: correr(n) for nombre, correr in VARIANTES.items()}


def main(cuantos: int = 40, semilla: int = 1) -> None:
    # La mitad de los procesadores: esto corre mientras se trabaja en otra cosa.
    with ProcessPoolExecutor(max(1, (cpu_count() or 2) // 2)) as varios:
        salen = list(varios.map(_un_negocio, (semilla * 100_000 + i for i in range(cuantos)), chunksize=4))
    print(f"{cuantos} negocios inventados, tres meses, semilla {semilla}\n")
    print(f"{'':<44}{'pagos':>7}{'solo':>9}{'mal':>7}{'% mal':>8}{'pregunta':>10}")
    for nombre in VARIANTES:
        meses = [sum(del_mes, Counter[str]()) for del_mes in zip(*(s[nombre] for s in salen), strict=True)]
        todo = sum(meses, Counter[str]())
        print(linea(nombre, todo))
        if nombre == "Este programa":
            for corte, c in zip(MESES, meses, strict=True):
                print(linea(f"  {corte:%m/%Y}", c))
            interesan = ("pregunta", "con la", "aviso", "sin")
            print("  ", {k: v for k, v in sorted(todo.items()) if k.startswith(interesan)})
        if fallos := {k: v for k, v in todo.items() if k.startswith("mal:")}:
            print("  ", fallos)


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))

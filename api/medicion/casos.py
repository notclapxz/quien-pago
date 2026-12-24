"""Lee un caso del banco de casos y comprueba que está bien escrito. El formato, en casos/README.md.

python -m medicion.casos ../casos/examen    # valida una carpeta entera
"""

import sys
import tomllib
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from quien_pago.dinero import centimos, escribir
from quien_pago.modelo import Abono, Conocido, Cuota, Factura

QueEs = Literal["repetido", "ajeno", "devuelto"]
MINIMO_DETRACCION = 70000


@dataclass(frozen=True, slots=True)
class Pago:
    """Un pago del mundo inventado: la respuesta correcta."""

    filas: frozenset[str]
    paga: dict[str, int]
    que_es: QueEs | None
    ambiguo: bool


@dataclass(frozen=True, slots=True)
class Caso:
    nombre: str
    titulo: str
    corte: date
    facturas: tuple[Factura, ...]
    abonos: tuple[Abono, ...]
    conocidos: tuple[Conocido, ...]
    pagos: tuple[Pago, ...]


class CasoMalEscrito(ValueError):
    pass


CAMPOS = {
    "factura": {
        "numero", "cliente", "doc", "emision", "vence", "total", "moneda", "detraccion", "retencion", "nota_credito",
        "anulada", "cuotas",
    },
    "banco": {"id", "fecha", "hora", "texto", "importe", "op", "moneda"},
    "yape": {"id", "fecha", "hora", "origen", "mensaje", "importe"},
    "conocido": {"texto", "doc"},
    "pago": {"filas", "paga", "que_es", "ambiguo"},
}  # fmt: skip


def _factura(f: dict[str, Any]) -> Factura:
    return Factura(
        numero=f["numero"],
        cliente=f["cliente"],
        doc=f["doc"],
        emision=f["emision"],
        vence=f["vence"],
        total=centimos(f["total"]),
        moneda=f.get("moneda", "PEN"),
        detraccion=Decimal(str(f["detraccion"])) if "detraccion" in f else None,
        retencion=Decimal(str(f["retencion"])) if "retencion" in f else None,
        nota_credito=centimos(f.get("nota_credito", "0")),
        anulada=f.get("anulada", False),
        cuotas=tuple(Cuota(c["vence"], centimos(c["importe"])) for c in f.get("cuotas", ())),
    )


def _abonos(crudo: dict[str, Any]) -> Iterator[Abono]:
    for b in crudo.get("banco", ()):
        yield Abono(
            id=b["id"],
            fuente="banco",
            fecha=b["fecha"],
            hora=b.get("hora"),
            importe=centimos(b["importe"]),
            moneda=b.get("moneda", "PEN"),
            texto=b["texto"],
            operacion=b.get("op", ""),
        )
    for y in crudo.get("yape", ()):
        yield Abono(
            id=y["id"],
            fuente="yape",
            fecha=y["fecha"],
            hora=y.get("hora"),
            importe=centimos(y["importe"]),
            texto=y["origen"],
            mensaje=y.get("mensaje", ""),
        )


def _es_de_alguien(doc: str) -> bool:
    """Un RUC con su dígito de control correcto puede existir; un DNI que no empiece por 99, también."""
    if len(doc) == 8:
        return not doc.startswith("99")
    suma = sum(int(cifra) * peso for cifra, peso in zip(doc, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2), strict=False))
    return int(doc[-1]) == (11 - suma % 11) % 10


def _errores(caso: Caso) -> Iterator[str]:
    facturas = {f.numero: f for f in caso.facturas}
    abonos = {a.id: a for a in caso.abonos}
    if len(facturas) != len(caso.facturas):
        yield "hay dos facturas con el mismo número"
    if len(abonos) != len(caso.abonos):
        yield "hay dos filas con el mismo id"
    for f in caso.facturas:
        if len(f.doc) not in (8, 11) or not f.doc.isdigit():
            yield f"{f.numero}: el doc «{f.doc}» no tiene 8 ni 11 cifras"
        elif _es_de_alguien(f.doc):
            yield f"{f.numero}: el doc «{f.doc}» podría ser de alguien; cambia la última cifra o empieza el DNI por 99"
        if f.detraccion is not None and f.retencion is not None:
            yield f"{f.numero}: lo que lleva detracción no lleva retención"
        if f.detraccion is not None and f.moneda == "PEN" and f.total <= MINIMO_DETRACCION:
            yield f"{f.numero}: hasta S/ 700.00 no hay detracción"
        if f.vence < f.emision:
            yield f"{f.numero}: vence antes de emitirse"
        if f.emision > caso.corte:
            yield f"{f.numero}: se emite después del corte"
    for a in caso.abonos:
        if a.fecha > caso.corte:
            yield f"{a.id}: es posterior al corte"
        if a.importe == 0:
            yield f"{a.id}: importe cero"
        if a.hora is not None and not isinstance(a.hora, time):
            yield f"{a.id}: la hora va sin comillas, así: hora=10:14:05"

    veces = Counter(fila for p in caso.pagos for fila in p.filas)
    for fila, n in veces.items():
        if fila not in abonos:
            yield f"la respuesta habla de la fila «{fila}», que no existe"
        if n > 1:
            yield f"la fila «{fila}» está en {n} pagos"
    for a in caso.abonos:
        if a.importe > 0 and a.id not in veces:
            yield f"falta decir qué fue la fila «{a.id}»"

    pagado: Counter[str] = Counter()
    for p in caso.pagos:
        quien = "+".join(sorted(p.filas))
        filas = [abonos[i] for i in p.filas if i in abonos]
        entradas = [a for a in filas if a.importe > 0]
        if not entradas:
            yield f"{quien}: ningún dinero que entre"
            continue
        if len({a.importe for a in entradas}) > 1 or len({a.fuente for a in entradas}) != len(entradas):
            yield f"{quien}: un pago con dos filas es el mismo importe visto en el banco y en el Yape"
        if bool(p.paga) == bool(p.que_es):
            yield f"{quien}: o paga facturas o dice que_es, y solo una de las dos"
        if sum(p.paga.values()) > entradas[0].importe:
            yield f"{quien}: reparte más de lo que entró"
        for numero, importe in p.paga.items():
            if importe <= 0:
                yield f"{quien}: aplica cero o menos a {numero}"
            if numero not in facturas:
                yield f"{quien}: paga la factura «{numero}», que no existe"
            elif facturas[numero].anulada:
                yield f"{quien}: paga {numero}, que está anulada"
            elif facturas[numero].moneda == entradas[0].moneda:
                pagado[numero] += importe
    for numero, importe in pagado.items():
        debe = facturas[numero].total - facturas[numero].nota_credito
        if importe > debe:
            yield f"{numero}: le aplican {escribir(importe)} y vale {escribir(debe)}"


def leer(ruta: Path) -> Caso:
    try:
        crudo = tomllib.loads(ruta.read_text(encoding="utf-8"))
        for tabla, permitidos in CAMPOS.items():
            for fila in crudo.get(tabla, ()):
                if sobran := set(fila) - permitidos:
                    raise CasoMalEscrito(f"{ruta.name}: {tabla} no tiene el campo {sorted(sobran)}")
        caso = Caso(
            nombre=ruta.stem,
            titulo=crudo["titulo"],
            corte=crudo["corte"],
            facturas=tuple(map(_factura, crudo.get("factura", ()))),
            abonos=tuple(_abonos(crudo)),
            conocidos=tuple(Conocido(c["texto"], c["doc"]) for c in crudo.get("conocido", ())),
            pagos=tuple(
                Pago(
                    filas=frozenset(p["filas"]),
                    paga={numero: centimos(importe) for numero, importe in p.get("paga", {}).items()},
                    que_es=p.get("que_es"),
                    ambiguo=p.get("ambiguo", False),
                )
                for p in crudo.get("pago", ())
            ),
        )
    except (tomllib.TOMLDecodeError, KeyError, ValueError) as error:
        raise CasoMalEscrito(f"{ruta.name}: {type(error).__name__}: {error}") from error
    if errores := list(_errores(caso)):
        raise CasoMalEscrito(f"{ruta.name}:\n  - " + "\n  - ".join(errores))
    return caso


def main(carpeta: str) -> int:
    malos = pagos = 0
    rutas = sorted(Path(carpeta).glob("*.toml"))
    for ruta in rutas:
        try:
            pagos += len(leer(ruta).pagos)
        except CasoMalEscrito as error:
            malos += 1
            print(error)
    print(f"{len(rutas)} casos, {pagos} pagos, {malos} mal escritos")
    return 1 if malos or not rutas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

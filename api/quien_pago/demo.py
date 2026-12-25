"""El ejemplo sin base de datos: la pantalla manda todo lo que hizo la persona y aquí se vuelve a hacer entero.

No se guarda nada. Lo último calculado queda un rato en memoria solo para no repetirlo: si se pierde, sale lo mismo.
"""

from dataclasses import dataclass, replace
from functools import cache, lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from medicion.casos import Caso, leer
from quien_pago.decisiones import (
    NINGUNA,
    TUYA,
    NoExiste,
    NoSePuede,
    comprobar_que_se_deshace,
    elegir,
    fila_inventada,
    numerar,
    por_decidir,
)
from quien_pago.modelo import Abono, Conocido, DecisionPago, Hecha, Parte, Resultado
from quien_pago.motor import cruzar
from quien_pago.quien import se_puede_recordar
from quien_pago.vista import LibroVista, ver

EJEMPLO = Path(__file__).parents[1] / "ejemplo" / "noviembre.toml"
TOPE_ABONOS = 100  # filas por copia
TOPE_PASOS = 30  # sin nada en memoria se repiten todos, y cada uno corre el motor entero


class Decision(BaseModel):
    """Una de las opciones, otra factura, o ninguna si no viene nada."""

    model_config = ConfigDict(frozen=True)

    opcion: Annotated[str | None, Field(max_length=400)] = None
    factura: Annotated[str | None, Field(max_length=20)] = None


class PagoNuevo(BaseModel):
    model_config = ConfigDict(frozen=True)

    nombre: Annotated[str, Field(min_length=1, max_length=60)]
    importe: Annotated[int, Field(gt=0, le=100_000_000, description="En céntimos")]


class Decide(Decision):
    que: Literal["decidir"]
    pago: int


class Deshace(BaseModel):
    model_config = ConfigDict(frozen=True)

    que: Literal["deshacer"]
    pago: int


class Llega(PagoNuevo):
    que: Literal["llega"]


Paso = Decide | Deshace | Llega


class Pasos(BaseModel):
    """Todo lo que hizo la persona desde que abrió la página, en orden."""

    pasos: list[Annotated[Paso, Field(discriminator="que")]]


@cache
def caso_de_ejemplo() -> Caso:
    return leer(EJEMPLO)


@dataclass(frozen=True, slots=True)
class _Estado:
    abonos: tuple[Abono, ...]
    hechas: dict[int, tuple[Parte, ...]]  # por número de pago: lo que dijo la persona. Vacío es «ninguna»
    a_mano: frozenset[int]
    resultado: Resultado
    numeros: dict[str, int]

    def decision(self, pago: int) -> DecisionPago:
        for d in self.resultado.pagos:
            if self.numeros[d.pago.id] == pago:
                return d
        raise NoExiste("Ese pago no está en esta copia")


def _correr(antes: _Estado) -> _Estado:
    caso = caso_de_ejemplo()
    doc = {f.numero: f.doc for f in caso.facturas}
    pagos = {antes.numeros[d.pago.id]: d.pago for d in antes.resultado.pagos}
    ensenado = [
        Conocido(fila.texto, doc[parte.factura])
        for numero, partes in antes.hechas.items()
        for parte in partes
        for fila in pagos[numero].filas
        if se_puede_recordar(fila)
    ]
    hechas = [Hecha(pagos[n].id, partes, TUYA if partes else NINGUNA) for n, partes in antes.hechas.items()]
    a_mano = [pagos[n].id for n in antes.a_mano]
    resultado = cruzar(caso.facturas, antes.abonos, caso.corte, [*caso.conocidos, *ensenado], hechas, a_mano)
    de_fila = {f.id: n for n, pago in pagos.items() for f in pago.filas}
    return replace(antes, resultado=resultado, numeros=numerar(de_fila, resultado))


@lru_cache(maxsize=256)
def _estado(pasos: tuple[Paso, ...]) -> _Estado:
    if not pasos:
        return _correr(_Estado(tuple(caso_de_ejemplo().abonos), {}, frozenset(), Resultado((), ()), {}))
    antes, paso = _estado(pasos[:-1]), pasos[-1]
    if isinstance(paso, Llega):
        fila = fila_inventada(len(antes.abonos), TOPE_ABONOS, caso_de_ejemplo().corte, paso.nombre, paso.importe)
        return _correr(replace(antes, abonos=(*antes.abonos, fila)))
    d = antes.decision(paso.pago)
    otras = {n: partes for n, partes in antes.hechas.items() if n != paso.pago}
    if isinstance(paso, Deshace):
        comprobar_que_se_deshace(d)
        return _correr(replace(antes, hechas=otras, a_mano=antes.a_mano | {paso.pago}))
    if not por_decidir(d):
        return antes
    partes = elegir(antes.resultado, d, paso.opcion, paso.factura)
    return _correr(replace(antes, hechas={**otras, paso.pago: partes}, a_mano=antes.a_mano - {paso.pago}))


def repetir(pasos: tuple[Paso, ...]) -> LibroVista:
    if len(pasos) > TOPE_PASOS:
        raise NoSePuede("Ya hiciste muchos cambios. Pulsa «Empezar de nuevo».")
    caso, estado = caso_de_ejemplo(), _estado(pasos)
    return ver(None, caso.titulo, caso.corte, estado.resultado, estado.numeros)

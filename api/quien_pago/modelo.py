"""Lo que entra al motor. Los importes van en céntimos y las fechas son días de Perú."""

from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal
from typing import Literal

Moneda = Literal["PEN", "USD"]
Fuente = Literal["banco", "yape"]


@dataclass(frozen=True, slots=True)
class Cuota:
    vence: date
    importe: int


@dataclass(frozen=True, slots=True)
class Factura:
    numero: str
    cliente: str
    doc: str
    emision: date
    vence: date
    total: int
    moneda: Moneda = "PEN"
    detraccion: Decimal | None = None
    retencion: Decimal | None = None
    nota_credito: int = 0
    anulada: bool = False
    cuotas: tuple[Cuota, ...] = ()


@dataclass(frozen=True, slots=True)
class Abono:
    """Una fila de un archivo. Un importe negativo es dinero que salió."""

    id: str
    fuente: Fuente
    fecha: date
    importe: int
    texto: str
    hora: time | None = None
    moneda: Moneda = "PEN"
    mensaje: str = ""
    operacion: str = ""


@dataclass(frozen=True, slots=True)
class Conocido:
    """Una persona ya confirmó que, cuando paga este nombre, paga este cliente."""

    texto: str
    doc: str

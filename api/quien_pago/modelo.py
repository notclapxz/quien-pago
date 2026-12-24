"""Lo que entra al motor y lo que sale. Los importes van en céntimos y las fechas son días de Perú."""

from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal
from enum import StrEnum
from typing import Literal

Moneda = Literal["PEN", "USD"]
Fuente = Literal["banco", "yape"]


# ── Entra ────────────────────────────────────────────────────────────────────────────────────────────────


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


@dataclass(frozen=True, slots=True)
class Hecha:
    """Lo ya decidido sobre un pago, por una persona o en otra corrida. No se vuelve a discutir."""

    pago: str
    partes: tuple["Parte", ...] = ()  # vacío: no paga ninguna factura
    frase: str = ""


@dataclass(frozen=True, slots=True)
class Ajustes:
    """Lo que decide quien usa el programa. De fábrica, lo prudente: ante la duda, preguntar."""

    sin_nombre_si_solo_encaja_una: bool = False
    centimos_de_tolerancia: int = 0
    entre_iguales_la_mas_antigua: bool = True


# ── Sale ─────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Pago:
    """Dinero que entró una vez. Un Yape que cae en la cuenta sale en dos archivos: aquí es un pago con dos filas."""

    filas: tuple[Abono, ...]
    devuelto: Abono | None = None  # la fila con la que el banco lo echó atrás
    quiza_repetida: bool = False  # puede ser la misma plata que otra fila, y no se sabe cuál
    quiza_devuelto: bool = False  # el banco echó atrás uno de varios pagos iguales, y no dice cuál

    @property
    def id(self) -> str:
        return "+".join(fila.id for fila in self.filas)

    @property
    def importe(self) -> int:
        return self.filas[0].importe

    @property
    def moneda(self) -> Moneda:
        return self.filas[0].moneda

    @property
    def fecha(self) -> date:
        return min(fila.fecha for fila in self.filas)

    @property
    def cuando(self) -> tuple[date, time, str]:
        """Para ordenar siempre igual, llegue como llegue el archivo."""
        return self.fecha, min(fila.hora or time.max for fila in self.filas), self.id


@dataclass(frozen=True, slots=True)
class Parte:
    """Lo que un pago pone en una factura. Lo descontado es la detracción o la retención, que va por otro lado."""

    factura: str
    del_pago: int
    a_la_factura: int
    descontado: int = 0


@dataclass(frozen=True, slots=True)
class Opcion:
    partes: tuple[Parte, ...]
    nota: str = ""  # lo que hay que saber antes de elegirla

    @property
    def clave(self) -> str:
        """La misma opción se llama igual aunque se vuelva a calcular: así la pantalla puede elegirla."""
        return "+".join(f"{p.factura}:{p.del_pago}:{p.descontado}" for p in self.partes)


class Veredicto(StrEnum):
    CRUZA = "cruza"
    PREGUNTA = "pregunta"  # caben varias lecturas, o falta saber quién es
    NO_COMPLETA = "no_completa"  # se sabe quién es, y el importe no cierra
    REPETIDO = "repetido"
    SIN_FACTURA = "sin_factura"
    DEVUELTO = "devuelto"


@dataclass(frozen=True, slots=True)
class DecisionPago:
    pago: Pago
    veredicto: Veredicto
    frase: str
    regla: str = ""
    partes: tuple[Parte, ...] = ()
    opciones: tuple[Opcion, ...] = ()


class Estado(StrEnum):
    PAGADA = "pagada"
    A_MEDIAS = "a_medias"
    EN_DUDA = "en_duda"  # hay un pago que podría ser suyo
    SIN_PAGO = "sin_pago"
    ANULADA = "anulada"


@dataclass(frozen=True, slots=True)
class DecisionFactura:
    factura: Factura
    estado: Estado
    falta: int
    frase: str


@dataclass(frozen=True, slots=True)
class Resultado:
    pagos: tuple[DecisionPago, ...]
    facturas: tuple[DecisionFactura, ...]

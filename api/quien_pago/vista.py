"""Lo que ve la pantalla. Solo ordena y cuenta: ni decide ni redondea."""

from collections.abc import Mapping
from datetime import date
from typing import Literal

from pydantic import BaseModel

from quien_pago.modelo import DecisionFactura, DecisionPago, Estado, Resultado, Veredicto
from quien_pago.razones import Porque, porque

Grupo = Literal["cuadra", "decide", "no_cuadra", "aparte"]
GrupoFactura = Literal["pagada", "en_pregunta", "sin_pagar", "por_vencer", "anulada"]


class ParteVista(BaseModel):
    factura: str
    cliente: str
    total: int
    moneda: str
    pone: int
    descontado: int


class OpcionVista(BaseModel):
    clave: str
    facturas: list[str]
    cliente: str
    nota: str
    total: int
    moneda: str


class PagoVista(BaseModel):
    id: int
    fecha: date
    texto: str
    mensaje: str
    donde: str
    importe: int
    moneda: str
    grupo: Grupo
    regla: str
    frase: str
    porque: Porque | None  # solo si cruzó el programa
    partes: list[ParteVista]
    opciones: list[OpcionVista]
    decidido_por_ti: bool


class FacturaVista(BaseModel):
    numero: str
    cliente: str
    emision: date
    vence: date
    total: int
    moneda: str
    falta: int
    grupo: GrupoFactura
    frase: str


class Cuentas(BaseModel):
    """El titular. Los pagos suman: cuadran + decides + no_cuadran = pagos."""

    pagos: int
    cuadran: int
    decides: int
    no_cuadran: int
    facturas_sin_pagar: int


class LibroVista(BaseModel):
    id: str | None
    propio: bool  # de quien lo usa en su computadora, no el ejemplo
    nombre: str
    corte: date
    cuentas: Cuentas
    pagos: list[PagoVista]
    facturas: list[FacturaVista]


def _grupo(d: DecisionPago) -> Grupo:
    if d.veredicto is Veredicto.CRUZA:
        return "cuadra"
    if d.regla == "no_es_cobro":
        return "aparte"
    if d.opciones:
        return "decide"
    return "no_cuadra"


def _grupo_factura(d: DecisionFactura, en_pregunta: set[str], corte: date) -> GrupoFactura:
    if d.estado is Estado.ANULADA:
        return "anulada"
    if d.estado is Estado.PAGADA:
        return "pagada"
    if d.factura.numero in en_pregunta:
        return "en_pregunta"
    return "sin_pagar" if d.factura.vence < corte else "por_vencer"


def _donde(d: DecisionPago) -> str:
    fuentes = {f.fuente for f in d.pago.filas}
    if fuentes == {"yape", "banco"}:
        return "Yape y banco"
    return "Yape" if fuentes == {"yape"} else "banco"


def _pago(d: DecisionPago, numero: int, facturas: Mapping[str, DecisionFactura]) -> PagoVista:
    primera = d.pago.filas[0]

    def parte(p_factura: str, pone: int, descontado: int) -> ParteVista:
        f = facturas[p_factura].factura
        return ParteVista(
            factura=f.numero,
            cliente=f.cliente,
            total=f.total - f.nota_credito,
            moneda=f.moneda,
            pone=pone,
            descontado=descontado,
        )

    opciones = []
    for o in d.opciones:
        suyas = [facturas[p.factura].factura for p in o.partes]
        opciones.append(
            OpcionVista(
                clave=o.clave,
                facturas=[f.numero for f in suyas],
                cliente=suyas[0].cliente,
                nota=o.nota,
                total=sum(f.total - f.nota_credito for f in suyas),
                moneda=suyas[0].moneda,
            )
        )
    return PagoVista(
        id=numero,
        fecha=d.pago.fecha,
        texto=primera.texto,
        mensaje=primera.mensaje,
        donde=_donde(d),
        importe=d.pago.importe,
        moneda=d.pago.moneda,
        grupo=_grupo(d),
        regla=d.regla,
        frase=d.frase,
        porque=porque(d, [facturas[p.factura].factura for p in d.partes], [f.factura for f in facturas.values()]),
        partes=[parte(p.factura, p.del_pago, p.descontado) for p in d.partes],
        opciones=opciones,
        decidido_por_ti=d.regla == "persona",
    )


def ver(
    libro: str | None,
    nombre: str,
    corte: date,
    resultado: Resultado,
    numeros: Mapping[str, int],
    *,
    propio: bool = False,
) -> LibroVista:
    facturas = {f.factura.numero: f for f in resultado.facturas}
    pagos = [_pago(d, numeros[d.pago.id], facturas) for d in resultado.pagos]
    en_pregunta = {n for p in pagos if p.grupo == "decide" for o in p.opciones for n in o.facturas}
    vistas = [
        FacturaVista(
            numero=d.factura.numero,
            cliente=d.factura.cliente,
            emision=d.factura.emision,
            vence=d.factura.vence,
            total=d.factura.total - d.factura.nota_credito,
            moneda=d.factura.moneda,
            falta=d.falta,
            grupo=_grupo_factura(d, en_pregunta, corte),
            frase=d.frase,
        )
        for d in resultado.facturas
    ]
    cuantos = {g: sum(p.grupo == g for p in pagos) for g in ("cuadra", "decide", "no_cuadra")}
    return LibroVista(
        id=libro,
        propio=propio,
        nombre=nombre,
        corte=corte,
        cuentas=Cuentas(
            pagos=sum(cuantos.values()),
            cuadran=cuantos["cuadra"],
            decides=cuantos["decide"],
            no_cuadran=cuantos["no_cuadra"],
            facturas_sin_pagar=sum(f.grupo == "sin_pagar" for f in vistas),
        ),
        pagos=pagos,
        facturas=vistas,
    )

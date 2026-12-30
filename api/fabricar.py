"""Fabrica los archivos del mes de ejemplo: los Excel del banco y de Yape, y los XML de las facturas.

Son los que enseña y deja bajar la portada. Que al leerlos salga lo mismo que en la demo se comprueba en
pruebas/test_fabricar.py.
"""

from collections.abc import Iterable, Sequence
from io import BytesIO
from itertools import accumulate
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook  # type: ignore[import-untyped]
from pydantic import BaseModel

from medicion.casos import Caso
from quien_pago.archivos import leer_excel, leer_zip
from quien_pago.dinero import escribir
from quien_pago.modelo import Abono, Factura

SOLES = "movimientos-banco-soles.xlsx"
DOLARES = "movimientos-banco-dolares.xlsx"
YAPE = "reporte-yape.xlsx"
FACTURAS = "facturas-sunat.zip"
_NACE = (2026, 12, 1, 8, 0, 0)  # fecha fija: el mismo contenido da el mismo archivo

_UBL = "urn:oasis:names:specification:ubl:schema:xsd:"


class Archivo(BaseModel):
    """Lo que la portada cuenta de un archivo, leído del propio archivo."""

    fuente: str
    nombre: str
    cuantos: int
    muestra: list[tuple[str, str]]


def _excel(filas: Iterable[Sequence[Any]]) -> bytes:
    libro = Workbook()
    hoja = libro.active
    for fila in filas:
        hoja.append(list(fila))
    for columna, ancho in zip("ABCDEFGHIJK", (24, 18, 30, 14, 14, 20, 20, 18, 12, 10, 14), strict=True):
        hoja.column_dimensions[columna].width = ancho
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _banco(filas: Sequence[Abono], moneda: str, saldo: int) -> bytes:
    titulos = [
        "Fecha", "Fecha valuta", "Descripción operación", "Monto", "Saldo", "Sucursal - agencia", "Operación - Número",
        "Operación - Hora", "Usuario", "UTC", "Referencia2",
    ]  # fmt: skip
    saldos = list(accumulate((a.importe for a in filas), initial=saldo))[1:]
    return _excel(
        [
            ["Cuenta", "000-0000000-0-00 (inventada)"],
            ["Moneda", moneda],
            [],
            [],
            titulos,
            *(
                (
                    f"{a.fecha:%d/%m/%Y}",
                    None,
                    a.texto,
                    a.importe / 100,
                    queda / 100,
                    "000-000",
                    a.operacion or f"{4_400_000 + i * 137:08}",
                    f"{a.hora:%H:%M:%S}",
                    "INVENT",
                )
                for i, (a, queda) in enumerate(zip(filas, saldos, strict=True))
            ),
        ]
    )


def _yape(filas: Sequence[Abono]) -> bytes:
    return _excel(
        [
            ["Reporte de Movimientos"],
            [],
            [],
            ["Tipo de Transacción", "Origen", "Destino", "Monto", "Mensaje", "Fecha de operación"],
            *(
                (
                    "TE PAGÓ",
                    a.texto,
                    "Imprenta inventada",
                    a.importe / 100,
                    a.mensaje or None,
                    f"{a.fecha:%d/%m/%Y} {a.hora:%H:%M:%S}",
                )
                for a in filas
            ),
        ]
    )


def _soles(importe: int) -> str:
    return f"{importe // 100}.{importe % 100:02}"


def _comprobante(clase: str, numero: str, f: Factura, dentro: str, total: int) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- Ejemplo inventado y sin firma: no es un comprobante de pago. -->
<{clase} xmlns="{_UBL}{clase}-2" xmlns:cac="{_UBL}CommonAggregateComponents-2"
  xmlns:cbc="{_UBL}CommonBasicComponents-2">
  <cbc:ID>{numero}</cbc:ID>
  <cbc:IssueDate>{f.emision}</cbc:IssueDate>
  <cbc:DocumentCurrencyCode>{f.moneda}</cbc:DocumentCurrencyCode>
  <cac:AccountingCustomerParty><cac:Party>
    <cac:PartyIdentification><cbc:ID schemeID="{6 if len(f.doc) == 11 else 1}">{f.doc}</cbc:ID>
    </cac:PartyIdentification>
    <cac:PartyLegalEntity><cbc:RegistrationName>{escape(f.cliente)}</cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingCustomerParty>
{dentro}  <cac:LegalMonetaryTotal>
    <cbc:PayableAmount currencyID="{f.moneda}">{_soles(total)}</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
</{clase}>
"""


def _factura(f: Factura) -> str:
    dentro = ""
    if f.detraccion:
        dentro += f"""  <cac:PaymentTerms><cbc:ID>Detraccion</cbc:ID><cbc:PaymentMeansID>022</cbc:PaymentMeansID>
    <cbc:PaymentPercent>{f.detraccion}</cbc:PaymentPercent></cac:PaymentTerms>
"""
    if f.retencion:
        dentro += f"""  <cac:AllowanceCharge><cbc:ChargeIndicator>false</cbc:ChargeIndicator>
    <cbc:AllowanceChargeReasonCode>62</cbc:AllowanceChargeReasonCode>
    <cbc:MultiplierFactorNumeric>{f.retencion / 100}</cbc:MultiplierFactorNumeric></cac:AllowanceCharge>
"""
    plazos = [(c.vence, c.importe) for c in f.cuotas] or ([(f.vence, f.total)] if f.vence > f.emision else [])
    for i, (vence, importe) in enumerate(plazos, 1):
        dentro += f"""  <cac:PaymentTerms><cbc:ID>FormaPago</cbc:ID><cbc:PaymentMeansID>Cuota{i:03}</cbc:PaymentMeansID>
    <cbc:Amount currencyID="{f.moneda}">{_soles(importe)}</cbc:Amount><cbc:PaymentDueDate>{vence}</cbc:PaymentDueDate>
  </cac:PaymentTerms>
"""
    return _comprobante("Invoice", f.numero, f, dentro, f.total)


def _nota(numero: str, f: Factura, importe: int, motivo: str) -> str:
    dentro = f"""  <cac:DiscrepancyResponse><cbc:ReferenceID>{f.numero}</cbc:ReferenceID>
    <cbc:ResponseCode>{motivo}</cbc:ResponseCode></cac:DiscrepancyResponse>
  <cac:BillingReference><cac:InvoiceDocumentReference><cbc:ID>{f.numero}</cbc:ID>
  </cac:InvoiceDocumentReference></cac:BillingReference>
"""
    return _comprobante("CreditNote", numero, f, dentro, importe)


def _sunat(facturas: Iterable[Factura]) -> bytes:
    salida = BytesIO()
    notas = 0
    with ZipFile(salida, "w", ZIP_DEFLATED) as zip_:

        def meter(numero: str, texto: str) -> None:
            ficha = ZipInfo(f"{numero}.xml", _NACE)
            ficha.compress_type = ZIP_DEFLATED
            zip_.writestr(ficha, texto)

        for f in facturas:
            meter(f.numero, _factura(f))
            # Un XML no dice que está anulado: en la vida real se anula con una nota de crédito por el total.
            if rebaja := f.total if f.anulada else f.nota_credito:
                notas += 1
                numero = f"FC01-{notas}"
                meter(numero, _nota(numero, f, rebaja, "01" if f.anulada else "07"))
    return salida.getvalue()


def fabricar(caso: Caso) -> dict[str, bytes]:
    banco = [a for a in caso.abonos if a.fuente == "banco"]
    return {
        SOLES: _banco([a for a in banco if a.moneda == "PEN"], "Soles", 821_430),
        DOLARES: _banco([a for a in banco if a.moneda == "USD"], "Dólares", 31_000),
        YAPE: _yape([a for a in caso.abonos if a.fuente == "yape"]),
        FACTURAS: _sunat(caso.facturas),
    }


def describir(archivos: dict[str, bytes]) -> list[Archivo]:
    salen = []
    with TemporaryDirectory() as carpeta:
        for nombre, crudo in archivos.items():
            ruta = Path(carpeta, nombre)
            ruta.write_bytes(crudo)
            if ruta.suffix == ".zip":
                facturas = [f for f in leer_zip(ruta) if isinstance(f, Factura)]
                filas = [(f.cliente, escribir(f.total, f.moneda)) for f in facturas if f.doc.startswith("20")]
                salen.append(Archivo(fuente="sunat", nombre=nombre, cuantos=len(facturas), muestra=filas[2:5]))
            else:
                abonos = leer_excel(ruta)
                filas = [(a.texto, escribir(a.importe, a.moneda)) for a in abonos]
                salen.append(Archivo(fuente=abonos[0].fuente, nombre=nombre, cuantos=len(abonos), muestra=filas[1:4]))
    return salen

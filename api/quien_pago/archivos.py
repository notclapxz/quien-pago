"""Lee los archivos de verdad: el Excel de movimientos del BCP, el de Yape, las facturas en XML y una tabla en CSV.

Las columnas del BCP y de Yape salen de lo que esperan varios programas públicos que los leen, no de una guía del banco.
Ante algo que no entiende, no adivina: dice qué archivo, qué fila y qué esperaba.
"""

import csv
import re
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path
from typing import Any, Literal
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook  # type: ignore[import-untyped]

from quien_pago.dinero import centimos
from quien_pago.modelo import Abono, Cuota, Factura, Moneda
from quien_pago.textos import normalizar

FILAS_ANTES_DE_LOS_TITULOS = 30
TOPE_XML = 5_000_000


class ArchivoRaro(ValueError):
    """Un archivo que no se puede leer, dicho para quien lo bajó del banco."""


# ── Excel ───────────────────────────────────────────────────────────────────────────────────────────────


def _celdas(ruta: Path) -> list[tuple[Any, ...]]:
    try:
        libro = load_workbook(ruta, read_only=True, data_only=True)
    except (BadZipFile, KeyError, OSError, ValueError) as error:
        pista = "es un Excel antiguo: ábrelo y guárdalo como .xlsx" if ruta.suffix == ".xls" else "no es un Excel sano"
        raise ArchivoRaro(f"{ruta.name}: {pista}") from error
    try:
        hoja = libro.worksheets[0]
        # Algunos exportadores mienten sobre el tamaño de la hoja y sin esto solo se vería la primera celda.
        hoja.reset_dimensions()
        return [tuple(fila) for fila in hoja.iter_rows(values_only=True)]
    finally:
        libro.close()


def _titulos(filas: Sequence[tuple[Any, ...]], hacen_falta: set[str]) -> tuple[int, dict[str, int]] | None:
    """La fila de títulos se busca: encima van la cuenta, el saldo y lo que el banco quiera."""
    for i, fila in enumerate(filas[:FILAS_ANTES_DE_LOS_TITULOS]):
        columnas = {normalizar(str(c)): j for j, c in reversed(list(enumerate(fila))) if c is not None}
        if hacen_falta <= columnas.keys():
            return i, columnas
    return None


def _importe(valor: Any, donde: str) -> int:
    """Número o texto: «1,250.00», «S/ 1250.00», «-85.5»."""
    if isinstance(valor, int | float):
        exacto = Decimal(str(valor))
        if exacto != round(exacto, 2):
            raise ArchivoRaro(f"{donde}: «{valor}» tiene más de dos decimales")
        return int(exacto * 100)
    texto = re.sub(r"S/\.?|US\$|\$|\s", "", str(valor or ""))
    if not re.fullmatch(r"-?(\d+|\d{1,3}(,\d{3})+)(\.\d{1,2})?", texto):
        raise ArchivoRaro(f"{donde}: «{valor}» no parece un importe")
    return centimos(texto.replace(",", ""))


def _fecha_hora(valor: Any, donde: str) -> tuple[date, time | None]:
    if isinstance(valor, datetime):
        return valor.date(), valor.time().replace(microsecond=0) if valor.time() != time.min else None
    if isinstance(valor, date):
        return valor, None
    texto = str(valor or "").strip()
    for forma in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            leido = datetime.strptime(texto, forma)  # noqa: DTZ007 - son horas de Perú, sin zona
        except ValueError:
            continue
        return leido.date(), leido.time() if "%H" in forma else None
    raise ArchivoRaro(f"{donde}: «{texto}» no es una fecha como 28/11/2026")


def _hora(valor: Any) -> time | None:
    if isinstance(valor, datetime):
        return valor.time()
    if isinstance(valor, time):
        return valor
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", str(valor or "").strip())
    return time(int(m[1]), int(m[2]), int(m[3] or 0)) if m else None


def leer_excel(ruta: Path) -> list[Abono]:
    """El del BCP o el de Yape: se reconoce por sus títulos."""
    filas = _celdas(ruta)
    if hallado := _titulos(filas, {"FECHA", "DESCRIPCION OPERACION", "MONTO"}):
        return _bcp(ruta, filas, *hallado)
    if hallado := _titulos(filas, {"TIPO DE TRANSACCION", "ORIGEN", "MONTO", "FECHA DE OPERACION"}):
        return _yape(ruta, filas, *hallado)
    raise ArchivoRaro(
        f"{ruta.name}: no encuentro los títulos. El del BCP trae «Fecha», «Descripción operación» y «Monto»; "
        "el de Yape, «Tipo de Transacción», «Origen», «Monto» y «Fecha de operación»"
    )


def _datos(filas: Sequence[tuple[Any, ...]], titulos: int, columna: int) -> Iterator[tuple[int, tuple[Any, ...]]]:
    """Las filas con algo en esa columna, con el número que tienen en el Excel."""
    for i, fila in enumerate(filas[titulos + 1 :], titulos + 2):
        if columna < len(fila) and fila[columna] not in (None, ""):
            yield i, fila


def _bcp(ruta: Path, filas: Sequence[tuple[Any, ...]], titulos: int, columnas: dict[str, int]) -> list[Abono]:
    encima = normalizar(" ".join(str(c) for fila in filas[:titulos] for c in fila if c is not None))
    moneda: Moneda = "USD" if re.search(r"\b(DOLARES|USD|US)\b", encima) else "PEN"
    operacion = next((columnas[c] for c in ("OPERACION NUMERO", "NO OPERACION", "N OPERACION") if c in columnas), None)
    hora = columnas.get("OPERACION HORA")
    salen = []
    for i, fila in _datos(filas, titulos, columnas["MONTO"]):
        donde = f"{ruta.name}, fila {i}"
        dia, _ = _fecha_hora(fila[columnas["FECHA"]], donde)
        importe = _importe(fila[columnas["MONTO"]], donde)
        if importe:
            salen.append(
                Abono(
                    id=f"{ruta.stem}:{i}",
                    fuente="banco",
                    fecha=dia,
                    importe=importe,
                    texto=str(fila[columnas["DESCRIPCION OPERACION"]] or "").rstrip(),
                    hora=_hora(fila[hora]) if hora is not None else None,
                    moneda=moneda,
                    # Excel se come los ceros de delante: «00133294» llega como 133294.
                    operacion=str(fila[operacion] or "").strip().zfill(8) if operacion is not None else "",
                )
            )
    return salen


def _yape(ruta: Path, filas: Sequence[tuple[Any, ...]], titulos: int, columnas: dict[str, int]) -> list[Abono]:
    salen = []
    for i, fila in _datos(filas, titulos, columnas["MONTO"]):
        if not normalizar(str(fila[columnas["TIPO DE TRANSACCION"]])).startswith("TE PAGO"):
            continue  # lo que salió no paga facturas
        donde = f"{ruta.name}, fila {i}"
        dia, hora = _fecha_hora(fila[columnas["FECHA DE OPERACION"]], donde)
        mensaje = fila[columnas["MENSAJE"]] if "MENSAJE" in columnas else ""
        salen.append(
            Abono(
                id=f"{ruta.stem}:{i}",
                fuente="yape",
                fecha=dia,
                importe=_importe(fila[columnas["MONTO"]], donde),
                texto=str(fila[columnas["ORIGEN"]] or "").strip(),
                hora=hora,
                mensaje=str(mensaje or "").strip(),
            )
        )
    return salen


# ── Facturas ────────────────────────────────────────────────────────────────────────────────────────────

_NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
# Notas de crédito que no bajan la deuda: corrigen la descripción (03) o las fechas y montos de las cuotas (13).
_NO_BAJAN = {"03", "13"}


def leer_xml(ruta: Path) -> Factura | tuple[Literal["nota"], str, int]:
    """Una factura o boleta de SUNAT, o una nota de crédito: a qué factura rebaja y cuánto."""
    return _xml(ruta.name, ruta.read_bytes())


def leer_zip(ruta: Path) -> Iterator[Factura | tuple[Literal["nota"], str, int]]:
    """SUNAT y los facturadores dan los XML dentro de un .zip. Se leen sin sacarlos; lo que no sea XML no se mira."""
    try:
        with ZipFile(ruta) as zip_:
            for ficha in zip_.infolist():
                if ficha.filename.lower().endswith(".xml") and not ficha.filename.startswith("__MACOSX"):
                    if ficha.file_size > TOPE_XML:
                        raise ArchivoRaro(f"{ruta.name}: {ficha.filename} es demasiado grande para ser un comprobante")
                    yield _xml(f"{ruta.name}, {ficha.filename}", zip_.read(ficha))
    except (BadZipFile, NotImplementedError, RuntimeError, OSError) as error:
        raise ArchivoRaro(f"{ruta.name}: no es un .zip sano, o tiene contraseña") from error


def _xml(archivo: str, crudo: bytes) -> Factura | tuple[Literal["nota"], str, int]:
    if b"<!DOCTYPE" in crudo or b"<!ENTITY" in crudo:
        raise ArchivoRaro(f"{archivo}: lleva un DOCTYPE, que un comprobante de SUNAT no trae. No lo abro")
    try:
        raiz = ET.fromstring(crudo)
    except ET.ParseError as error:
        raise ArchivoRaro(f"{archivo}: el XML está cortado o dañado ({error})") from error
    clase = raiz.tag.rpartition("}")[2]

    def texto(donde: str, desde: ET.Element = raiz) -> str:
        return (desde.findtext(donde, "", _NS) or "").strip()

    def obligatorio(donde: str, que: str) -> str:
        if valor := texto(donde):
            return valor
        raise ArchivoRaro(f"{archivo}: no trae {que}")

    try:
        total = centimos(obligatorio("cac:LegalMonetaryTotal/cbc:PayableAmount", "el importe total"))
        if clase == "CreditNote":
            motivo = texto("cac:DiscrepancyResponse/cbc:ResponseCode")
            de = obligatorio("cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID", "la factura que corrige")
            return "nota", de, 0 if motivo in _NO_BAJAN else total
        if clase != "Invoice":
            raise ArchivoRaro(f"{archivo}: es «{clase}», y solo leo facturas, boletas y notas de crédito")

        cuotas = []
        detraccion = None
        for forma in raiz.findall("cac:PaymentTerms", _NS):
            que, medio = texto("cbc:ID", forma), texto("cbc:PaymentMeansID", forma)
            if que == "Detraccion":
                detraccion = Decimal(texto("cbc:PaymentPercent", forma))
            elif medio.startswith("Cuota"):
                vence = date.fromisoformat(texto("cbc:PaymentDueDate", forma))
                cuotas.append(Cuota(vence, centimos(texto("cbc:Amount", forma))))
        retencion = next(
            (
                Decimal(texto("cbc:MultiplierFactorNumeric", c)) * 100
                for c in raiz.findall("cac:AllowanceCharge", _NS)
                if texto("cbc:AllowanceChargeReasonCode", c) == "62"
            ),
            None,
        )
        emision = date.fromisoformat(obligatorio("cbc:IssueDate", "la fecha de emisión"))
        vence = max((c.vence for c in cuotas), default=None) or date.fromisoformat(
            texto("cbc:DueDate") or emision.isoformat()
        )
        cliente = "cac:AccountingCustomerParty/cac:Party/"
        moneda = obligatorio("cbc:DocumentCurrencyCode", "la moneda")
        if moneda not in ("PEN", "USD"):
            raise ArchivoRaro(f"{archivo}: está en {moneda}, y solo leo soles y dólares")
        return Factura(
            numero=obligatorio("cbc:ID", "el número"),
            cliente=obligatorio(f"{cliente}cac:PartyLegalEntity/cbc:RegistrationName", "el nombre del cliente"),
            doc=obligatorio(f"{cliente}cac:PartyIdentification/cbc:ID", "el RUC o DNI del cliente"),
            emision=emision,
            vence=max(vence, emision),
            total=total,
            moneda="USD" if moneda == "USD" else "PEN",
            detraccion=detraccion or None,
            retencion=None if detraccion else retencion,
            # Con una sola cuota no hay nada que repartir: es la factura entera a plazo.
            cuotas=tuple(sorted(cuotas, key=lambda c: c.vence)) if len(cuotas) > 1 else (),
        )
    except (ValueError, InvalidOperation) as error:
        if isinstance(error, ArchivoRaro):
            raise
        raise ArchivoRaro(f"{archivo}: una fecha o un importe no se entiende ({error})") from error


_COLUMNAS_CSV = ("numero", "cliente", "doc", "emision", "vence", "total")


def leer_csv(ruta: Path) -> list[Factura]:
    """Una tabla hecha a mano, para recibos por honorarios o para quien no tiene los XML."""
    try:
        crudo = ruta.read_text("utf-8-sig")
    except UnicodeDecodeError:
        crudo = ruta.read_text("cp1252")
    separador = ";" if crudo.partition("\n")[0].count(";") > crudo.partition("\n")[0].count(",") else ","
    tabla = csv.DictReader(StringIO(crudo), delimiter=separador)
    titulos = [t.strip().lower() for t in tabla.fieldnames or ()]
    if faltan := [c for c in _COLUMNAS_CSV if c not in titulos]:
        raise ArchivoRaro(f"{ruta.name}: faltan las columnas {', '.join(faltan)}")
    tabla.fieldnames = titulos
    salen = []
    for i, fila in enumerate(tabla, 2):
        donde = f"{ruta.name}, fila {i}"
        if not (fila["numero"] or "").strip():
            continue
        doc = (fila["doc"] or "").strip()
        if len(doc) not in (8, 11) or not doc.isdigit():
            raise ArchivoRaro(f"{donde}: «{doc}» no es un RUC (11 cifras) ni un DNI (8)")
        moneda = (fila.get("moneda") or "PEN").strip().upper()
        if moneda not in ("PEN", "USD"):
            raise ArchivoRaro(f"{donde}: «{moneda}» no es PEN ni USD")
        try:
            detraccion, retencion = (
                Decimal(v.strip().rstrip("%").strip()) if (v := fila.get(c) or "").strip() else None
                for c in ("detraccion", "retencion")
            )
        except InvalidOperation as error:
            raise ArchivoRaro(f"{donde}: la detracción o la retención va como 12, sin letras") from error
        salen.append(
            Factura(
                numero=(fila["numero"] or "").strip(),
                cliente=(fila["cliente"] or "").strip(),
                doc=doc,
                emision=_fecha_hora(fila["emision"], donde)[0],
                vence=_fecha_hora(fila["vence"], donde)[0],
                total=_importe(fila["total"], donde),
                moneda="USD" if moneda == "USD" else "PEN",
                detraccion=detraccion,
                retencion=retencion,
                nota_credito=_importe(fila.get("nota_credito") or 0, donde),
            )
        )
    return salen


# ── Una carpeta entera ──────────────────────────────────────────────────────────────────────────────────


def leer_carpeta(carpeta: Path) -> tuple[list[Factura], list[Abono]]:
    """Todo lo que haya: .xlsx del BCP o de Yape, .xml de SUNAT, sueltos o en .zip, y .csv de facturas."""
    facturas: dict[str, Factura] = {}
    abonos: list[Abono] = []
    notas: list[tuple[str, int]] = []
    for ruta in sorted(carpeta.iterdir()):
        nuevas: list[Factura] = []
        match ruta.suffix.lower():
            case ".xlsx" | ".xls" if not ruta.name.startswith("~$"):
                abonos += leer_excel(ruta)
            case ".csv":
                nuevas = leer_csv(ruta)
            case ".xml" | ".zip" as clase:
                for leido in [leer_xml(ruta)] if clase == ".xml" else leer_zip(ruta):
                    if isinstance(leido, Factura):
                        nuevas.append(leido)
                    else:
                        notas.append(leido[1:])
        for f in nuevas:
            if facturas.setdefault(f.numero, f) != f:
                raise ArchivoRaro(f"{ruta.name}: la {f.numero} ya estaba en otro archivo con otros datos")
    for numero, importe in notas:
        if numero in facturas:
            f = facturas[numero]
            facturas[numero] = replace(f, nota_credito=min(f.nota_credito + importe, f.total))
    if not facturas or not abonos:
        falta = "facturas (.xml, .zip o .csv)" if not facturas else "movimientos (.xlsx)"
        raise ArchivoRaro(f"En {carpeta} no hay {falta}")
    return list(facturas.values()), abonos

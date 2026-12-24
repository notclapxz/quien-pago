from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from quien_pago.archivos import ArchivoRaro, leer_carpeta, leer_csv, leer_excel, leer_xml
from quien_pago.base import borrar_viejos, conectar
from quien_pago.mio import main as mio
from quien_pago.modelo import Factura

BCP = ["Fecha", "Fecha valuta", "Descripción operación", "Monto", "Saldo", "Sucursal - agencia", "Operación - Número",
       "Operación - Hora", "Usuario", "UTC", "Referencia2"]  # fmt: skip
YAPE = ["Tipo de Transacción", "Origen", "Destino", "Monto", "Mensaje", "Fecha de operación"]


def excel(ruta: Path, *filas: list[Any]) -> Path:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None
    for fila in filas:
        hoja.append(fila)
    libro.save(ruta)
    return ruta


def bcp(ruta: Path, *filas: list[Any], moneda: str = "Soles") -> Path:
    return excel(ruta, ["Cuenta", "000-0000000-0-00"], ["Moneda", moneda], [], [], BCP, *filas)


def test_bcp(tmp_path: Path) -> None:
    ruta = bcp(
        tmp_path / "bcp.xlsx",
        ["28/11/2026", None, "DE CONSTRUCTORA LOS AL", 4154, 9000.5, "111-017", 133294, "10:14:05", "X", 2401, None],
        ["29/11/2026", None, "COMISION", "-1,250.50", 1, "111-017", "00000007", None, "X", 4032, None],
        [None, None, None, None, None, None, None, None, None, None, None],
    )
    uno, dos = leer_excel(ruta)
    assert (uno.fecha, uno.hora, uno.importe) == (date(2026, 11, 28), time(10, 14, 5), 415400)
    assert (uno.texto, uno.operacion, uno.moneda) == ("DE CONSTRUCTORA LOS AL", "00133294", "PEN")
    assert dos.importe == -125050


def test_bcp_en_dolares(tmp_path: Path) -> None:
    ruta = bcp(tmp_path / "d.xlsx", ["28/11/2026", None, "DE X", 10.1, 0, "", 1, None, "", 1, None], moneda="Dólares")
    assert [(a.moneda, a.importe) for a in leer_excel(ruta)] == [("USD", 1010)]


def test_yape_solo_lo_que_entra(tmp_path: Path) -> None:
    ruta = excel(
        tmp_path / "yape.xlsx",
        ["Reporte de Movimientos"],
        [],
        [],
        YAPE,
        ["TE PAGÓ", "Rosa Qui*", "Yo", "350.00", "gracias", "19/11/2026 08:47:59"],
        ["PAGASTE", "Yo", "Bodega*", "12.00", None, "19/11/2026 09:00:00"],
        ["TE PAGÓ", "PLIN - ANA TORRES", "Yo", 20, None, datetime(2026, 11, 20, 9, 1, 2)],  # noqa: DTZ001
    )
    uno, dos = leer_excel(ruta)
    assert (uno.texto, uno.mensaje, uno.importe, uno.hora) == ("Rosa Qui*", "gracias", 35000, time(8, 47, 59))
    assert (dos.texto, dos.mensaje, dos.hora) == ("PLIN - ANA TORRES", "", time(9, 1, 2))


@pytest.mark.parametrize(
    ("celda", "dice"),
    [("12,50", "fila 6: «12,50» no parece un importe"), (1.005, "más de dos decimales"), ("abc", "no parece")],
)
def test_un_importe_raro_dice_la_fila(tmp_path: Path, celda: Any, dice: str) -> None:
    ruta = bcp(tmp_path / "x.xlsx", ["28/11/2026", None, "DE X", celda, 0, "", 1, None, "", 1, None])
    with pytest.raises(ArchivoRaro, match=dice):
        leer_excel(ruta)


def test_una_fecha_rara_y_un_excel_que_no_lo_es(tmp_path: Path) -> None:
    with pytest.raises(ArchivoRaro, match="fila 6: «ayer» no es una fecha"):
        leer_excel(bcp(tmp_path / "x.xlsx", ["ayer", None, "DE X", 1, 0, "", 1, None, "", 1, None]))
    with pytest.raises(ArchivoRaro, match="no encuentro los títulos"):
        leer_excel(excel(tmp_path / "otro.xlsx", ["Hola"], ["mundo"]))
    roto = tmp_path / "roto.xlsx"
    roto.write_bytes(b"PK\x03\x04 cortado")
    with pytest.raises(ArchivoRaro, match="no es un Excel sano"):
        leer_excel(roto)


# ── XML ─────────────────────────────────────────────────────────────────────────────────────────────────

ESPACIOS = (
    'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
    'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"'
)


def xml(ruta: Path, clase: str, dentro: str, total: str = "4720.00") -> Path:
    ruta.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<{clase} xmlns="urn:oasis:names:specification:ubl:schema:xsd:{clase}-2" {ESPACIOS}>
  <cbc:ID>F001-231</cbc:ID><cbc:IssueDate>2026-11-03</cbc:IssueDate>
  <cbc:DocumentCurrencyCode>PEN</cbc:DocumentCurrencyCode>
  <cac:AccountingCustomerParty><cac:Party>
    <cac:PartyIdentification><cbc:ID schemeID="6">20999000012</cbc:ID></cac:PartyIdentification>
    <cac:PartyLegalEntity><cbc:RegistrationName><![CDATA[Los Álamos S.A.C.]]></cbc:RegistrationName>
    </cac:PartyLegalEntity>
  </cac:Party></cac:AccountingCustomerParty>
  {dentro}
  <cac:LegalMonetaryTotal><cbc:PayableAmount currencyID="PEN">{total}</cbc:PayableAmount></cac:LegalMonetaryTotal>
</{clase}>""",
        "utf-8",
    )
    return ruta


CREDITO = """
  <cac:PaymentTerms><cbc:ID>Detraccion</cbc:ID><cbc:PaymentMeansID>022</cbc:PaymentMeansID>
    <cbc:PaymentPercent>12</cbc:PaymentPercent><cbc:Amount currencyID="PEN">566</cbc:Amount></cac:PaymentTerms>
  <cac:PaymentTerms><cbc:ID>FormaPago</cbc:ID><cbc:PaymentMeansID>Credito</cbc:PaymentMeansID>
    <cbc:Amount currencyID="PEN">4154.00</cbc:Amount></cac:PaymentTerms>
  <cac:PaymentTerms><cbc:ID>FormaPago</cbc:ID><cbc:PaymentMeansID>Cuota001</cbc:PaymentMeansID>
    <cbc:Amount currencyID="PEN">2000.00</cbc:Amount><cbc:PaymentDueDate>2026-12-03</cbc:PaymentDueDate>
  </cac:PaymentTerms>
  <cac:PaymentTerms><cbc:ID>FormaPago</cbc:ID><cbc:PaymentMeansID>Cuota002</cbc:PaymentMeansID>
    <cbc:Amount currencyID="PEN">2154.00</cbc:Amount><cbc:PaymentDueDate>2027-01-03</cbc:PaymentDueDate>
  </cac:PaymentTerms>
"""


def test_factura_con_detraccion_y_cuotas(tmp_path: Path) -> None:
    f = leer_xml(xml(tmp_path / "f.xml", "Invoice", CREDITO))
    assert isinstance(f, Factura)
    assert (f.numero, f.cliente, f.doc, f.total) == ("F001-231", "Los Álamos S.A.C.", "20999000012", 472000)
    assert (f.detraccion, f.vence) == (Decimal(12), date(2027, 1, 3))
    assert [c.importe for c in f.cuotas] == [200000, 215400]


def test_factura_con_retencion(tmp_path: Path) -> None:
    dentro = """<cac:AllowanceCharge><cbc:ChargeIndicator>false</cbc:ChargeIndicator>
      <cbc:AllowanceChargeReasonCode>62</cbc:AllowanceChargeReasonCode>
      <cbc:MultiplierFactorNumeric>0.03</cbc:MultiplierFactorNumeric></cac:AllowanceCharge>"""
    f = leer_xml(xml(tmp_path / "f.xml", "Invoice", dentro))
    assert isinstance(f, Factura)
    assert f.retencion == 3


@pytest.mark.parametrize(("motivo", "baja"), [("01", 47200), ("07", 47200), ("03", 0), ("13", 0)])
def test_nota_de_credito(tmp_path: Path, motivo: str, baja: int) -> None:
    dentro = f"""<cac:DiscrepancyResponse><cbc:ResponseCode>{motivo}</cbc:ResponseCode></cac:DiscrepancyResponse>
      <cac:BillingReference><cac:InvoiceDocumentReference><cbc:ID>F001-9</cbc:ID></cac:InvoiceDocumentReference>
      </cac:BillingReference>"""
    assert leer_xml(xml(tmp_path / "n.xml", "CreditNote", dentro, "472.00")) == ("nota", "F001-9", baja)


def test_xml_que_no_se_abre(tmp_path: Path) -> None:
    malo = tmp_path / "m.xml"
    malo.write_text('<!DOCTYPE x [<!ENTITY a "b">]><Invoice/>')
    with pytest.raises(ArchivoRaro, match="DOCTYPE"):
        leer_xml(malo)
    malo.write_text("<Invoice><sin cerrar")
    with pytest.raises(ArchivoRaro, match="cortado o dañado"):
        leer_xml(malo)
    malo.write_text("<Invoice/>")
    with pytest.raises(ArchivoRaro, match="no trae el importe total"):
        leer_xml(malo)


# ── CSV y carpeta ───────────────────────────────────────────────────────────────────────────────────────


def test_csv_de_recibos_por_honorarios(tmp_path: Path) -> None:
    """Excel en español guarda con punto y coma y en cp1252."""
    ruta = tmp_path / "recibos.csv"
    ruta.write_bytes(
        "Numero;Cliente;Doc;Emision;Vence;Total;Retencion\n"
        'E001-5;Muñoz S.A.C.;20999000012;01/11/2026;15/11/2026;"2,000.00";8\n;;;;;;\n'.encode("cp1252")
    )
    (f,) = leer_csv(ruta)
    assert (f.cliente, f.total, f.retencion, f.vence) == ("Muñoz S.A.C.", 200000, Decimal(8), date(2026, 11, 15))


def test_csv_que_dice_que_falta(tmp_path: Path) -> None:
    ruta = tmp_path / "x.csv"
    ruta.write_text("numero,cliente,total\n")
    with pytest.raises(ArchivoRaro, match="faltan las columnas doc, emision, vence"):
        leer_csv(ruta)
    ruta.write_text("numero,cliente,doc,emision,vence,total\nE1,X,123,2026-11-01,2026-11-02,5\n")
    with pytest.raises(ArchivoRaro, match="fila 2: «123» no es un RUC"):
        leer_csv(ruta)


def test_una_carpeta_entera(tmp_path: Path) -> None:
    xml(tmp_path / "f.xml", "Invoice", "")
    nota = """<cac:BillingReference><cac:InvoiceDocumentReference><cbc:ID>F001-231</cbc:ID>
      </cac:InvoiceDocumentReference></cac:BillingReference>"""
    xml(tmp_path / "n.xml", "CreditNote", nota, "20.00")
    bcp(tmp_path / "b.xlsx", ["28/11/2026", None, "DE X", 1, 0, "", 1, None, "", 1, None])
    (tmp_path / "leeme.txt").write_text("no se mira")
    (f,), (a,) = leer_carpeta(tmp_path)
    assert (f.nota_credito, a.id) == (2000, "b:6")
    (tmp_path / "b.xlsx").unlink()
    with pytest.raises(ArchivoRaro, match="no hay movimientos"):
        leer_carpeta(tmp_path)


def test_tus_archivos_acaban_en_un_libro_que_no_se_borra(
    tmp_path: Path, direccion: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", direccion)
    xml(tmp_path / "f.xml", "Invoice", "")
    bcp(tmp_path / "b.xlsx", ["28/11/2026", None, "DE LOS ALAMOS SAC", 4720, 0, "", 1, None, "", 1, None])
    assert mio(str(tmp_path)) == 0
    assert "1 pagos: 1 cuadran, 0 los decides tú y 0 no." in capsys.readouterr().out
    with conectar(direccion) as c:
        c.execute("update libro set creado = now() - interval '3 days' where nombre = %s", (tmp_path.name,))
        borrar_viejos(c)
        assert c.execute("select propio from libro where nombre = %s", (tmp_path.name,)).fetchone() == {"propio": True}
    (tmp_path / "f.xml").write_text("<x")
    assert mio(str(tmp_path)) == 1

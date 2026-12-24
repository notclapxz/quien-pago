"""Dinero en céntimos enteros: con decimales binarios, 0.10 + 0.20 no da 0.30 y aquí un céntimo decide."""

import re
from decimal import ROUND_HALF_UP, Decimal

SIMBOLO = {"PEN": "S/", "USD": "US$"}
_IMPORTE = re.compile(r"-?\d+(\.\d{1,2})?")


def centimos(texto: str) -> int:
    """«4720.00» → 472000. Solo acepta la forma limpia; cada lector de archivos limpia la suya."""
    if not _IMPORTE.fullmatch(texto):
        raise ValueError(f"«{texto}» no es un importe con punto decimal")
    return int(Decimal(texto) * 100)


def escribir(importe: int, moneda: str = "PEN") -> str:
    """472000 → «S/ 4,720.00»."""
    signo = "-" if importe < 0 else ""
    return f"{signo}{SIMBOLO[moneda]} {abs(importe) // 100:,}.{abs(importe) % 100:02d}"


def porcentaje(importe: int, pct: Decimal) -> int:
    """El porcentaje, al céntimo más cercano."""
    return int((importe * pct / 100).quantize(Decimal(1), ROUND_HALF_UP))


def porcentaje_en_soles_enteros(importe: int, pct: Decimal) -> int:
    """El depósito de la detracción se «podrá» hacer sin decimales, redondeando según el primer decimal.

    R.S. 183-2004/SUNAT, Quinta Disposición Final. Se redondea el producto sin tocar: pasar antes por el
    céntimo convierte 566.496 en 566.50, y de ahí en 567 en vez de 566.
    """
    return int((importe * pct / 10000).quantize(Decimal(1), ROUND_HALF_UP)) * 100

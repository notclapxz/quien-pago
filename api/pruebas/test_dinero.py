from decimal import Decimal

import pytest

from quien_pago.dinero import centimos, escribir, porcentaje, porcentaje_en_soles_enteros


def test_el_deposito_se_redondea_sin_pasar_por_el_centimo() -> None:
    # 4720.80 × 12 % = 566.496: el primer decimal es 4, así que quedan 566.
    assert porcentaje(472080, Decimal(12)) == 56650
    assert porcentaje_en_soles_enteros(472080, Decimal(12)) == 56600


def test_ida_y_vuelta() -> None:
    assert centimos("4720.00") == 472000
    assert centimos("0.1") == 10
    assert escribir(472000) == "S/ 4,720.00"
    assert escribir(-5, "USD") == "-US$ 0.05"


@pytest.mark.parametrize("texto", ["4,720.00", "S/ 10", "", "1.234", "1e3"])
def test_lo_dudoso_no_se_adivina(texto: str) -> None:
    with pytest.raises(ValueError, match="no es un importe"):
        centimos(texto)

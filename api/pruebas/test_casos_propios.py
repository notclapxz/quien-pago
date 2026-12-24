from pathlib import Path

import pytest

from medicion.casos import leer
from medicion.puntuar import puntuar

PROPIOS = sorted((Path(__file__).parents[2] / "casos" / "propios").glob("*.toml"))


@pytest.mark.parametrize("ruta", PROPIOS, ids=lambda r: r.stem)
def test_no_afirma_nada_falso(ruta: Path) -> None:
    assert puntuar(leer(ruta)).malos == []


# Lo que cruza solo en cada caso. Si baja, el motor se volvió más miedoso; si sube, hay que mirar por qué.
SOLOS = {
    "a-medio-pagar-no-es-igual": 1,
    "cuotas": 2,
    "detraccion-en-soles-enteros": 2,
    "dolares-pagados-en-soles": 1,
    "dos-facturas-con-detraccion": 1,
    "dos-facturas-iguales": 2,
    "el-banco-lo-echa-atras": 1,
    "en-partes": 3,
    "justo-la-mitad-de-otra": 0,
    "lo-que-no-es-de-una-factura": 0,
    "no-se-sabe-quien": 0,
    "nombra-una-anulada": 0,
    "otro-con-parte-del-nombre": 0,
    "paga-de-menos": 1,
    "paga-dos-veces": 1,
    "retenciones": 2,
    "suma-por-casualidad": 0,
    "un-pago-sin-nombre-llego-antes": 0,
    "ya-lo-conoce": 1,
    "yape-en-los-dos-archivos": 2,
}


@pytest.mark.parametrize("ruta", PROPIOS, ids=lambda r: r.stem)
def test_cruza_solo_lo_que_puede(ruta: Path) -> None:
    assert puntuar(leer(ruta)).solos == SOLOS[ruta.stem]

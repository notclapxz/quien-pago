"""Los archivos que se bajan de la portada son los de la demo: leerlos da el mismo cruce."""

from pathlib import Path

from fabricar import describir, fabricar
from quien_pago.archivos import leer_carpeta
from quien_pago.decisiones import numerar
from quien_pago.demo import caso_de_ejemplo, repetir
from quien_pago.motor import cruzar
from quien_pago.vista import LibroVista, ver

PUBLICADOS = Path(__file__).parents[2] / "web" / "public" / "ejemplo"


def _cruce(libro: LibroVista) -> list[dict[str, object]]:
    return [p.model_dump(exclude={"id"}) for p in libro.pagos]


def test_los_publicados_dan_lo_mismo_que_la_demo() -> None:
    corte = caso_de_ejemplo().corte
    resultado = cruzar(*leer_carpeta(PUBLICADOS), corte)
    leido, demo = ver(None, "", corte, resultado, numerar({}, resultado)), repetir(())
    assert _cruce(leido) == _cruce(demo)
    assert leido.cuentas == demo.cuentas


def test_lo_que_cuenta_la_portada_sale_de_los_archivos() -> None:
    caso = caso_de_ejemplo()
    archivos = describir(fabricar(caso))
    assert sum(a.cuantos for a in archivos if a.fuente != "sunat") == len(caso.abonos)
    assert sum(a.cuantos for a in archivos if a.fuente == "sunat") == len(caso.facturas)
    assert all(len(a.muestra) == min(3, max(a.cuantos - 1, 0)) for a in archivos)

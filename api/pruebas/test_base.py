"""Lo que la base no deja hacer, también con dos personas a la vez."""

from collections.abc import Callable
from datetime import date
from threading import Barrier, Thread
from uuid import UUID

import pytest
from psycopg import errors

from quien_pago.base import Conexion, Libro, conectar, crear, reintentar
from quien_pago.modelo import Abono, Factura

DIA = date(2026, 11, 10)
APLICAR = """insert into aplicacion (libro, pago, factura, del_pago, a_la_factura, regla, frase, quien)
             values (%s, %s, %s, %s, %s, 'prueba', '', 'persona')"""


@pytest.fixture
def libro(direccion: str) -> UUID:
    """Dos pagos de 100 y dos facturas de 100."""
    with conectar(direccion) as c:
        facturas = [Factura(f"F001-{n}", "Rosa Quispe", "99000001", DIA, DIA, 10000) for n in (1, 2)]
        nuevo = crear(c, "prueba", DIA, facturas, [Abono(f"b{n}", "banco", DIA, 10000, "DE ROSA") for n in (1, 2)])
        for n in (1, 2):
            c.execute("insert into pago (libro, id, moneda, importe) values (%s, %s, 'PEN', 10000)", (nuevo, n))
            c.execute("insert into pago_fila (libro, pago, abono) values (%s, %s, %s)", (nuevo, n, f"b{n}"))
    return nuevo


def a_la_vez(direccion: str, *hacen: Callable[[Conexion], object]) -> list[Exception | None]:
    """Cada una en su conexión. Todas escriben antes de que ninguna confirme, salvo que la base las haga esperar."""
    salida = Barrier(len(hacen))
    errores: list[Exception | None] = [None] * len(hacen)

    def correr(i: int) -> None:
        try:
            with conectar(direccion) as c:
                c.execute("select count(*) from aplicacion").fetchone()
                salida.wait(timeout=10)
                hacen[i](c)
                c.execute("select pg_sleep(0.2)")
        except Exception as error:
            errores[i] = error

    hilos = [Thread(target=correr, args=(i,)) for i in range(len(hacen))]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return errores


def aplicado(direccion: str, libro: UUID) -> tuple[list[int], list[int]]:
    with conectar(direccion) as c:
        pagos = c.execute("select aplicado from pago where libro = %s order by id", (libro,)).fetchall()
        facturas = c.execute("select cobrado from factura where libro = %s order by numero", (libro,)).fetchall()
    return [p["aplicado"] for p in pagos], [f["cobrado"] for f in facturas]


def test_dos_personas_aplican_el_mismo_pago_y_pierde_una(direccion: str, libro: UUID) -> None:
    errores = a_la_vez(
        direccion,
        lambda c: c.execute(APLICAR, (libro, 1, "F001-1", 8000, 8000)),
        lambda c: c.execute(APLICAR, (libro, 1, "F001-2", 8000, 8000)),
    )
    assert sum(e is None for e in errores) == 1
    assert any(isinstance(e, errors.CheckViolation) for e in errores)
    assert aplicado(direccion, libro)[0] == [8000, 0]


def test_dos_pagos_a_la_misma_factura_no_la_cobran_de_mas(direccion: str, libro: UUID) -> None:
    errores = a_la_vez(
        direccion,
        lambda c: c.execute(APLICAR, (libro, 1, "F001-1", 8000, 8000)),
        lambda c: c.execute(APLICAR, (libro, 2, "F001-1", 8000, 8000)),
    )
    assert sum(e is None for e in errores) == 1
    assert aplicado(direccion, libro)[1] == [8000, 0]


def test_deshacer_a_la_vez_devuelve_el_dinero_una_sola_vez(direccion: str, libro: UUID) -> None:
    with conectar(direccion) as c:
        c.execute(APLICAR, (libro, 1, "F001-1", 10000, 10000))
    quitar = "update aplicacion set deshecha = now() where libro = %s"
    errores = a_la_vez(direccion, lambda c: c.execute(quitar, (libro,)), lambda c: c.execute(quitar, (libro,)))
    assert sum(e is None for e in errores) == 1
    assert aplicado(direccion, libro) == ([0, 0], [0, 0])


def test_abrir_un_libro_para_cambiarlo_hace_esperar_al_siguiente(direccion: str, libro: UUID) -> None:
    with conectar(direccion) as uno, conectar(direccion) as otro:
        Libro(uno, libro)
        otro.execute("set local lock_timeout = '100ms'")
        Libro(otro, libro, para_cambiar=False)  # leer no espera
        with pytest.raises(errors.LockNotAvailable):
            Libro(otro, libro)
        otro.rollback()


def test_un_interbloqueo_se_reintenta(direccion: str, libro: UUID) -> None:
    """Dos que tocan los mismos dos pagos en orden contrario: la base aborta a uno, y ese vuelve a empezar."""
    salida = Barrier(2)
    veces = [0, 0]

    def cruzado(i: int) -> None:
        orden = [(1, "F001-1"), (2, "F001-2")]

        def hacer(c: Conexion) -> None:
            veces[i] += 1
            primero, segundo = orden if i == 0 else reversed(orden)
            c.execute(APLICAR, (libro, *primero, 100, 100)) if i == 0 else c.execute(
                "update pago set descarte = null where libro = %s and id = %s", (libro, primero[0])
            )
            if veces[i] == 1:
                salida.wait(timeout=10)
            c.execute("update pago set descarte = null where libro = %s and id = %s", (libro, segundo[0]))

        reintentar(direccion, hacer)

    hilos = [Thread(target=cruzado, args=(i,)) for i in (0, 1)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sorted(veces) == [1, 2]
    assert aplicado(direccion, libro)[0] == [100, 0]


@pytest.mark.parametrize(
    "orden",
    [
        "update aplicacion set del_pago = 1 where libro = %s",
        "delete from aplicacion where libro = %s",
        "update pago set importe = 5000 where libro = %s and id = 1",
        "update pago set descarte = 'ajeno' where libro = %s and id = 1",
        "update factura set anulada = true where libro = %s and numero = 'F001-1'",
    ],
)
def test_lo_aplicado_no_se_corrige_por_detras(direccion: str, libro: UUID, orden: str) -> None:
    with conectar(direccion) as c:
        c.execute(APLICAR, (libro, 1, "F001-1", 10000, 10000))
    with pytest.raises((errors.CheckViolation, errors.RestrictViolation)), conectar(direccion) as c:
        c.execute(orden, (libro,))  # type: ignore[arg-type]


def test_borrar_el_libro_se_lo_lleva_todo(direccion: str, libro: UUID) -> None:
    with conectar(direccion) as c:
        c.execute(APLICAR, (libro, 1, "F001-1", 10000, 10000))
    with conectar(direccion) as c:
        c.execute("delete from libro where id = %s", (libro,))
        fila = c.execute("select count(*) as n from aplicacion where libro = %s", (libro,)).fetchone()
    assert fila == {"n": 0}

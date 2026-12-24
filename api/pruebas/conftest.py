"""Las pruebas de la base corren en un esquema propio que se crea y se borra. Sin DATABASE_URL_PRUEBAS, se saltan."""

import os
from collections.abc import Iterator
from uuid import uuid4

import psycopg
import pytest

from quien_pago.base import conectar, crear_tablas


@pytest.fixture(scope="session")
def direccion() -> Iterator[str]:
    raiz = os.environ.get("DATABASE_URL_PRUEBAS")
    if not raiz:
        if os.environ.get("CI"):
            pytest.fail("En integración continua la base es obligatoria")
        pytest.skip("falta DATABASE_URL_PRUEBAS")
    esquema = f"prueba_{uuid4().hex[:8]}"
    with psycopg.connect(raiz, autocommit=True) as conexion:
        conexion.execute(f"create schema {esquema}")  # type: ignore[arg-type]
    suya = f"{raiz}{'&' if '?' in raiz else '?'}options=-csearch_path%3D{esquema}"
    with conectar(suya) as conexion:
        crear_tablas(conexion)
    yield suya
    with psycopg.connect(raiz, autocommit=True) as conexion:
        conexion.execute(f"drop schema {esquema} cascade")  # type: ignore[arg-type]

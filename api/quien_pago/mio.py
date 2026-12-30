"""Tus archivos, en tu computadora: python -m quien_pago.mio carpeta/

Lee la carpeta, guarda el libro en tu base y dice dónde abrirlo. La demo no recibe archivos de nadie.
"""

import os
import sys
from pathlib import Path

from quien_pago.archivos import ArchivoRaro, leer_carpeta
from quien_pago.base import Conexion, Libro, crear, reintentar
from quien_pago.vista import LibroVista, ver


def guardar_carpeta(direccion: str, carpeta: Path, nombre: str) -> LibroVista:
    """Lee lo que haya, lo cruza y lo guarda. Lo que no entiende lo dice como `ArchivoRaro`, y no guarda nada."""
    facturas, abonos = leer_carpeta(carpeta)
    corte = max(a.fecha for a in abonos)
    # Lo emitido después del último movimiento no pudo pagarse todavía.
    facturas = [f for f in facturas if f.emision <= corte]

    def hacer(conexion: Conexion) -> LibroVista:
        libro = crear(conexion, nombre, corte, facturas, abonos, propio=True)
        abierto = Libro(conexion, libro)
        return ver(str(libro), nombre, corte, abierto.poner_al_dia(), abierto.numeros(), propio=True)

    return reintentar(direccion, hacer)


def main(carpeta: str) -> int:
    try:
        libro = guardar_carpeta(os.environ["DATABASE_URL"], Path(carpeta), Path(carpeta).resolve().name)
    except (ArchivoRaro, NotADirectoryError, FileNotFoundError) as error:
        print(error, file=sys.stderr)
        return 1
    c = libro.cuentas
    print(f"{c.pagos} pagos: {c.cuadran} cuadran, {c.decides} los decides tú y {c.no_cuadran} no.")
    print(f"Ábrelo en http://localhost:5173/?libro={libro.id}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))

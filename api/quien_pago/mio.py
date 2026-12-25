"""Tus archivos, en tu computadora: python -m quien_pago.mio carpeta/

Lee la carpeta, guarda el libro en tu base y dice dónde abrirlo. Por internet no se reciben archivos de nadie.
"""

import os
import sys
from pathlib import Path

from quien_pago.archivos import ArchivoRaro, leer_carpeta
from quien_pago.base import Conexion, Libro, crear, reintentar
from quien_pago.vista import ver


def main(carpeta: str) -> int:
    try:
        facturas, abonos = leer_carpeta(Path(carpeta))
    except (ArchivoRaro, NotADirectoryError, FileNotFoundError) as error:
        print(error, file=sys.stderr)
        return 1
    corte = max(a.fecha for a in abonos)
    # Lo emitido después del último movimiento no pudo pagarse todavía.
    facturas = [f for f in facturas if f.emision <= corte]

    def hacer(conexion: Conexion) -> str:
        libro = crear(conexion, Path(carpeta).resolve().name, corte, facturas, abonos, propio=True)
        abierto = Libro(conexion, libro)
        c = ver(str(libro), abierto.nombre, corte, abierto.poner_al_dia(), abierto.numeros()).cuentas
        print(f"{c.pagos} pagos: {c.cuadran} cuadran, {c.decides} los decides tú y {c.no_cuadran} no.")
        return str(libro)

    print(f"Ábrelo en http://localhost:5173/?libro={reintentar(os.environ['DATABASE_URL'], hacer)}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))

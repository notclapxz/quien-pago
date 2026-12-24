"""La API. Cada visita trabaja sobre su copia del ejemplo, que se borra al día."""

import os
import re
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from medicion.casos import leer
from quien_pago.base import Conexion, Libro, NoExiste, NoSePuede, borrar_viejos, crear, guardar_abonos, reintentar
from quien_pago.modelo import Abono
from quien_pago.motor import cruzar
from quien_pago.textos import normalizar
from quien_pago.vista import LibroVista, ver

EJEMPLO = Path(__file__).parents[1] / "ejemplo" / "noviembre.toml"
TOPE_LIBROS = 3000  # copias vivas a la vez: la base gratuita es pequeña
TOPE_ABONOS = 100  # filas por copia

app = FastAPI(title="Quién pagó", description="Cruza los pagos del banco y de Yape con las facturas.", version="0.1.0")


@app.exception_handler(NoExiste)
def _no_existe(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(NoSePuede)
def _no_se_puede(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)


def _direccion() -> str:
    direccion = os.environ.get("DATABASE_URL")
    if not direccion:
        raise HTTPException(503, "Falta la dirección de la base: DATABASE_URL")
    return direccion


@cache
def ejemplo_cruzado() -> LibroVista:
    caso = leer(EJEMPLO)
    resultado = cruzar(caso.facturas, caso.abonos, caso.corte, caso.conocidos)
    numeros = {d.pago.id: i for i, d in enumerate(resultado.pagos, 1)}
    return ver(None, caso.titulo, caso.corte, resultado, numeros)


def _cambiar(libro: UUID, cambio: Callable[[Libro], None]) -> LibroVista:
    """Un cambio y el libro como queda, en la misma transacción."""

    def hacer(conexion: Conexion) -> LibroVista:
        abierto = Libro(conexion, libro)
        cambio(abierto)
        abierto = Libro(conexion, libro)
        resultado = abierto.poner_al_dia()
        return ver(str(libro), abierto.nombre, abierto.corte, resultado, abierto.numeros(), propio=abierto.propio)

    return reintentar(_direccion(), hacer)


class Decision(BaseModel):
    """Una de las opciones, otra factura, o ninguna si no viene nada."""

    opcion: Annotated[str | None, Field(max_length=400)] = None
    factura: Annotated[str | None, Field(max_length=20)] = None


class PagoNuevo(BaseModel):
    nombre: Annotated[str, Field(min_length=1, max_length=60)]
    importe: Annotated[int, Field(gt=0, le=100_000_000, description="En céntimos")]


@app.get("/api/ejemplo")
def ejemplo(respuesta: Response) -> LibroVista:
    """El mes inventado, ya cruzado. Es igual para todos y no toca la base."""
    respuesta.headers["Cache-Control"] = "public, max-age=300, s-maxage=86400"
    return ejemplo_cruzado()


@app.post("/api/libros", status_code=201)
def nuevo_libro() -> LibroVista:
    """Una copia del ejemplo para esta visita."""

    def hacer(conexion: Conexion) -> LibroVista:
        borrar_viejos(conexion)
        fila = conexion.execute("select count(*) as n from libro").fetchone()
        if fila and fila["n"] >= TOPE_LIBROS:
            raise HTTPException(503, "Hay demasiada gente probando a la vez. Vuelve en un rato.")
        caso = leer(EJEMPLO)
        libro = crear(conexion, caso.titulo, caso.corte, caso.facturas, caso.abonos, caso.conocidos)
        abierto = Libro(conexion, libro)
        resultado = abierto.poner_al_dia()
        return ver(str(libro), abierto.nombre, abierto.corte, resultado, abierto.numeros(), propio=abierto.propio)

    return reintentar(_direccion(), hacer)


@app.get("/api/libros/{libro}")
def ver_libro(libro: UUID) -> LibroVista:
    def hacer(conexion: Conexion) -> LibroVista:
        abierto = Libro(conexion, libro, para_cambiar=False)
        return ver(
            str(libro), abierto.nombre, abierto.corte, abierto.correr(), abierto.numeros(), propio=abierto.propio
        )

    return reintentar(_direccion(), hacer)


@app.post("/api/libros/{libro}/pagos/{pago}/decidir")
def decidir(libro: UUID, pago: int, decision: Decision) -> LibroVista:
    return _cambiar(libro, lambda abierto: abierto.decidir(pago, decision.opcion, decision.factura))


@app.post("/api/libros/{libro}/pagos/{pago}/deshacer")
def deshacer(libro: UUID, pago: int) -> LibroVista:
    return _cambiar(libro, lambda abierto: abierto.deshacer(pago))


@app.post("/api/libros/{libro}/pagos", status_code=201)
def llega_un_pago(libro: UUID, nuevo: PagoNuevo) -> LibroVista:
    """Un pago inventado por quien mira, como lo escribiría el banco: recortado a 22 letras."""

    def cambio(abierto: Libro) -> None:
        if len(abierto.abonos) >= TOPE_ABONOS:
            raise NoSePuede("Ya añadiste bastantes pagos a esta copia")
        nombre = re.sub(r"\b(YAPE|PLIN)\b", "", normalizar(nuevo.nombre).replace("*", " ")).strip()
        if not nombre:
            raise NoSePuede("Escribe quién paga")
        fila = Abono(f"t{len(abierto.abonos) + 1}", "banco", abierto.corte, nuevo.importe, f"DE {nombre}"[:22].rstrip())
        guardar_abonos(abierto.conexion, libro, [fila])

    return _cambiar(libro, cambio)

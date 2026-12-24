"""La API. Cada visita trabaja sobre su copia del ejemplo, que se borra al día."""

import hmac
import logging
import os
import re
from collections.abc import Awaitable, Callable
from functools import cache
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from medicion.casos import leer
from quien_pago.base import (
    Conexion,
    Libro,
    NoExiste,
    NoSePuede,
    contar_visita,
    crear,
    guardar_abonos,
    hacer_sitio,
    reintentar,
)
from quien_pago.modelo import Abono
from quien_pago.motor import cruzar
from quien_pago.textos import normalizar
from quien_pago.vista import LibroVista, ver

EJEMPLO = Path(__file__).parents[1] / "ejemplo" / "noviembre.toml"
TOPE_COPIAS = 1000  # vivas a la vez: la base gratuita es pequeña
TOPE_ABONOS = 100  # filas por copia
TOPE_CAMBIOS = 100  # por copia
TOPE_CUERPO = 4096  # bytes de una petición: aquí no se suben archivos
VENTANA = 10  # minutos
TOPES = {"copia": 30, "peticion": 300}  # por visitante y ventana. Holgados: en una red móvil muchos salen por la misma

registro = logging.getLogger("quien_pago")
app = FastAPI(title="Quién pagó", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def _bordes(peticion: Request, seguir: Callable[[Request], Awaitable[Response]]) -> Response:
    largo = peticion.headers.get("content-length", "0")
    if "transfer-encoding" in peticion.headers or not largo.isdigit() or int(largo) > TOPE_CUERPO:
        return JSONResponse({"detail": "Esa petición es demasiado grande"}, status_code=413)
    respuesta = await seguir(peticion)
    respuesta.headers.setdefault("Cache-Control", "no-store")
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    return respuesta


@app.exception_handler(NoExiste)
def _no_existe(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(NoSePuede)
def _no_se_puede(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(RequestValidationError)
def _no_se_entiende(_: Request, __: Exception) -> JSONResponse:
    # La respuesta de fábrica repite lo que llegó, y hay cosas que llegan y no se pueden volver a escribir (NaN).
    return JSONResponse({"detail": "No entendí esos datos. Revísalos y vuelve a intentarlo."}, status_code=422)


@app.exception_handler(psycopg.Error)
def _falla_la_base(_: Request, error: Exception) -> JSONResponse:
    # El mensaje de la base puede llevar su dirección o lo que escribió la persona: se anota solo la clase.
    registro.error("falla la base: %s %s", type(error).__name__, getattr(error, "sqlstate", None))
    return JSONResponse(
        {"detail": "Ahora mismo no puedo guardar cambios. El ejemplo se puede leer igual."}, status_code=503
    )


def _direccion() -> str:
    direccion = os.environ.get("DATABASE_URL")
    if not direccion:
        registro.error("falta DATABASE_URL")
        raise HTTPException(503, "Esta demo no puede guardar cambios ahora mismo.")
    return direccion


def visitante(peticion: Request) -> str:
    """Una huella de quien pide. La cabecera solo vale en Vercel, que la escribe él: fuera, cualquiera la inventa."""
    texto = peticion.client.host if peticion.client else ""
    if os.environ.get("VERCEL"):
        texto = peticion.headers.get("x-vercel-forwarded-for", texto).partition(",")[0].strip()
    try:
        ip = ip_address(texto)
        ip = getattr(ip, "ipv4_mapped", None) or ip  # ::ffff:1.2.3.4 es 1.2.3.4
        # Una casa tiene millones de direcciones IPv6: se cuenta su red.
        texto = str(ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        pass
    # Con clave: sin ella, probar todas las direcciones IPv4 diría de quién es cada huella.
    clave = os.environ.get("DATABASE_URL", "")
    return hmac.digest(clave.encode(), texto.encode(), "sha256").hex()[:32]


def _operar(
    peticion: Request, que: str, hacer: Callable[[Conexion], LibroVista], *, solo_leer: bool = False
) -> LibroVista:
    """Cuenta la petición, y si no pasa del tope, la hace en una transacción."""
    quien_es = visitante(peticion)
    contada = False

    def con_tope(conexion: Conexion) -> LibroVista:
        nonlocal contada
        if not contada:
            veces = contar_visita(conexion, quien_es, que, VENTANA)
            conexion.commit()  # cuenta aunque lo de después falle
            contada = True
            if veces > TOPES[que]:
                raise HTTPException(429, f"Van demasiados cambios seguidos. Espera {VENTANA} minutos.")
        if solo_leer:
            # Leer no bloquea: todas sus consultas ven el mismo instante, aunque otro cambie o borre la copia.
            conexion.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conexion.execute("set local statement_timeout = '8s'")
        conexion.execute("set local lock_timeout = '5s'")
        return hacer(conexion)

    return reintentar(_direccion(), con_tope)


@cache
def ejemplo_cruzado() -> LibroVista:
    caso = leer(EJEMPLO)
    resultado = cruzar(caso.facturas, caso.abonos, caso.corte, caso.conocidos)
    numeros = {d.pago.id: i for i, d in enumerate(resultado.pagos, 1)}
    return ver(None, caso.titulo, caso.corte, resultado, numeros)


def _cambiar(peticion: Request, libro: UUID, cambio: Callable[[Libro], None]) -> LibroVista:
    """Un cambio y el libro como queda, en la misma transacción."""

    def hacer(conexion: Conexion) -> LibroVista:
        abierto = Libro(conexion, libro)
        abierto.anotar_cambio(TOPE_CAMBIOS)
        cambio(abierto)
        abierto = Libro(conexion, libro)
        resultado = abierto.poner_al_dia()
        return ver(str(libro), abierto.nombre, abierto.corte, resultado, abierto.numeros(), propio=abierto.propio)

    return _operar(peticion, "peticion", hacer)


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
def nuevo_libro(peticion: Request) -> LibroVista:
    """Una copia del ejemplo para esta visita."""

    def hacer(conexion: Conexion) -> LibroVista:
        if not hacer_sitio(conexion, TOPE_COPIAS):
            raise HTTPException(503, "Hay demasiada gente probando a la vez. Vuelve en un rato.")
        caso = leer(EJEMPLO)
        libro = crear(conexion, caso.titulo, caso.corte, caso.facturas, caso.abonos, caso.conocidos)
        abierto = Libro(conexion, libro)
        resultado = abierto.poner_al_dia()
        return ver(str(libro), abierto.nombre, abierto.corte, resultado, abierto.numeros(), propio=abierto.propio)

    return _operar(peticion, "copia", hacer)


@app.get("/api/libros/{libro}")
def ver_libro(peticion: Request, libro: UUID) -> LibroVista:
    def hacer(conexion: Conexion) -> LibroVista:
        abierto = Libro(conexion, libro, para_cambiar=False)
        return ver(
            str(libro), abierto.nombre, abierto.corte, abierto.correr(), abierto.numeros(), propio=abierto.propio
        )

    return _operar(peticion, "peticion", hacer, solo_leer=True)


@app.post("/api/libros/{libro}/pagos/{pago}/decidir")
def decidir(peticion: Request, libro: UUID, pago: int, decision: Decision) -> LibroVista:
    return _cambiar(peticion, libro, lambda abierto: abierto.decidir(pago, decision.opcion, decision.factura))


@app.post("/api/libros/{libro}/pagos/{pago}/deshacer")
def deshacer(peticion: Request, libro: UUID, pago: int) -> LibroVista:
    return _cambiar(peticion, libro, lambda abierto: abierto.deshacer(pago))


@app.post("/api/libros/{libro}/pagos", status_code=201)
def llega_un_pago(peticion: Request, libro: UUID, nuevo: PagoNuevo) -> LibroVista:
    """Un pago inventado por quien mira, como lo escribiría el banco: recortado a 22 letras."""

    def cambio(abierto: Libro) -> None:
        if len(abierto.abonos) >= TOPE_ABONOS:
            raise NoSePuede("Ya añadiste bastantes pagos a esta copia")
        nombre = re.sub(r"\b(YAPE|PLIN)\b", "", normalizar(nuevo.nombre).replace("*", " ")).strip()
        if not nombre:
            raise NoSePuede("Escribe quién paga")
        fila = Abono(f"t{len(abierto.abonos) + 1}", "banco", abierto.corte, nuevo.importe, f"DE {nombre}"[:22].rstrip())
        guardar_abonos(abierto.conexion, libro, [fila])

    return _cambiar(peticion, libro, cambio)

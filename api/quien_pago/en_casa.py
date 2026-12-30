"""La misma API y, además, tus archivos: uvicorn quien_pago.en_casa:app --port 8417

Es otra entrada a propósito. La publicada es web.py, que no tiene dónde subir nada: son nombres, RUC y dinero de otros.
"""

import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Base64Bytes, BaseModel, Field

from quien_pago.archivos import ArchivoRaro
from quien_pago.mio import guardar_carpeta
from quien_pago.vista import LibroVista
from quien_pago.web import app as publica

TOPE = 40_000_000  # bytes de una petición: caben unos 30 MB de archivos

app = FastAPI(title="Conciliación de pagos, en tu computadora", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def _tope(peticion: Request, seguir: Callable[[Request], Awaitable[Response]]) -> Response:
    largo = peticion.headers.get("content-length", "0")
    if "transfer-encoding" in peticion.headers or not largo.isdigit() or int(largo) > TOPE:
        return JSONResponse({"detail": "Son demasiados archivos a la vez. Hasta 30 MB."}, status_code=413)
    return await seguir(peticion)


class Subido(BaseModel):
    nombre: Annotated[str, Field(min_length=1, max_length=200)]
    contenido: Base64Bytes


class Subidos(BaseModel):
    archivos: Annotated[list[Subido], Field(min_length=1, max_length=2000)]


@app.post("/api/mio", status_code=201)
def mis_archivos(subidos: Subidos) -> LibroVista:
    """Se leen de una carpeta que desaparece al terminar. Queda lo cruzado, en tu base."""
    with TemporaryDirectory() as carpeta:
        for archivo in subidos.archivos:
            # El nombre lo pone quien sube: solo vale el final, y dos iguales no se pisan en silencio.
            nombre = archivo.nombre.replace("\\", "/").rpartition("/")[2].replace("\0", "")
            if nombre in ("", ".", "..") or len(nombre.encode()) > 200:
                raise HTTPException(422, "Un archivo llegó sin nombre, o con uno demasiado largo")
            ruta = Path(carpeta, nombre)
            if ruta.exists():
                raise HTTPException(422, f"Hay dos archivos que se llaman {nombre}. Cámbiale el nombre a uno.")
            ruta.write_bytes(archivo.contenido)
        try:
            return guardar_carpeta(os.environ["DATABASE_URL"], Path(carpeta), "Tus archivos")
        except ArchivoRaro as error:
            raise HTTPException(422, str(error).replace(f"En {carpeta} no", "No")) from error


app.mount("/", publica)

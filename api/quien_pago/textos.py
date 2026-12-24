"""Los textos del banco y los nombres de los clientes, en una forma que se pueda comparar."""

import re
import unicodedata
from datetime import date

_FORMAS = {
    "SOCIEDAD ANONIMA CERRADA": "SAC",
    "SOCIEDAD ANONIMA ABIERTA": "SAA",
    "SOCIEDAD ANONIMA": "SA",
    "S A C": "SAC",
    "S A A": "SAA",
    "E I R L": "EIRL",
    "S R L": "SRL",
    "S A": "SA",
}
_FORMA_LARGA = re.compile(r"\b(" + "|".join(_FORMAS) + r")\b")


def sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.upper()) if not unicodedata.combining(c))


def normalizar(texto: str) -> str:
    """«Constructora Los Álamos S.A.C.» → «CONSTRUCTORA LOS ALAMOS SAC». Conserva el asterisco con que Yape recorta."""
    limpio = " ".join(re.sub(r"[^A-Z0-9*]+", " ", sin_tildes(texto)).split())
    return _FORMA_LARGA.sub(lambda m: _FORMAS[m[1]], limpio)


_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
    "diciembre",
)  # fmt: skip


def dia(fecha: date) -> str:
    return f"{fecha.day} de {_MESES[fecha.month - 1]}"

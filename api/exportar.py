"""Escribe para la web los tipos de la API y el ejemplo ya cruzado. Se corre al cambiar la API o el ejemplo.

.venv/bin/python exportar.py            # escribe
.venv/bin/python exportar.py --revisar  # falla si lo escrito está viejo
"""

import json
import sys
from pathlib import Path
from typing import Any

from quien_pago.web import app, ejemplo_cruzado

WEB = Path(__file__).parents[1] / "web" / "src"
SIMPLES = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}


def tipo(esquema: dict[str, Any]) -> str:
    if "$ref" in esquema:
        return str(esquema["$ref"]).rpartition("/")[2]
    if "const" in esquema:
        return json.dumps(esquema["const"], ensure_ascii=False)
    if "enum" in esquema:
        return " | ".join(json.dumps(v, ensure_ascii=False) for v in esquema["enum"])
    if varios := esquema.get("anyOf") or esquema.get("oneOf"):
        return " | ".join(tipo(e) for e in varios)
    if esquema.get("type") == "array":
        cosa = tipo(esquema["items"])
        return f"({cosa})[]" if " | " in cosa else f"{cosa}[]"
    return SIMPLES[esquema["type"]]


def tipos() -> str:
    lineas = ["// Sale de la API con api/exportar.py. No se edita a mano."]
    for nombre, esquema in app.openapi()["components"]["schemas"].items():
        if nombre in ("HTTPValidationError", "ValidationError"):
            continue
        obligatorios = esquema.get("required", ())
        campos = (f"  {c}{'' if c in obligatorios else '?'}: {tipo(e)}" for c, e in esquema["properties"].items())
        lineas += ["", f"export interface {nombre} {{", *campos, "}"]
    return "\n".join(lineas) + "\n"


def main() -> int:
    archivos = {
        WEB / "tipos.ts": tipos(),
        WEB / "ejemplo.json": json.dumps(ejemplo_cruzado().model_dump(mode="json"), ensure_ascii=False, indent=1)
        + "\n",
    }
    if "--revisar" in sys.argv:
        viejos = [r.name for r, texto in archivos.items() if not r.exists() or r.read_text("utf-8") != texto]
        print(f"Están viejos: {viejos}. Corre exportar.py" if viejos else "Al día")
        return 1 if viejos else 0
    for ruta, texto in archivos.items():
        ruta.write_text(texto, "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Quién paga, según lo poco que dice el banco.

El banco recorta los nombres y muchas veces ni los pone. Aquí no se mide parecido: «Jose Luis Torres» y «Jose Luis
Flores» se parecen un 95 % y son dos personas. Un nombre señala a un cliente solo si todas sus palabras caben en él.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from quien_pago.modelo import Abono, Conocido, Factura, Pago
from quien_pago.textos import normalizar, sin_tildes

# Largo al que el banco corta la glosa: 22 en cuenta corriente y 18 en ahorros. Si llega ahí, la última palabra puede
# estar a medias.
CORTES_DEL_BANCO = {18, 22}

FORMAS_JURIDICAS = {"SAC", "SA", "SAA", "SRL", "EIRL", "SCRL"}
ENLACES = {"DE", "DEL", "LA", "LAS", "LOS", "EL", "Y", "E"}

# Palabras que llevan cientos de empresas: solas no señalan a nadie.
GENERICAS = FORMAS_JURIDICAS | {
    "AGENCIA", "ASOCIACION", "BOTICA", "CENTRO", "CLINICA", "COLEGIO", "COMERCIAL", "COMERCIALIZADORA", "COMPANIA",
    "CONSORCIO", "CONSTRUCTORA", "CONSULTORA", "CORPORACION", "DISTRIBUIDORA", "EMPRESA", "ESTUDIO", "FARMACIA",
    "FERRETERIA", "GRUPO", "HOTEL", "IMPORTACIONES", "INDUSTRIAS", "INSTITUTO", "INVERSIONES", "LIBRERIA", "MINIMARKET",
    "MULTISERVICIOS", "NEGOCIOS", "PANADERIA", "PERU", "PERUANA", "POLLERIA", "RESTAURANTE", "SERVICIOS", "TALLER",
    "TIENDA", "TRANSPORTES",
}  # fmt: skip

# Con esto empieza la glosa y no es parte del nombre.
_CANAL = {
    "ABON", "ABONO", "BCO", "BM", "CTA", "CTAS", "DE", "DEP", "DEPOSITO", "EFECTIVO", "INTERB", "PAGO", "PLIN", "TERC",
    "TLC", "TRAN", "TRANSF", "TRANSFERENCIA", "VARIOS", "YAPE",
}  # fmt: skip
_BANCOS = re.compile(r"^(INTERBA|SCOTIA|BBVA|NACION|MIBANCO|BCP|BANBIF|PICHINCHA|CAJA|CREDITO|AG\b|AGENCIA|CCE)")
_NO_ES_COBRO = re.compile(r"^(INTERES|EXTORNO|DEVOLUCION|REVERSION|ANULACION)")
_PASARELAS = {"CULQI": "Culqi", "IZIPAY": "Izipay", "NIUBIZ": "Niubiz", "COMPANIA PERUANA DE": "Niubiz"}

_LISTA = r"0*(\d{1,8})\b(?!\s*(?:DE|SOLES)\b)((?:\s*(?:,|/|\+|&|-|\bY\b|\bE\b)\s*0*\d{1,8}\b(?!\s*(?:DE|SOLES)\b))*)"
_CON_SERIE = re.compile(r"\b([FEB][A-Z0-9]{2}\d)\s*[- ]\s*" + _LISTA)
_CON_PALABRA = re.compile(
    r"\b(?:FACTURAS?|FACTS?|FACS?|FTS?|F/|RECIBOS?|RXH|RHE|BOLETAS?|BOL)\.?\s*(?:N(?:RO|UM|[°º])?\.?\s*)?" + _LISTA
)
_DOCUMENTO = re.compile(r"(?<!\d)0*(\d{11}|\d{8})(?!\d)")
_EFECTIVO_CON_CODIGO = re.compile(r"^EFECTIVO\s*(\d{14})$")


@dataclass(frozen=True, slots=True)
class Quien:
    """Lo que se sabe del que paga."""

    clientes: frozenset[str] = frozenset()  # los RUC o DNI con los que es compatible
    citadas: frozenset[str] = frozenset()  # las facturas que nombra
    cita_perdida: bool = False  # nombra una factura que no está en la lista, o no se sabe cuál de varias
    conflicto: bool = False  # una señal dice un cliente y otra dice otro
    nombre: str = ""  # el nombre que trae, sea de un cliente o no
    pasarela: str = ""
    no_es_cobro: bool = False

    @property
    def seguro(self) -> bool:
        return len(self.clientes) == 1 and not self.conflicto and not self.cita_perdida


@dataclass(frozen=True, slots=True)
class Nombre:
    palabras: tuple[str, ...]
    cortado: bool  # la última palabra puede estar a medias

    def cabe_en(self, cliente: str, persona: bool = False) -> bool:
        """Cada palabra es una palabra distinta del cliente; la última, si está cortada, el comienzo de una."""
        suyas = normalizar(cliente).split()
        libres = [p for p in suyas if p not in ENLACES]
        *enteras, ultima = self.palabras
        if not self.cortado:
            enteras.append(ultima)
        coinciden = []
        for palabra in enteras:
            if palabra in ENLACES:
                continue
            if palabra not in libres:
                return False
            libres.remove(palabra)
            coinciden.append(palabra)
        if self.cortado:
            de = next((p for p in libres if p.startswith(ultima)), None)
            if de is not None:
                libres.remove(de)
                coinciden.append(ultima)
            elif not any(p.startswith(ultima) for p in suyas if p in ENLACES):
                return False
        if persona and not self._en_orden([p for p in suyas if p not in ENLACES]):
            return False
        # «CONSTRUCTORA L» cabe en muchas; «JUAN», también. Hacen falta tres letras propias, y dos palabras o el nombre
        # entero. Los enlaces cuentan: «LOS AL» distingue más que «AL».
        propias = sum(len(p) for p in self.palabras if p not in GENERICAS)
        return propias >= 3 and (len(coinciden) >= 2 or all(p in GENERICAS for p in libres))

    def _en_orden(self, suyas: list[str]) -> bool:
        """Una persona empieza por su primer nombre o por su primer apellido, y no se salta el comienzo.

        «Juan Soto» no es «Lucía Juan Soto». El registro y el banco pueden poner los apellidos delante o detrás.
        """
        mias = [p for p in self.palabras if p not in ENLACES]
        for orden in (suyas, suyas[2:] + suyas[:2], suyas[-2:] + suyas[:-2]):
            quedan = iter(orden)
            if mias and orden[0].startswith(mias[0]) and all(any(s.startswith(m) for s in quedan) for m in mias):
                return True
        return False


def nombre_en(fila: Abono) -> Nombre | None:
    """El nombre que trae una fila, si trae alguno."""
    texto = sin_tildes(fila.texto)
    if fila.fuente == "yape":
        palabras = normalizar(texto.replace("*", " ")).split()
        if palabras and palabras[0] == "PLIN":
            palabras = palabras[1:]
        return Nombre(tuple(palabras), texto.rstrip().endswith("*")) if palabras else None
    # «EFECTIVO» va pegado al nombre, y si el nombre es corto lo rellena con espacios por delante: ahí no hay corte.
    relleno = texto.startswith("EFECTIVO ")
    if texto.startswith("EFECTIVO"):
        texto = "EFECTIVO " + texto.removeprefix("EFECTIVO")
    palabras = normalizar(texto.replace("*", " ")).split()
    if _NO_ES_COBRO.match(" ".join(palabras)):
        return None
    canal = 0
    while canal < len(palabras) and palabras[canal] in _CANAL:
        canal += 1
    resto = palabras[canal:]
    if canal == 0 or not resto or _BANCOS.match(" ".join(resto)) or any(p.isdigit() for p in resto):
        return None
    if sum(map(len, resto)) < 3:
        return None
    return Nombre(tuple(resto), "*" in fila.texto or (len(fila.texto) in CORTES_DEL_BANCO and not relleno))


def _numeros(primero: str, lista: str) -> list[int]:
    return [int(primero), *map(int, re.findall(r"\d+", lista))]


def _citas(texto: str, facturas: Sequence[Factura]) -> tuple[list[frozenset[str]], bool]:
    """Por cada factura nombrada, cuáles podrían ser; y si nombra alguna que no está."""
    limpio = sin_tildes(texto)
    por_numero: dict[int, list[Factura]] = {}
    for f in facturas:
        cola = f.numero.rpartition("-")[2]
        if cola.isdigit():
            por_numero.setdefault(int(cola), []).append(f)
    citas: list[frozenset[str]] = []
    perdida = False
    for m in _CON_SERIE.finditer(limpio):
        for n in _numeros(m[2], m[3]):
            cual = frozenset(f.numero for f in por_numero.get(n, ()) if f.numero.upper().startswith(m[1]))
            citas.append(cual) if cual else (perdida := True)
    for m in _CON_PALABRA.finditer(_CON_SERIE.sub(" ", limpio)):
        for n in _numeros(m[1], m[2]):
            cual = frozenset(f.numero for f in por_numero.get(n, ()))
            citas.append(cual) if cual else (perdida := True)
    return citas, perdida


def _documentos(fila: Abono) -> set[str]:
    texto = sin_tildes(fila.texto)
    if m := _EFECTIVO_CON_CODIGO.match(texto):
        sin_ceros = m[1].lstrip("0")
        return {sin_ceros.zfill(8)} if len(sin_ceros) <= 8 else {sin_ceros}
    return set(_DOCUMENTO.findall(texto)) | set(_DOCUMENTO.findall(sin_tildes(fila.mensaje)))


def _mismo_documento(doc: str, cliente: str) -> bool:
    """El RUC de una persona lleva su DNI dentro: 10 + DNI + una cifra."""
    if doc == cliente:
        return True
    dni, ruc = sorted((doc, cliente), key=len)
    return len(dni) == 8 and len(ruc) == 11 and ruc.startswith("10") and ruc[2:10] == dni


def _es_persona(doc: str) -> bool:
    return len(doc) == 8 or not doc.startswith("20")


def se_puede_recordar(fila: Abono) -> bool:
    """Una glosa sin nombre, o «Pago YAPE de 19345», la comparten muchos: no sirve para la próxima vez."""
    return nombre_en(fila) is not None


def quien(pago: Pago, facturas: Sequence[Factura], conocidos: Iterable[Conocido] = ()) -> Quien:
    clientes = {f.doc: f.cliente for f in facturas}
    aprendido: dict[str, set[str]] = {}
    for c in conocidos:
        aprendido.setdefault(normalizar(c.texto), set()).add(c.doc)

    senales: list[frozenset[str]] = []
    citas: list[frozenset[str]] = []
    perdida = False
    nombre = pasarela = ""
    no_es_cobro = False
    for fila in pago.filas:
        encontradas, falta = _citas(f"{fila.texto} | {fila.mensaje}", facturas)
        citas += encontradas
        perdida = perdida or falta
        if docs := {c for d in _documentos(fila) for c in clientes if _mismo_documento(d, c)}:
            senales.append(frozenset(docs))
        no_es_cobro = no_es_cobro or bool(_NO_ES_COBRO.match(normalizar(fila.texto)))
        leido = nombre_en(fila)
        if leido is None:
            continue
        nombre = nombre or " ".join(leido.palabras)
        suyos = {doc for doc, cliente in clientes.items() if leido.cabe_en(cliente, _es_persona(doc))}
        suyos |= aprendido.get(normalizar(fila.texto), set()) & clientes.keys()
        if suyos:
            senales.append(frozenset(suyos))
        elif not pasarela:
            pasarela = next((p for clave, p in _PASARELAS.items() if clave in " ".join(leido.palabras)), "")

    compatibles: frozenset[str] = frozenset()
    conflicto = False
    for senal in senales:
        if compatibles and not compatibles & senal:
            conflicto = True
            compatibles |= senal
        else:
            compatibles = compatibles & senal if compatibles else senal

    # Lo que dice el que paga manda sobre lo que se deduce del nombre; si se contradicen, se pregunta.
    de = {f.numero: f.doc for f in facturas}
    citadas: set[str] = set()
    for cita in dict.fromkeys(citas):
        suyas = frozenset(n for n in cita if de[n] in compatibles) or cita
        if len(suyas) == 1:
            citadas |= suyas
        else:
            perdida = True
    if citadas and not conflicto:
        de_quien = frozenset(de[n] for n in citadas)
        conflicto = len(de_quien) > 1 or bool(compatibles and not de_quien <= compatibles)
        compatibles = compatibles | de_quien if conflicto else de_quien
    return Quien(compatibles, frozenset(citadas), perdida, conflicto, nombre, pasarela, no_es_cobro)


def como_se_supo(pago: Pago, factura: Factura, facturas: Sequence[Factura]) -> str:
    """De dónde salió que ese pago es de ese cliente. Mira lo mismo que `quien`, y en el orden en que manda."""
    for fila in pago.filas:
        citas, _ = _citas(f"{fila.texto} | {fila.mensaje}", facturas)
        if any(factura.numero in cita for cita in citas):
            return f"Escribió «{fila.mensaje}»" if fila.mensaje else "El banco trae el número de la factura"
    for fila in pago.filas:
        if any(_mismo_documento(d, factura.doc) for d in _documentos(fila)):
            return f"El banco trae su {'DNI' if len(factura.doc) == 8 else 'RUC'}, {factura.doc}"
    for fila in pago.filas:
        leido = nombre_en(fila)
        if leido and leido.cabe_en(factura.cliente, _es_persona(factura.doc)):
            visto = f"«{' '.join(leido.palabras)}»"
            if leido.palabras[-1] in normalizar(factura.cliente).split():
                return f"{visto} es su nombre"
            return f"{visto} es su nombre, cortado por {'Yape' if fila.fuente == 'yape' else 'el banco'}"
    return "Ya confirmaste antes que ese nombre es de este cliente"

"""Guardar y leer un libro. La base prohíbe lo que no puede pasar; aquí no se decide qué paga qué.

De un libro se guarda lo que entró (facturas y filas), lo que dijo la persona y lo que cruzó el programa. Al cambiar
algo se vuelve a correr el motor con lo que dijo la persona, y solo se escribe la diferencia: lo que ya no vale se
deshace, no se borra.
"""

import os
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from quien_pago.modelo import (
    Abono,
    Conocido,
    Cuota,
    DecisionPago,
    Factura,
    Hecha,
    Parte,
    Resultado,
    Veredicto,
)
from quien_pago.motor import cruzar
from quien_pago.quien import se_puede_recordar

Fila = dict[str, Any]
Conexion = psycopg.Connection[Fila]

SQL = Path(__file__).parents[1] / "sql"
INTENTOS = 4


class NoExiste(LookupError):
    pass


class NoSePuede(ValueError):
    pass


def conectar(direccion: str) -> Conexion:
    # Sin sentencias preparadas: la base publicada va detrás de un repartidor de conexiones.
    return psycopg.connect(direccion, row_factory=dict_row, connect_timeout=10, prepare_threshold=None)


def crear_tablas(conexion: Conexion) -> None:
    for archivo in sorted(SQL.glob("*.sql")):
        conexion.execute(archivo.read_bytes())


def reintentar[T](direccion: str, hacer: Callable[[Conexion], T]) -> T:
    """En una transacción. Si dos personas se cruzan y la base aborta a una, esa vuelve a empezar."""
    for intento in range(1, INTENTOS + 1):
        try:
            with conectar(direccion) as conexion:
                return hacer(conexion)
        except (errors.SerializationFailure, errors.DeadlockDetected, errors.UniqueViolation):
            if intento == INTENTOS:
                raise
    raise AssertionError("no se llega aquí")


# ── Crear y leer ────────────────────────────────────────────────────────────────────────────────────────


def crear(
    conexion: Conexion,
    nombre: str,
    corte: date,
    facturas: Iterable[Factura],
    abonos: Iterable[Abono],
    conocidos: Iterable[Conocido] = (),
    *,
    propio: bool = False,
) -> UUID:
    fila = conexion.execute(
        "insert into libro (nombre, corte, propio) values (%s, %s, %s) returning id", (nombre, corte, propio)
    ).fetchone()
    assert fila is not None
    libro: UUID = fila["id"]
    facturas = tuple(facturas)
    with conexion.cursor() as cursor:
        cursor.executemany(
            """insert into factura (libro, numero, cliente, doc, emision, vence, moneda, total, nota_credito,
                                    detraccion, retencion, anulada)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    libro, f.numero, f.cliente, f.doc, f.emision, f.vence, f.moneda, f.total, f.nota_credito,
                    f.detraccion, f.retencion, f.anulada,
                )
                for f in facturas
            ],
        )  # fmt: skip
        cursor.executemany(
            "insert into cuota (libro, factura, orden, vence, importe) values (%s, %s, %s, %s, %s)",
            [(libro, f.numero, i, c.vence, c.importe) for f in facturas for i, c in enumerate(f.cuotas, 1)],
        )
        cursor.executemany(
            "insert into conocido (libro, texto, doc) values (%s, %s, %s) on conflict do nothing",
            [(libro, c.texto, c.doc) for c in conocidos],
        )
    guardar_abonos(conexion, libro, abonos)
    return libro


def guardar_abonos(conexion: Conexion, libro: UUID, abonos: Iterable[Abono]) -> None:
    with conexion.cursor() as cursor:
        cursor.executemany(
            """insert into abono (libro, id, fuente, fecha, hora, moneda, importe, texto, mensaje, operacion)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (libro, a.id, a.fuente, a.fecha, a.hora, a.moneda, a.importe, a.texto, a.mensaje, a.operacion)
                for a in abonos
            ],
        )


def borrar_viejos(conexion: Conexion) -> None:
    conexion.execute("delete from libro where not propio and creado < now() - interval '1 day'")
    conexion.execute("delete from visita where desde < now() - interval '1 hour'")


def hacer_sitio(conexion: Conexion, tope: int) -> bool:
    """Si cabe otra copia. Si no, se va la que lleva más tiempo sin usarse, siempre que nadie la toque hace una hora.

    De una en una: sin el cerrojo, muchas visitas a la vez contarían lo mismo y todas creerían que caben. Y una copia
    bloqueada se salta: alguien la está cambiando ahora mismo, aunque su «usado» todavía diga otra cosa.
    """
    conexion.execute("select pg_advisory_xact_lock(hashtext('quien_pago.copias'))")
    borrar_viejos(conexion)
    fila = conexion.execute("select count(*) as n from libro where not propio").fetchone()
    if fila is None or fila["n"] < tope:
        return True
    return bool(
        conexion.execute(
            """delete from libro where id = (
                 select id from libro where not propio and usado < now() - interval '1 hour'
                  order by usado limit 1 for update skip locked)"""
        ).rowcount
    )


def contar_visita(conexion: Conexion, quien: str, que: str, minutos: int) -> int:
    """Suma una petición de ese visitante y dice cuántas lleva en esta ventana de tiempo."""
    fila = conexion.execute(
        """insert into visita (quien, que) values (%(quien)s, %(que)s)
           on conflict (quien, que) do update set
             veces = case when visita.desde < %(corte)s then 1 else visita.veces + 1 end,
             desde = case when visita.desde < %(corte)s then now() else visita.desde end
           returning veces""",
        {"quien": quien, "que": que, "corte": datetime.now(UTC) - timedelta(minutes=minutos)},
    ).fetchone()
    return int(fila["veces"]) if fila else 0


# Una copia de más de un día ya no existe, aunque nadie haya venido a borrarla.
VIVO = "(propio or creado > now() - interval '1 day')"


class Libro:
    """Un libro leído entero, con su fila bloqueada: quien venga detrás espera a que este termine."""

    def __init__(self, conexion: Conexion, libro: UUID, *, para_cambiar: bool = True) -> None:
        self.conexion, self.id = conexion, libro
        cerrojo = " for update" if para_cambiar else ""
        cabeza = conexion.execute(
            f"select nombre, corte, propio from libro where id = %s and {VIVO}{cerrojo}", (libro,)
        ).fetchone()
        if cabeza is None:
            raise NoExiste("Esta copia ya no existe: se borran al día")
        self.nombre: str = cabeza["nombre"]
        self.corte: date = cabeza["corte"]
        self.propio: bool = cabeza["propio"]

        cuotas: dict[str, list[Cuota]] = {}
        for c in self._filas("select factura, vence, importe from cuota where libro = %s order by factura, orden"):
            cuotas.setdefault(c["factura"], []).append(Cuota(c["vence"], c["importe"]))
        self.facturas = [
            Factura(**f, cuotas=tuple(cuotas.get(f["numero"], ())))
            for f in self._filas(
                """select numero, cliente, doc, emision, vence, total, moneda, detraccion, retencion, nota_credito,
                          anulada
                     from factura where libro = %s"""
            )
        ]
        self.abonos = [
            Abono(**a)
            for a in self._filas(
                """select id, fuente, fecha, importe, texto, hora, moneda, mensaje, operacion
                     from abono where libro = %s"""
            )
        ]

    def _filas(self, consulta: str) -> list[Fila]:
        return self.conexion.execute(consulta, (self.id,)).fetchall()

    # ── Correr el motor con lo que hay guardado ─────────────────────────────────────────────────────────

    def _pagos(self) -> dict[int, Fila]:
        """Cada pago guardado con sus filas en el orden del motor: primero la de Yape."""
        return {
            p["id"]: p
            for p in self._filas(
                """select p.id, p.descarte, p.a_mano,
                          string_agg(a.id, '+' order by a.fuente desc, a.id) as clave
                     from pago p
                     join pago_fila pf on pf.libro = p.libro and pf.pago = p.id
                     join abono a on a.libro = pf.libro and a.id = pf.abono
                    where p.libro = %s
                    group by p.libro, p.id"""
            )
        }

    def _vigentes(self) -> list[Fila]:
        return self._filas(
            """select id, pago, factura, del_pago, a_la_factura, descontado, quien, frase
                 from aplicacion where libro = %s and deshecha is null order by id"""
        )

    def _conocidos(self) -> list[Conocido]:
        """Lo que venía sabido y lo que la persona enseñó al decidir. Si deshace su decisión, se olvida solo."""
        filas = self._filas("select texto, doc from conocido where libro = %s")
        conocidos = [Conocido(f["texto"], f["doc"]) for f in filas]
        ensenado = self._filas(
            """select distinct a.*, f.doc
                 from aplicacion ap
                 join pago_fila pf on pf.libro = ap.libro and pf.pago = ap.pago
                 join abono a on a.libro = pf.libro and a.id = pf.abono
                 join factura f on f.libro = ap.libro and f.numero = ap.factura
                where ap.libro = %s and ap.quien = 'persona' and ap.deshecha is null"""
        )
        for fila in ensenado:
            doc = fila.pop("doc")
            fila.pop("libro")
            abono = Abono(**fila)
            if se_puede_recordar(abono):
                conocidos.append(Conocido(abono.texto, doc))
        return conocidos

    def correr(self) -> Resultado:
        pagos = self._pagos()
        partes: dict[int, list[Parte]] = {}
        frases: dict[int, str] = {}
        for a in self._vigentes():
            if a["quien"] == "persona":
                partes.setdefault(a["pago"], []).append(
                    Parte(a["factura"], a["del_pago"], a["a_la_factura"], a["descontado"])
                )
                frases[a["pago"]] = a["frase"]
        hechas = [Hecha(pagos[n]["clave"], tuple(p), frases[n]) for n, p in partes.items()]
        hechas += [
            Hecha(p["clave"], (), "Dijiste que no paga ninguna factura.") for p in pagos.values() if p["descarte"]
        ]
        a_mano = [p["clave"] for p in pagos.values() if p["a_mano"]]
        return cruzar(self.facturas, self.abonos, self.corte, self._conocidos(), hechas, a_mano)

    # ── Cambiar ─────────────────────────────────────────────────────────────────────────────────────────

    def poner_al_dia(self) -> Resultado:
        """Corre el motor y deja la base igual que el resultado."""
        resultado = self.correr()
        numeros = self._sincronizar_pagos(resultado)
        quedan = {
            (numeros[d.pago.id], p.factura, p.del_pago, p.a_la_factura, p.descontado): d
            for d in resultado.pagos
            if d.veredicto is Veredicto.CRUZA and d.regla != "persona"
            for p in d.partes
        }
        for a in self._vigentes():
            if a["quien"] == "programa":
                clave = (a["pago"], a["factura"], a["del_pago"], a["a_la_factura"], a["descontado"])
                if quedan.pop(clave, None) is None:
                    self._deshacer_aplicaciones([a["id"]])
        for (pago, factura, del_pago, a_la_factura, descontado), d in quedan.items():
            self._aplicar(pago, Parte(factura, del_pago, a_la_factura, descontado), d, "programa")
        return resultado

    def _sincronizar_pagos(self, resultado: Resultado) -> dict[str, int]:
        de_fila = {f["abono"]: f["pago"] for f in self._filas("select abono, pago from pago_fila where libro = %s")}
        numeros: dict[str, int] = {}
        usados: set[int] = set()
        siguiente = max(de_fila.values(), default=0) + 1
        for d in resultado.pagos:
            suyos = [de_fila[f.id] for f in d.pago.filas if f.id in de_fila and de_fila[f.id] not in usados]
            if suyos:
                numero = suyos[0]
            else:
                numero, siguiente = siguiente, siguiente + 1
                self.conexion.execute(
                    "insert into pago (libro, id, moneda, importe) values (%s, %s, %s, %s)",
                    (self.id, numero, d.pago.moneda, d.pago.importe),
                )
            numeros[d.pago.id] = numero
            usados.add(numero)
            for fila in d.pago.filas:
                if de_fila.get(fila.id) != numero:
                    self.conexion.execute(
                        """insert into pago_fila (libro, pago, abono) values (%s, %s, %s)
                           on conflict (libro, abono) do update set pago = excluded.pago""",
                        (self.id, numero, fila.id),
                    )
        return numeros

    def _aplicar(self, pago: int, parte: Parte, d: DecisionPago, quien: str) -> None:
        self.conexion.execute(
            """insert into aplicacion (libro, pago, factura, del_pago, a_la_factura, descontado, regla, frase, quien)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                self.id, pago, parte.factura, parte.del_pago, parte.a_la_factura, parte.descontado,
                d.regla or "persona", d.frase, quien,
            ),
        )  # fmt: skip

    def _deshacer_aplicaciones(self, ids: list[int]) -> None:
        self.conexion.execute(
            "update aplicacion set deshecha = now() where libro = %s and id = any(%s) and deshecha is null",
            (self.id, ids),
        )

    def anotar_cambio(self, tope: int) -> None:
        """Deshacer no borra, así que decidir y deshacer sin parar llenaría la base."""
        fila = self.conexion.execute(
            "update libro set cambios = cambios + 1, usado = now() where id = %s returning cambios", (self.id,)
        ).fetchone()
        if fila and fila["cambios"] > tope and not self.propio:
            raise NoSePuede("Ya hiciste muchos cambios en esta copia. Pulsa «Empezar de nuevo».")

    def numeros(self) -> dict[str, int]:
        return {p["clave"]: n for n, p in self._pagos().items()}

    def _decision(self, pago: int) -> DecisionPago:
        clave = self._pagos().get(pago, {}).get("clave")
        for d in self.correr().pagos:
            if d.pago.id == clave:
                return d
        raise NoExiste("Ese pago no está en esta copia")

    def decidir(self, pago: int, opcion: str | None = None, factura: str | None = None) -> None:
        """Lo que dice la persona. Sin opción ni factura es «ninguna».

        Las opciones se calculan aquí otra vez: la pantalla solo elige.

        Decidir de nuevo lo ya decidido no hace nada: así un doble clic no aplica dos veces.
        """
        d = self._decision(pago)
        if d.veredicto not in (Veredicto.PREGUNTA, Veredicto.NO_COMPLETA):
            return
        if opcion is None and factura is None:
            self.conexion.execute(
                "update pago set descarte = 'ajeno', a_mano = false where libro = %s and id = %s", (self.id, pago)
            )
            return
        if factura is not None:
            partes = self._a_una_factura(d, factura)
        else:
            elegida = next((o for o in d.opciones if o.clave == opcion), None)
            if elegida is None:
                raise NoSePuede("Esa opción ya no vale: algo cambió mientras mirabas")
            partes = elegida.partes
        self.conexion.execute("update pago set a_mano = false where libro = %s and id = %s", (self.id, pago))
        for parte in partes:
            hecha = DecisionPago(d.pago, Veredicto.CRUZA, "Lo decidiste tú.", "persona")
            self._aplicar(pago, parte, hecha, "persona")

    def _a_una_factura(self, d: DecisionPago, factura: str) -> tuple[Parte, ...]:
        """La persona eligió una factura que el programa no proponía: se le pone lo que quepa."""
        f = next((f for f in self.correr().facturas if f.factura.numero == factura), None)
        if f is None or f.falta <= 0 or f.factura.moneda != d.pago.moneda:
            raise NoSePuede("Esa factura no admite este pago")
        pone = min(f.falta, d.pago.importe)
        return (Parte(f.factura.numero, pone, pone),)

    def deshacer(self, pago: int) -> None:
        """Quita lo decidido sobre un pago, lo hiciera quien lo hiciera. El programa no lo vuelve a decidir solo.

        Deshacer dos veces deja lo mismo que una: así un doble clic no da error.
        """
        d = self._decision(pago)
        if d.veredicto not in (Veredicto.CRUZA, Veredicto.REPETIDO) and d.regla not in ("persona", "a_mano"):
            raise NoSePuede("En ese pago no hay nada que deshacer")
        self._deshacer_aplicaciones([a["id"] for a in self._vigentes() if a["pago"] == pago])
        self.conexion.execute(
            "update pago set descarte = null, a_mano = true where libro = %s and id = %s", (self.id, pago)
        )


if __name__ == "__main__":  # python -m quien_pago.base: crea las tablas en una base vacía
    with conectar(os.environ["DATABASE_URL"]) as abierta:
        crear_tablas(abierta)

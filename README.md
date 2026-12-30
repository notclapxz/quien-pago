# Cotejo

Junta lo que entró al banco y al Yape con las facturas de una empresa peruana, dice qué pago paga qué factura y señala lo que no cuadra:
la que nadie pagó, la que pagaron dos veces, el dinero que no es de ninguna.

**Pruébalo: [quien-pago.vercel.app](https://quien-pago.vercel.app)**. La demo no guarda nada: al recargar empieza de nuevo.

![Tres sitios, uno para el Excel del banco, otro para el de Yape y otro para las facturas de SUNAT, con los archivos de ejemplo ya dentro](captura.jpg)

Entran tres cosas que ya se descargan: los movimientos del banco, los de Yape y los XML de las facturas. Sale cada pago junto a su factura, con
el nombre, el monto y la fecha que lo explican. Los archivos de la captura se pueden [bajar](web/public/ejemplo) y abrir: la imprenta, sus
clientes y los importes son inventados.

Python (FastAPI), PostgreSQL y React con TypeScript. Sin inteligencia artificial: son reglas, y cada cruce dice por qué se hizo.

## Por qué no basta con buscar el mismo importe

- **No llega el total.** Con detracción, el cliente deposita una parte en el Banco de la Nación; con retención, se la queda. De una factura de
  S/ 4,720.00 llegan S/ 4,153.60, o S/ 4,154.00 si redondeó el depósito, que también vale.
- **El banco casi no dice quién paga.** Recorta el nombre a 22 letras, o pone solo «TRANSF.BCO.INTERBANK».
- **Un Yape sale dos veces**, en su reporte y en el banco. Es un solo pago.
- **Un pago puede ser de varias facturas, y varios de una.** Con precios redondos, muchas sumas cuadran por casualidad.

El programa cruza solo si sabe quién paga, el importe es exacto al céntimo y no hay otra explicación. Si caben dos, pregunta.

## Cuánto acierta

El examen son 40 casos inventados con su respuesta, escritos aparte y guardados [antes que el motor](casos/README.md). Se corrió una vez:

| 447 pagos | Cruza solo y bien | Afirma algo falso | Deja a la persona |
|---|---|---|---|
| **Este programa** | 200 (45 %) | **1** | 237 (53 %) |
| Mismo importe y 2 días de diferencia | 119 (27 %) | 21 | el resto |
| Mismo importe, la factura más antigua | 169 (38 %) | 54 | el resto |

De los 9 que faltan para sumar 447, en 8 avisó bien de un pago repetido, devuelto o que no era de una factura, y en el otro preguntó si dos
filas eran el mismo dinero.

La meta era cero y salió uno: un cliente nombró una factura anulada y el programa dejó de contar ese pago como posible. Está corregido, con
[su caso](casos/propios/nombra-una-anulada.toml), y la cifra de arriba sigue siendo la de esa primera vez.

También hay un simulador de tres meses de trabajo (`python -m medicion.simular 300 2026`). En 18 124 pagos cruza solo el 46 % y falla en 4.
Lo que queda es sobre todo lo que nadie vería en estos archivos: alguien que se llama como otro de tus clientes y paga justo lo que ese debe.

**Lo que estas cifras no dicen**: los casos son inventados, así que no garantizan nada en un negocio de verdad.

## Que un pago no se aplique dos veces

Lo impide PostgreSQL, no el programa: lo aplicado se acumula en la fila del pago y en la de la factura, con un `CHECK` que le pone tope
([`002_guardas.sql`](api/sql/002_guardas.sql)). Si dos personas confirman a la vez, la segunda espera y pierde. Hay
[pruebas con dos conexiones](api/pruebas/test_base.py). Nada se borra: se deshace, y queda escrito.

## Usarlo con tus archivos

En tu computadora: la demo no recibe archivos de nadie. Hacen falta PostgreSQL 17, [uv](https://docs.astral.sh/uv/) y [Bun](https://bun.sh).

```sh
export DATABASE_URL=postgresql://localhost/quien_pago   # una base vacía
cd api
uv sync --locked
uv run python -m quien_pago.base                        # crea las tablas, una vez
uv run uvicorn quien_pago.en_casa:app --port 8417       # la misma API, y además recibe tus archivos

cd ../web && bun install --frozen-lockfile && bun run dev   # http://localhost:5173
```

Se sueltan en la página, o se lee una carpeta entera con `uv run python -m quien_pago.mio ~/mi-carpeta`. Valen los Excel de movimientos del BCP y
de Yape, los XML de tus facturas y notas de crédito, sueltos o en `.zip`, o una tabla `.csv` con las columnas
`numero, cliente, doc, emision, vence, total` y, si quieres, `moneda, detraccion, retencion, nota_credito`.

Las columnas del BCP y de Yape salen de lo que esperan otros programas públicos. **Todavía no se han probado con un archivo real.**

## Cómo está hecho

- [`unir.py`](api/quien_pago/unir.py): de filas de dos archivos a dinero que entró una vez.
- [`quien.py`](api/quien_pago/quien.py): quién paga, con nombres recortados. No mide parecido: «Jose Luis Torres» y «Jose Luis Flores» son dos
  personas.
- [`esperado.py`](api/quien_pago/esperado.py): cuánto debía llegar por cada factura.
- [`explicar.py`](api/quien_pago/explicar.py) y [`cruces.py`](api/quien_pago/cruces.py): qué facturas explican un importe, y cuándo eso basta.
- [`decisiones.py`](api/quien_pago/decisiones.py): lo que puede decir una persona, se guarde o no.
- [`razones.py`](api/quien_pago/razones.py): por qué van juntos, en nombre, monto y fecha.
- [`preguntas.py`](api/quien_pago/preguntas.py): qué se le pregunta a la persona, y con qué opciones.
- [`base.py`](api/quien_pago/base.py) y [`sql/`](api/sql): guardar, deshacer y prohibir.
- [`en_casa.py`](api/quien_pago/en_casa.py): recibir archivos. Es otra entrada, y la demo publicada no la lleva.
- [`medicion/`](api/medicion): los casos, la nota y el simulador.
- [`web/`](web): la pantalla.

El motor es una función sin base ni reloj: entran facturas y abonos, salen decisiones. El orden de los archivos no cambia el resultado, y eso se
prueba con miles de entradas al azar.

```sh
cd api && DATABASE_URL_PRUEBAS=$DATABASE_URL uv run pytest
```

## La demo

Lo que haces vive en tu pestaña. La pantalla manda la lista de lo que hiciste y la API la repite sobre el mes de ejemplo, con el mismo motor
([`demo.py`](api/quien_pago/demo.py)). Da lo mismo que guardándolo en PostgreSQL: se comprueba con [recorridos al azar](api/pruebas/test_demo.py)
hechos de las dos maneras. Admite 30 pasos por visita y 100 peticiones por minuto desde una misma dirección. La portada se lee aunque la API esté
caída. Los archivos de ejemplo
son de verdad, y [se comprueba](api/pruebas/test_fabricar.py) que leerlos da el mismo resultado que se ve en la demo.

Con una base, cada visita tiene su copia, que se borra al día, con [sus topes](api/pruebas/test_bordes.py).

## Lo que no hace

No se conecta al banco ni a SUNAT, no lee vouchers en foto o PDF, y el depósito de la detracción en el Banco de la Nación no lo ve.

MIT. La letra es [Chivo](web/public/fuentes/OFL.txt), de Omnibus-Type.

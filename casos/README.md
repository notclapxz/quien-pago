# Banco de casos

Cada archivo es una situación inventada: unas facturas, lo que entró al banco y al Yape, y **lo que de verdad pasó**. El programa
recibe todo menos la última parte. La respuesta se escribe antes de correrlo y no se cambia para que salga bien.

Ninguna empresa ni persona existe: los RUC fallan a propósito su dígito de control y los DNI empiezan por 99.

- `propios/`: con los que se programó.
- `examen/`: los escribió otro autor, sin ver el programa, antes de que el programa existiera. Se corren al final.

## Un caso

```toml
titulo = "Paga dos facturas juntas, cada una menos su detracción"
corte = 2026-11-30            # hasta qué día llegan los archivos; el programa nunca mira el reloj

factura = [
  {numero="F001-231", cliente="Constructora Los Álamos S.A.C.", doc="20999000012", emision=2026-11-03, vence=2026-12-03, total="4720.00", detraccion=12},
  {numero="F001-232", cliente="Constructora Los Álamos S.A.C.", doc="20999000012", emision=2026-11-05, vence=2026-12-05, total="1180.00", detraccion=12},
]

banco = [
  {id="b1", fecha=2026-11-28, hora=10:14:05, texto="DE CONSTRUCTORA LOS AL", importe="5192.00"},
]

yape = []

pago = [
  {filas=["b1"], paga={"F001-231"="4153.60", "F001-232"="1038.40"}},
]
```

## Lo que recibe el programa

**`factura`**: lo que emitió la empresa.

| Campo | Qué es |
|---|---|
| `numero`, `cliente`, `doc` | como salen en el comprobante; `doc` es el RUC (11 cifras) o el DNI (8) |
| `emision`, `vence` | fechas |
| `total` | con IGV, en texto y con dos decimales |
| `moneda` | `"PEN"` si no se dice; o `"USD"` |
| `detraccion` | porcentaje, si la factura la declara |
| `retencion` | porcentaje, si la declara: 3 en una factura, 8 en un recibo por honorarios |
| `nota_credito` | lo que una nota de crédito le rebajó al total |
| `anulada` | `true` si se dio de baja |
| `cuotas` | si es al crédito: `[{vence=2026-12-03, importe="1384.53"}]`. Son importes netos, ya sin detracción ni retención |

**`banco`**: filas del extracto. `texto` es la glosa tal como la recorta el banco. Un importe negativo es dinero que salió.

**`yape`**: filas del reporte de Yape. `origen` es el nombre recortado (`"Rosa Qui*"`) y `mensaje`, lo que escribió quien paga.
Un Yape que cae en la cuenta del banco sale en los dos archivos: es un solo pago con dos filas.

**`conocido`**: lo que una persona ya confirmó otra vez, por ejemplo `{texto="Rosa Qui*", doc="20999000038"}`: cuando paga ese
nombre, paga ese cliente.

## Lo que pasó de verdad

**`pago`** lista cada pago del mundo inventado, una sola vez:

| Campo | Qué es |
|---|---|
| `filas` | en qué filas del banco o del Yape se ve. Si el banco lo echó atrás, también la fila de salida |
| `paga` | cuánto de ese pago, en su moneda, fue a cada factura. Vacío si no paga ninguna |
| `que_es` | solo si no paga ninguna: `"repetido"`, `"ajeno"` (dinero que no es de una factura) o `"devuelto"` (el banco lo echó atrás) |
| `ambiguo` | `true` si con estos archivos caben dos lecturas igual de buenas y habría que preguntar |

Si un cliente debe dos facturas iguales y no dice cuál paga, paga la más antigua: así lo manda el Código Civil peruano (art. 1259).
Eso no es ambiguo.

## Cómo se puntúa

- **Cruzó solo y bien**: mismo pago, mismas facturas, mismos céntimos.
- **Mal**: cualquier afirmación falsa. Un cruce equivocado, contar dos veces el mismo dinero, decir «pagó dos veces» o «sin pagar»
  cuando no era, y también cruzar solo un pago `ambiguo`, aunque acierte.
- **Lo dejó a la persona**: preguntó. No es un error; se cuenta aparte si la respuesta buena estaba entre las opciones.

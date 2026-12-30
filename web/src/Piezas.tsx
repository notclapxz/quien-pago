import type { ReactNode } from 'react'
import { dia, plata } from './escribir.ts'
import type { FacturaVista, PagoVista } from './tipos.ts'

/** De dónde sale algo se ve por su color en toda la página: el banco, Yape y las facturas. */
export type Fuente = 'banco' | 'yape' | 'sunat'
/** Las dos piezas encajadas, separadas, o una sola con el hueco de la que falta. */
export type Union = 'junta' | 'duda' | 'sola'

const soles = (importe: number, moneda = 'PEN') => (moneda === 'PEN' ? `S/ ${plata(importe)}` : plata(importe, moneda))

function Pieza({ fuente, etiqueta, quien, importe, sub }: {
  fuente: Fuente
  etiqueta: string
  quien: string
  importe: string
  sub: string
}) {
  return (
    <div className={`pieza ${fuente}`}>
      <span className="etiqueta">{etiqueta}</span>
      <span className="quien">{quien}</span>
      <span className="plata">{importe}</span>
      <span className="sub">{sub}</span>
    </div>
  )
}

export function Pago({ pago }: { pago: PagoVista }) {
  const fuente = pago.donde.startsWith('Yape') ? 'yape' : 'banco'
  return (
    <Pieza
      fuente={fuente}
      etiqueta={pago.donde === 'banco' ? 'Banco' : pago.donde}
      quien={pago.texto}
      importe={soles(pago.importe, pago.moneda)}
      sub={dia(pago.fecha) + (pago.mensaje && ` · «${pago.mensaje}»`)}
    />
  )
}

export const Factura = ({ numero, cliente, total, moneda, nota }: {
  numero: string
  cliente: string
  total: number
  moneda: string
  nota?: string
}) => (
  <Pieza
    fuente="sunat"
    etiqueta={numero.startsWith('B') ? 'Boleta' : 'Factura'}
    quien={cliente}
    importe={soles(total, moneda)}
    sub={numero + (nota ? ` · ${nota}` : '')}
  />
)

export const Hueco = ({ children }: { children: ReactNode }) => <div className="hueco">{children}</div>

/** Un pago a la izquierda y su factura a la derecha. */
export function Fila({ union, izq, der, frase, children }: {
  union: Union
  izq: ReactNode
  der: ReactNode
  frase?: string
  children?: ReactNode
}) {
  const motivo = frase && <p className="frase">{frase}</p>
  return (
    <li className="fila">
      <div className={`par ${union}`}>
        <div className="izq">
          {izq}
          {union !== 'junta' && motivo}
        </div>
        <div className="der">{der}</div>
      </div>
      {union === 'junta' && motivo}
      {children}
    </li>
  )
}

export const FacturasDe = ({ pago }: { pago: PagoVista }) =>
  pago.partes.map((p) => (
    <Factura
      key={p.factura}
      numero={p.factura}
      cliente={p.cliente}
      total={p.total}
      moneda={p.moneda}
      nota={p.pone + p.descontado < p.total ? `de aquí, ${soles(p.pone, p.moneda)}` : undefined}
    />
  ))

export const FacturaSola = ({ factura: f }: { factura: FacturaVista }) => (
  <Factura numero={f.numero} cliente={f.cliente} total={f.total} moneda={f.moneda} />
)

/** Las tres cosas que miraría una persona. */
export function Porque({ pago, children }: { pago: PagoVista; children?: ReactNode }) {
  if (!pago.porque) return children
  const { nombre, monto, fecha } = pago.porque
  return (
    <div className="porque">
      <dl>
        {[
          ['Nombre', nombre],
          ['Monto', monto],
          ['Fecha', fecha],
        ].map(([que, texto]) => (
          <div key={que}>
            <dt>{que}</dt>
            <dd>{texto}</dd>
          </div>
        ))}
      </dl>
      {children}
    </div>
  )
}

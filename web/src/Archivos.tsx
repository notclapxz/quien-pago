import { type DragEvent, type ReactNode, useEffect, useState } from 'react'
import losDelEjemplo from './archivos.json'
import { cuantos } from './escribir.ts'
import { Factura, FacturasDe, Fila, type Fuente, Hueco, Pago, Porque } from './Piezas.tsx'
import type { LibroVista } from './tipos.ts'

const SITIOS: { fuente: Fuente; titulo: string; que: string; deDonde: string; acepta: string }[] = [
  {
    fuente: 'banco',
    titulo: 'El banco',
    que: 'Lo que entró a tu cuenta.',
    deDonde: 'El Excel de movimientos que bajas del BCP.',
    acepta: '.xlsx',
  },
  {
    fuente: 'yape',
    titulo: 'Yape',
    que: 'Quién te yapeó, y con qué mensaje.',
    deDonde: 'El Excel de movimientos que te da la app.',
    acepta: '.xlsx',
  },
  {
    fuente: 'sunat',
    titulo: 'Tus facturas',
    que: 'Lo que facturaste, y a quién.',
    deDonde: 'Los XML que te da SUNAT o tu programa de facturas.',
    acepta: '.xml,.zip,.csv',
  },
]

export interface Propio {
  fuente: Fuente
  archivo: File
}

/** De dónde sale todo: tres sitios donde soltar lo que uno ya descarga. */
export function Archivos({ demo, ejemplo, ocupado, error, verEjemplo, cruzar }: {
  demo: boolean
  ejemplo: LibroVista
  ocupado: boolean
  error: string | null
  verEjemplo: () => void
  cruzar: (archivos: File[]) => void
}) {
  const [puestos, setPuestos] = useState<Fuente[]>([]) // los del ejemplo que ya están en su sitio
  const [propios, setPropios] = useState<Propio[]>([])
  const [aviso, setAviso] = useState<string | null>(null)
  const listo = puestos.length === SITIOS.length

  // Sin esto, un archivo que cae fuera de su sitio hace que el navegador salga de la página para abrirlo.
  useEffect(() => {
    const quieto = (e: Event) => e.preventDefault()
    addEventListener('dragover', quieto)
    addEventListener('drop', quieto)
    return () => {
      removeEventListener('dragover', quieto)
      removeEventListener('drop', quieto)
    }
  }, [])

  const poner = (fuente: Fuente) => {
    setAviso(null)
    setPuestos((antes) => (antes.includes(fuente) ? antes : [...antes, fuente]))
  }

  function recibir(fuente: Fuente, archivos: File[]) {
    if (!archivos.length) return
    if (demo) {
      setAviso('Ese archivo no salió de tu computadora: esta demo no recibe archivos de nadie. Prueba con los del ejemplo.')
      return
    }
    setAviso(null)
    setPuestos([])
    setPropios((antes) => [
      ...antes.filter((p) => !archivos.some((a) => a.name === p.archivo.name)),
      ...archivos.map((archivo) => ({ fuente, archivo })),
    ])
  }

  function soltar(e: DragEvent, fuente: Fuente) {
    e.preventDefault()
    const delEjemplo = e.dataTransfer.getData('text/plain')
    if (!e.dataTransfer.files.length && SITIOS.some((s) => s.fuente === delEjemplo)) poner(delEjemplo as Fuente)
    else recibir(fuente, [...e.dataTransfer.files])
  }

  const dosVeces = ejemplo.pagos.filter((p) => p.donde === 'Yape y banco').length
  const filas = losDelEjemplo.filter((a) => a.fuente !== 'sunat').reduce((n, a) => n + a.cuantos, 0)
  const facturas = losDelEjemplo.filter((a) => a.fuente === 'sunat').reduce((n, a) => n + a.cuantos, 0)

  let accion: ReactNode
  if (propios.length) {
    accion = (
      <button type="button" className="grande" disabled={ocupado} onClick={() => cruzar(propios.map((p) => p.archivo))}>
        {ocupado ? 'Leyendo…' : 'Ver quién me pagó'}
      </button>
    )
  } else if (listo) {
    accion = (
      <button type="button" className="grande" onClick={verEjemplo}>
        Ver quién pagó
      </button>
    )
  } else {
    accion = (
      <button type="button" className="grande" onClick={() => SITIOS.forEach((s) => poner(s.fuente))}>
        Probar con archivos de ejemplo
      </button>
    )
  }

  return (
    <main>
      <section className="entrada">
        <h1>¿Quién ya te pagó?</h1>
        <div>
          <p>
            Suelta lo que bajas del banco, de Yape y de SUNAT. Sale qué factura pagó cada cliente, cuál sigue sin pagar y qué
            dinero no sabes de quién es.
          </p>
          {accion}
          <p className="leido" aria-live="polite">
            {error || aviso ? (
              <span className="error">{error ?? aviso}</span>
            ) : listo ? (
              <>
                Leí {filas} movimientos y {facturas} facturas. {dosVeces} yapeos estaban en los dos Excel: cuentan una vez.
              </>
            ) : demo ? (
              'Son de una imprenta inventada. Esta demo no recibe archivos de nadie.'
            ) : (
              'Todo se queda en esta computadora.'
            )}
          </p>
        </div>
      </section>

      <ol className="sitios">
        {SITIOS.map((s) => {
          const suyos = losDelEjemplo.filter((a) => a.fuente === s.fuente)
          const mios = propios.filter((p) => p.fuente === s.fuente)
          const dentro = puestos.includes(s.fuente)
          return (
            <li key={s.fuente} className={`sitio ${s.fuente}`} onDragOver={(e) => e.preventDefault()} onDrop={(e) => soltar(e, s.fuente)}>
              <h2>{s.titulo}</h2>
              <p>
                {s.que} {s.deDonde}
              </p>
              <div className={dentro || mios.length ? 'ranura llena' : 'ranura'}>
                {mios.map(({ archivo }) => (
                  <div className="archivo" key={archivo.name}>
                    <b>{archivo.name}</b>
                    <button type="button" className="suelto" onClick={() => setPropios((antes) => antes.filter((p) => p.archivo !== archivo))}>
                      Quitar<span className="oculto"> {archivo.name}</span>
                    </button>
                  </div>
                ))}
                {dentro &&
                  suyos.map((a) => (
                    <div className="archivo" key={a.nombre}>
                      <a href={`/ejemplo/${a.nombre}`} download>
                        <b>{a.nombre}</b>
                        <span className="oculto"> (descargar)</span>
                      </a>
                      <span>{s.fuente === 'sunat' ? cuantos(a.cuantos, 'factura', 'facturas') : cuantos(a.cuantos, 'fila', 'filas')}</span>
                      {a.muestra.length > 0 && (
                        <table>
                          <tbody>
                            {a.muestra.map(([quien, importe]) => (
                              <tr key={quien}>
                                <td>{quien}</td>
                                <td>{importe}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                    </div>
                  ))}
                {!dentro && !mios.length && (
                  <span className="vacia">{s.fuente === 'sunat' ? 'Suelta aquí tus facturas' : 'Suelta aquí el Excel'}</span>
                )}
                {!demo && !dentro && (
                  <label className="elegir">
                    {mios.length ? 'Añadir otro' : 'Elegir archivo'}
                    <input
                      type="file"
                      multiple
                      accept={s.acepta}
                      onChange={(e) => {
                        recibir(s.fuente, [...(e.target.files ?? [])])
                        e.target.value = ''
                      }}
                    />
                  </label>
                )}
              </div>
              {!dentro && !propios.length && (
                <button
                  type="button"
                  className="archivo suyo"
                  draggable
                  onDragStart={(e) => e.dataTransfer.setData('text/plain', s.fuente)}
                  onClick={() => poner(s.fuente)}
                >
                  <b>{suyos[0]?.nombre}</b>
                  <span>De ejemplo. Púlsalo o arrástralo</span>
                </button>
              )}
            </li>
          )
        })}
      </ol>

      <Sale ejemplo={ejemplo} />
    </main>
  )
}

/** Un caso de cada, para que se entienda qué sale antes de pulsar nada. */
function Sale({ ejemplo }: { ejemplo: LibroVista }) {
  const pago = (texto: string) => ejemplo.pagos.find((p) => p.texto === texto)
  const cuadra = pago('DE CONSTRUCTORA LOS AL')
  const duda = pago('Juan Per*')
  const sobra = pago('TRANSF.BCO.SCOTIABANK')
  if (!cuadra || !duda || !sobra) return null
  return (
    <section className="sale">
      <h2>Y sale esto</h2>
      <div className="caso">
        <div>
          <h3>Cuadra</h3>
          <p>El pago encaja con su factura, y te dice por qué.</p>
        </div>
        <ul>
          <Fila union="junta" izq={<Pago pago={cuadra} />} der={<FacturasDe pago={cuadra} />}>
            <Porque pago={cuadra} />
          </Fila>
        </ul>
      </div>
      <div className="caso">
        <div>
          <h3>Lo decides tú</h3>
          <p>Podría ser de más de una factura, o falta saber de quién es. No adivina: te pregunta.</p>
        </div>
        <ul>
          <Fila
            union="duda"
            izq={<Pago pago={duda} />}
            der={duda.opciones.map((o) => (
              <Factura key={o.clave} numero={o.facturas.join(' y ')} cliente={o.cliente} total={o.total} moneda={o.moneda} />
            ))}
          />
        </ul>
      </div>
      <div className="caso">
        <div>
          <h3>No cuadra</h3>
          <p>Entró dinero y ninguna factura lo explica.</p>
        </div>
        <ul>
          <Fila union="sola" izq={<Pago pago={sobra} />} der={<Hueco>Ninguna factura</Hueco>} />
        </ul>
      </div>
    </section>
  )
}

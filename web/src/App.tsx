import { type FormEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { api, Fallo, type Paso } from './api.ts'
import ejemplo from './ejemplo.json'
import { cuantos, dia, leerPlata, plata } from './escribir.ts'
import { Circulo, Pregunta, Subrayado, Visto } from './marcas.tsx'
import type { Decision, FacturaVista, LibroVista, PagoVista } from './tipos.ts'

const GUARDADO = 'quien-pago.libro'
const EJEMPLO = ejemplo as LibroVista
/** La publicada no guarda nada: lo que haces vive en esta pestaña. Se decide al compilar, para que el HTML ya lo diga. */
const DEMO = import.meta.env.VITE_DEMO === '1'
const HECHO = DEMO ? 'Hecho' : 'Guardado'

interface Aviso {
  texto: string
  malo?: boolean
  deshacer?: number
}

export function App() {
  const [libro, setLibro] = useState(EJEMPLO)
  const [ocupado, setOcupado] = useState(false)
  const [aviso, setAviso] = useState<Aviso | null>(null)
  const enCurso = useRef(false)
  const [pasos, setPasos] = useState<Paso[]>([]) // solo en la demo

  useEffect(() => {
    if (DEMO) return
    // Un libro propio llega en la dirección: lo imprime la orden que leyó tus archivos.
    const propio = new URLSearchParams(location.search).get('libro')
    if (propio) localStorage.setItem(GUARDADO, propio)
    const id = localStorage.getItem(GUARDADO)
    if (!id) return
    api.ver(id).then(setLibro, (error: unknown) => {
      if (error instanceof Fallo && error.estado === 404) localStorage.removeItem(GUARDADO)
    })
  }, [])

  /** La copia de esta visita nace con su primer cambio. */
  async function guardar(paso: Paso): Promise<LibroVista> {
    let id = libro.id ?? localStorage.getItem(GUARDADO)
    if (!id) {
      id = (await api.nuevo()).id as string
      localStorage.setItem(GUARDADO, id)
    }
    return api.guardar(id, paso)
  }

  /** Un paso que falla no se apunta: el siguiente sale de donde estaba. */
  async function repetir(paso: Paso): Promise<LibroVista> {
    const todos = [...pasos, paso]
    const despues = await api.repetir(todos)
    setPasos(todos)
    return despues
  }

  /** Lo que se enseña es siempre lo que devolvió la API. */
  async function cambiar(paso: Paso, contar: (despues: LibroVista) => Aviso | null): Promise<LibroVista | null> {
    if (enCurso.current) return null
    enCurso.current = true
    setOcupado(true)
    try {
      const despues = await (DEMO ? repetir(paso) : guardar(paso))
      setLibro(despues)
      setAviso(contar(despues))
      return despues
    } catch (error) {
      if (!DEMO && error instanceof Fallo && error.estado === 404) {
        localStorage.removeItem(GUARDADO)
        setLibro(EJEMPLO)
        setAviso({ texto: 'Tu copia ya se había borrado. Este es el ejemplo desde el principio.', malo: true })
      } else {
        setAviso({ texto: error instanceof Fallo ? error.message : 'Algo falló. Recarga la página.', malo: true })
      }
      return null
    } finally {
      enCurso.current = false
      setOcupado(false)
    }
  }

  const decidir = (pago: PagoVista, decision: Decision) =>
    cambiar(
      { que: 'decidir', pago: pago.id, ...decision },
      (despues) => {
        const partes = despues.pagos.find((p) => p.id === pago.id)?.partes ?? []
        const cuales = partes.map((p) => p.factura).join(' y ')
        const solos = despues.cuentas.cuadran - libro.cuentas.cuadran - 1
        const extra = partes.length > 0 && solos > 0 ? ` Con eso cuadró ${cuantos(solos, 'pago', 'pagos')} más.` : ''
        return {
          texto: partes.length ? `${HECHO}: ${pago.texto} pagó la ${cuales}.${extra}` : `${HECHO}: no paga ninguna factura.`,
          deshacer: pago.id,
        }
      },
    )
  const deshacer = (id: number) =>
    cambiar(
      { que: 'deshacer', pago: id },
      () => ({ texto: 'Deshecho. Ahora ese pago lo decides tú.' }),
    )
  const empezarDeNuevo = () => {
    if (DEMO) setPasos([])
    else localStorage.removeItem(GUARDADO)
    setLibro(EJEMPLO)
    setAviso({ texto: 'Este es el ejemplo desde el principio.' })
  }

  const pagos = (grupo: PagoVista['grupo']) => libro.pagos.filter((p) => p.grupo === grupo)
  const facturas = (grupo: FacturaVista['grupo']) => libro.facturas.filter((f) => f.grupo === grupo)
  const { cuentas } = libro

  return (
    <div className="hoja" aria-busy={ocupado}>
      <header className="barra">
        <b>Quién pagó</b>
        {(pasos.length > 0 || (libro.id && !libro.propio)) && (
          <button type="button" className="suelto" onClick={empezarDeNuevo} disabled={ocupado}>
            Empezar de nuevo
          </button>
        )}
      </header>
      <main>
        <h1>
          Llegaron {cuentas.pagos} pagos.{' '}
          <span className="n azul">
            {cuentas.cuadran} cuadran
            <Subrayado />
          </span>
          , {cuentas.decides > 0 && <>{cuentas.decides} los decides tú y </>}
          <span className="n rojo">
            {cuentas.no_cuadran} no
            <Circulo />
          </span>
          .
        </h1>
        <p className="nota">
          {libro.propio
            ? `Son tus archivos de «${libro.nombre}», hasta el ${dia(libro.corte)}.`
            : 'Es el noviembre de una imprenta inventada: lo que entró a su banco y a su Yape, contra las facturas que emitió.'}{' '}
          {cuentas.facturas_sin_pagar > 0 && (
            <>
              Además, {cuantos(cuentas.facturas_sin_pagar, 'factura venció', 'facturas vencieron')} y no{' '}
              {cuentas.facturas_sin_pagar === 1 ? 'encontré su pago' : 'encontré sus pagos'}.
            </>
          )}
        </p>
        {DEMO && <p className="demo">Pruébalo: decide, deshaz, haz que llegue un pago. Nada se guarda, y al recargar empieza de nuevo.</p>}
        <div className="perfora" />
        <div className="cab" aria-hidden="true">
          <span>Lo que llegó</span>
          <span className="der">Lo que facturó</span>
        </div>

        <Grupo titulo="Decide tú" vacio="Ya no queda nada por decidir.">
          {pagos('decide').map((p) => (
            <Fila key={p.id} izq={<Llego pago={p} />} marca={<Pregunta />} porque={p.frase}>
              <div className="opciones">
                {p.opciones.map((o) => (
                  <button key={o.clave} type="button" disabled={ocupado} onClick={() => decidir(p, { opcion: o.clave })}>
                    <span>{o.cliente}</span>
                    <small>
                      {o.facturas.length > 3 ? `${o.facturas.length} facturas` : o.facturas.join(' y ')} ·{' '}
                      {plata(o.total, o.moneda)}
                      {o.nota && ` · ${o.nota}`}
                    </small>
                  </button>
                ))}
                <button type="button" className="ninguna" disabled={ocupado} onClick={() => decidir(p, {})}>
                  Ninguna
                </button>
              </div>
            </Fila>
          ))}
        </Grupo>

        <Grupo titulo="No cuadra" clase="rojo">
          {[
            ...pagos('no_cuadra').map((p) => (
              <Fila key={p.id} izq={<Llego pago={p} />} marca={<Circulo />} porque={p.frase}>
                {p.regla === 'sin_pistas' || p.regla === 'sin_deuda' ? (
                  <Asignar pago={p} facturas={libro.facturas} ocupado={ocupado} decidir={decidir} />
                ) : (
                  <div className="vacio">Ninguna factura</div>
                )}
                {p.decidido_por_ti && <Deshacer pago={p} ocupado={ocupado} deshacer={deshacer} />}
              </Fila>
            )),
            ...facturas('sin_pagar').map((f) => (
              <Fila key={f.numero} izq={<div className="vacio">Sin pago</div>} marca={<Circulo />} porque={f.frase}>
                <Facturado factura={f} />
              </Fila>
            )),
          ]}
        </Grupo>

        {!libro.propio && (
          <Prueba ocupado={ocupado} llega={(nuevo, contar) => cambiar({ que: 'llega', ...nuevo }, contar)} />
        )}

        <Grupo titulo="Cuadran" clase="azul">
          {pagos('cuadra').map((p) => (
            <Fila
              key={p.id}
              izq={<Llego pago={p} />}
              marca={<Visto />}
              detalle={p.regla === 'unica' && p.frase === 'El importe es exacto.' ? '' : p.frase}
            >
              <div className="facturas">
                {p.partes.map((parte) => (
                  <Lado
                    key={parte.factura}
                    quien={parte.cliente}
                    importe={plata(parte.total, parte.moneda)}
                    sub={
                      parte.factura +
                      (parte.pone + parte.descontado < parte.total ? ` · de aquí, ${plata(parte.pone)}` : '')
                    }
                  />
                ))}
              </div>
              <Deshacer pago={p} ocupado={ocupado} deshacer={deshacer} />
            </Fila>
          ))}
        </Grupo>

        <Grupo titulo="Todavía no vencen">
          {facturas('por_vencer').map((f) => (
            <Fila key={f.numero} izq={<div className="vacio">Sin pago</div>} detalle={f.frase}>
              <Facturado factura={f} />
            </Fila>
          ))}
        </Grupo>

        <Grupo titulo="No son pagos de facturas">
          {pagos('aparte').map((p) => (
            <Fila key={p.id} izq={<Llego pago={p} />} detalle={p.frase} />
          ))}
        </Grupo>

        <section className="como">
          <h2>Cómo decide</h2>
          <p>
            Cruza solo cuando sabe quién paga, el importe es exacto al céntimo y no hay otra explicación. Si caben dos,
            pregunta. No usa inteligencia artificial: son reglas, y cada una se puede leer.
          </p>
          <p>
            Cuenta con que a veces no llega el total: el cliente deposita la detracción en el Banco de la Nación o
            retiene una parte. Ese depósito no se ve desde aquí, así que falta comprobarlo aparte.
          </p>
        </section>
      </main>
      <footer>
        {libro.propio
          ? 'Tus datos están solo en esta computadora.'
          : DEMO
            ? 'Todo es inventado: la imprenta, los clientes y los importes. Lo que haces aquí no se guarda en ningún sitio.'
            : 'Todo es inventado: la imprenta, los clientes y los importes. Tu copia se borra al día. Para que nadie sature la demo cuento las visitas con una huella cifrada, sin guardar tu dirección de internet.'}
        {DEMO && (
          <p className="autor">
            <span>Sebastian Risco</span>
            <a href="https://github.com/notclapxz/quien-pago">Ver el código en GitHub</a>
          </p>
        )}
      </footer>
      <Barra aviso={aviso} ocupado={ocupado} deshacer={deshacer} cerrar={() => setAviso(null)} />
    </div>
  )
}

function Grupo({ titulo, clase = '', vacio, children }: {
  titulo: string
  clase?: string
  vacio?: string
  children: ReactNode[]
}) {
  if (children.length === 0 && !vacio) return null
  return (
    <section className={`grupo ${clase}`}>
      <h2>{titulo}</h2>
      {children.length ? <ul>{children}</ul> : <p className="nada">{vacio}</p>}
    </section>
  )
}

function Fila({ izq, marca, porque, detalle, children }: {
  izq: ReactNode
  marca?: ReactNode
  porque?: string
  detalle?: string
  children?: ReactNode
}) {
  return (
    <li className="fila">
      <div className="izq">
        {izq}
        {porque && <p className="porque">{porque}</p>}
        {detalle && <p className="detalle">{detalle}</p>}
      </div>
      <div className="marca" aria-hidden="true">{marca}</div>
      <div className="derl">{children}</div>
    </li>
  )
}

function Lado({ quien, importe, sub, banco = false }: { quien: string; importe: string; sub: string; banco?: boolean }) {
  return (
    <div className={banco ? 'lado banco' : 'lado'}>
      <span className="quien">{quien}</span>
      <span className="plata">{importe}</span>
      <span className="sub">{sub}</span>
    </div>
  )
}

function Llego({ pago }: { pago: PagoVista }) {
  const mensaje = pago.mensaje && ` · «${pago.mensaje}»`
  return <Lado banco quien={pago.texto} importe={plata(pago.importe, pago.moneda)} sub={`${dia(pago.fecha)} · ${pago.donde}${mensaje}`} />
}

function Facturado({ factura }: { factura: FacturaVista }) {
  return <Lado quien={factura.cliente} importe={plata(factura.total, factura.moneda)} sub={factura.numero} />
}

function Deshacer({ pago, ocupado, deshacer }: { pago: PagoVista; ocupado: boolean; deshacer: (id: number) => void }) {
  return (
    <button type="button" className="suelto" disabled={ocupado} onClick={() => deshacer(pago.id)}>
      {pago.decidido_por_ti ? 'Lo decidiste tú. Deshacer' : 'No es así'}
      <span className="oculto"> ({pago.texto})</span>
    </button>
  )
}

function Asignar({ pago, facturas, ocupado, decidir }: {
  pago: PagoVista
  facturas: FacturaVista[]
  ocupado: boolean
  decidir: (pago: PagoVista, decision: Decision) => void
}) {
  const abiertas = facturas.filter((f) => f.falta > 0 && f.moneda === pago.moneda)
  return (
    <div className="asignar">
      <select
        aria-label={`Qué factura paga ${pago.texto}`}
        disabled={ocupado}
        value=""
        onChange={(e) => decidir(pago, { factura: e.target.value })}
      >
        <option value="" disabled>
          Si sabes de cuál es, elígela
        </option>
        {abiertas.map((f) => (
          <option key={f.numero} value={f.numero}>
            {f.cliente} · {f.numero} · faltan {plata(f.falta, f.moneda)}
          </option>
        ))}
      </select>
    </div>
  )
}

function Prueba({ ocupado, llega }: {
  ocupado: boolean
  llega: (nuevo: { nombre: string; importe: number }, contar: (d: LibroVista) => Aviso | null) => Promise<LibroVista | null>
}) {
  const [error, setError] = useState<{ campo: 'nombre' | 'importe'; texto: string } | null>(null)
  const [visto, setVisto] = useState<PagoVista | null>(null)

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const formulario = evento.currentTarget
    const datos = new FormData(formulario)
    const nombre = String(datos.get('nombre')).trim()
    const importe = leerPlata(String(datos.get('importe')))
    const fallo = !nombre
      ? ({ campo: 'nombre', texto: 'Escribe quién paga' } as const)
      : !importe
        ? ({ campo: 'importe', texto: 'Escribe un importe, por ejemplo 1180.00' } as const)
        : null
    setError(fallo)
    if (fallo) {
      ;(formulario.elements.namedItem(fallo.campo) as HTMLInputElement).focus()
      return
    }
    const despues = await llega({ nombre, importe: importe as number }, () => null) // lo que pasó se cuenta aquí mismo, debajo del botón
    const nuevo = despues?.pagos.reduce((a, b) => (b.id > a.id ? b : a))
    if (nuevo) setVisto(nuevo)
  }

  const campo = (nombre: 'nombre' | 'importe', etiqueta: string, inicial: string, modo: 'text' | 'decimal') => (
    <div className="campo">
      <label htmlFor={nombre}>{etiqueta}</label>
      {error?.campo === nombre && (
        <p className="error" id={`${nombre}-error`}>
          {error.texto}
        </p>
      )}
      <input
        id={nombre}
        name={nombre}
        defaultValue={inicial}
        inputMode={modo}
        maxLength={modo === 'text' ? 60 : 14}
        autoComplete="off"
        aria-invalid={error?.campo === nombre || undefined}
        aria-describedby={error?.campo === nombre ? `${nombre}-error` : undefined}
        onChange={() => error?.campo === nombre && setError(null)}
      />
    </div>
  )

  return (
    <section className="prueba">
      <h2>Haz que llegue un pago</h2>
      <p>El colegio debe 1,180.00. Mira qué pasa si paga eso, si paga 1,144.60 o si paga dos veces.</p>
      <form onSubmit={enviar} noValidate>
        {campo('nombre', 'Quién paga', 'Colegio Los Nogales', 'text')}
        {campo('importe', 'Cuánto, en soles', '1180.00', 'decimal')}
        <button type="submit" disabled={ocupado}>
          {ocupado ? 'Un momento…' : 'Que llegue'}
        </button>
      </form>
      <div aria-live="polite">
        {visto && (
          <p className={`veredicto ${visto.grupo}`}>
            <span className="quien">{visto.texto}</span> {plata(visto.importe)}.{' '}
            {visto.partes.length > 0 && `Paga la ${visto.partes.map((p) => p.factura).join(' y ')}. `}
            {visto.frase}
            {visto.grupo === 'decide' && ' Está arriba, en «Decide tú».'}
          </p>
        )}
      </div>
    </section>
  )
}

function Barra({ aviso, ocupado, deshacer, cerrar }: {
  aviso: Aviso | null
  ocupado: boolean
  deshacer: (id: number) => void
  cerrar: () => void
}) {
  const caja = useRef<HTMLDivElement>(null)
  // El botón que se pulsó ya no está: sin esto, quien usa el teclado volvería al principio de la página.
  useEffect(() => {
    if (aviso && document.activeElement === document.body) caja.current?.focus()
  }, [aviso])
  return (
    <div className="aviso" ref={caja} tabIndex={-1} role="status" data-malo={aviso?.malo || undefined} hidden={!aviso && !ocupado}>
      <span>{ocupado ? (DEMO ? 'Un momento…' : 'Guardando…') : aviso?.texto}</span>
      {!ocupado && aviso?.deshacer !== undefined && (
        <button type="button" onClick={() => deshacer(aviso.deshacer as number)}>
          Deshacer
        </button>
      )}
      {!ocupado && aviso && (
        <button type="button" onClick={cerrar}>
          Cerrar
        </button>
      )}
    </div>
  )
}

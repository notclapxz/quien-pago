import { type FormEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { api, Fallo, type Paso } from './api.ts'
import ejemplo from './ejemplo.json'
import { cuantos, dia, leerPlata, plata } from './escribir.ts'
import { Archivos } from './Archivos.tsx'
import { NOMBRE } from './nombre.ts'
import { Factura, FacturaSola, FacturasDe, Fila, Hueco, Pago, Porque } from './Piezas.tsx'
import type { Decision, FacturaVista, LibroVista, PagoVista } from './tipos.ts'

const GUARDADO = 'quien-pago.libro'
const EJEMPLO = ejemplo as LibroVista
/** La publicada no guarda nada: lo que haces vive en esta pestaña. Se decide al compilar, para que el HTML ya lo diga. */
const DEMO = import.meta.env.VITE_DEMO === '1'
const RESULTADO = '#resultado'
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
  const [viendo, setViendo] = useState(false) // el resultado; si no, de dónde sale
  const [error, setError] = useState<string | null>(null) // al leer archivos propios

  // En la dirección, para que «atrás» vuelva a los archivos y recargar no saque de donde estabas.
  useEffect(() => {
    const mirar = () => setViendo(location.hash === RESULTADO)
    mirar()
    addEventListener('popstate', mirar)
    return () => removeEventListener('popstate', mirar)
  }, [])

  function ir(alResultado: boolean) {
    history.pushState(null, '', alResultado ? RESULTADO : location.pathname)
    setViendo(alResultado)
    setAviso(null)
    scrollTo(0, 0)
  }

  useEffect(() => {
    if (DEMO) return
    // Un libro propio llega en la dirección: lo imprime la orden que leyó tus archivos.
    const propio = new URLSearchParams(location.search).get('libro')
    if (propio) {
      localStorage.setItem(GUARDADO, propio)
      history.replaceState(null, '', location.pathname + RESULTADO)
      setViendo(true)
    }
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

  async function cruzar(archivos: File[]) {
    setOcupado(true)
    setError(null)
    try {
      const mio = await api.mio(archivos)
      localStorage.setItem(GUARDADO, mio.id as string)
      setLibro(mio)
      ir(true)
    } catch (fallo) {
      setError(fallo instanceof Fallo ? fallo.message : 'No pude leer esos archivos. Vuelve a elegirlos.')
    } finally {
      setOcupado(false)
    }
  }

  const verEjemplo = () => {
    if (libro.propio) {
      localStorage.removeItem(GUARDADO)
      setLibro(EJEMPLO)
    }
    ir(true)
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
  const tocado = pasos.length > 0 || (libro.id && !libro.propio)

  return (
    <div className="hoja" aria-busy={ocupado}>
      <header className="barra">
        <b>{NOMBRE}</b>
        {viendo && (
          <nav>
            {tocado && (
              <button type="button" className="suelto" onClick={empezarDeNuevo} disabled={ocupado}>
                Empezar de nuevo
              </button>
            )}
            <button type="button" className="suelto" onClick={() => ir(false)} disabled={ocupado}>
              Ver los archivos
            </button>
          </nav>
        )}
      </header>
      {!viendo ? (
        <Archivos demo={DEMO} ejemplo={EJEMPLO} ocupado={ocupado} error={error} verEjemplo={verEjemplo} cruzar={cruzar} />
      ) : (
        <main className="resultado">
          <h1>
            De {cuantos(cuentas.pagos, 'pago', 'pagos')}, {cuentas.cuadran} ya {cuentas.cuadran === 1 ? 'tiene' : 'tienen'} su
            factura.
          </h1>
          <p className="nota">
            {libro.propio
              ? `Tus archivos, hasta el ${dia(libro.corte)}.`
              : 'Noviembre de una imprenta inventada: lo que entró a su banco y a su Yape, contra lo que facturó.'}
          </p>
          <nav className="cuentas" aria-label="Lo que salió">
            <Cuenta a="decides" n={cuentas.decides} que={cuentas.decides === 1 ? 'lo decides tú' : 'los decides tú'} porque="Cabe más de una factura, o falta un dato" />
            <Cuenta a="no-cuadran" n={cuentas.no_cuadran} que={cuentas.no_cuadran === 1 ? 'no cuadra' : 'no cuadran'} porque="Dinero que ninguna factura explica" />
            <Cuenta
              a="sin-cobrar"
              n={cuentas.facturas_sin_pagar}
              que={cuentas.facturas_sin_pagar === 1 ? 'factura sin pago' : 'facturas sin pago'}
              porque={cuentas.facturas_sin_pagar === 1 ? 'Ya venció y no llegó el dinero' : 'Ya vencieron y no llegó el dinero'}
            />
            <Cuenta a="cuadran" n={cuentas.cuadran} que={cuentas.cuadran === 1 ? 'cuadra' : 'cuadran'} porque="Pago y factura van juntos, sin dudas" />
          </nav>

          <Grupo
            id="decides"
            titulo="Los decides tú"
            que="Podrían ser de más de una factura, o falta un dato. Pulsa la que sea."
            vacio="Ya no queda nada por decidir."
          >
            {pagos('decide').map((p) => (
              <Fila
                key={p.id}
                union="duda"
                frase={p.frase}
                izq={<Pago pago={p} />}
                der={
                  <>
                    {p.opciones.map((o) => (
                      <button key={o.clave} type="button" className="opcion" disabled={ocupado} onClick={() => decidir(p, { opcion: o.clave })}>
                        <Factura
                          numero={o.facturas.length > 3 ? `${o.facturas.length} facturas` : o.facturas.join(' y ')}
                          cliente={o.cliente}
                          total={o.total}
                          moneda={o.moneda}
                          nota={o.nota}
                        />
                        <span className="elige">Es esta</span>
                      </button>
                    ))}
                    <button type="button" className="suelto" disabled={ocupado} onClick={() => decidir(p, {})}>
                      Ninguna<span className="oculto"> es de {p.texto}</span>
                    </button>
                  </>
                }
               />
            ))}
          </Grupo>

          <Grupo id="no-cuadran" titulo="No cuadran" que="Entró dinero y ninguna factura lo explica.">
            {pagos('no_cuadra').map((p) => (
              <Fila
                key={p.id}
                union="sola"
                frase={p.frase}
                izq={<Pago pago={p} />}
                der={
                  p.regla === 'sin_pistas' || p.regla === 'sin_deuda' ? (
                    <Asignar pago={p} facturas={libro.facturas} ocupado={ocupado} decidir={decidir} />
                  ) : (
                    <Hueco>Ninguna factura</Hueco>
                  )
                }
              >
                {p.decidido_por_ti && <Deshacer pago={p} ocupado={ocupado} deshacer={deshacer} />}
              </Fila>
            ))}
          </Grupo>

          <Grupo id="sin-cobrar" titulo="Facturas sin pago" que="Ya venció el plazo y no llegó el dinero.">
            {facturas('sin_pagar').map((f) => (
              <Fila key={f.numero} union="sola" frase={f.frase} izq={<Hueco>Ningún pago</Hueco>} der={<FacturaSola factura={f} />} />
            ))}
          </Grupo>

          {!libro.propio && (
            <Prueba ocupado={ocupado} llega={(nuevo, contar) => cambiar({ que: 'llega', ...nuevo }, contar)} />
          )}

          <Grupo id="cuadran" titulo="Cuadran" que="Cada pago con su factura, y por qué van juntos." primeras={6}>
            {pagos('cuadra').map((p) => (
              <Fila
                key={p.id}
                union="junta"
                // Lo que las tres razones no cuentan: que faltan cuotas, o que se completó con otro pago.
                frase={p.porque && !p.frase.includes('es exacto') ? p.frase : undefined}
                izq={<Pago pago={p} />}
                der={<FacturasDe pago={p} />}
              >
                <Porque pago={p}>
                  <Deshacer pago={p} ocupado={ocupado} deshacer={deshacer} />
                </Porque>
              </Fila>
            ))}
          </Grupo>

          <Grupo id="por-vencer" titulo="Facturas que aún no vencen" que="Todavía están a tiempo de pagarlas.">
            {facturas('por_vencer').map((f) => (
              <Fila key={f.numero} union="sola" frase={f.frase} izq={<Hueco>Ningún pago todavía</Hueco>} der={<FacturaSola factura={f} />} />
            ))}
          </Grupo>

          <Grupo id="aparte" titulo="No son de clientes" que="Dinero que entró por otra razón. No cuenta arriba.">
            {pagos('aparte').map((p) => (
              <Fila key={p.id} union="sola" frase={p.frase} izq={<Pago pago={p} />} der={<Hueco>No es de una factura</Hueco>} />
            ))}
          </Grupo>

          <section className="como">
            <h2>Cómo decide</h2>
            <p>
              Junta un pago con una factura solo cuando sabe quién paga, el importe es exacto al céntimo y no hay otra
              explicación. Si caben dos, pregunta. No usa inteligencia artificial: son reglas, y cada una se puede leer.
            </p>
            <p>
              Cuenta con que a veces no llega el total: el cliente deposita la detracción en el Banco de la Nación o retiene
              una parte. Ese depósito no se ve desde aquí, así que falta comprobarlo aparte.
            </p>
          </section>
        </main>
      )}
      <footer>
        <p>
          {libro.propio
            ? 'Tus datos están solo en esta computadora.'
            : DEMO
              ? 'Todo es inventado: la imprenta, los clientes y los importes. Lo que haces aquí no se guarda, y al recargar empieza de nuevo.'
              : 'El ejemplo es inventado: la imprenta, los clientes y los importes. Tu copia del ejemplo se borra al día.'}
        </p>
        {DEMO && (
          <p className="autor">
            <span>Sebastian Risco</span>
            <a href="https://github.com/notclapxz/quien-pago">Ver el código en GitHub</a>
          </p>
        )}
      </footer>
      <Barra aviso={aviso} ocupado={ocupado && viendo} deshacer={deshacer} cerrar={() => setAviso(null)} />
    </div>
  )
}

const Cuenta = ({ a, n, que, porque }: { a: string; n: number; que: string; porque: string }) =>
  n > 0 && (
    <a href={`#${a}`} onClick={(e) => { e.preventDefault(); document.getElementById(a)?.scrollIntoView() }}>
      <b>{n}</b> <strong>{que}</strong> <span>{porque}</span>
    </a>
  )

function Grupo({ id, titulo, que, vacio, primeras = Infinity, children }: {
  id: string
  titulo: string
  que: string
  vacio?: string
  primeras?: number
  children: ReactNode[]
}) {
  const [todas, setTodas] = useState(false)
  if (children.length === 0 && !vacio) return null
  const faltan = todas ? 0 : children.length - primeras
  return (
    <section className="grupo" id={id}>
      <h2>{titulo}</h2>
      <p>{children.length ? que : vacio}</p>
      <ul>{faltan > 0 ? children.slice(0, primeras) : children}</ul>
      {faltan > 0 && (
        <button type="button" className="mas" onClick={() => setTodas(true)}>
          Ver los otros {faltan}
        </button>
      )}
    </section>
  )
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
          ¿Sabes de cuál es? Elígela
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
            {visto.grupo === 'decide' && ' Está arriba, en «Los decides tú».'}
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

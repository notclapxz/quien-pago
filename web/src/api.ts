import type { Decide, Deshace, LibroVista, Llega } from './tipos.ts'

/** Lo que puede hacer quien mira. Qué cambia con eso lo decide la API. */
export type Paso = Decide | Deshace | Llega

/** Un fallo que se le puede enseñar a la persona tal cual. */
export class Fallo extends Error {
  constructor(
    mensaje: string,
    readonly estado: number,
  ) {
    super(mensaje)
  }
}

async function pedir(ruta: string, cuerpo?: object): Promise<LibroVista> {
  let respuesta: Response
  try {
    respuesta = await fetch(`/api${ruta}`, {
      ...(cuerpo && {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(cuerpo),
      }),
      signal: AbortSignal.timeout(20_000),
    })
  } catch {
    throw new Fallo('No pude confirmar el cambio. Revisa tu conexión y vuelve a intentarlo.', 0)
  }
  const datos: unknown = await respuesta.json().catch(() => null)
  if (respuesta.ok) return datos as LibroVista
  const detalle = (datos as { detail?: unknown } | null)?.detail
  throw new Fallo(
    typeof detalle === 'string'
      ? detalle
      : respuesta.status === 429 // lo corta Vercel antes de llegar a la API, y responde en inglés
        ? 'Van muchos cambios seguidos. Espera un minuto y vuelve a intentarlo.'
        : 'El servidor no pudo hacerlo. Vuelve a intentarlo.',
    respuesta.status,
  )
}

export const api = {
  nuevo: () => pedir('/libros', {}),
  ver: (libro: string) => pedir(`/libros/${libro}`),
  guardar: (libro: string, paso: Paso) => {
    if (paso.que === 'llega') return pedir(`/libros/${libro}/pagos`, { nombre: paso.nombre, importe: paso.importe })
    const cuerpo = paso.que === 'decidir' ? { opcion: paso.opcion, factura: paso.factura } : {}
    return pedir(`/libros/${libro}/pagos/${paso.pago}/${paso.que}`, cuerpo)
  },
  /** Sin guardar: va todo lo hecho desde que se abrió la página. */
  repetir: (pasos: Paso[]) => pedir('/demo', { pasos }),
}

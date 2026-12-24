import type { Decision, LibroVista, PagoNuevo } from './tipos.ts'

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
    typeof detalle === 'string' ? detalle : 'El servidor no pudo hacerlo. Vuelve a intentarlo.',
    respuesta.status,
  )
}

export const api = {
  nuevo: () => pedir('/libros', {}),
  ver: (libro: string) => pedir(`/libros/${libro}`),
  decidir: (libro: string, pago: number, decision: Decision) =>
    pedir(`/libros/${libro}/pagos/${pago}/decidir`, decision),
  deshacer: (libro: string, pago: number) => pedir(`/libros/${libro}/pagos/${pago}/deshacer`, {}),
  llega: (libro: string, pago: PagoNuevo) => pedir(`/libros/${libro}/pagos`, pago),
}

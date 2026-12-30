// Sale de la API con api/exportar.py. No se edita a mano.

export interface Cuentas {
  pagos: number
  cuadran: number
  decides: number
  no_cuadran: number
  facturas_sin_pagar: number
}

export interface Decide {
  opcion?: string | null
  factura?: string | null
  que: "decidir"
  pago: number
}

export interface Decision {
  opcion?: string | null
  factura?: string | null
}

export interface Deshace {
  que: "deshacer"
  pago: number
}

export interface FacturaVista {
  numero: string
  cliente: string
  emision: string
  vence: string
  total: number
  moneda: string
  falta: number
  grupo: "pagada" | "en_pregunta" | "sin_pagar" | "por_vencer" | "anulada"
  frase: string
}

export interface LibroVista {
  id: string | null
  propio: boolean
  nombre: string
  corte: string
  cuentas: Cuentas
  pagos: PagoVista[]
  facturas: FacturaVista[]
}

export interface Llega {
  nombre: string
  importe: number
  que: "llega"
}

export interface OpcionVista {
  clave: string
  facturas: string[]
  cliente: string
  nota: string
  total: number
  moneda: string
}

export interface PagoNuevo {
  nombre: string
  importe: number
}

export interface PagoVista {
  id: number
  fecha: string
  texto: string
  mensaje: string
  donde: string
  importe: number
  moneda: string
  grupo: "cuadra" | "decide" | "no_cuadra" | "aparte"
  regla: string
  frase: string
  porque: Porque | null
  partes: ParteVista[]
  opciones: OpcionVista[]
  decidido_por_ti: boolean
}

export interface ParteVista {
  factura: string
  cliente: string
  total: number
  moneda: string
  pone: number
  descontado: number
}

export interface Pasos {
  pasos: (Decide | Deshace | Llega)[]
}

export interface Porque {
  nombre: string
  monto: string
  fecha: string
}

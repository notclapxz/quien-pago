const MESES =
  'enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre'.split(' ')

/** «2026-11-28» → «28 de noviembre». Sin Date: la zona horaria del navegador correría el día. */
export function dia(fecha: string): string {
  const [, mes, numero] = fecha.split('-').map(Number)
  return `${numero} de ${MESES[(mes ?? 1) - 1]}`
}

/** 472000 → «4,720.00»; los soles van sin símbolo porque son lo normal. */
export function plata(centimos: number, moneda = 'PEN'): string {
  const enteros = String(Math.trunc(centimos / 100)).replace(/\B(?=(\d{3})+$)/g, ',')
  return `${moneda === 'USD' ? 'US$ ' : ''}${enteros}.${String(centimos % 100).padStart(2, '0')}`
}

/** «1,180.50», «1180.5» o «S/ 1180» → céntimos; null si no es un importe. */
export function leerPlata(texto: string): number | null {
  const limpio = texto.replace(/^\s*S\/\.?/i, '').replace(/\s/g, '')
  if (!/^(\d+|\d{1,3}(,\d{3})+)(\.\d{1,2})?$/.test(limpio)) return null
  const [enteros = '0', decimales = ''] = limpio.replace(/,/g, '').split('.')
  return Number(enteros) * 100 + Number(decimales.padEnd(2, '0'))
}

export const cuantos = (n: number, uno: string, varios: string) => `${n} ${n === 1 ? uno : varios}`

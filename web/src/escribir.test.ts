import { expect, test } from 'bun:test'
import { dia, leerPlata, plata } from './escribir.ts'

test('plata', () => {
  expect(plata(472000)).toBe('4,720.00')
  expect(plata(5)).toBe('0.05')
  expect(plata(123456789, 'USD')).toBe('US$ 1,234,567.89')
})

test('dia', () => expect(dia('2026-11-01')).toBe('1 de noviembre'))

test.each([
  ['1180', 118000],
  ['1,180.5', 118050],
  ['S/ 1180.05', 118005],
  ['0', 0],
  ['11,80', null],
  ['1.180,00', null],
  ['-5', null],
  ['', null],
])('leerPlata %s', (texto, esperado) => expect(leerPlata(texto)).toBe(esperado))

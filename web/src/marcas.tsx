// Los trazos de lápiz: azul lo que cuadra, rojo lo que no. Son adorno; lo que dicen va también escrito.
export const Visto = () => (
  <svg viewBox="0 0 44 44" className="trazo azul" aria-hidden="true">
    <path d="M7 25c4 3 7 8 9 13C21 23 29 12 40 5" strokeWidth="4" />
  </svg>
)
export const Circulo = () => (
  <svg viewBox="0 0 44 44" className="trazo rojo circulo" preserveAspectRatio="none" aria-hidden="true">
    <path d="M24 5C9 4 4 14 5 24s11 17 21 14 15-14 12-23S26 4 17 7" strokeWidth="3" vectorEffect="non-scaling-stroke" />
  </svg>
)
export const Subrayado = () => (
  <svg viewBox="0 0 300 20" className="trazo azul subrayado" preserveAspectRatio="none" aria-hidden="true">
    <path d="M2 12C60 4 120 15 180 9S270 6 298 11" strokeWidth="5" vectorEffect="non-scaling-stroke" />
  </svg>
)
export const Pregunta = () => <span className="interrogacion">?</span>

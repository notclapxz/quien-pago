// Deja el mes de ejemplo escrito en el HTML: se lee al instante, sin esperar a la API ni al JavaScript.
import { renderToString } from 'react-dom/server'
import { App } from '../src/App.tsx'

const ruta = new URL('../dist/index.html', import.meta.url)
const html = await Bun.file(ruta).text()
const hueco = '<!--contenido-->'
if (!html.includes(hueco)) throw new Error('index.html no tiene el hueco para el contenido')
await Bun.write(ruta, html.replace(hueco, () => renderToString(<App />)))

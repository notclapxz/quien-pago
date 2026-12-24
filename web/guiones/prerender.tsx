// Deja el mes de ejemplo escrito en el HTML: se lee al instante, sin esperar a la API ni al JavaScript.
import { renderToString } from 'react-dom/server'
import { App } from '../src/App.tsx'

const ruta = new URL('../dist/index.html', import.meta.url)
const html = await Bun.file(ruta).text()
const hueco = '<!--contenido-->'
if (!html.includes(hueco)) throw new Error('index.html no tiene el hueco para el contenido')
let pagina = html.replace(hueco, () => renderToString(<App />))

// Quien comparte el enlace necesita la dirección entera de la imagen, y solo se sabe al publicar.
const dominio = process.env.VERCEL_PROJECT_PRODUCTION_URL
if (dominio) {
  const imagen = 'property="og:image" content="'
  if (!pagina.includes(`${imagen}/`)) throw new Error('index.html no tiene la imagen para compartir')
  pagina = pagina
    .replace(`${imagen}/`, `${imagen}https://${dominio}/`)
    .replace(
      '</head>',
      `  <link rel="canonical" href="https://${dominio}/" />\n    <meta property="og:url" content="https://${dominio}/" />\n  </head>`,
    )
}
await Bun.write(ruta, pagina)

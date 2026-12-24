import { StrictMode } from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import { App } from './App.tsx'
import './estilo.css'

const raiz = document.getElementById('raiz')
if (!raiz) throw new Error('falta #raiz')
const app = (
  <StrictMode>
    <App />
  </StrictMode>
)
// En desarrollo el HTML llega vacío; publicado, ya trae el ejemplo escrito.
if (raiz.firstElementChild) hydrateRoot(raiz, app)
else createRoot(raiz).render(app)

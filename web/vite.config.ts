import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  appType: 'mpa', // una ruta que no existe es un 404, no la portada
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8417' } },
  preview: { proxy: { '/api': 'http://127.0.0.1:8417' } },
})

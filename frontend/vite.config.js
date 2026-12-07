import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The browser only ever talks to the frontend's own origin (/api/...).
// Vite forwards each API path to the right service, so there are no
// cross-origin (CORS) problems whether the app is opened as
// http://localhost:3000, http://127.0.0.1:3000 or from another machine.
const AUTH_SERVICE = process.env.AUTH_SERVICE_URL || 'http://127.0.0.1:5001'
const BACKEND = process.env.BACKEND_URL || 'http://127.0.0.1:8080'

const proxy = {
  '/api/auth': AUTH_SERVICE,
  '/api/analyses': AUTH_SERVICE,
  '/api/documents': BACKEND,
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: { port: 3000, proxy },
  preview: { port: 3000, proxy },
})

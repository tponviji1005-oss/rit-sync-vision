import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// In development the UI calls /api/* on its own origin and Vite forwards it to FastAPI,
// so no CORS setup is needed. In Docker Compose, VITE_PROXY_TARGET points at the backend service.
const target = process.env.VITE_PROXY_TARGET ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': { target, changeOrigin: true, ws: true },
      '/health': { target, changeOrigin: true },
    },
  },
})

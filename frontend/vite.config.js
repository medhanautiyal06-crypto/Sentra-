import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The dev server proxies /api and /ws to FastAPI, so the frontend code can use
// relative URLs and never needs to know the backend's port.
const backend = process.env.BACKEND_URL || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      '/api': { target: backend, rewrite: (p) => p.replace(/^\/api/, '') },
      '/ws': { target: backend.replace(/^http/, 'ws'), ws: true },
    },
  },
})

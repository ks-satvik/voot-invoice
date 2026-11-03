import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': process.env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000', '/health': process.env.VITE_API_PROXY_TARGET ?? 'http://localhost:8000' } },
  test: { globals: true, environment: 'jsdom', setupFiles: './src/test/setup.ts' },
})


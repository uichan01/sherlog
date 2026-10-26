import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { rendererSupport } from './config/renderer'

export default defineConfig({
  cacheDir: resolve(__dirname, 'node_modules/.vite-web'),
  root: resolve(__dirname, 'src/renderer'),
  plugins: [tailwindcss(), react(), ...rendererSupport()],
  server: { host: '127.0.0.1', port: 5173, strictPort: true, fs: { allow: [resolve(__dirname, '..')] } },
  build: { outDir: resolve(__dirname, 'out/web'), emptyOutDir: true }
})

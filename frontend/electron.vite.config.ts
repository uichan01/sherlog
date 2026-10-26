import { resolve } from 'node:path'
import { defineConfig } from 'electron-vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { rendererSupport } from './config/renderer'

export default defineConfig({
  main: {},
  preload: {},
  renderer: {
    plugins: [tailwindcss(), react(), ...rendererSupport()],
    server: { host: '127.0.0.1', fs: { allow: [resolve(__dirname, '..')] } }
  }
})

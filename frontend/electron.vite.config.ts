import { resolve } from 'node:path'
import { defineConfig } from 'electron-vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { rendererSupport } from './config/renderer'

const win7 = process.env.SHERLOG_WIN7_BUILD === '1'
const legacyOutput = (entry: string) => resolve(__dirname, 'out-win7', entry)

export default defineConfig({
  main: win7 ? { build: { target: 'node16', outDir: legacyOutput('main') } } : {},
  preload: win7 ? { build: { target: 'node16', outDir: legacyOutput('preload') } } : {},
  renderer: {
    cacheDir: resolve(__dirname, win7 ? 'node_modules/.vite-win7' : 'node_modules/.vite-electron'),
    plugins: [tailwindcss(), react(), ...rendererSupport()],
    ...(win7 ? { build: { target: 'chrome108', cssTarget: 'chrome108', outDir: legacyOutput('renderer') } } : {}),
    server: { host: '127.0.0.1', fs: { allow: [resolve(__dirname, '..')] } }
  }
})

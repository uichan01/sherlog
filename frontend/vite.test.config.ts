import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import web from './vite.web.config'
// 앱 소스의 실패·재시도 UI 검증용 페이지. 배포 빌드에 포함하지 않는다.
export default defineConfig({ ...web, root: resolve(__dirname, 'tests'), cacheDir: resolve(__dirname, 'node_modules/.vite-test'), server: { ...web.server, port: 5199, strictPort: true } })

// 빌드·패키지 실행 후 검증. 테스트에서만 OS dialog 응답을 대체해 취소/오류를 재현한다.
const { chromium, _electron: electron, expect } = require('@playwright/test')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { resolve, join } = require('node:path')
const { spawn } = require('node:child_process')
const { once } = require('node:events')

const root = resolve(__dirname, '..')
const output = resolve(root, 'test-results')
mkdirSync(output, { recursive: true })
const env = { ...process.env }
delete env.ELECTRON_RUN_AS_NODE
delete env.ELECTRON_RENDERER_URL
const passed = []
const ok = (message) => { passed.push(message); console.log('PASS', message) }

async function assertTheme(page, theme) {
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
  // CSS 전환이 끝난 실제 색상을 검사한다. 속성 값만 바뀐 순간의 스크린샷은 피한다.
  await expect(page.locator('.sl-input')).toHaveCSS('background-color', theme === 'dark' ? 'rgb(35, 36, 41)' : 'rgb(238, 240, 242)')
}

async function desktop(executablePath) {
  const profile = mkdtempSync(join(tmpdir(), 'sherlog-smoke-'))
  const launch = () => electron.launch({
    ...(executablePath ? { executablePath } : {}),
    args: [...(executablePath ? [] : [root]), `--user-data-dir=${profile}`],
    env: executablePath ? { ...env, ELECTRON_RENDERER_URL: 'https://invalid.example' } : env
  })
  let app = await launch()
  let page = await app.firstWindow()
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  const label = executablePath ? 'packaged' : 'built'
  try {
    await expect(page.getByRole('heading', { name: '로그 폴더 선택' })).toBeVisible()
    expect(page.url().startsWith('file:///')).toBe(true)
    expect(await app.evaluate(({ BrowserWindow }) => {
      const p = BrowserWindow.getAllWindows()[0].webContents.getLastWebPreferences()
      return { sandbox: p.sandbox, contextIsolation: p.contextIsolation, nodeIntegration: p.nodeIntegration }
    })).toEqual({ sandbox: true, contextIsolation: true, nodeIntegration: false })
    expect(await page.evaluate(() => ({ api: Object.keys(window.sherlog), node: typeof window.require })))
      .toEqual({ api: ['selectFolder'], node: 'undefined' })
    ok(`${label}: rendered with isolated preload and local production URL`)

    await app.evaluate(({ dialog }) => {
      globalThis.dialogCalls = 0
      dialog.showOpenDialog = async () => {
        globalThis.dialogCalls++
        await new Promise(r => setTimeout(r, 500))
        return { canceled: false, filePaths: ['C:\\SHERLOG smoke\\한글 경로'] }
      }
    })
    await page.getByRole('button', { name: '폴더 선택', exact: true }).click()
    await expect(page.getByRole('button', { name: '폴더 선택 중…', exact: true })).toBeDisabled()
    await expect(page.getByLabel('선택한 경로')).toHaveValue('C:\\SHERLOG smoke\\한글 경로')
    expect(await app.evaluate(() => globalThis.dialogCalls)).toBe(1)
    ok(`${label}: IPC selection, Korean/spaced path and busy button`)

    await app.evaluate(({ dialog }) => { dialog.showOpenDialog = async () => ({ canceled: true, filePaths: [] }) })
    await page.getByRole('button', { name: '폴더 선택', exact: true }).click()
    await expect(page.getByRole('status')).toContainText('선택을 취소했어요')
    await expect(page.getByLabel('선택한 경로')).toHaveValue('C:\\SHERLOG smoke\\한글 경로')
    await app.evaluate(({ dialog }) => { dialog.showOpenDialog = async () => { throw new Error('test-only failure') } })
    await page.getByRole('button', { name: '폴더 선택', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('다시 선택')
    await expect(page.getByLabel('선택한 경로')).toHaveValue('C:\\SHERLOG smoke\\한글 경로')
    ok(`${label}: simulated native cancel/error preserve previous path`)

    await app.evaluate(({ dialog }) => {
      globalThis.dialogCalls = 0
      dialog.showOpenDialog = async () => {
        globalThis.dialogCalls++
        await new Promise(r => setTimeout(r, 200))
        return { canceled: false, filePaths: ['C:\\SHERLOG smoke\\한글 경로'] }
      }
    })
    expect(await page.evaluate(async () => {
      const results = await Promise.all([window.sherlog.selectFolder(), window.sherlog.selectFolder()])
      return results.map(result => result.status).sort()
    })).toEqual(['cancelled', 'selected'])
    expect(await app.evaluate(() => globalThis.dialogCalls)).toBe(1)
    ok(`${label}: concurrent IPC requests open only one dialog`)

    const before = await page.locator('html').getAttribute('data-theme')
    await page.getByRole('button', { name: /테마로 전환/ }).click()
    const after = before === 'light' ? 'dark' : 'light'
    await assertTheme(page, after)
    await page.getByRole('button', { name: /테마로 전환/ }).click()
    await assertTheme(page, before)
    await page.getByRole('button', { name: /테마로 전환/ }).click()
    await assertTheme(page, after)
    await page.screenshot({ path: resolve(output, `${label}.png`) })
    expect(errors).toEqual([])
    const process = app.process()
    const exited = once(process, 'exit')
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close())
    let exitTimeout
    try {
      await Promise.race([exited, new Promise((_, reject) => { exitTimeout = setTimeout(() => reject(new Error('app did not exit')), 10000) })])
    } finally { clearTimeout(exitTimeout) }
    expect(process.exitCode).toBe(0)
    ok(`${label}: window close exits the Electron root process`)

    app = await launch()
    page = await app.firstWindow()
    await expect(page.getByLabel('선택한 경로')).toHaveValue('')
    await assertTheme(page, after)
    ok(`${label}: restart preserves theme and resets folder`)
  } finally { await app.close().catch(() => {}) }
}

async function browser() {
  const port = 5198
  const server = spawn(process.execPath, [resolve(root, 'node_modules/vite/bin/vite.js'), '--config', 'vite.web.config.ts', '--port', String(port)], { cwd: root, env, stdio: 'pipe' })
  let browser
  try {
    for (let n = 0; n < 60; n++) {
      try { if ((await fetch(`http://127.0.0.1:${port}`)).ok) break } catch {}
      if (server.exitCode !== null) throw new Error('web server exited')
      await new Promise(r => setTimeout(r, 250))
    }
    browser = await chromium.launch({ channel: 'chrome', headless: true })
    const page = await browser.newPage({ viewport: { width: 1360, height: 860 } })
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await page.goto(`http://127.0.0.1:${port}`)
    await expect(page.getByRole('note')).toContainText('브라우저 미리보기')
    await page.getByRole('button', { name: '목업 폴더 선택', exact: true }).click()
    await expect(page.getByLabel('목업 경로')).toHaveValue('MOCK:/SHERLOG/20261014/Module1')
    const before = await page.locator('html').getAttribute('data-theme')
    await page.getByRole('button', { name: /테마로 전환/ }).click()
    const after = before === 'light' ? 'dark' : 'light'
    await page.reload()
    await assertTheme(page, after)
    await expect(page.getByLabel('목업 경로')).toHaveValue('')
    await page.screenshot({ path: resolve(output, 'browser.png') })
    expect(errors).toEqual([])
    ok('browser: real Chrome renderer, mock path, theme persistence, no page errors')
  } finally {
    await browser?.close()
    server.kill()
  }
}

;(async () => {
  if (process.argv.includes('--packaged')) await desktop(resolve(root, 'release/win-unpacked/SHERLOG.exe'))
  else { await browser(); await desktop() }
  writeFileSync(resolve(output, process.argv.includes('--packaged') ? 'packaged.json' : 'smoke.json'), JSON.stringify({ timestamp: new Date().toISOString(), passed }, null, 2))
})().catch(error => { console.error(error); process.exitCode = 1 })

const { chromium, _electron: electron, expect } = require('@playwright/test')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { resolve, join } = require('node:path')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const root = resolve(__dirname, '..')
const output = resolve(root, 'test-results')
mkdirSync(output, { recursive: true })
const env = { ...process.env }; delete env.ELECTRON_RUN_AS_NODE; delete env.ELECTRON_RENDERER_URL
const passed = []
const ok = message => { passed.push(message); console.log('PASS', message) }
const next = page => page.getByRole('button', { name: '다음 · 읽는 방법', exact: true })
const date14 = page => page.getByRole('button', { name: '2026/10/14 로그 있음', exact: true })
async function ready(page) {
  await expect(page.getByRole('heading', { name: '새 분석', exact: true })).toBeVisible()
  await expect(next(page)).toBeDisabled()
  const themeButton = page.getByRole('button', { name: /테마로 전환/ })
  await expect(themeButton).toHaveCSS('border-top-width', '0px')
  await expect(themeButton).toHaveCSS('appearance', 'none')
}
async function chooseDate(page) {
  await expect(date14(page)).toBeEnabled()
  await date14(page).click()
  await expect(page.getByText('로그 파일 15개', { exact: true })).toBeVisible()
  await expect(next(page)).toBeEnabled()
}
async function assertTheme(page, theme) {
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
  await expect(page.locator('.selection-panel').first()).toHaveCSS('background-color', theme === 'dark' ? 'rgb(20, 21, 24)' : 'rgb(255, 255, 255)')
  // shadcn 버튼의 색 전환이 끝난 뒤 시각 검증용 화면을 기록한다.
  await expect(next(page)).toHaveCSS('color', theme === 'dark' ? 'rgb(8, 8, 10)' : 'rgb(255, 255, 255)')
}
async function uiFlow(page) {
  await expect(page.getByRole('button', { name: '2026/10/01 로그 없음', exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: '2026/10/07 로그 있음 · 분석한 날짜', exact: true })).toBeEnabled()
  await expect(page.getByRole('radio', { name: 'Module3', exact: true })).toBeDisabled()
  await chooseDate(page)
  await next(page).click()
  const handoff = page.getByRole('region', { name: '다음 단계 전달값' })
  await expect(handoff).toContainText('2026/10/14 · Module1 · 로그 파일 15개')
  await expect(handoff).toContainText('목업')
  await expect(handoff).toContainText('② 화면은 아직 연결되지 않았어요.')
  await page.getByRole('radio', { name: 'Module1', exact: true }).focus()
  // Radix의 비동기 focus 이동 전에 keyup이 끝나지 않도록 실제 키 입력 간격을 둔다.
  await page.keyboard.press('ArrowDown', { delay: 80 })
  await expect(page.getByRole('radio', { name: 'Module2', exact: true })).toBeChecked()
  await expect(next(page)).toBeDisabled()
  await expect(handoff).toHaveCount(0)
  await expect(date14(page)).toBeEnabled()
  await date14(page).focus(); await page.keyboard.press('Enter')
  await expect(page.getByText('로그 파일 8개', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '다음 달', exact: true }).click()
  await expect(page.getByRole('heading', { name: '2026년 11월', exact: true })).toBeVisible()
  await expect(next(page)).toBeDisabled()
  await expect(page.getByText('이 달에는 목업 로그가 없어요.', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '이전 달', exact: true }).click()
  await expect(date14(page)).toBeEnabled()
  await page.getByRole('radio', { name: 'Module1', exact: true }).check()
  await chooseDate(page)
  await page.locator('label[for="module-module2"] .selection-module-path').click()
  await expect(page.getByRole('radio', { name: 'Module2', exact: true })).toBeChecked()
  await expect(next(page)).toBeDisabled()
  await page.getByRole('radio', { name: 'Module1', exact: true }).check()
  await chooseDate(page)
}
async function desktop(executablePath) {
  const profile = mkdtempSync(join(tmpdir(), 'sherlog-smoke-'))
  const label = executablePath ? 'packaged' : 'built'
  const launch = () => electron.launch({ ...(executablePath ? { executablePath } : {}), args: [...(executablePath ? [] : [root]), `--user-data-dir=${profile}`], env: executablePath ? { ...env, ELECTRON_RENDERER_URL: 'https://invalid.example' } : env })
  let app = await launch(); let page = await app.firstWindow()
  page.setDefaultTimeout(10000)
  const errors = []; page.on('pageerror', error => errors.push(error.message))
  const button = () => page.getByRole('button', { name: '로그 폴더 등록', exact: true })
  try {
    await ready(page)
    expect(page.url().startsWith('file:///')).toBe(true)
    expect(await app.evaluate(({ BrowserWindow }) => { const p = BrowserWindow.getAllWindows()[0].webContents.getLastWebPreferences(); return [p.sandbox, p.contextIsolation, p.nodeIntegration] })).toEqual([true, true, false])
    expect(await page.evaluate(() => [Object.keys(window.sherlog).join(','), typeof window.require])).toEqual(['selectFolder', 'undefined'])
    ok(`${label}: renderer, isolated preload and local production URL`)
    await app.evaluate(({ dialog }) => { dialog.showOpenDialog = async () => ({ canceled: true, filePaths: [] }) })
    await button().click(); await expect(page.getByText('폴더 선택을 취소했어요. 기존 선택은 유지돼요.', { exact: true })).toBeVisible()
    await expect(next(page)).toBeDisabled()
    await app.evaluate(({ dialog }) => { dialog.showOpenDialog = async () => { throw new Error('test-only failure') } })
    await button().click(); await expect(page.getByRole('alert')).toContainText('다시 선택')
    await app.evaluate(({ dialog }) => { globalThis.dialogCalls = 0; dialog.showOpenDialog = async () => { globalThis.dialogCalls++; await new Promise(r => setTimeout(r, 300)); return { canceled: false, filePaths: ['C:\\SHERLOG smoke\\20261014\\한글 경로'] } } })
    await button().click(); await expect(page.getByRole('button', { name: '폴더 선택 중…', exact: true })).toBeDisabled()
    await expect(page.locator('.selection-path')).toContainText('C:\\SHERLOG smoke\\20261014\\한글 경로')
    await expect(page.getByRole('note')).toContainText('폴더 선택창과 선택한 경로만 실제예요.')
    ok(`${label}: real IPC with simulated cancellation/error/selection, Korean path and mock disclosure`)
    await uiFlow(page)
    ok(`${label}: calendar, module radio keyboard input, reset and handoff`)
    await app.evaluate(() => { globalThis.dialogCalls = 0 })
    expect(await page.evaluate(async () => (await Promise.all([window.sherlog.selectFolder(), window.sherlog.selectFolder()])).map(r => r.status).sort())).toEqual(['cancelled', 'selected'])
    expect(await app.evaluate(() => globalThis.dialogCalls)).toBe(1)
    ok(`${label}: concurrent IPC requests open only one dialog`)
    await page.getByRole('button', { name: '다크 테마로 전환', exact: true }).click().catch(async () => { await page.getByRole('button', { name: '라이트 테마로 전환', exact: true }).click(); await page.getByRole('button', { name: '다크 테마로 전환', exact: true }).click() })
    await assertTheme(page, 'dark'); await page.screenshot({ path: resolve(output, `${label}-dark.png`), fullPage: true })
    await page.getByRole('button', { name: '라이트 테마로 전환', exact: true }).click(); await assertTheme(page, 'light')
    await page.screenshot({ path: resolve(output, `${label}.png`), fullPage: true })
    expect(errors).toEqual([])
    const process = app.process(); const exited = once(process, 'exit')
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close())
    let timer; try { await Promise.race([exited, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('app did not exit')), 10000) })]) } finally { clearTimeout(timer) }
    expect(process.exitCode).toBe(0)
    app = await launch(); page = await app.firstWindow(); await ready(page); await assertTheme(page, 'light'); await expect(button()).toBeVisible()
    ok(`${label}: theme persistence, root process exit and registration reset on restart`)
  } finally { await app.close().catch(() => {}) }
}
async function server(port, config) {
  const process = spawn(globalThis.process.execPath, [resolve(root, 'node_modules/vite/bin/vite.js'), '--config', config, '--port', String(port)], { cwd: root, env, stdio: 'pipe' })
  for (let n = 0; n < 60; n++) {
    if (process.exitCode !== null) throw new Error('web server exited')
    try { if ((await fetch(`http://127.0.0.1:${port}${config === 'vite.test.config.ts' ? '/harness.html' : '/'}`)).ok) return process } catch {}
    await new Promise(r => setTimeout(r, 250))
  }
  process.kill(); throw new Error('server did not become ready')
}
async function browser() {
  const web = await server(5198, 'vite.web.config.ts'); let harness; let browser
  try {
    harness = await server(5199, 'vite.test.config.ts')
    browser = await chromium.launch({ channel: 'chrome', headless: true })
    const page = await browser.newPage({ viewport: { width: 1440, height: 1024 } }); page.setDefaultTimeout(10000); const errors = []; page.on('pageerror', e => errors.push(e.message))
    await page.goto('http://127.0.0.1:5198'); await ready(page)
    await expect(page.getByRole('note')).toContainText('브라우저 미리보기')
    await page.getByRole('button', { name: /테마로 전환/ }).focus()
    await expect(page.getByRole('tooltip')).toContainText('테마로 전환')
    await page.keyboard.press('Escape')
    await expect(page.getByRole('tooltip')).toHaveCount(0)
    await page.getByRole('button', { name: '목업 폴더 등록', exact: true }).click()
    await uiFlow(page)
    await expect(page.locator('[data-slot="radio-group-item"]')).toHaveCount(3)
    await expect(page.locator('[data-slot="card"]')).toHaveCount(3)
    await expect(next(page)).toHaveCSS('border-top-width', '0px')
    await expect(page.getByRole('button', { name: '이전 달', exact: true })).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
    const assets = await page.locator('.design-theme, .design-log-dot, .design-header-line').evaluateAll(elements => elements.map(e => { const s = getComputedStyle(e); return { width: e.getBoundingClientRect().width, height: e.getBoundingClientRect().height, mask: s.maskImage } }))
    expect(assets.every(asset => asset.width > 0 && asset.height > 0 && asset.mask !== 'none')).toBe(true)
    expect(await page.locator('.design-step').first().evaluate(e => getComputedStyle(e, '::before').maskImage)).not.toBe('none')
    expect(await page.locator('.selection-panel').first().evaluate(e => getComputedStyle(e).boxShadow)).toBe('none')
    await page.getByRole('button', { name: '다크 테마로 전환', exact: true }).click().catch(async () => { await page.getByRole('button', { name: '라이트 테마로 전환', exact: true }).click(); await page.getByRole('button', { name: '다크 테마로 전환', exact: true }).click() })
    await assertTheme(page, 'dark'); await page.screenshot({ path: resolve(output, 'browser-dark.png'), fullPage: true })
    await page.getByRole('button', { name: '라이트 테마로 전환', exact: true }).click(); await assertTheme(page, 'light')
    await page.screenshot({ path: resolve(output, 'browser.png'), fullPage: true })
    await page.reload(); await ready(page); await assertTheme(page, 'light')
    ok('browser: calendar/module/handoff/keyboard, local SVG masks, no panel shadows, both themes and reset')
    for (const scenario of ['summary-failure', 'calendar-failure']) {
      await page.goto(`http://127.0.0.1:5199/harness.html?scenario=${scenario}`)
      await page.getByRole('button', { name: '목업 폴더 등록', exact: true }).click()
      if (scenario === 'summary-failure') await date14(page).click()
      await expect(page.getByRole('alert')).toBeVisible(); await expect(next(page)).toBeDisabled()
      await page.getByRole('button', { name: scenario === 'summary-failure' ? '요약 다시 조회' : '날짜 다시 조회', exact: true }).click()
      if (scenario === 'calendar-failure') await date14(page).click()
      await expect(next(page)).toBeEnabled()
      ok(`browser: injected ${scenario} UI and retry`)
    }
    expect(errors).toEqual([])
  } finally { await browser?.close(); web.kill(); harness?.kill() }
}
;(async () => {
  if (process.argv.includes('--packaged')) await desktop(resolve(root, 'release/win-unpacked/SHERLOG.exe'))
  else { await browser(); await desktop() }
  writeFileSync(resolve(output, process.argv.includes('--packaged') ? 'packaged.json' : 'smoke.json'), JSON.stringify({ timestamp: new Date().toISOString(), passed }, null, 2))
})().catch(error => { console.error(error); process.exitCode = 1 })

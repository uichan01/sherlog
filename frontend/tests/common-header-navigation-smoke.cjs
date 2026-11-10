const { chromium, _electron: electron, expect } = require('@playwright/test')
const { spawn } = require('node:child_process')
const { resolve, join } = require('node:path')
const { mkdtempSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { startMockRenderer } = require('./mock-desktop.cjs')

const root = resolve(__dirname, '..')
const output = resolve(root, 'test-results')
const env = { ...process.env }
delete env.ELECTRON_RUN_AS_NODE
delete env.ELECTRON_RENDERER_URL

async function verify(page, resultHeading) {
  await page.locator('.app-navigation-toggle').click()
  const controls = page.getByRole('navigation', { name: '화면 이동', exact: true })
  const back = controls.getByRole('button', { name: '뒤로가기', exact: true })
  const forward = controls.getByRole('button', { name: '앞으로가기', exact: true })
  const refresh = controls.getByRole('button', { name: '현재 화면 새로고침', exact: true })
  await expect(controls).toBeVisible()
  await expect(back).toBeDisabled()
  await expect(forward).toBeDisabled()
  await page.getByRole('navigation', { name: '분석 메뉴', exact: true }).getByRole('button', { name: '공정 분석', exact: true }).click()
  await expect(page.getByRole('heading', { name: resultHeading, exact: true })).toBeFocused()
  await expect(back).toBeEnabled()
  await back.click()
  await expect(page.getByRole('heading', { name: '분석', exact: true })).toBeFocused()
  await expect(forward).toBeEnabled()
  await forward.click()
  await expect(page.getByRole('heading', { name: resultHeading, exact: true })).toBeFocused()
  await page.getByRole('navigation', { name: '분석 메뉴', exact: true }).getByRole('button', { name: '분석 설정', exact: true }).click()
  await expect(page.getByRole('heading', { name: '분석 설정', exact: true })).toBeFocused()
  await expect(refresh).toBeEnabled()
  await refresh.click()
  await expect(page.getByRole('heading', { name: '분석 설정', exact: true })).toBeVisible()
}

;(async () => {
  const server = spawn(process.execPath, [resolve(root, 'node_modules/vite/bin/vite.js'), '--config', 'vite.web.config.ts', '--port', '5199', '--strictPort'], { cwd: root, env, stdio: 'pipe' })
  let browser, app, mockRenderer
  try {
    for (let i = 0; i < 60; i++) { try { if ((await fetch('http://127.0.0.1:5199/')).ok) break } catch {} await new Promise(resolve => setTimeout(resolve, 100)) }
    browser = await chromium.launch({ channel: 'chrome', headless: true })
    const web = await browser.newPage({ viewport: { width: 1280, height: 900 } })
    await web.goto('http://127.0.0.1:5199/')
    await verify(web, '공정 분석 결과')
    await browser.close(); browser = null

    mockRenderer = await startMockRenderer(root, env)
    app = await electron.launch({ args: [root, `--user-data-dir=${mkdtempSync(join(tmpdir(), 'sherlog-navigation-'))}`], env: { ...env, ELECTRON_RENDERER_URL: mockRenderer.url } })
    const desktop = await app.firstWindow()
    await desktop.setViewportSize({ width: 1280, height: 900 })
    await verify(desktop, '공정 분석')
    writeFileSync(resolve(output, 'common-navigation-smoke.json'), JSON.stringify({ timestamp: new Date().toISOString(), passed: ['browser and Electron common controls', 'back and forward actual screen history', 'settings refresh keeps current screen'] }, null, 2))
    console.log('PASS: common header navigation in browser and Electron')
  } finally {
    await browser?.close()
    await app?.close()
    mockRenderer?.close()
    server.kill()
  }
})().catch(error => { console.error(error); process.exitCode = 1 })

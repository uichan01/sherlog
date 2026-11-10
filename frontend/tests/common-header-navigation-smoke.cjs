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

const routeHistory = page => page.evaluate(() => ({ length: history.length, state: history.state }))
async function wizardExcluded(page, register) {
  const before = await routeHistory(page)
  await page.getByRole('button', { name: '새 분석 시작', exact: true }).click()
  const wizard = page.getByRole('dialog', { name: '새 분석', exact: true })
  await expect(wizard).toBeVisible()
  await expect.poll(() => routeHistory(page)).toEqual(before)
  if (register) {
    await register()
    await wizard.getByRole('button', { name: '2026/10/14 로그 있음', exact: true }).click()
    for (const [name, step] of [['다음 · 파싱 기준', '파싱 기준'], ['다음 · 비교 기준', '비교 기준'], ['다음', '확인']]) {
      await wizard.getByRole('button', { name, exact: true }).click()
      await expect(wizard.locator('.wizard-steps [aria-current="step"]')).toContainText(step)
      await expect.poll(() => routeHistory(page)).toEqual(before)
    }
    await wizard.locator('.wizard-steps').getByRole('button', { name: '1 로그 선택', exact: true }).click()
    await expect.poll(() => routeHistory(page)).toEqual(before)
  }
  await wizard.getByRole('button', { name: '분석 창 닫기', exact: true }).click()
  await expect(page.getByRole('dialog', { name: '분석 작성 닫기', exact: true })).toBeVisible()
  await expect.poll(() => routeHistory(page)).toEqual(before)
  await page.getByRole('button', { name: register ? '임시 저장' : '저장 안 함', exact: true }).click()
  await expect(wizard).not.toBeVisible()
  await expect.poll(() => routeHistory(page)).toEqual(before)
}

async function verify(page, resultHeading, register) {
  await page.locator('.app-navigation-toggle').click()
  const controls = page.getByRole('navigation', { name: '화면 이동', exact: true })
  const back = controls.getByRole('button', { name: '뒤로가기', exact: true })
  const forward = controls.getByRole('button', { name: '앞으로가기', exact: true })
  const refresh = controls.getByRole('button', { name: '현재 화면 새로고침', exact: true })
  await expect(controls).toBeVisible()
  await expect(back).toBeDisabled()
  await expect(forward).toBeDisabled()
  await wizardExcluded(page)
  await expect(back).toBeDisabled()
  await expect(forward).toBeDisabled()
  await page.getByRole('navigation', { name: '분석 메뉴', exact: true }).getByRole('button', { name: '공정 분석', exact: true }).click()
  await expect(page.getByRole('heading', { name: resultHeading, exact: true })).toBeFocused()
  await expect(back).toBeEnabled()
  await back.click()
  await expect(page.getByRole('heading', { name: '분석', exact: true })).toBeFocused()
  await expect(forward).toBeEnabled()
  await wizardExcluded(page, register)
  await expect(back).toBeDisabled()
  await expect(forward).toBeEnabled()
  const beforePopup = await routeHistory(page)
  await page.getByRole('button', { name: /^임시 보관함/ }).click()
  const drafts = page.getByRole('dialog', { name: '임시 보관함', exact: true })
  await expect(drafts).toBeVisible()
  await expect.poll(() => routeHistory(page)).toEqual(beforePopup)
  await page.keyboard.press('Escape')
  await expect(drafts).not.toBeVisible()
  await expect.poll(() => routeHistory(page)).toEqual(beforePopup)
  await page.getByRole('button', { name: /^임시 보관함/ }).click()
  await drafts.getByRole('button', { name: '이어 작성', exact: true }).click()
  const reopened = page.getByRole('dialog', { name: '새 분석', exact: true })
  await expect(reopened).toBeVisible()
  await expect.poll(() => routeHistory(page)).toEqual(beforePopup)
  await reopened.getByRole('button', { name: '분석 창 닫기', exact: true }).click()
  await page.getByRole('button', { name: '저장 안 함', exact: true }).click()
  await expect(reopened).not.toBeVisible()
  await expect.poll(() => routeHistory(page)).toEqual(beforePopup)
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
    await verify(web, '공정 분석 결과', () => web.getByRole('button', { name: '목업 폴더 등록', exact: true }).click())
    await browser.close(); browser = null

    mockRenderer = await startMockRenderer(root, env)
    app = await electron.launch({ args: [root, `--user-data-dir=${mkdtempSync(join(tmpdir(), 'sherlog-navigation-'))}`], env: { ...env, ELECTRON_RENDERER_URL: mockRenderer.url } })
    const desktop = await app.firstWindow()
    await app.evaluate(({ dialog }) => { dialog.showOpenDialog = async () => ({ canceled: false, filePaths: ['C:\\Synthetic\\20261014'] }) })
    await desktop.setViewportSize({ width: 1280, height: 900 })
    await verify(desktop, '공정 분석', () => desktop.getByRole('button', { name: '로그 폴더 등록', exact: true }).click())
    writeFileSync(resolve(output, 'common-navigation-smoke.json'), JSON.stringify({ timestamp: new Date().toISOString(), passed: ['browser and Electron common controls', 'back and forward actual screen history', 'settings refresh keeps current screen', 'new-analysis open/close and steps 1-4 never add page history', 'draft store, archive popup, resume and discard preserve page forward history'], limits: ['isolated mock adapters; no real analysis or external AI request', 'no desktop capture'] }, null, 2))
    console.log('PASS: common header navigation in browser and Electron')
  } finally {
    await browser?.close()
    await app?.close()
    mockRenderer?.close()
    server.kill()
  }
})().catch(error => { console.error(error); process.exitCode = 1 })

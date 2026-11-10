// Actual Electron/IPC/Python with synthetic stored executions; no AI calls.
const { _electron: electron, expect } = require('@playwright/test')
const {analysisMenu}=require('./menu-helper.cjs')
const { resolve, join } = require('node:path')
const { mkdirSync, mkdtempSync, writeFileSync } = require('node:fs')
const { spawnSync } = require('node:child_process')
const root = resolve(__dirname, '..'), out = join(root, 'test-results')
mkdirSync(out, { recursive: true })
const directory = mkdtempSync(join(out, 'incident-timeline-'))
const userData = join(directory, 'userData'), results = join(userData, 'results')
const python = resolve(root, '../.build/windows/dev-python/python.exe')
const env = { ...process.env, SHERLOG_PYTHON_EXECUTABLE: python }
delete env.ELECTRON_RUN_AS_NODE; delete env.ELECTRON_RENDERER_URL
let app, page
async function launch() {
  app = await electron.launch({ args: [root, `--user-data-dir=${userData}`], env })
  page = await app.firstWindow(); page.setDefaultTimeout(15000)
  await page.setViewportSize({ width: 1440, height: 1000 })
  await expect.poll(() => page.evaluate(() => window.sherlog.backend.getConnectionStatus()), { timeout: 25000 }).toMatchObject({ state: 'ready' })
}
;(async () => {
  await launch()
  const settings = await page.evaluate(() => window.sherlog.backend.getSettings({}))
  expect(settings.ok).toBe(true); expect(resolve(settings.data.result_directory)).toBe(resolve(results))
  await app.close(); app = null
  const seeded = spawnSync(python, ['-B', '-X', 'utf8', join(__dirname, 'seed-result-followup.py')], {
    input: JSON.stringify({ results, logs: join(directory, 'logs') }), encoding: 'utf8', windowsHide: true
  })
  if (seeded.status !== 0) throw Error(seeded.stderr)
  await launch()
  await page.getByRole('button', { name: 'synthetic-result-job 결과 보기', exact: true }).click()
  const main = page.locator('.actual-result-main')
  await (await analysisMenu(page)).getByRole('button', { name: '이상 분석', exact: true }).click()
  const incidents = main.getByRole('region', { name: '실제 이상 분석', exact: true })
  const timelineButton = incidents.getByRole('button', { name: '타임라인에서 보기', exact: true })
  async function choose(index) {
    const all = incidents.getByRole('button', { name: /^전체 후보/ })
    await expect(all).toBeVisible(); await all.click()
    const rows = incidents.locator('.actual-incident-list > button')
    await expect(rows).toHaveCount(100); await rows.nth(index).click()
    await expect(incidents.getByRole('region', { name: '선택 이상 후보 상세', exact: true })).toBeVisible()
  }
  for (const index of [0, 1, 3]) {
    await choose(index) // process, Step, Function -> Step -> process
    await expect(timelineButton).toBeEnabled(); await timelineButton.click()
    const timeline = main.getByRole('region', { name: '통합 로그', exact: true })
    await expect(timeline.locator('tbody tr')).toHaveCount(109)
    await expect(main).not.toContainText('VALIDATION_ERROR')
    await page.screenshot({ path: join(directory, `timeline-${index}.png`) })
    await main.getByRole('button', { name: '돌아가기: 이상 분석', exact: true }).click()
  }
  for (const index of [2, 4]) {
    await choose(index) // standalone Function, no execution
    await expect(timelineButton).toBeDisabled()
    await expect(incidents).toContainText('공정 미연결')
    await incidents.getByRole('button', { name: '확인 지점 보기', exact: true }).click()
    const popup = page.getByRole('dialog', { name: '원문 근거', exact: true })
    await expect(popup.getByRole('region', { name: '실제 원문 행', exact: true })).toBeVisible()
    await popup.getByRole('button', { name: '원문 근거 닫기', exact: true }).click()
  }
  await page.screenshot({ path: join(directory, 'standalone-explanation.png') })
  writeFileSync(join(directory, 'audit.json'), JSON.stringify({
    passed: ['process, Step, nested Function open the process timeline through the actual API',
      'standalone Function and no-execution incidents explain the disabled timeline action',
      'original evidence popup remains usable without a process'],
    limits: ['synthetic stored results, no AI call or actual equipment logs',
      'late responses and invalid chains are verified by model tests']
  }, null, 2))
  console.log('PASS incident process/Step/Function routing and standalone evidence'); console.log(directory)
})().catch(async error => {
  console.error(error); console.log(directory)
  if (page) await page.screenshot({ path: join(directory, 'failure.png') }).catch(() => {})
  process.exitCode = 1
}).finally(async () => { await app?.close() })

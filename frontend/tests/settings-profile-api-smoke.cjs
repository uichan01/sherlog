// Production renderer -> real backend. Profile APIs remain available while the confirmed
// settings information architecture exposes only paths, defaults and AI connection.
const { _electron: electron, expect } = require('@playwright/test')
const {analysisMenu}=require('./menu-helper.cjs')
const { resolve, join } = require('node:path')
const { mkdirSync, mkdtempSync } = require('node:fs')

const root = resolve(__dirname, '..')
const output = join(root, 'test-results')
mkdirSync(output, { recursive: true })
const directory = mkdtempSync(join(output, 'settings-profile-tab-'))
const env = {
  ...process.env,
  SHERLOG_PYTHON_EXECUTABLE:
    process.env.SHERLOG_PYTHON_EXECUTABLE ||
    resolve(root, '../.build/windows/dev-python/python.exe')
}
delete env.ELECTRON_RUN_AS_NODE
delete env.ELECTRON_RENDERER_URL

let app
;(async () => {
  app = await electron.launch({
    args: [root, `--user-data-dir=${join(directory, 'userData')}`],
    env
  })
  const page = await app.firstWindow()
  await page.setViewportSize({ width: 1440, height: 1000 })
  await expect
    .poll(() => page.evaluate(() => window.sherlog.backend.getConnectionStatus()), {
      timeout: 25000
    })
    .toMatchObject({ state: 'ready' })

  const profiles = await page.evaluate(() =>
    window.sherlog.backend.listProfiles({ query: { limit: 1 } })
  )
  expect(profiles.ok).toBe(true)

  await (await analysisMenu(page))
    .getByRole('button', { name: '분석 설정', exact: true })
    .click()
  const main = page.locator('.settings-main')
  await expect(main.getByRole('button', { name: '모듈 추가', exact: true })).toBeEnabled()
  await expect(main).not.toContainText('서버에서 저장된 설정을 불러왔어요.')
  await expect(main.getByRole('tab')).toHaveCount(3)
  await expect(main.getByRole('tab', { name: '파싱 프로파일', exact: true })).toHaveCount(0)
  await expect(main.getByRole('button', { name: '최신 설정 불러오기', exact: true })).toHaveCount(0)

  console.log('PASS: profile API remains connected and actual settings uses the confirmed three-tab layout')
})()
  .catch(error => {
    console.error(error)
    process.exitCode = 1
  })
  .finally(async () => {
    await app?.close()
  })

// Real Electron -> backend profile flow with automatic current-file validation.
const { _electron: electron, expect } = require('@playwright/test')
const { resolve, join } = require('node:path')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')

const root = resolve(__dirname, '..')
const directory = mkdtempSync(join(root, 'test-results/profile-api-'))
const now = new Date()
const year = now.getFullYear(), month = String(now.getMonth() + 1).padStart(2, '0')
const date = `${year}${month}15`, day = join(directory, 'logs', date)
mkdirSync(day, { recursive: true })
for (const kind of ['sequence', 'submodule']) {
  writeFileSync(join(day, `${kind}.log`), Array.from({ length: 250 }, () => `ts=${year}-${month}-15 18:00:00|OK A\n`).join(''))
}
const rules = ['sequence', 'submodule', 'alarm'].map(log_type => ({
  log_type, file_patterns: [`^${log_type}[.]log$`], encodings: ['utf-8'],
  header: { regex: '^ts=(?P<ts>[^|]+)[|]', ts_format: '%Y-%m-%d %H:%M:%S' },
  rules: [{ id: 'ok', regex: '^OK (?P<value>[A-Za-z0-9]+)$', template: 'OK <*>', event_type: 'info' }],
}))
const env = { ...process.env, SHERLOG_PYTHON_EXECUTABLE: process.env.SHERLOG_PYTHON_EXECUTABLE || resolve(root, '../.build/windows/backend/python/python.exe') }
delete env.ELECTRON_RUN_AS_NODE
delete env.ELECTRON_RENDERER_URL
let app

;(async () => {
  app = await electron.launch({ args: [root, `--user-data-dir=${join(directory, 'userData')}`], env })
  const page = await app.firstWindow()
  await expect.poll(() => page.evaluate(() => window.sherlog.backend.getConnectionStatus()), { timeout: 25000 }).toMatchObject({ state: 'ready' })
  await page.evaluate(async template => {
    const api = window.sherlog.backend, current = await api.getSettings({})
    if (!current.ok) throw Error(current.error.code)
    const saved = await api.replaceSettings({ if_match: current.etag, body: {
      ...current.data, modules: [{ module_id: null, equipment_id: 'PROFILE_API_TEST', pm: 'Module1', aliases: [], root: { path_template: template, source_type: 'SYNTHETIC', masking_scope: 'synthetic profile smoke' }, default_profile_version: null, default_baselines: [] }], default_module_id: null,
    } })
    if (!saved.ok) throw Error(saved.error.code)
  }, join(directory, 'logs', '{날짜}'))
  await page.getByRole('button', { name: '새 분석 시작', exact: true }).click()
  await page.locator('.log-selection-main').getByRole('button', { name: `${year}/${month}/15 날짜 폴더 있음`, exact: true }).click()
  await page.getByRole('button', { name: '다음 · 읽는 방법', exact: true }).click()
  const main = page.locator('.backend-profile-main')
  await expect(main).toContainText('등록된 프로파일이 없어요.')
  await main.getByRole('button', { name: '수동 프로파일 등록', exact: true }).click()
  const editor = page.getByRole('dialog', { name: '수동 프로파일 등록', exact: true })
  await editor.getByRole('textbox', { name: '수동 프로파일 이름', exact: true }).fill('manual-auto-check')
  await editor.getByRole('textbox', { name: '로그 종류별 규칙 JSON', exact: true }).fill(JSON.stringify(rules))
  await editor.getByRole('button', { name: '서버에 초안 저장', exact: true }).click()
  await expect(editor).not.toBeVisible({ timeout: 30000 })
  await expect(main.getByRole('button', { name: '현재 파일 표본 검증', exact: true })).toHaveCount(0)
  await expect(main.getByRole('region', { name: '실제 표본 검증 리포트', exact: true })).toContainText('200', { timeout: 30000 })
  await expect(main.getByRole('button', { name: '알람 없이 검사', exact: true })).toBeVisible()
  await expect(main.getByRole('button', { name: '프로파일 승인', exact: true })).toBeDisabled()
  await main.getByRole('button', { name: '알람 없이 검사', exact: true }).click()
  const alarmDialog = page.getByRole('dialog', { name: '알람 로그를 제외할까요?', exact: true })
  await alarmDialog.getByRole('button', { name: '취소', exact: true }).click()
  await expect(main.getByText('알람을 제외하고 검사했어요.', { exact: true })).toHaveCount(0)
  await main.getByRole('button', { name: '알람 없이 검사', exact: true }).click()
  await alarmDialog.getByRole('button', { name: '동의하고 다시 검사', exact: true }).click()
  await expect(main.getByText('알람을 제외하고 검사했어요.', { exact: true })).toBeVisible({ timeout: 30000 })
  await main.getByRole('button', { name: /^검증 안내 확인/ }).click()
  await page.getByRole('dialog', { name: '검증 안내 확인', exact: true }).getByRole('button', { name: '안내 확인', exact: true }).click()
  await expect(main.getByRole('button', { name: '프로파일 승인', exact: true })).toBeEnabled()

  writeFileSync(join(day, 'unknown.bin'), 'synthetic unclassified file\n')
  await main.getByRole('button', { name: '프로파일 승인', exact: true }).click()
  const approve = page.getByRole('dialog', { name: '검증한 프로파일 승인', exact: true })
  await approve.getByRole('button', { name: '검증 결과 승인', exact: true }).click()
  await expect(main.getByRole('alert')).toContainText('다시 검증', { timeout: 30000 })
  await main.getByRole('button', { name: '표본 검사 다시 시도', exact: true }).click()
  await expect(main.getByRole('button', { name: /^검증 안내 확인/ })).toBeVisible({ timeout: 30000 })
  await main.getByRole('button', { name: /^검증 안내 확인/ }).click()
  await page.getByRole('dialog', { name: '검증 안내 확인', exact: true }).getByRole('button', { name: '안내 확인', exact: true }).click()
  await main.getByRole('button', { name: '프로파일 승인', exact: true }).click()
  await approve.getByRole('button', { name: '검증 결과 승인', exact: true }).click()
  await expect(main.locator('.profile-status')).toContainText('승인됨', { timeout: 30000 })
  await expect(page.getByRole('button', { name: '다음 · 비교 기준', exact: true })).toBeEnabled()
  console.log('PASS: automatic profile validation, explicit Alarm exclusion, stale-file retry, approval and next step')
})().catch(error => { console.error(error); process.exitCode = 1 }).finally(async () => { await app?.close() })

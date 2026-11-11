// -555: real Electron -> backend import of a Windows 7 tool candidate (profile.json + report.json) as an AI draft.
const { _electron: electron, expect } = require('@playwright/test')
const { resolve, join } = require('node:path')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')

const root = resolve(__dirname, '..')
const directory = mkdtempSync(join(root, 'test-results/profile-import-'))
const now = new Date()
const year = now.getFullYear(), month = String(now.getMonth() + 1).padStart(2, '0')
const date = `${year}${month}15`, day = join(directory, 'logs', date), tool = join(directory, 'tool')
mkdirSync(day, { recursive: true }); mkdirSync(tool)
for (const kind of ['sequence', 'submodule', 'alarm']) {
  writeFileSync(join(day, `${kind}.log`), Array.from({ length: 50 }, () => `ts=${year}-${month}-15 18:00:00|OK A\n`).join(''))
}
const profile = source => ({ name: 'win7-tool', version: 1, status: 'draft', source, log_types: ['sequence', 'submodule', 'alarm'].map(log_type => ({
  log_type, file_patterns: [`^${log_type}[.]log$`], encodings: ['utf-8'],
  header: { regex: '^ts=(?P<ts>[^|]+)[|]', ts_format: '%Y-%m-%d %H:%M:%S' },
  rules: [{ id: 'ok', regex: '^OK (?P<value>[A-Za-z0-9]+)$', template: 'OK <*>', event_type: 'info' }],
})) })
writeFileSync(join(tool, 'manual.json'), JSON.stringify(profile('manual')))
writeFileSync(join(tool, 'profile.json'), JSON.stringify(profile('llm')))
writeFileSync(join(tool, 'report.json'), JSON.stringify({ tool: 'sherlog-win7-profile', all_lines_parsed: true, model: { sequence: 'test' } }))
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
      ...current.data, modules: [{ module_id: null, equipment_id: 'PROFILE_IMPORT_TEST', pm: 'Module1', aliases: [], root: { path_template: template, source_type: 'SYNTHETIC', masking_scope: 'synthetic import smoke' }, default_profile_version: null, default_baselines: [] }], default_module_id: null,
    } })
    if (!saved.ok) throw Error(saved.error.code)
  }, join(directory, 'logs', '{날짜}'))
  await page.getByRole('button', { name: '새 분석 시작', exact: true }).click()
  await page.locator('.log-selection-main').getByRole('button', { name: `${year}/${month}/15 날짜 폴더 있음`, exact: true }).click()
  await page.getByRole('button', { name: '다음 · 파싱 기준', exact: true }).click()
  const main = page.locator('.backend-profile-main'), files = main.locator('input[type=file]')
  // let the built-in profile's own sample check finish first
  await expect(main.getByRole('region', { name: '실제 표본 검증 리포트', exact: true })).toBeVisible({ timeout: 30000 })
  await expect(main.getByRole('button', { name: 'Windows 7 도구 결과 가져오기', exact: true })).toBeEnabled({ timeout: 30000 })

  // A hand-written profile is refused with the reason and nothing is selected from it.
  await files.setInputFiles([join(tool, 'manual.json')])
  await expect(main.getByRole('alert').filter({ hasText: '도구 결과 형식 확인 필요' })).toBeVisible({ timeout: 30000 })
  // The tool's AI candidate becomes the selected AI draft and is checked against this PC's files.
  await files.setInputFiles([join(tool, 'profile.json'), join(tool, 'report.json')])
  await expect(main.locator('.profile-selection-identity')).toContainText('win7-tool', { timeout: 30000 })
  await expect(main.getByRole('button', { name: '프로파일 검토', exact: true })).toBeVisible()
  await expect(main.getByRole('region', { name: '실제 표본 검증 리포트', exact: true })).toBeVisible({ timeout: 30000 })
  const record = await page.evaluate(() => window.sherlog.backend.getProfile({ query: { profile_version: 'win7-tool-v1' } }))
  if (!record.ok || record.data.profile.source !== 'llm' || record.data.generation.imported.tool_report.tool !== 'sherlog-win7-profile') throw Error('imported record mismatch')
  console.log('PASS: Windows 7 tool result imported as an AI draft, refused manual file explained, sample check started')
})().catch(error => { console.error(error); process.exitCode = 1 }).finally(async () => { await app?.close() })

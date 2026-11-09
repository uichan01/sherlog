// Real Electron -> backend profile flow with automatic current-file validation.
const { _electron: electron, expect } = require('@playwright/test')
const { resolve, join } = require('node:path')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')

const root = resolve(__dirname, '..')
const directory = mkdtempSync(join(root, 'test-results/manual-validation-476-'))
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
const env = { ...process.env, SHERLOG_PYTHON_EXECUTABLE: process.env.SHERLOG_PYTHON_EXECUTABLE || resolve(root, '../.build/windows/dev-python/python.exe') }
delete env.ELECTRON_RUN_AS_NODE
delete env.ELECTRON_RENDERER_URL
let app

;(async () => {
  app = await electron.launch({ args: [root, `--user-data-dir=${join(directory, 'userData')}`], env })
  const page = await app.firstWindow()
  await app.evaluate(({BrowserWindow})=>BrowserWindow.getAllWindows()[0].setSize(1366,900))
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
  await page.getByRole('button', { name: '다음 · 파싱 기준', exact: true }).click()
  const main = page.locator('.backend-profile-main')
  await expect(main.getByRole('button', { name: '수동 프로파일 등록', exact: true })).toBeVisible()
  await main.getByRole('button', { name: '수동 프로파일 등록', exact: true }).click()
  const editor = page.getByRole('dialog', { name: '수동 프로파일 등록', exact: true })
  await editor.getByRole('textbox', { name: '수동 프로파일 이름', exact: true }).fill('manual-auto-check')
  const previous=await main.locator('.profile-selected-name').textContent()
  const input=editor.getByRole('textbox', { name: '로그 종류별 규칙 JSON', exact:true })
  const save=editor.getByRole('button', { name:'서버에 초안 저장',exact:true })
  await input.fill('[{"log_type":"sequence"}]')
  await save.click()
  const alert=editor.getByRole('alert')
  await expect(alert).toContainText('Sequence → 파일 이름 규칙: 필수 항목을 입력해 주세요.')
  await expect(alert).toBeFocused()
  await expect(alert.locator('details')).not.toHaveAttribute('open')
  await expect(input).toHaveValue('[{"log_type":"sequence"}]')
  await expect(main.locator('.profile-selected-name')).toHaveText(previous)
  await expect(input).toHaveAttribute('aria-invalid','true')
  await editor.screenshot({path:join(directory,'missing-light.png')})
  const invalid=structuredClone(rules)
  invalid[0].rules[0].regex='(private-log-secret'
  await input.fill(JSON.stringify(invalid))
  await save.click()
  await expect(alert).toContainText('Sequence → 메시지 규칙 1 → 정규식: 정규식 문법을 확인해 주세요.')
  await expect(input).toHaveValue(JSON.stringify(invalid))
  await expect(alert).not.toContainText('private-log-secret')
  await expect(main.locator('.profile-selected-name')).toHaveText(previous)
  await alert.getByText('오류 상세',{exact:true}).click()
  await expect(alert).toContainText('body.profile.log_types[0].rules[0].regex')
  await alert.getByText('오류 상세',{exact:true}).click()
  await editor.screenshot({path:join(directory,'regex-light.png')})
  await page.evaluate(()=>{document.documentElement.dataset.theme='dark';document.documentElement.style.colorScheme='dark'})
  await expect(editor).toHaveCSS('background-color','rgb(20, 21, 24)')
  await editor.screenshot({path:join(directory,'regex-dark.png')})
  await input.fill(JSON.stringify(rules))
  await save.click()
  await expect(editor).not.toBeVisible({timeout:30000})
  await expect(main).toContainText('manual-auto-check')
  const saved=await page.evaluate(()=>window.sherlog.backend.listProfiles({query:{limit:100}}))
  expect(saved.ok).toBeTruthy()
  expect(saved.data.items.some(row=>row.name==='manual-auto-check')).toBeTruthy()
  console.log('PASS: real Electron bridge missing field, Python regex location, collapsed details, input retention, valid save; screenshots '+directory)
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{await app?.close()})

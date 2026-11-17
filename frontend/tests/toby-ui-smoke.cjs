// Real Electron -> IPC -> standard backend startup -> Toby. Uses a COPY of a
// previously parsed synthetic job. --live explicitly spends LLM calls.
const { _electron: electron, expect } = require('@playwright/test')
const { parseArgs } = require('node:util')
const { resolve, join } = require('node:path')
const { mkdirSync, readFileSync, writeFileSync, existsSync, unlinkSync } = require('node:fs')
const { spawnSync } = require('node:child_process')
const { values } = parseArgs({ options: {
  case: { type: 'string' }, output: { type: 'string' }, live: { type: 'boolean', default: false },
  'key-file': { type: 'string' }, python: { type: 'string', default: 'python' },
  'results-source': { type: 'string' },
} })
if (!values.case || !values.output || (values.live && !values['key-file'])) throw Error('Use --case EXPERIMENT --output NEW_DIRECTORY [--live --key-file LOCAL_FILE]')
const root = resolve(__dirname, '..'), source = resolve(values.case), output = resolve(values.output)
if (existsSync(output)) throw Error('Output must be a new directory')
mkdirSync(output, { recursive: true })
const userData = join(output, 'userData'), results = join(userData, 'results')
let summary = JSON.parse(readFileSync(join(source, 'summary.json'), 'utf8'))
if (!summary.job_id && existsSync(join(source, 'response.json'))) {
  const stored = JSON.parse(readFileSync(join(source, 'response.json'), 'utf8'))
  summary = { ...summary, job_id: stored.job_id, incident_id: stored.incident_id }
}
const input = { source: values['results-source'] ? resolve(values['results-source']) : join(source, 'results'), target: results }
const copy = spawnSync(values.python, ['-X', 'utf8', '-c', `
import json, sqlite3, sys
from pathlib import Path
data=json.load(sys.stdin); src=Path(data['source']); dst=Path(data['target']); dst.mkdir(parents=True)
with sqlite3.connect((src/'sherlog.db').as_uri()+'?mode=ro',uri=True) as old, sqlite3.connect(dst/'sherlog.db') as new: old.backup(new)
settings=json.loads((src/'sherlog-settings.json').read_text(encoding='utf-8')); settings['result_directory']=str(dst)
(dst/'sherlog-settings.json').write_text(json.dumps(settings,ensure_ascii=False),encoding='utf-8')
`], { input: JSON.stringify(input), encoding: 'utf8', windowsHide: true })
if (copy.status !== 0) throw Error(copy.stderr)
const env = { ...process.env, SHERLOG_PYTHON_EXECUTABLE: values.python }
delete env.ELECTRON_RUN_AS_NODE; delete env.ELECTRON_RENDERER_URL
delete env.GMS_API_KEY; delete env.OPENAI_API_KEY
let app, page, secret = '', response
const errors = []
async function launch() {
  app = await electron.launch({ args: [root, `--user-data-dir=${userData}`], env })
  page = await app.firstWindow()
  page.setDefaultTimeout(15000)
  page.on('pageerror', error => errors.push(error.message))
  await page.setViewportSize({ width: 1440, height: 1000 })
  await expect.poll(() => page.evaluate(() => window.sherlog.backend.getConnectionStatus()), { timeout: 25000 }).toMatchObject({ state: 'ready' })
}
const api = (operation, input) => page.evaluate(async ({ operation, input }) => {
  const result = await window.sherlog.backend[operation](input)
  if (!result.ok) throw Error(result.error.code)
  return result.data
}, { operation, input })

;(async () => {
  await launch()
  if (values.live) {
    const credentials = readFileSync(values['key-file'], 'utf8').match(/(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{24,}(?![A-Za-z0-9_-])/g) ?? []
    if (credentials.length !== 1) throw Error('Expected one unambiguous credential in the selected local file')
    secret = credentials[0]
    // Use the same encrypted bootstrap file consumed by the app. Never send the
    // credential to the renderer, environment, command line or result database.
    const encrypted = await app.evaluate(({ safeStorage }, connection) => {
      if (!safeStorage.isEncryptionAvailable()) throw Error('OS encryption unavailable')
      return safeStorage.encryptString(JSON.stringify(connection)).toString('base64')
    }, { base_url: 'https://gms.ssafy.io/gmsapi/api.openai.com/v1', model: 'gpt-4o', api_key: secret })
    writeFileSync(join(userData, 'ai-connection.bin'), Buffer.from(encrypted, 'base64'))
    await app.close(); app = undefined
    await launch()
  }
  const job = summary.job_id, incident = summary.incident_id
  const detail = await api('getIncident', { path: { job_id: job, incident_id: incident } })
  const historyInput = { path: { job_id: job, incident_id: incident }, query: { limit: 100 } }
  const before = await api('listAnalyses', historyInput)
  await page.getByRole('button', { name: `${job} 결과 보기`, exact: true }).click()
  const main = page.locator('.actual-result-main')
  await main.getByRole('button', { name: '실제 이상 분석 열기', exact: true }).click()
  const incidents = main.getByRole('region', { name: '실제 이상 분석', exact: true })
  await incidents.getByRole('textbox', { name: '사건의 실행 ID', exact: true }).fill(detail.incident.execution_id)
  await incidents.getByRole('button', { name: '사건 필터 적용', exact: true }).click()
  await incidents.locator('.actual-incident-list > button').filter({ has: page.getByText(detail.incident.title, { exact: true }) }).click()
  expect((await api('listAnalyses', historyInput)).items.length).toBe(before.items.length) // viewing never starts AI
  if (values.live) {
    await page.evaluate(async () => {
      const backend = window.sherlog.backend, settings = await backend.getSettings({})
      if (!settings.ok) throw Error(settings.error.code)
      const saved = await backend.replaceSettings({ body: { ...settings.data, defaults: { ...settings.data.defaults, } }, if_match: settings.etag })
      if (!saved.ok) throw Error(saved.error.code)
    })
    await incidents.getByRole('checkbox', { name: /선택한 사건의 저장 근거/ }).check()
    await incidents.getByRole('button', { name: '선택 사건 AI 분석 요청', exact: true }).click()
    await expect(incidents.getByRole('button', { name: 'AI 상태 다시 조회', exact: true })).toBeVisible({ timeout: 10000 })
    await expect.poll(async () => {
      const history = await api('listAnalyses', historyInput)
      const newest = history.items.find(item => !before.items.some(old => old.analysis_id === item.analysis_id))
      if (!newest) return 'not_accepted'
      response = await api('getAnalysis', { path: { job_id: job, analysis_id: newest.analysis_id } })
      if (response.status === 'failed' || response.status === 'cancelled') throw Error(`Analysis ${response.status}: ${response.error_message}`)
      return response.status
    }, { timeout: 240000, intervals: [1000, 3000, 5000] }).toBe('completed')
    await incidents.getByRole('button', { name: 'AI 상태 다시 조회', exact: true }).click()
  } else {
    const stored = before.items.find(item => item.status === 'completed' && item.purpose === 'explanation')
    if (!stored) throw Error('No stored completed explanation')
    response = await api('getAnalysis', { path: { job_id: job, analysis_id: stored.analysis_id } })
    await incidents.getByRole('button', { name: `설명 · completed · ${stored.requested_at}`, exact: true }).click()
  }
  writeFileSync(join(output, 'analysis.json'), JSON.stringify(response, null, 2))
  const t = response.response.toby
  expect(response.response.engine).toBe('toby')
  const panel = incidents.getByRole('region', { name: 'AI 원인 분석 결과', exact: true })
  if (t.cause_candidates.length > 1) await expect(panel).toContainText(`원인 후보 ${t.cause_candidates.length}개`) // -562: list folds only when there is more than one
  await expect(panel).toContainText('우선 조사 위치')
  await expect(panel).toContainText('최초 관측 신호')
  if (t.last_observed_event_id) {
    await expect(panel).toContainText('마지막 관측 위치')
  } else if (!['OPEN_AT_CAPTURE_END', 'END_NOT_RECORDED'].includes(t.incident_kind)) await expect(panel).not.toContainText('마지막 관측 위치')
  for (const candidate of t.cause_candidates) await expect(panel).toContainText(candidate.description)
  for (const item of t.findings) {
    await panel.getByText(`관측별 판단 · ${t.findings.length}건`, { exact: true }).evaluate(node => { node.parentElement.open = true })
    await expect(panel).toContainText(item.description)
    if (item.relation_reason) await expect(panel).toContainText(item.relation_reason)
  }
  if (t.findings.some(item => item.relation_reason)) {
    await panel.getByText('지지·반증 근거 보기', { exact: true }).first().click()
    await page.setViewportSize({ width: 1440, height: 2200 })
    await panel.evaluate(node => node.scrollIntoView({ block: 'center' }))
    await panel.screenshot({ path: join(output, 'toby-relations-light.png') })
  }
  await expect(panel.locator('.actual-ai-trace')).not.toHaveAttribute('open', '');
  await panel.locator('.actual-ai-trace > summary').click();
  if (t.retrieval_history) {
    await panel.getByText(`실제 도구 조회 기록 · ${t.retrieval_history.calls.length}건`, { exact: true }).click()
    for (const tool of new Set(t.retrieval_history.calls.map(call => call.tool))) await expect(panel).toContainText(tool)
    expect(await panel.locator('.actual-ai-tool-calls > li').count()).toBe(t.retrieval_history.calls.length)
    await panel.getByText('호출 인자 보기', { exact: true }).first().click()
    await expect(panel.locator('.actual-ai-tool-calls pre').first()).toBeVisible()
  } else await expect(panel).toContainText('조회 기록 없음')
  const first = t.sources.find(source => source.event_id === (t.primary_event_id ?? t.last_observed_event_id)) ?? t.sources[0]
  await panel.getByRole('button', { name: new RegExp(first.source_file.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ':' + first.line_no) }).first().click()
  await expect(main.getByRole('region', { name: '실제 원문 행', exact: true })).toBeVisible()
  await expect(main.getByRole('region', { name: '실제 원문 행', exact: true })).toContainText(String(first.line_no))
  // Close long disclosure bodies for the main result screenshot, then capture
  // the query history separately. Read values are still checked above.
  await panel.locator('details').evaluateAll(nodes => nodes.forEach(node => { node.open = false }))
  await page.setViewportSize({ width: 1440, height: 2200 })
  await panel.evaluate(node => node.scrollIntoView({ block: 'center' }))
  await panel.screenshot({ path: join(output, 'toby-result-light.png') })
  if (t.retrieval_history) {
    await panel.getByText(`실제 도구 조회 기록 · ${t.retrieval_history.calls.length}건`, { exact: true }).click()
    await panel.locator('.actual-ai-trace').screenshot({ path: join(output, 'toby-tools-light.png') })
  }
  await page.getByRole('button', { name: '다크 테마로 전환', exact: true }).click()
  await expect(panel.locator('.actual-ai-conclusion [data-slot="badge"]')).toHaveCSS('color', 'rgb(250, 250, 250)')
  await panel.screenshot({ path: join(output, 'toby-result-dark.png') })
  for (const width of [1440, 1280, 1000]) {
    await page.setViewportSize({ width, height: 1000 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false)
  }
  expect(errors).toEqual([])
  const serialized = JSON.stringify(response)
  if (secret && serialized.includes(secret)) throw Error('Credential found in public response')
  const report = { live: values.live, model: response.model, job_id: job, incident_id: incident, analysis_id: response.analysis_id,
    status: response.status, candidates: t.cause_candidates.length, findings: t.findings.length,
    relation_reasons: t.findings.filter(item => item.relation_reason).length,
    baseline_id: t.baseline_id, retrieval_history: t.retrieval_history, usage: response.response.usage,
    passed: ['standard desktop bootstrap', 'viewing does not start AI', 'actual response fields', 'relations and candidate roles', 'source navigation', 'light/dark', '1440/1280/1000 widths', 'no renderer errors'],
    limitations: ['synthetic log case', 'source-tree Python runtime; installer not exercised', 'encrypted connection was prepared by test harness; settings editor not in scope'] }
  writeFileSync(join(output, 'report.json'), JSON.stringify(report, null, 2))
  console.log(JSON.stringify({ status: 'passed', live: values.live, model: response.model, candidates: t.cause_candidates.length, output }))
})().catch(error => {
  console.error(secret ? String(error).split(secret).join('[REDACTED]') : String(error))
  process.exitCode = 1
}).finally(async () => {
  await app?.close()
  const keyPath = join(userData, 'ai-connection.bin')
  if (existsSync(keyPath)) unlinkSync(keyPath) // Test credential no longer needed.
})

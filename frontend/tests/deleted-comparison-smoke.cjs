// Headless browser test; API data and deletion affect synthetic memory only. No desktop capture.
const { chromium, expect } = require('@playwright/test')
const { spawn } = require('node:child_process')
const { resolve, join } = require('node:path')
const { writeFileSync } = require('node:fs')
const { selectOption } = require('./select-helper.cjs')
const root = resolve(__dirname, '..'), url = 'http://127.0.0.1:5217/'
let server, browser
;(async () => {
  server = spawn(process.execPath, [join(root, 'node_modules/vite/bin/vite.js'), '--config', 'vite.web.config.ts', '--port', '5217', '--strictPort'], { cwd: root, stdio: 'pipe', windowsHide: true })
  let ready = false
  for (let i = 0; i < 80; i++) { try { if ((await fetch(url)).ok) { ready = true; break } } catch {} await new Promise(r => setTimeout(r, 100)) }
  expect(ready).toBe(true)
  browser = await chromium.launch({ channel: 'chrome', headless: true })
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } }), errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(url)
  await page.evaluate(async root => {
    const { mount } = await import('/@fs/' + root.replaceAll('\\', '/') + '/tests/deleted-comparison-harness.tsx')
    const ok = data => ({ ok: true, status: 200, data }), list = items => ({ items, page: { next_cursor: null, previous_cursor: null, provisional: false } })
    const attr = value => ({ state: value ? 'confirmed' : 'missing', value, candidates: [] })
    let items = ['a', 'b', 'c'].map((job_id, i) => ({ job_id, module_id: 'm', equipment_id: 'EQ', pm: 'PM1', profile_version: 'v', target_date: `2026110${i + 1}`, created_at: `2026-11-0${i + 1}T00:00:00Z`, status: 'completed', stage: 'completed', progress: 100, mode: 'full', started_at: null, finished_at: null }))
    window.deletionCalls = { modules: 0, patches: 0 }
    const api = {
      getConnectionStatus: async () => ({ state: 'ready' }),
      listJobs: async ({ query }) => ok(list(query.limit === 10 ? [] : items)),
      deleteJob: async ({ path }) => { items = items.filter(x => x.job_id !== path.job_id); return { ok: true, status: 204, data: null } },
      listExecutions: async ({ path }) => ok(list([{ job_id: path.job_id, execution_id: 'p', execution_type: 'process', process_type: 'PROC', pairing_status: 'paired', end_status: 'SUCCESS', start_ts: '2026-11-01T01:00:00', attributes: { recipe: attr('R'), process_key: attr('process'), lot: attr(null), wafer: attr(null), slot: attr(null) }, duration: { value_ms: 1000, method: 'run_end', reason: null } }])),
      compareModules: async ({ body }) => { window.deletionCalls.modules++; return ok({ recipe: 'R', process_type: 'PROC', reference: body.reference, groups: body.groups.map(() => ({ selected_count: 1, used_count: 1 })), cells: [], top_items: [] }) },
      comparePatches: async () => { window.deletionCalls.patches++; return ok({ before_jobs: 1, after_jobs: 1, before_processes: 1, after_processes: 1, before_day_processes: 1, after_day_processes: 1, events: [], alarms: [], incidents: [], steps: [], warnings: [] }) },
    }
    window.unmountDeletionTest = mount(api)
  }, root)
  const nav = page.getByRole('navigation', { name: '테스트 메뉴' })
  await page.getByRole('button', { name: /공정 고르기 0\/6/ }).click()
  let picker = page.getByRole('dialog', { name: '비교할 공정 고르기' })
  for (const id of ['a', 'b']) {
    await selectOption(picker.getByRole('combobox', { name: /^완료 분석/ }), id)
    if (id === 'a') await selectOption(picker.getByRole('combobox', { name: '레시피 · 공정', exact: true }), 'R · PROC')
    await picker.getByRole('checkbox').check()
  }
  await picker.getByRole('button', { name: '확인', exact: true }).click()
  await expect(page.locator('.comparison-group')).toHaveCount(2)
  await expect.poll(() => page.evaluate(() => window.deletionCalls.modules)).toBe(1)
  await nav.getByRole('button', { name: 'patch', exact: true }).click()
  await selectOption(page.getByRole('combobox', { name: '패치 버전 A', exact: true }), 'a')
  await selectOption(page.getByRole('combobox', { name: '패치 버전 B', exact: true }), 'b')
  await selectOption(page.getByRole('combobox', { name: '레시피 · 공정', exact: true }), 'R · PROC')
  await page.getByRole('checkbox', { name: /^A / }).check(); await page.getByRole('checkbox', { name: /^B / }).check()
  await page.getByRole('button', { name: '패치 비교 실행', exact: true }).click()
  await expect(page.getByRole('button', { name: '비교 대상 수정' })).toBeVisible()
  await nav.getByRole('button', { name: 'home', exact: true }).click()
  for (const id of ['a', 'b', 'c']) { await page.getByRole('button', { name: `${id} 삭제`, exact: true }).click(); await expect(page.getByRole('button', { name: `${id} 삭제`, exact: true })).toHaveCount(0) }
  await expect(page.getByLabel('남은 분석 수')).toHaveText('0')
  await nav.getByRole('button', { name: 'modules', exact: true }).click()
  await expect(page.locator('.comparison-group')).toHaveCount(0)
  await page.getByRole('button', { name: /공정 고르기 0\/6/ }).click()
  picker = page.getByRole('dialog', { name: '비교할 공정 고르기' })
  await expect(picker).toContainText('완료한 분석 없음')
  await expect(picker.getByRole('combobox', { name: '레시피 · 공정', exact: true })).toBeDisabled()
  await expect(picker.getByRole('checkbox')).toHaveCount(0)
  await picker.getByRole('button', { name: '확인', exact: true }).click()
  await nav.getByRole('button', { name: 'patch', exact: true }).click()
  await expect(page.getByText('완료한 전체 분석 없음', { exact: true })).toBeVisible()
  await expect(page.getByRole('combobox', { name: '패치 버전 A', exact: true })).toHaveText('분석 선택')
  await expect(page.getByRole('combobox', { name: '패치 버전 B', exact: true })).toHaveText('A를 먼저 선택')
  await expect(page.getByRole('combobox', { name: '패치 버전 A', exact: true })).toBeDisabled()
  await expect(page.getByRole('combobox', { name: '레시피 · 공정', exact: true })).toBeDisabled()
  await expect(page.getByRole('checkbox')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '패치 비교 실행', exact: true })).toBeDisabled()
  expect(await page.evaluate(() => window.deletionCalls)).toEqual({ modules: 1, patches: 1 })
  expect(errors).toEqual([])
  await page.evaluate(() => window.unmountDeletionTest())
  writeFileSync(join(root, 'test-results/deleted-comparison-533.json'), JSON.stringify({ passed: ['select and compare synthetic processes in both screens', 'delete all via the history model while screens are unmounted', 'return without reload: no stale recipes or processes, no compare requests'], limits: ['synthetic API replies; backend deletion regression verified separately', 'headless browser; no desktop capture'] }, null, 2))
  console.log('PASS: deletion clears module/patch selections across menu remounts without reload')
})().catch(error => { console.error(error); process.exitCode = 1 }).finally(async () => { await browser?.close(); server?.kill() })

import test from 'node:test'
import assert from 'node:assert/strict'
import { SelectionModel } from '../src/renderer/src/log-selection/model.ts'
import { ModuleChecksModel } from '../src/renderer/src/parsing-profile/backend/targetChecks.ts'
import { BackendJobModel } from '../src/renderer/src/analysis-progress/backend/model.ts'

// -322: several modules, common dates, one profile checked per module, one job per module x date
const modules = [
  { id: 'm1', name: 'EQ1 · Module1', pathTemplate: 'C:\\logs\\{날짜}\\PM1', location: 'local', access: 'available' },
  { id: 'm2', name: 'EQ1 · Module2', pathTemplate: 'C:\\logs\\{날짜}\\PM2', location: 'local', access: 'available' },
  { id: 'm3', name: 'EQ1 · Module3', pathTemplate: 'C:\\logs\\{날짜}\\PM3', location: 'local', access: 'available' },
]
// m1 has 10-07·10-08, m2 only 10-08 (+10-09 with no files), m3 10-07..10-12
const folders = { m1: ['20261007', '20261008'], m2: ['20261008', '20261009'], m3: ['20261007', '20261008', '20261009', '20261010', '20261011', '20261012'] }
const files = (id, date) => id === 'm2' && date === '20261009' ? 0 : 5
function adapter(extra = {}) {
  const calls = []
  return { calls, source: 'backend', registerPath: async () => { throw Error('no') },
    loadRegistered: async () => ({ modules: structuredClone(modules), initialMonth: '2026-10', defaultModuleId: 'm1' }),
    getMonth: async (id, month) => { calls.push(['month', id, month]); return folders[id].filter(d => d.startsWith(month.replace('-', ''))).map(date => ({ date, hasLogs: true, analyzed: false })) },
    getSummary: async (id, date) => { calls.push(['summary', id, date]); return { date, file_count: files(id, date), first_ts: null, last_ts: null, recipes: [] } }, ...extra }
}
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise(r => setTimeout(r, 0)) }

test('-322: checked modules share dates; a date without a folder or files is skipped, never sent', async () => {
  const a = adapter(), m = new SelectionModel(a); await m.loadRegistered()
  assert.deepEqual(m.snapshot().moduleIds, ['m1'])
  await m.toggleModule('m2')
  assert.deepEqual(m.snapshot().days.map(d => d.date), ['20261007', '20261008', '20261009'])  // union of both modules
  for (const date of ['20261007', '20261008', '20261009']) await m.chooseDate(date)
  await settle()
  assert.deepEqual(m.snapshot().moduleCounts, { m1: { '20261007': 5, '20261008': 5, '20261009': null }, m2: { '20261007': null, '20261008': 5, '20261009': 0 } })
  assert.equal(a.calls.some(([kind, id, date]) => kind === 'summary' && id === 'm2' && date === '20261007'), false)  // no folder: never read
  assert.equal(m.blockedReason(), '')
  const s = m.selection()
  assert.equal(s.moduleId, 'm1'); assert.deepEqual(s.dates, ['20261007', '20261008']); assert.equal(s.date, '20261007'); assert.equal(s.resolvedPath, 'C:\\logs\\20261007\\PM1')  // sample: first module, first date
  assert.deepEqual(s.targets.map(t => [t.moduleId, t.dates, t.resolvedPath]), [['m2', ['20261008'], 'C:\\logs\\20261008\\PM2']])
  assert.deepEqual(s.skipped.map(x => [x.moduleId, x.date, x.reason]), [['m1', '20261009', 'no-folder'], ['m2', '20261007', 'no-folder'], ['m2', '20261009', 'no-files']])
  m.dispose()
})

test('-322: the profile sample moves to the next module when the first has no files, and more than 10 jobs are blocked', async () => {
  const m = new SelectionModel(adapter()); await m.loadRegistered()
  await m.toggleModule('m3'); await m.toggleModule('m1')  // m3 first now
  assert.equal(m.snapshot().moduleId, 'm3')
  for (const date of ['20261007', '20261008', '20261009', '20261010', '20261011', '20261012']) await m.chooseDate(date)
  await m.toggleModule('m2'); await m.toggleModule('m1'); await settle()
  // m3 x 6 + m2 x 1 (10-08) + m1 x 2 = 9 jobs
  assert.equal(m.jobs().length, 9); assert.equal(m.blockedReason(), '')
  const solo = new SelectionModel(adapter({ getMonth: async (id, month) => ['20261001', '20261002', '20261003', '20261004', '20261005', '20261006', '20261007', '20261008', '20261009', '20261010'].map(date => ({ date, hasLogs: month === '2026-10', analyzed: false })) }))
  await solo.loadRegistered(); await solo.toggleModule('m2')
  for (const date of ['20261001', '20261002', '20261003', '20261004', '20261005', '20261006']) await solo.chooseDate(date)
  await settle()
  assert.equal(solo.jobs().length, 12); assert.match(solo.blockedReason(), /분석 12건 · 한 번에 최대 10건/); assert.equal(solo.selection(), null)
  m.dispose(); solo.dispose()
})

test('-322: draft format 2 restores every checked module; an older draft restores one; a moved module drops with a notice', async () => {
  const base = { source: 'backend', modules: structuredClone(modules), moduleId: 'm1', month: '2026-10', date: '20261008', dates: ['20261008'], selectedPath: '', pathSource: 'settings-api' }
  const old = new SelectionModel(adapter(), structuredClone(base)); await old.loadRegistered()
  assert.deepEqual(old.snapshot().moduleIds, ['m1']); assert.equal(old.draft().format, 2)
  const both = new SelectionModel(adapter(), { ...structuredClone(base), format: 2, moduleIds: ['m1', 'm2'] }); await both.loadRegistered()
  assert.deepEqual(both.snapshot().moduleIds, ['m1', 'm2']); assert.deepEqual(both.snapshot().dates, ['20261008'])
  const moved = structuredClone(modules); moved[1].pathTemplate = 'D:\\other\\{날짜}\\PM2'
  const partly = new SelectionModel(adapter({ loadRegistered: async () => ({ modules: moved, initialMonth: '2026-10' }) }), { ...structuredClone(base), format: 2, moduleIds: ['m1', 'm2'] })
  await partly.loadRegistered()
  assert.deepEqual(partly.snapshot().moduleIds, ['m1']); assert.match(partly.snapshot().dateNotice, /일부/)
  old.dispose(); both.dispose(); partly.dispose()
})

const okTag = (data, etag = '"1"') => ({ ok: true, status: 200, etag, data })
const validation = (id, date, change = {}) => ({ report: { profile_version: 'p-1', can_proceed: true, log_types: [{ log_type: 'sequence', verdict: 'ok', total: 3, rate: 1 }, { log_type: 'submodule', verdict: 'ok', total: 3, rate: 1 }, { log_type: 'alarm', verdict: 'ok', total: 1, rate: 1, failed_files: {} }] }, selection: { module_id: id, target_date: date }, checked_at: 'now', warnings: [], roots: { [id]: { path_template: `C:\\logs\\{날짜}\\${id}`, source_type: 'REAL', masking_scope: '' } }, files: [], allow_alarm_unavailable: false, ...change })
const target = (id, dates) => ({ moduleId: id, name: id, resolvedPath: `C:\\logs\\${dates[0]}\\${id}`, dates, fileCount: 5 })

test('-322: each other module is validated with the same profile on its first date; alarm, warnings and exclusion are explicit', async () => {
  const sent = []
  const results = { m2: v => v, m3: (v, allow) => allow ? { ...v, allow_alarm_unavailable: true, report: { ...v.report, log_types: v.report.log_types.filter(x => x.log_type !== 'alarm') } } : { ...v, report: { ...v.report, log_types: v.report.log_types.filter(x => x.log_type !== 'alarm') } }, m4: v => ({ ...v, warnings: ['FEW_LINES'] }), m5: v => ({ ...v, report: { ...v.report, can_proceed: false } }) }
  const api = { getProfile: async () => okTag({ profile_version: 'p-1' }, `"${sent.length}"`),
    validateProfile: async ({ query, if_match, body }) => { sent.push([query.profile_version, if_match, body.selection.module_id, body.selection.target_date, body.allow_alarm_unavailable]); const id = body.selection.module_id; return okTag(results[id](validation(id, body.selection.target_date), body.allow_alarm_unavailable), '"x"') } }
  const m = new ModuleChecksModel(api, [target('m2', ['20261008', '20261009']), target('m3', ['20261007']), target('m4', ['20261007']), target('m5', ['20261007'])])
  await m.run('p-1')
  assert.deepEqual(sent.map(x => x.slice(2)), [['m2', '20261008', false], ['m3', '20261007', false], ['m4', '20261007', false], ['m5', '20261007', false]])
  assert.deepEqual(sent.map(x => x[1]), ['"0"', '"1"', '"2"', '"3"'])  // a fresh tag every time
  assert.deepEqual(m.snapshot().checks.map(x => x.result), ['ok', 'alarm', 'warnings', 'failed'])
  assert.match(m.reason('p-1'), /m3/)
  await m.allowAlarm('m3'); assert.deepEqual(sent.at(-1).slice(2), ['m3', '20261007', true]); assert.equal(m.snapshot().checks[1].result, 'ok')
  m.acceptWarnings('m4'); m.exclude('m5', true)
  assert.equal(m.reason('p-1'), '')
  assert.deepEqual(m.targets().map(t => [t.moduleId, t.allow_alarm_unavailable]), [['m2', false], ['m3', true], ['m4', false]])
  assert.deepEqual(m.excluded().map(t => t.moduleId), ['m5'])
  assert.equal(m.reason('p-2'), '다른 모듈 표본 검증 필요')  // another profile checks again
  const wrong = new ModuleChecksModel({ ...api, validateProfile: async ({ body }) => okTag(validation('m9', body.selection.target_date)) }, [target('m2', ['20261008'])])
  await wrong.run('p-1'); assert.equal(wrong.snapshot().checks[0].result, 'failed'); assert.match(wrong.snapshot().checks[0].error, /다름/)
})

test('-322: one job per module x date, each with its own validation, alarm choice and baselines; a moved module stops the batch first', async () => {
  const root = id => ({ path_template: `C:\\logs\\{날짜}\\${id}`, source_type: 'REAL', masking_scope: '' })
  const settings = { modules: ['m1', 'm2'].map(id => ({ module_id: id, equipment_id: 'EQ1', pm: id, root: root(id) })) }
  const job = body => ({ job_id: `${body.module_id}-${body.target_date}`, module_id: body.module_id, equipment_id: 'EQ1', pm: body.module_id, target_date: body.target_date, profile_version: body.profile_version, mode: 'full', status: 'queued', stage: 'queued', progress: 0, created_at: 'now', started_at: null, finished_at: null, files_done: null, files_total: null, lines_read: null, has_issues: false })
  const sent = []
  const api = { getSettings: async () => okTag(structuredClone(settings)), getConnectionStatus: async () => ({ state: 'ready' }), createJob: async ({ body }) => { sent.push(body); return okTag(job(body)) }, getJob: async () => { throw Error('no') }, cancelJob: async () => { throw Error('no') }, listJobFiles: async () => { throw Error('no') } }
  const choice = { source: 'backend', profile_version: 'p-1', allow_alarm_unavailable: false, validation: { roots: { m1: root('m1') } }, baselines: [{ recipe: 'R', process_type: 'PROC', baseline_id: 'b1' }],
    logs: { dataSource: 'backend', moduleId: 'm1', moduleName: 'Module1', date: '20261008', dates: ['20261008', '20261007'], resolvedPath: 'C:\\logs\\20261008\\m1', summary: { date: '20261008', file_count: 5 } },
    targets: [{ moduleId: 'm2', name: 'Module2', dates: ['20261008'], resolvedPath: 'C:\\logs\\20261008\\m2', fileCount: 5, allow_alarm_unavailable: true, validation: { roots: { m2: root('m2') } }, baselines: [] }] }
  const model = new BackendJobModel(api, choice, '', false); await model.submit(true)
  assert.deepEqual(sent.map(b => [b.module_id, b.target_date, b.profile_version, b.allow_alarm_unavailable, b.baselines.length]), [['m1', '20261007', 'p-1', false, 1], ['m1', '20261008', 'p-1', false, 1], ['m2', '20261008', 'p-1', true, 0]])
  assert.deepEqual(model.snapshot().batchResults.map(r => [r.moduleName, r.date, r.outcome]), [['Module1', '20261007', 'accepted'], ['Module1', '20261008', 'accepted'], ['Module2', '20261008', 'accepted']])
  sent.length = 0
  const moved = structuredClone(settings); moved.modules[1].root.path_template = 'D:\\moved\\{날짜}\\m2'
  const stopped = new BackendJobModel({ ...api, getSettings: async () => okTag(moved) }, choice, '', false); await stopped.submit(true)
  assert.equal(sent.length, 0); assert.ok(stopped.snapshot().batchResults.every(r => r.outcome === 'not_sent')); assert.match(stopped.snapshot().batchResults[0].message, /Module2 모듈 경로 변경됨/)
  const many = { ...choice, targets: [{ ...choice.targets[0], dates: Array.from({ length: 9 }, (_, i) => `202610${String(i + 10)}`) }] }
  const capped = new BackendJobModel(api, many, '', false); await capped.submit(true)
  assert.equal(sent.length, 0); assert.match(capped.snapshot().error, /분석 11건/)
  model.dispose(); stopped.dispose(); capped.dispose()
})

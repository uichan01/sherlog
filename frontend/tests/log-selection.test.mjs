import { test } from 'node:test'
import assert from 'node:assert/strict'
import { SelectionModel } from '../src/renderer/src/log-selection/model.ts'
import { calendarCoordinate, calendarFocusDate, formatDateLong, monthCells, moveMonth } from '../src/renderer/src/log-selection/calendar.ts'
import { createMockAdapter } from '../src/renderer/src/log-selection/mockAdapter.ts'
import { MOCK_MODULES } from '../src/renderer/src/log-selection/fixtures.ts'

const day = date => ({ date, hasLogs: true, analyzed: date === '20261014' })
test('calendar keyboard skips unavailable dates, keeps week/weekday meaning and never wraps month', () => {
  const dates = ['20261006','20261007','20261013','20261014','20261016','20261020']
  assert.equal(calendarFocusDate(dates, '20261007', 'ArrowRight'), '20261013')
  assert.equal(calendarFocusDate(dates, '20261007', 'ArrowDown'), '20261014')
  assert.equal(calendarFocusDate(dates, '20261020', 'ArrowUp'), '20261013')
  assert.equal(calendarFocusDate(dates, '20261014', 'Home'), '20261013')
  assert.equal(calendarFocusDate(dates, '20261014', 'End'), '20261016')
  assert.equal(calendarFocusDate(dates, '20261006', 'ArrowLeft'), '20261006')
  assert.equal(calendarFocusDate(dates, '20261020', 'ArrowRight'), '20261020')
  assert.equal(calendarFocusDate(dates, '20261016', 'ArrowDown'), '20261016')
  assert.equal(calendarFocusDate([], '20261016', 'ArrowRight'), '20261016')
})
const summary = date => ({ date, file_count: 15, first_ts: '2026-10-14 23:55:00.000', last_ts: '2026-10-15 00:05:00.000', recipes: ['TEST'] })
function adapter(extra = {}) {
  return { source: 'mock', registerPath: async () => ({ modules: MOCK_MODULES, initialMonth: '2026-10' }), getMonth: async () => [day('20261014'), day('20261015')], getSummary: async (_module, date) => summary(date), ...extra }
}
async function registered(extra) {
  const model = new SelectionModel(adapter(extra))
  await model.registerPath('D:\\EQLog\\20261014\\PM1', 'electron')
  return model
}
function deferred() { let resolve; let reject; const promise = new Promise((a, b) => { resolve = a; reject = b }); return { promise, resolve, reject } }

test('calendar: real weekday, month length, leap year and year rollover', () => {
  assert.deepEqual(monthCells('2026-10').slice(0, 5), [null, null, null, null, '20261001'])
  assert.equal(monthCells('2026-10').filter(Boolean).length, 31)
  assert.equal(monthCells('2024-02').filter(Boolean).length, 29)
  assert.equal(monthCells('2026-02').filter(Boolean).length, 28)
  assert.equal(moveMonth('2026-12', 1), '2027-01')
  assert.equal(moveMonth('2026-01', -1), '2025-12')
  assert.equal(formatDateLong('20261021'), '2026년 10월 21일 수요일')
  assert.equal(calendarCoordinate('20261021'), '4주차 · 수요일 열')
})
test('unregistered, no-log date and denied module cannot advance', async () => {
  const model = new SelectionModel(adapter())
  assert.equal(model.selection(), null)
  await model.registerPath('example', 'browser-mock')
  await model.chooseDate('20261001')
  assert.equal(model.selection(), null)
  await model.chooseModule('module3')
  assert.equal(model.snapshot().moduleId, 'module1')
})
test('handoff preserves cross-midnight timestamps, source and immutable snapshot', async () => {
  const model = await registered()
  await model.chooseDate('20261014')
  const selected = model.selection()
  assert.equal(selected.date, '20261014')
  assert.equal(selected.selectionRule, 'process-start-date')
  assert.equal(selected.summary.last_ts, '2026-10-15 00:05:00.000')
  assert.equal(selected.resolvedPath, 'D:\\EQLog\\20261014\\PM1')
  assert.equal(selected.pathSource, 'electron')
  assert.equal(selected.dataSource, 'mock')
  selected.summary.recipes.push('changed')
  assert.deepEqual(model.selection().summary.recipes, ['TEST'])
  await model.chooseModule('module2')
  assert.equal(model.snapshot().summary.date, '20261014')
  assert.equal(model.snapshot().date, '20261014')
  assert.equal(model.selection().pathSource, 'fixture')
})
test('late date response cannot overwrite current date, even if adapter ignores abort', async () => {
  const old = deferred(); const latest = deferred()
  const model = await registered({ getSummary: async (_module, date) => date === '20261014' ? old.promise : latest.promise })
  const first = model.chooseDate('20261014')
  const second = model.chooseDate('20261015')
  assert.equal(model.snapshot().summary, null)
  latest.resolve(summary('20261015')); await second
  old.resolve(summary('20261014')); await first
  assert.equal(model.selection().date, '20261015')
})
test('late summary failure after module change cannot overwrite new module state', async () => {
  const old = deferred()
  const model = await registered({ getSummary: (module, date) => module === 'module1' ? old.promise : Promise.resolve(summary(date)) })
  const first = model.chooseDate('20261014')
  await model.chooseModule('module2')
  old.reject(new Error('late failure')); await first
  assert.equal(model.snapshot().summaryError, '')
  assert.equal(model.snapshot().summary.date, '20261014')
  assert.equal(model.selection().moduleId, 'module2')
})
test('module change retains available date, clears old files and fetches the new summary before advancing', async () => {
  const pending = deferred()
  const model = await registered({ getSummary: (module, date) => module === 'module2' ? pending.promise : Promise.resolve(summary(date)) })
  await model.chooseDate('20261014')
  const change = model.chooseModule('module2')
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(model.snapshot().date, '20261014')
  assert.equal(model.snapshot().summary, null)
  assert.equal(model.selection(), null)
  pending.resolve({ ...summary('20261014'), file_count: 7 })
  await change
  assert.equal(model.selection().summary.file_count, 7)
  assert.equal(model.selection().moduleId, 'module2')
})
test('module without selected date clears selection and explains why', async () => {
  const model = await registered({ getMonth: async module => module === 'module2' ? [day('20261015')] : [day('20261014')] })
  await model.chooseDate('20261014')
  await model.chooseModule('module2')
  assert.equal(model.snapshot().date, '')
  assert.equal(model.snapshot().summary, null)
  assert.match(model.snapshot().dateNotice, /로그 폴더가 없어요/)
  assert.equal(model.selection(), null)
  await model.chooseDate('20261015')
  assert.equal(model.snapshot().dateNotice, '')
  assert.equal(model.selection().date, '20261015')
})
test('late module calendar cannot clear the date or fetch files for an obsolete module', async () => {
  const stale = deferred(), calls = []
  const model = await registered({ getMonth: async module => module === 'module2' ? stale.promise : [day('20261014')], getSummary: async (module, date) => { calls.push(module); return summary(date) } })
  await model.chooseDate('20261014')
  const previous = model.chooseModule('module2')
  await model.chooseModule('module1')
  stale.resolve([]); await previous
  assert.equal(model.selection().moduleId, 'module1')
  assert.equal(model.selection().date, '20261014')
  assert.equal(model.snapshot().dateNotice, '')
  assert.deepEqual(calls, ['module1', 'module1'])
})
test('late calendar and empty month leave only newest month selectable', async () => {
  const old = deferred(); let calls = 0
  const model = await registered({ getMonth: async () => ++calls === 2 ? old.promise : calls === 3 ? [] : [day('20261014')] })
  const previous = model.changeMonth(-1)
  await model.changeMonth(2)
  old.resolve([day('20260930')]); await previous
  assert.equal(model.snapshot().month, '2026-11')
  assert.deepEqual(model.snapshot().days, [])
  assert.equal(model.selection(), null)
})
test('query failure blocks next, retry succeeds, zero files stay blocked', async () => {
  let fail = true
  const model = await registered({ getSummary: async (_module, date) => { if (fail) throw new Error('network'); return summary(date) } })
  await model.chooseDate('20261014')
  assert.match(model.snapshot().summaryError, /다시 조회/)
  assert.equal(model.selection(), null)
  fail = false; await model.loadSummary()
  assert.equal(model.selection().summary.file_count, 15)
  const empty = await registered({ getSummary: async (_module, date) => ({ ...summary(date), file_count: 0 }) })
  await empty.chooseDate('20261014')
  assert.equal(empty.selection(), null)
})
test('calendar retry and mismatched summary date cannot unlock next', async () => {
  let fail = true
  const model = await registered({ getMonth: async () => { if (fail) throw new Error('failure'); return [day('20261014')] }, getSummary: async () => summary('20261015') })
  assert.match(model.snapshot().calendarError, /불러오지/)
  fail = false; await model.loadMonth(); await model.chooseDate('20261014')
  assert.equal(model.selection(), null)
  assert.match(model.snapshot().summaryError, /다시 조회/)
})
test('registration ignores disposed responses and reports invalid mock path', async () => {
  const pending = deferred()
  const model = new SelectionModel(adapter({ registerPath: () => pending.promise }))
  const registration = model.registerPath('x', 'electron')
  model.dispose(); pending.resolve({ modules: MOCK_MODULES, initialMonth: '2026-10' }); await registration
  assert.deepEqual(model.snapshot().modules, [])
  const mock = new SelectionModel(createMockAdapter())
  await mock.registerPath('D:\\EQLog\\20260230', 'electron')
  assert.match(mock.snapshot().registrationError, /YYYYMMDD/)
  assert.deepEqual(mock.snapshot().modules, [])
})

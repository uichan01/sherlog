import { test } from 'node:test'
import assert from 'node:assert/strict'
import { SelectionModel } from '../src/renderer/src/log-selection/model.ts'
import { calendarFocusDate, formatDateLong, monthCells, moveMonth } from '../src/renderer/src/log-selection/calendar.ts'
import { createMockAdapter } from '../src/renderer/src/log-selection/mockAdapter.ts'
import { MOCK_MODULES } from '../src/renderer/src/log-selection/fixtures.ts'

const day = date => ({ date, hasLogs: true, analyzed: date === '20261014' })

test('-340: backend picks one date; a new date replaces it, paging keeps it, and an old multi-module draft restores its first module and shown date',async()=>{
 const api=()=>adapter({source:'backend',loadRegistered:async()=>({modules:structuredClone(MOCK_MODULES),initialMonth:'2026-10'}),getMonth:async(_id,month)=>Array.from({length:14},(_,i)=>day(month.replace('-','')+String(i+1).padStart(2,'0')))})
 const m=new SelectionModel(api());await m.loadRegistered()
 await m.chooseDate('20261003');await m.chooseDate('20261005')
 assert.equal(m.snapshot().date,'20261005');assert.equal(m.selection().date,'20261005');assert.equal('dates' in m.selection(),false);assert.equal(m.selection().moduleName,'Module1')
 await m.changeMonth(1);assert.equal(m.snapshot().date,'20261005');assert.equal('dates' in m.draft(),false)
 const legacy={...m.draft(),moduleId:'module2',date:'20261007',month:'2026-10',dates:['20261004','20261007'],format:2,moduleIds:['module2','module1']}
 const restored=new SelectionModel(api(),legacy);await restored.loadRegistered()
 assert.equal(restored.selection().moduleId,'module2');assert.equal(restored.selection().date,'20261007');assert.equal('dates' in restored.draft(),false)
 m.dispose();restored.dispose()
})

test('backend month change drops a date its module no longer has and ignores stale month replies',async()=>{
 const pending=deferred();let first=true
 const m=new SelectionModel(adapter({source:'backend',loadRegistered:async()=>({modules:structuredClone(MOCK_MODULES),initialMonth:'2026-10'}),getMonth:async(_id,month)=>month==='2026-10'?(first?[day('20261014')]:[]):pending.promise}))
 await m.loadRegistered();await m.chooseDate('20261014');const old=m.changeMonth(1);first=false;await m.changeMonth(-1)
 assert.equal(m.snapshot().date,'');pending.resolve([day('20261101')]);await old
 assert.equal(m.snapshot().month,'2026-10');assert.equal(m.snapshot().date,'');assert.equal(m.selection(),null);m.dispose()
})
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
  assert.match(model.snapshot().dateNotice, /해당 날짜 로그 없음/)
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
  assert.match(model.snapshot().calendarError, /조회 실패/)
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

test('a session draft restores a non-default module and date but refreshes calendar and file results', async () => {
  const original = await registered()
  await original.chooseModule('module2'); await original.chooseDate('20261015')
  const draft = original.draft()
  assert.equal('summary' in draft, false)
  let summaryCalls = 0
  const restored = new SelectionModel(adapter({ getSummary: async (_module, date) => { summaryCalls++; return { ...summary(date), file_count: 23 } } }), draft)
  await restored.loadRegistered()
  assert.equal(restored.snapshot().moduleId, 'module2'); assert.equal(restored.snapshot().date, '20261015')
  assert.equal(restored.selection().summary.file_count, 23); assert.equal(summaryCalls, 1)
  draft.modules[0].pathTemplate = 'mutated'; assert.notEqual(restored.draft().modules[0].pathTemplate, 'mutated')
})

async function backendDraft() {
  const model = await registered()
  await model.chooseModule('module2'); await model.chooseDate('20261015')
  return { ...model.draft(), source: 'backend' }
}
function restoringBackend(extra = {}) {
  return adapter({ source: 'backend', loadRegistered: async () => ({ modules: structuredClone(MOCK_MODULES), defaultModuleId: 'module1', initialMonth: '2026-11' }), ...extra })
}

test('backend restoration rechecks access, retains the chosen month over the default and blocks until files arrive', async () => {
  const pending = deferred(), draft = await backendDraft(), calls = []
  const model = new SelectionModel(restoringBackend({ getMonth: async (id, month) => { calls.push([id, month]); return [day(draft.date)] }, getSummary: () => pending.promise }), draft)
  const loading = model.loadRegistered(); await new Promise(resolve => setImmediate(resolve))
  assert.equal(model.selection(), null); assert.equal(model.snapshot().summaryLoading, true)
  pending.resolve({ ...summary(draft.date), file_count: 9 }); await loading
  assert.deepEqual(calls, [['module2','2026-10']]); assert.equal(model.snapshot().date, draft.date)
  assert.equal(model.selection().summary.file_count, 9); assert.equal(model.selection().dataSource, 'backend')
})

test('removed, denied or changed saved module paths do not restore old dates or summaries', async () => {
  const draft = await backendDraft()
  for (const change of ['removed','denied','path']) {
    let summaries = 0
    const modules = structuredClone(MOCK_MODULES).filter(row => change !== 'removed' || row.id !== 'module2')
    const selected = modules.find(row => row.id === 'module2')
    if (change === 'denied') selected.access = 'denied'
    if (change === 'path') selected.pathTemplate = 'D:\\new\\{날짜}'
    const model = new SelectionModel(restoringBackend({ loadRegistered: async () => ({ modules, initialMonth: '2026-11' }), getSummary: async () => { summaries++; return summary(draft.date) } }), draft)
    await model.loadRegistered()
    assert.equal(model.snapshot().date, ''); assert.equal(model.selection(), null); assert.equal(summaries, 0)
    assert.match(model.snapshot().dateNotice, /모듈/)
  }
})

test('failed restore can retry the saved input without admitting stale files; missing dates stay unselected', async () => {
  const draft = await backendDraft(); let fail = true
  const model = new SelectionModel(restoringBackend({ loadRegistered: async () => { if (fail) throw Error('offline'); return { modules: structuredClone(MOCK_MODULES), initialMonth: '2026-11' } } }), draft)
  await model.loadRegistered(); assert.equal(model.selection(), null); assert.match(model.snapshot().registrationError, /offline/)
  assert.equal(model.draft().moduleId, 'module2')
  fail = false; await model.loadRegistered(); assert.equal(model.selection().date, draft.date)
  const missing = new SelectionModel(restoringBackend({ getMonth: async () => [] }), draft)
  await missing.loadRegistered(); assert.equal(missing.snapshot().date, ''); assert.equal(missing.selection(), null)
})

test('restoration rejects old async responses after disposal and safely initializes again', async () => {
  const draft = await backendDraft(), pending = deferred(); let calls = 0
  const model = new SelectionModel(restoringBackend({ loadRegistered: async () => ++calls === 1 ? pending.promise : { modules: structuredClone(MOCK_MODULES), initialMonth: '2026-11' } }), draft)
  const old = model.loadRegistered(); model.dispose(); await model.loadRegistered()
  pending.resolve({ modules: [], initialMonth: '2000-01' }); await old
  assert.equal(model.snapshot().month, '2026-10'); assert.equal(model.selection().moduleId, 'module2')
  const fresh = new SelectionModel(adapter())
  await fresh.loadRegistered(); assert.equal(fresh.snapshot().date, ''); assert.equal(fresh.snapshot().modules.length, 0)
})

const backendWith = extra => adapter({ source: 'backend', loadRegistered: async () => ({ modules: structuredClone(MOCK_MODULES), initialMonth: '2026-11' }), ...extra })
test('-316: a fresh start opens the latest month with logs (12 months back at most); a module change seeks again, user paging does not', async () => {
  const asked = []
  const m = new SelectionModel(backendWith({ getMonth: async (id, month) => { asked.push(`${id} ${month}`); return id === 'module1' && month === '2026-10' ? [day('20261010')] : id === 'module2' && month === '2026-08' ? [day('20260805')] : [] } }))
  await m.loadRegistered(); assert.equal(m.snapshot().month, '2026-10'); assert.deepEqual(asked, ['module1 2026-11', 'module1 2026-10'])
  await m.chooseModule('module2'); assert.equal(m.snapshot().month, '2026-08'); assert.deepEqual(m.snapshot().days.map(row => row.date), ['20260805'])
  await m.changeMonth(1); assert.equal(m.snapshot().month, '2026-09'); assert.deepEqual(m.snapshot().days, [])
  let calls = 0
  const none = new SelectionModel(backendWith({ getMonth: async () => { calls++; return [] } }))
  await none.loadRegistered(); assert.equal(none.snapshot().month, '2026-11'); assert.equal(calls, 13)
  m.dispose(); none.dispose()
})
test('-316·-340: the chosen date shows its file count; an empty date or a failed count blocks next', async () => {
  const counts = { '20261005': 4, '20261006': 0 }; let fail = false
  const m = new SelectionModel(backendWith({ getMonth: async () => Object.keys(counts).map(day), getSummary: async (_id, date) => { if (fail) throw Error('offline'); return { ...summary(date), file_count: counts[date] } } }))
  await m.loadRegistered(); await m.chooseDate('20261005')
  assert.equal(m.snapshot().summary.file_count, 4); assert.equal(m.selection().date, '20261005')
  await m.chooseDate('20261006'); assert.equal(m.blockedReason(), '2026/10/06: 분석할 로그 파일 없음'); assert.equal(m.selection(), null)
  await m.chooseDate('20261005'); fail = true; await m.loadSummary()
  assert.equal(m.snapshot().summaryError, 'offline'); assert.equal(m.selection(), null)
  fail = false; await m.loadSummary(); assert.equal(m.selection().date, '20261005'); m.dispose()
})


test('equipment change clears module/date/results and rejects late reads before another module is selected',async()=>{
 let resolveSummary;const m=new SelectionModel(adapter({source:'backend',loadRegistered:async()=>({modules:structuredClone(MOCK_MODULES),initialMonth:'2026-10'}),getMonth:async()=>[day('20261014')],getSummary:()=>new Promise(resolve=>resolveSummary=resolve)}))
 await m.loadRegistered();const pending=m.chooseDate('20261014');assert.equal(m.snapshot().summaryLoading,true)
 m.clearModule();assert.equal(m.snapshot().moduleId,'');assert.equal(m.snapshot().date,'');assert.deepEqual(m.snapshot().days,[]);assert.equal(m.snapshot().summary,null);assert.match(m.blockedReason(),/모듈 선택/)
 resolveSummary({date:'20261014',file_count:99,first_ts:null,last_ts:null,recipes:[]});await pending;assert.equal(m.snapshot().summary,null);assert.equal(m.selection(),null)
 await m.chooseModule('module2');assert.equal(m.snapshot().moduleId,'module2');assert.equal(m.snapshot().date,'')
})

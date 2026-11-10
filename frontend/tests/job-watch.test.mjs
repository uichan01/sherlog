import test from 'node:test'
import assert from 'node:assert/strict'
import { JobWatchModel, completionText, proposalNotice, runId } from '../src/renderer/src/components/jobWatch.ts'

const job = (id, status, extra = {}) => ({ job_id: id, status, stage: status === 'queued' ? 'queued' : 'parsing', progress: 30, mode: 'full', equipment_id: 'ETCH-01', pm: 'Module1', target_date: '20261006', created_at: `2026-11-10T00:00:0${id.slice(-1)}Z`, ...extra })
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(resolve => setTimeout(resolve, 0)) }
function setup(initial) {
  let jobs = initial, final = {}, failList = false
  const store = new Map()
  const storage = { getItem: key => store.get(key) ?? null, setItem: (key, value) => store.set(key, value) }
  const api = {
    listJobs: async ({ query }) => failList ? { ok: false, status: 503, error: { code: 'BACKEND_NOT_READY' } } : { ok: true, status: 200, data: { items: jobs.filter(item => item.status === query.status && item.mode === query.mode), page: {} } },
    getJob: async ({ path }) => ({ ok: true, status: 200, data: { ...jobs.find(item => item.job_id === path.job_id), ...final[path.job_id], job_id: path.job_id } }),
  }
  const model = new JobWatchModel(api, storage, { active: 60_000, idle: 60_000, toast: 60_000 })
  return { model, storage, set: next => { jobs = next }, finish: (id, status) => { final[id] = { status, progress: 100 } }, fail: value => { failList = value } }
}

test('watches running and queued jobs in queue order', async () => {
  const t = setup([job('j2', 'queued'), job('j1', 'parsing')])
  t.model.start(); await flush()
  assert.deepEqual(t.model.snapshot().active.map(item => item.job_id), ['j1', 'j2'])
  t.model.dispose()
})

test('the same watcher resumes after effect cleanup and keeps publishing progress', async () => {
  const t = setup([job('j1', 'parsing')])
  t.model.start()
  t.model.dispose()
  const changes = []
  const unsubscribe = t.model.subscribe(() => changes.push(t.model.snapshot().active))
  t.model.start(); await flush()
  assert.deepEqual(t.model.snapshot().active.map(item => item.job_id), ['j1'])
  t.set([job('j1', 'parsing', { progress: 42 })]); t.model.nudge(); await flush()
  assert.equal(t.model.snapshot().active[0].progress, 42)
  assert.ok(changes.some(items => items.some(item => item.progress === 42)))
  unsubscribe(); t.model.dispose()
})

test('a response from the previous effect cannot publish jobs or a completion toast after restart', async () => {
  const t = setup([job('j2', 'parsing')]), pending = [], changes = []
  const current = t.model.api.listJobs
  let calls = 0
  t.model.api.listJobs = async input => ++calls <= 6
    ? new Promise(resolve => pending.push(() => resolve({ ok: true, data: { items: input.query.mode === 'full' && input.query.status === 'parsing' ? [job('j1', 'parsing')] : [] } })))
    : current(input)
  t.model.start()
  assert.equal(pending.length, 6)
  t.model.dispose()
  t.model.subscribe(() => changes.push(t.model.snapshot()))
  t.model.start()
  pending.forEach(resolve => resolve()); await flush()
  assert.deepEqual(t.model.snapshot().active.map(item => item.job_id), ['j2'])
  assert.ok(changes.length > 0)
  assert.ok(changes.every(state => !state.active.some(item => item.job_id === 'j1') && state.toast === null))
  t.model.dispose()
})

test('a terminal response from the previous effect cannot announce a completion after restart', async () => {
  const t = setup([job('j1', 'parsing')])
  t.model.start(); await flush()
  let resolveTerminal
  t.model.api.getJob = async () => new Promise(resolve => { resolveTerminal = resolve })
  t.set([]); t.model.nudge(); await flush()
  assert.equal(typeof resolveTerminal, 'function')
  t.model.dispose()
  t.set([job('j1', 'parsing', { progress: 45 })])
  const changes = []
  t.model.subscribe(() => changes.push(t.model.snapshot()))
  t.model.start()
  resolveTerminal({ ok: true, data: job('j1', 'completed', { progress: 100 }) }); await flush()
  assert.equal(t.model.snapshot().active[0].progress, 45)
  assert.ok(changes.every(state => state.toast === null && state.finished.length === 0))
  t.model.dispose()
})

test('a completed job leaves the queue with a toast; a failed one only shows in the finished list', async () => {
  const t = setup([job('j1', 'parsing'), job('j2', 'queued')])
  t.model.start(); await flush()
  t.set([job('j2', 'parsing')]); t.finish('j1', 'completed'); t.model.nudge(); await flush()
  let s = t.model.snapshot()
  assert.equal(s.toast.text, completionText(job('j1', 'completed')))
  assert.match(s.toast.text, /10\/06 분석이 끝났어요$/)
  assert.deepEqual(s.finished.map(item => [item.job.job_id, item.status]), [['j1', 'completed']])
  t.model.dismissToast()
  t.set([]); t.finish('j2', 'failed'); t.model.nudge(); await flush()
  s = t.model.snapshot()
  assert.equal(s.toast, null)
  assert.deepEqual(s.finished.map(item => item.status), ['failed', 'completed'])
  t.model.clearFinished(); assert.deepEqual(t.model.snapshot().finished, [])
  t.model.dispose()
})

test('a failed queue read keeps the last known jobs instead of announcing them as finished', async () => {
  const t = setup([job('j1', 'parsing')])
  t.model.start(); await flush()
  t.fail(true); t.model.nudge(); await flush()
  assert.deepEqual(t.model.snapshot().active.map(item => item.job_id), ['j1'])
  assert.equal(t.model.snapshot().toast, null)
  t.model.dispose()
})

test('a job whose final state cannot be read stays in the queue and is announced once it can', async () => {
  const t = setup([job('j1', 'parsing')])
  let readFails = true
  const getJob = t.model.api.getJob
  t.model.api.getJob = async input => readFails ? { ok: false, status: 503, error: { code: 'BACKEND_NOT_READY' } } : getJob(input)
  t.model.start(); await flush()
  t.set([]); t.finish('j1', 'completed'); t.model.nudge(); await flush()
  assert.deepEqual(t.model.snapshot().active.map(item => item.job_id), ['j1'])
  assert.equal(t.model.snapshot().toast, null)
  readFails = false; t.model.nudge(); await flush()
  assert.deepEqual(t.model.snapshot().active, [])
  assert.match(t.model.snapshot().toast.text, /분석이 끝났어요$/)
  t.model.dispose()
})

test('the panel starts collapsed, remembers being opened, and a new job does not reopen it', async () => {
  const t = setup([job('j1', 'parsing')])
  assert.equal(t.model.snapshot().collapsed, true)
  t.model.start(); await flush()
  t.model.setCollapsed(false)
  assert.equal(t.storage.getItem('sherlog.jobPanelCollapsed'), '0')
  t.model.setCollapsed(true)
  t.set([job('j1', 'parsing'), job('j3', 'queued')]); t.model.nudge(); await flush()
  assert.equal(t.model.snapshot().collapsed, true)
  t.model.dispose()
  const reopened = new JobWatchModel({ listJobs: async () => ({ ok: true, data: { items: [] } }), getJob: async () => ({ ok: false }) }, { getItem: () => '0', setItem: () => {} })
  assert.equal(reopened.snapshot().collapsed, false)
  reopened.dispose()
})

test('-528: a background AI profile generation toasts once when it ends, unless its dialog shows it or it was cancelled', () => {
  const run = { name: 'etch-01-ai', working: false, startedAt: 5, created: 'etch-01-ai-v1', failed: '', progressStage: '완료' }
  assert.deepEqual(proposalNotice(true, run, false), { text: 'etch-01-ai 프로파일이 준비됐어요', action: '검토' })
  assert.equal(proposalNotice(false, run, false), null)                                   // already finished before: no repeat
  assert.equal(proposalNotice(true, run, true), null)                                     // its dialog is open and goes on to review
  assert.equal(proposalNotice(true, { ...run, working: true }, false), null)
  assert.equal(proposalNotice(true, { ...run, created: '', progressStage: '취소' }, false), null)
  assert.deepEqual(proposalNotice(true, { ...run, created: '', failed: '파일 확인 단계 · AI 제안 시간 초과', progressStage: '실패' }, false), { text: 'AI 프로파일을 만들지 못했어요', action: '확인', failed: true })
  assert.deepEqual(proposalNotice(true, { ...run, failed: '시험 파싱 실패' }, false), { text: 'etch-01-ai 프로파일을 확인해 주세요', action: '확인', failed: true })
  assert.notEqual(runId('k', { startedAt: 1 }), runId('k', { startedAt: 2 }))
})

test('-528: a generation toast carries its run; clearing finished work also hides finished runs', () => {
  const t = setup([])
  t.model.notifyProposal('key', { text: 'etch-01-ai 프로파일이 준비됐어요', action: '검토' })
  assert.deepEqual([t.model.snapshot().toast.run, t.model.snapshot().toast.action, t.model.snapshot().toast.job], ['key', '검토', undefined])
  t.model.clearFinished(['key:5']); assert.deepEqual(t.model.snapshot().clearedRuns, ['key:5'])
  t.model.dispose()
})

test('-541: notify shows a plain toast with no action and hides it after the toast delay', async () => {
  const model = new JobWatchModel({ listJobs: async () => ({ ok: false }), getJob: async () => ({ ok: false }) }, undefined, { active: 60_000, idle: 60_000, toast: 5 })
  model.notify('정상 기준 v2을 저장했어요')
  assert.deepEqual([model.snapshot().toast.text, model.snapshot().toast.action], ['정상 기준 v2을 저장했어요', undefined])
  await new Promise(resolve => setTimeout(resolve, 20))
  assert.equal(model.snapshot().toast, null)
  model.dispose()
})

test('-536: a job the app submitted is watched before any poll lists it, so a fast finish still stays as a finished row', async () => {
  const t = setup([])
  t.model.start(); await flush()
  t.model.observe(job('j1', 'queued'))
  t.model.observe(job('j1', 'parsing'))                                                   // already watched: no duplicate
  t.model.observe(job('j2', 'completed'))                                                 // a finished job alone is not watched
  assert.deepEqual(t.model.snapshot().active.map(item => item.job_id), ['j1'])
  t.finish('j1', 'completed'); t.model.nudge(); await flush()                             // never listed as active
  assert.deepEqual(t.model.snapshot().finished.map(item => [item.job.job_id, item.status]), [['j1', 'completed']])
  assert.match(t.model.snapshot().toast.text, /분석이 끝났어요$/)
  t.model.dispose()
})

test('-536: a cancelled job leaves at once; a finished job or run is dismissed one at a time', async () => {
  const t = setup([job('j1', 'parsing'), job('j2', 'parsing'), job('j3', 'queued')])
  t.model.start(); await flush()
  t.set([]); t.finish('j1', 'completed'); t.finish('j2', 'failed'); t.finish('j3', 'cancelled'); t.model.nudge(); await flush()
  assert.deepEqual(t.model.snapshot().active, [])
  assert.deepEqual(t.model.snapshot().finished.map(item => item.job.job_id).sort(), ['j1', 'j2'])
  t.model.dismissJob('j2'); t.model.dismissJob('nope')
  assert.deepEqual(t.model.snapshot().finished.map(item => item.job.job_id), ['j1'])
  t.model.dismissRun('key:5'); t.model.dismissRun('key:5')
  assert.deepEqual(t.model.snapshot().clearedRuns, ['key:5'])
  t.model.dispose()
})

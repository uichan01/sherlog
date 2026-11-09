import test from 'node:test'
import assert from 'node:assert/strict'
import { JobWatchModel, completionText } from '../src/renderer/src/components/jobWatch.ts'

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

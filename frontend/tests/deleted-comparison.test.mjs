import test from 'node:test'
import assert from 'node:assert/strict'
import { BackendHistoryModel } from '../src/renderer/src/home/backendHistory.ts'
import { ComparisonModel } from '../src/renderer/src/results/comparison-api/model.ts'
import { BackendPatchModel, patchBlocked } from '../src/renderer/src/results/patch-comparison/backendModel.ts'
import { analysisDeleted, watchDeletedAnalyses } from '../src/renderer/src/results/deletedAnalyses.ts'

const page = items => ({ items, page: { next_cursor: null, previous_cursor: null, provisional: false } })
const ok = data => ({ ok: true, status: 200, data })
const job = (id, day) => ({ job_id: id, module_id: 'm', equipment_id: 'EQ', pm: 'PM1', profile_version: 'v', mode: 'full', status: 'completed', stage: 'completed', progress: 100, target_date: `2026110${day}`, created_at: `2026-11-0${day}T00:00:00Z`, started_at: null, finished_at: null })
const run = id => ({ job_id: id, execution_id: 'p', execution_type: 'process', pairing_status: 'paired', end_status: 'SUCCESS', process_type: 'PROC', attributes: { recipe: { state: 'confirmed', value: 'R' } } })
const base = { baseline_id: 'base', module_id: 'm', profile_version: 'v', recipe: 'R', process_type: 'PROC', version: 1, items: [] }
const patchResult = { before_jobs: 1, after_jobs: 1, before_processes: 1, after_processes: 1 }
function deferred() { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
function fixture() {
  let items = [job('a', 1), job('b', 2), job('c', 3)], rejected = false
  const calls = { patches: 0, modules: 0, heat: 0 }
  const api = {
    getConnectionStatus: async () => ({ state: 'ready' }),
    listJobs: async ({ query }) => ok(page(query.limit === 10 ? [] : items)),
    deleteJob: async ({ path }) => { if (rejected) return { ok: false, status: 409, error: { code: 'RESOURCE_IN_USE', details: [] } }; items = items.filter(j => j.job_id !== path.job_id); return { ok: true, status: 204, data: null } },
    listExecutions: async ({ path }) => ok(page([run(path.job_id)])),
    listBaselines: async () => ok(page([base])), getBaseline: async () => ok(base),
    comparePatches: async () => { calls.patches++; return ok(patchResult) },
    compareModules: async ({ body }) => { calls.modules++; return ok({ recipe: 'R', process_type: 'PROC', reference: body.reference, groups: body.groups.map(() => ({ selected_count: 1 })), cells: [] }) },
    compareBaseline: async () => { calls.heat++; return ok({ baseline_id: 'base', cells: [] }) },
  }
  const modules = new ComparisonModel(api), patch = new BackendPatchModel(api), history = new BackendHistoryModel(api)
  const watch = () => { const a = watchDeletedAnalyses(api, id => modules.removeJob(id)), b = watchDeletedAnalyses(api, id => patch.removeJob(id)); return () => { a(); b() } }
  return { api, modules, patch, history, calls, watch, reject: () => { rejected = true } }
}
async function ready(f) {
  await f.history.refresh(); await f.modules.jobs()
  for (const id of ['a', 'b']) { await f.modules.pickJob(id); f.modules.pickScope('R · PROC'); f.modules.pickToggle('p') }
  await f.modules.modules()
  await f.patch.initialize(); await f.patch.choose('before', 'a'); await f.patch.choose('after', 'b')
  f.patch.setScope('R · PROC'); f.patch.pick('before', 'p'); f.patch.pick('after', 'p'); await f.patch.compare()
}

test('successful history deletion immediately removes only that analysis from both comparisons', async () => {
  const f = fixture(), stop = f.watch()
  try {
    await ready(f)
    const result = f.modules.snapshot().modules, patches = f.patch.snapshot().result
    assert.equal(await f.history.remove('c'), true)
    assert.equal(f.modules.snapshot().modules, result); assert.equal(f.patch.snapshot().result, patches)
    assert.equal(await f.history.remove('a'), true)
    assert.deepEqual(f.modules.snapshot().picks.map(p => p.job.job_id), ['b'])
    assert.equal(f.patch.snapshot().before, null); assert.equal(f.patch.snapshot().after.job_id, 'b')
    assert.deepEqual(f.patch.snapshot().picked.after, ['p'])
    assert.equal(f.modules.snapshot().modules, null); assert.equal(f.patch.snapshot().result, null)
    assert.equal(await f.history.remove('b'), true)
    assert.deepEqual(f.modules.snapshot().picks, []); assert.equal(f.modules.snapshot().pick.job, null)
    assert.equal(f.modules.snapshot().pick.scope, ''); assert.equal(f.modules.snapshot().pick.runs, null)
    assert.equal(f.patch.snapshot().scope, ''); assert.deepEqual(f.patch.snapshot().runs, { before: null, after: null })
    assert.deepEqual(f.patch.snapshot().jobs.items, []); assert.deepEqual(f.modules.snapshot().jobs.items, [])
    await f.patch.compare(); await f.modules.modules()
    assert.deepEqual(f.calls, { patches: 1, modules: 1, heat: 0 }); assert.ok(patchBlocked(f.patch.snapshot()))
  } finally { stop(); f.history.dispose() }
})

test('failed deletion keeps the selected processes and comparison results', async () => {
  const f = fixture(), stop = f.watch()
  try { await ready(f); f.reject(); const result = f.patch.snapshot().result
    assert.equal(await f.history.remove('a'), false)
    assert.equal(f.patch.snapshot().before.job_id, 'a'); assert.equal(f.patch.snapshot().result, result)
    assert.equal(f.modules.snapshot().picks.length, 2)
  } finally { stop(); f.history.dispose() }
})

test('deletion while the comparison screens are unmounted is replayed on return without reload', async () => {
  const f = fixture(); let stop = f.watch()
  try { await ready(f); stop(); await f.history.remove('a'); await f.history.remove('b')
    stop = f.watch()
    assert.deepEqual(f.modules.snapshot().picks, []); assert.equal(f.modules.snapshot().pick.runs, null)
    assert.equal(f.patch.snapshot().before, null); assert.equal(f.patch.snapshot().after, null)
    assert.equal(f.patch.snapshot().result, null)
  } finally { stop(); f.history.dispose() }
})

test('a committed delete still invalidates comparisons after the history view is disposed', async () => {
  const f = fixture(), stop = f.watch()
  try { await ready(f); const reply = deferred(); f.api.deleteJob = () => reply.promise
    const deleting = f.history.remove('a'); f.history.dispose()
    reply.resolve({ ok: true, status: 204, data: null }); await deleting
    assert.equal(f.patch.snapshot().before, null)
    assert.deepEqual(f.modules.snapshot().picks.map(p => p.job.job_id), ['b'])
  } finally { stop(); f.history.dispose() }
})

test('late process and comparison replies cannot resurrect a deleted selection or result', async () => {
  const f = fixture(), stop = f.watch()
  try { await ready(f)
    const moduleReply = deferred(), patchReply = deferred()
    f.api.compareModules = () => moduleReply.promise; f.api.comparePatches = () => patchReply.promise
    const a = f.modules.modules(), b = f.patch.compare()
    analysisDeleted(f.api, 'a'); moduleReply.resolve(ok({ recipe: 'R', process_type: 'PROC', reference: 'first', groups: [{ selected_count: 1 }, { selected_count: 1 }], cells: [] })); patchReply.resolve(ok(patchResult)); await Promise.all([a, b])
    assert.equal(f.modules.snapshot().modules, null); assert.equal(f.patch.snapshot().result, null)
    const runs = deferred(); f.api.listExecutions = () => runs.promise
    const c = f.modules.pickJob('b'), d = f.patch.choose('after', 'b')
    analysisDeleted(f.api, 'b'); runs.resolve(ok(page([run('b')]))); await Promise.all([c, d])
    assert.equal(f.modules.snapshot().pick.runs, null); assert.equal(f.patch.snapshot().runs.after, null)
  } finally { stop(); f.history.dispose() }
})

test('late list responses filter known deletions; a different backend is unaffected', async () => {
  const f = fixture(), stop = f.watch(), other = fixture()
  try {
    const list = deferred(); f.api.listJobs = () => list.promise
    const a = f.modules.jobs(), b = f.patch.jobs()
    analysisDeleted(f.api, 'a'); list.resolve(ok(page([job('a', 1), job('b', 2)]))); await Promise.all([a, b])
    assert.deepEqual(f.modules.snapshot().jobs.items.map(x => x.job_id), ['b'])
    assert.deepEqual(f.patch.snapshot().jobs.items.map(x => x.job_id), ['b'])
    await other.patch.initialize(); assert.equal(other.patch.snapshot().jobs.items.length, 3)
  } finally { stop(); f.history.dispose(); other.history.dispose() }
})

test('deleting a heatmap target clears its processes and blocks another compare request', async () => {
  const f = fixture(), stop = f.watch()
  try { await f.modules.jobs(); await f.modules.job('a'); await f.modules.baseline('base'); f.modules.toggle(run('a'))
    analysisDeleted(f.api, 'a'); await f.modules.heat()
    assert.equal(f.modules.snapshot().job, null); assert.equal(f.modules.snapshot().baseline, null)
    assert.equal(f.modules.snapshot().executions, null); assert.deepEqual(f.modules.snapshot().selected, [])
    assert.equal(f.calls.heat, 0)
  } finally { stop(); f.history.dispose() }
})

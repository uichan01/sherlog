import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ProfileModel } from '../src/renderer/src/parsing-profile/model.ts'
import { LOG_TYPES, logKey } from '../src/renderer/src/parsing-profile/types.ts'
import { MOCK_PROFILES } from '../src/renderer/src/parsing-profile/fixtures.ts'

const logs = { version: 1, date: '20261014', moduleId: 'module1', resolvedPath: 'D:\\EQLog\\20261014\\PM1', dataSource: 'mock', pathSource: 'electron', selectionRule: 'process-start-date', summary: { date: '20261014', file_count: 15, first_ts: null, last_ts: null, recipes: ['TEST'] } }
const preview = (profile, folder) => ({ source: 'mock', logKey: logKey(logs), profileId: profile.id, alarmFolder: folder, rows: LOG_TYPES.map(kind => ({ kind, fileName: `${kind}.log`, totalLines: 500, sampledLines: 200, readLines: profile.sampleReadCounts[kind], failedLines: 200 - profile.sampleReadCounts[kind] })) })
function adapter(extra = {}) { return { source: 'mock', listProfiles: async () => ({ profiles: MOCK_PROFILES, alarmFolder: 'D:\\Alarm' }), preview: async (_logs, profile, folder) => preview(profile, folder), ...extra } }
async function loaded(extra) { const model = new ProfileModel(adapter(extra), logs); await model.load(); return model }
function deferred() { let resolve; let reject; const promise = new Promise((a, b) => { resolve = a; reject = b }); return { promise, resolve, reject } }

test('recommended approved profile, partial positive results and immutable handoff', async () => {
  const model = await loaded()
  assert.equal(model.snapshot().profileId, 'ETCH-A-v3')
  assert.equal(model.blockedReason(), '')
  const choice = model.selection()
  assert.equal(choice.profile.version, 3)
  assert.equal(choice.alarm.include, true)
  assert.equal(choice.dataSource, 'mock')
  choice.logs.summary.recipes.push('mutated')
  assert.deepEqual(model.selection().logs.summary.recipes, ['TEST'])
  await model.chooseProfile('ETCH-B-v1')
  assert.equal(model.snapshot().profileId, 'ETCH-A-v3')
})
test('Sequence or Submodule zero blocks progression, not just Alarm zero', async () => {
  const model = await loaded()
  await model.chooseProfile('ETCH-A-v2')
  assert.match(model.blockedReason(), /Submodule/)
  assert.equal(model.selection(), null)
  const sequenceFailure = await loaded({ preview: async (_logs, profile, folder) => { const result = preview(profile, folder); result.rows[0].readLines = 0; result.rows[0].failedLines = 200; return result } })
  assert.match(sequenceFailure.blockedReason(), /Sequence/)
})
test('Alarm-only zero requires acknowledgement and excludes Alarm in handoff', async () => {
  const model = await loaded()
  await model.chooseProfile('ETCH-A-v1')
  assert.equal(model.selection(), null)
  model.confirmSkipAlarm(true)
  assert.equal(model.selection().alarm.include, false)
  await model.setAlarmFolder('E:\\Alarm', 'electron')
  assert.equal(model.snapshot().skipAlarmConfirmed, false)
  assert.equal(model.selection(), null)
  model.confirmSkipAlarm(true)
  assert.equal(model.selection().alarm.pathSource, 'electron')
  await model.chooseProfile('ETCH-A-v3')
  assert.equal(model.snapshot().skipAlarmConfirmed, false)
  assert.equal(model.selection().alarm.include, true)
})
test('late profile response ignored even when adapter ignores abort', async () => {
  const old = deferred(); const latest = deferred()
  let useDeferred = false
  const model = await loaded({ preview: async (_logs, profile, folder) => useDeferred ? (profile.id === 'ETCH-A-v2' ? old.promise : latest.promise) : preview(profile, folder) })
  useDeferred = true
  const first = model.chooseProfile('ETCH-A-v2')
  assert.equal(model.snapshot().preview, null)
  const second = model.chooseProfile('ETCH-A-v1')
  latest.resolve(preview(MOCK_PROFILES[2], 'D:\\Alarm')); await second
  old.resolve(preview(MOCK_PROFILES[1], 'D:\\Alarm')); await first
  assert.equal(model.snapshot().preview.profileId, 'ETCH-A-v1')
  assert.equal(model.needsAlarmWarning(), true)
})
test('late folder response/error cannot replace current folder result', async () => {
  const old = deferred(); let pending = false
  const model = await loaded({ preview: async (_logs, profile, folder) => pending && folder === 'old' ? old.promise : preview(profile, folder) })
  pending = true
  const first = model.setAlarmFolder('old', 'electron')
  await model.setAlarmFolder('latest', 'browser-mock')
  old.reject(new Error('late failure')); await first
  assert.equal(model.snapshot().previewError, '')
  assert.equal(model.selection().alarm.folder, 'latest')
})
test('catalog and preview failures support retry; empty catalog stays blocked', async () => {
  let fail = true
  const model = await loaded({ listProfiles: async () => { if (fail) throw new Error('failure'); return { profiles: MOCK_PROFILES, alarmFolder: 'D:\\Alarm' } } })
  assert.match(model.snapshot().listError, /다시 조회/)
  fail = false; await model.load(); assert.ok(model.selection())
  let previewFail = true
  const failed = await loaded({ preview: async (_logs, profile, folder) => { if (previewFail) throw new Error('failure'); return preview(profile, folder) } })
  assert.equal(failed.selection(), null)
  previewFail = false; await failed.check(); assert.ok(failed.selection())
  const empty = await loaded({ listProfiles: async () => ({ profiles: [], alarmFolder: '' }) })
  assert.equal(empty.selection(), null)
})
test('reject wrong selection/profile/folder, duplicate kinds and invalid sample counts', async () => {
  for (const mutate of [p => { p.logKey = 'other' }, p => { p.profileId = 'other' }, p => { p.alarmFolder = 'other' }, p => { p.rows[1].kind = 'Sequence' }, p => { p.rows[0].sampledLines = 201 }, p => { p.rows[0].readLines = -1 }, p => { p.rows[0].failedLines = 9 }]) {
    const model = await loaded({ preview: async (_logs, profile, folder) => { const result = preview(profile, folder); mutate(result); return result } })
    assert.equal(model.selection(), null)
    assert.match(model.snapshot().previewError, /다시 검사/)
  }
})
test('disposal ignores pending work and selection key includes module/date/path/source', async () => {
  const old = deferred()
  const model = new ProfileModel(adapter({ listProfiles: () => old.promise }), logs)
  const pending = model.load(); model.dispose(); old.resolve({ profiles: MOCK_PROFILES, alarmFolder: 'x' }); await pending
  assert.deepEqual(model.snapshot().profiles, [])
  for (const delta of [{ date: '20261015' }, { moduleId: 'module2' }, { resolvedPath: 'other' }, { pathSource: 'fixture' }]) assert.notEqual(logKey({ ...logs, ...delta }), logKey(logs))
})

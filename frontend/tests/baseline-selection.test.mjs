import { test } from 'node:test'
import assert from 'node:assert/strict'
import { BaselineModel } from '../src/renderer/src/baseline-selection/model.ts'
import { MOCK_BASELINES } from '../src/renderer/src/baseline-selection/fixtures.ts'
import { readingKey, scopeKey } from '../src/renderer/src/baseline-selection/types.ts'

const reading = { version: 1, logs: { version: 1, date: '20261014', moduleId: 'module1', resolvedPath: 'MOCK:/test', dataSource: 'mock', pathSource: 'browser-mock', selectionRule: 'process-start-date', summary: { date: '20261014', file_count: 15, first_ts: null, last_ts: null, recipes: ['TEST_RCP_03', 'TEST_RCP_05'] } }, profile: { id: 'ETCH-A-v3', name: 'ETCH-A', version: 3 }, alarm: { folder: 'MOCK:/Alarm', include: false, pathSource: 'fixture' }, preview: { source: 'mock', rows: [], logKey: 'mock', profileId: 'ETCH-A-v3', alarmFolder: 'MOCK:/Alarm' }, dataSource: 'mock' }
const recipes = [{ recipe: 'TEST_RCP_03', processType: 'PROC', executionCount: 8 }, { recipe: 'TEST_RCP_05', processType: 'PROC', executionCount: 4 }]
const key = scopeKey(recipes[0])
function catalog(extra = {}) { return { source: 'mock', readingKey: readingKey(reading), recipes: structuredClone(recipes), baselines: structuredClone(MOCK_BASELINES), ...extra } }
async function loaded(value = catalog()) { const model = new BaselineModel({ source: 'mock', load: async () => value }, reading); await model.load(); return model }
function deferred() { let resolve; let reject; const promise = new Promise((a,b) => { resolve=a; reject=b }); return { promise, resolve, reject } }

test('initially optional; compatible baseline, none and immutable handoff retain Alarm exclusion', async () => {
  const model = await loaded()
  assert.equal(model.blockedReason(), '')
  assert.equal(model.selection().explicitErrorsOnly, true)
  model.choose(key, 'mock-baseline-1007')
  const selection = model.selection()
  assert.equal(selection.choices[0].baseline.id, 'mock-baseline-1007')
  assert.equal(selection.choices[1].baseline, null)
  assert.equal(selection.reading.alarm.include, false)
  selection.choices[0].baseline.name = 'mutated'
  selection.reading.logs.summary.recipes.push('mutated')
  assert.equal(model.selection().choices[0].baseline.name, '정상기준_1007')
  assert.equal(model.selection().reading.logs.summary.recipes.length, 2)
  model.choose(key, null); assert.equal(model.selection().explicitErrorsOnly, true)
})
test('skip clears every selected baseline and never sends previous baseline IDs', async () => {
  const model = await loaded(); model.choose(key, 'mock-baseline-1020')
  assert.equal(model.selection().explicitErrorsOnly, false)
  assert.equal(model.selection(true).explicitErrorsOnly, true)
  assert.equal(model.selection().choices[0].baseline, null)
})
test('module, profile, recipe and process kind all scope available choices', async () => {
  const base = MOCK_BASELINES[0]
  const wrong = [{ ...base, id: 'wrong-module', moduleId: 'module2' }, { ...base, id: 'wrong-profile', profileId: 'ETCH-A-v1' }, { ...base, id: 'wrong-recipe', recipe: 'OTHER' }, { ...base, id: 'wrong-process', processType: 'POST' }]
  const model = await loaded(catalog({ baselines: [...MOCK_BASELINES, ...wrong] }))
  assert.equal(model.options(recipes[0]).length, 2)
  for (const row of wrong) { model.choose(key, row.id); assert.equal(model.selection().choices[0].baseline, null) }
  model.choose('unknown', base.id); assert.equal(Object.keys(model.snapshot().selected).length, 2)
})
test('PROC and POST of same recipe have independent selection', async () => {
  const post = { ...recipes[0], processType: 'POST' }
  const model = await loaded(catalog({ recipes: [recipes[0], post], baselines: [...MOCK_BASELINES, { ...MOCK_BASELINES[0], id: 'post', processType: 'POST' }] }))
  model.choose(scopeKey(post), 'post'); assert.equal(model.selection().choices[0].baseline, null); assert.equal(model.selection().choices[1].baseline.id, 'post')
})
test('failure blocks both ordinary and skip handoff; retry clears stale selections', async () => {
  let fail = true
  const model = new BaselineModel({ source: 'mock', load: async () => { if(fail) throw Error('test'); return catalog() } }, reading)
  await model.load(); assert.ok(model.blockedReason()); assert.equal(model.selection(true), null)
  fail = false; await model.load(); model.choose(key, 'mock-baseline-1007'); await model.load(); assert.equal(model.selection().explicitErrorsOnly, true)
})
test('late success and late failure do not replace current result, even ignoring abort', async () => {
  const pending = [deferred(), deferred(), deferred()]; let index = 0
  const model = new BaselineModel({ source: 'mock', load: () => pending[index++].promise }, reading)
  const first = model.load(); const second = model.load(); const third = model.load()
  pending[2].resolve(catalog()); await third
  model.choose(key, 'mock-baseline-1007')
  pending[0].resolve(catalog({ recipes: [] })); pending[1].reject(Error('late')); await Promise.all([first, second])
  assert.equal(model.selection().choices[0].baseline.id, 'mock-baseline-1007')
  assert.equal(model.snapshot().error, '')
})
test('invalid scope response, duplicate rows/IDs, negative counts and invalid process kind stay blocked', async () => {
  for (const extra of [{ readingKey: 'old' }, { source: 'api' }, { recipes: [recipes[0], recipes[0]] }, { recipes: [{...recipes[0], executionCount: -1}] }, { recipes: [{...recipes[0], processType: 'OTHER'}] }, { baselines: [MOCK_BASELINES[0], MOCK_BASELINES[0]] }, { baselines: [{...MOCK_BASELINES[0], trainingCount: 0}] }]) {
    const model = await loaded(catalog(extra)); assert.ok(model.blockedReason()); assert.equal(model.selection(true), null)
  }
})
test('empty catalog permits explicit error-only handoff; disposed responses ignored; reading key invalidates changes', async () => {
  const model = await loaded(catalog({ recipes: [], baselines: [] })); assert.equal(model.selection().explicitErrorsOnly, true)
  const task = deferred(); const disposed = new BaselineModel({ source: 'mock', load: () => task.promise }, reading)
  const promise = disposed.load(); disposed.dispose(); task.resolve(catalog()); await promise; assert.equal(disposed.snapshot().catalog, null)
  for (const change of [{...reading, profile:{...reading.profile,id:'changed'}}, {...reading, alarm:{...reading.alarm,include:true}}, {...reading,logs:{...reading.logs,date:'20261015'}}]) assert.notEqual(readingKey(change),readingKey(reading))
})

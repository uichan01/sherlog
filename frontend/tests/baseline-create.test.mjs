import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CreationModel } from '../src/renderer/src/baseline-create/model.ts'
import { previewRange } from '../src/renderer/src/baseline-create/ranges.ts'
import { makeTrainingData } from '../src/renderer/src/baseline-create/fixtures.ts'
import { createMockCreationAdapter } from '../src/renderer/src/baseline-create/mockAdapter.ts'
import { createSessionBaselineStore } from '../src/renderer/src/baseline-create/sessionBaselines.ts'
import { createMockBaselineAdapter } from '../src/renderer/src/baseline-selection/mockAdapter.ts'
import { creationKey, defaultRange } from '../src/renderer/src/baseline-create/types.ts'

const reading={version:1,logs:{version:1,date:'20261014',moduleId:'module1',resolvedPath:'MOCK:/test',dataSource:'mock',pathSource:'browser-mock',selectionRule:'process-start-date',summary:{date:'20261014',file_count:15,first_ts:null,last_ts:null,recipes:['TEST_RCP_03']}},profile:{id:'ETCH-A-v3',name:'ETCH-A',version:3},alarm:{folder:'MOCK:/Alarm',pathSource:'fixture',include:true},preview:{source:'mock',logKey:'mock',profileId:'ETCH-A-v3',alarmFolder:'MOCK:/Alarm',rows:[]},dataSource:'mock'}
const scope={id:'create-test',reading,recipe:'TEST_RCP_03',processType:'PROC'}
const base=createMockCreationAdapter()
const adapter={source:'mock',load:async s=>makeTrainingData(s),save:(...args)=>base.save(...args)}
async function loaded(extra={}){const m=new CreationModel({...adapter,...extra},scope);await m.load();return m}
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}
const item={id:'test',label:'Test',unit:'V',category:'parameter'}
const runs=values=>values.map(value=>({values:{test:value}}))

test('min/max and population 3 sigma recalculate from selected synthetic samples',()=>{
  const result=previewRange(item,runs([1,2,3]));assert.equal(result.mean,2);assert.deepEqual(result.applied,[1,3]);assert.equal(result.sigma,Math.sqrt(2/3))
  const sigma=previewRange(item,runs([1,2,3]),{...defaultRange(),automatic:'sigma'});assert.deepEqual(sigma.applied,[2-3*Math.sqrt(2/3),2+3*Math.sqrt(2/3)])
  assert.deepEqual(previewRange(item,runs([2]),defaultRange()).applied,[2,2])
})
test('percent boundaries, negative and zero means; invalid values preserve automatic range',()=>{
  for(const percent of ['0','-1','50.01','','NaN','Infinity','0x10']){const r=previewRange(item,runs([10,20]),{...defaultRange(),mode:'percent',percent});assert.ok(r.error);assert.deepEqual(r.applied,[10,20]);assert.equal(r.adjusted,false)}
  assert.deepEqual(previewRange(item,runs([10,20]),{...defaultRange(),mode:'percent',percent:'50'}).applied,[7.5,22.5])
  assert.deepEqual(previewRange(item,runs([-10,-20]),{...defaultRange(),mode:'percent',percent:'10'}).applied,[-16.5,-13.5])
  assert.ok(previewRange(item,runs([0,0]),{...defaultRange(),mode:'percent'}).error)
})
test('manual lower < upper and finite input; missing values do not silently leave training sample',()=>{
  for(const [lower,upper] of [['2','2'],['3','2'],['','3'],['1','Infinity']]){const r=previewRange(item,runs([1,3]),{...defaultRange(),mode:'manual',lower,upper});assert.ok(r.error);assert.deepEqual(r.applied,[1,3])}
  assert.deepEqual(previewRange(item,runs([1,3]),{...defaultRange(),mode:'manual',lower:'-2',upper:'4'}).applied,[-2,4])
  for(const values of [[],[null],[1,null],[1,undefined],[Number.NaN]])assert.ok(previewRange(item,runs(values)).error)
})
test('only completed matching scope runs selected; toggles, reset and empty selections gate save',async()=>{
  const m=await loaded();assert.equal(m.snapshot().draft.runIds.length,6);assert.equal(m.blockedReason(),'')
  m.chooseRun('SYNTHETIC-RUN-3',true);assert.equal(m.snapshot().draft.runIds.length,6)
  for(const id of [...m.snapshot().draft.runIds])m.chooseRun(id,false);assert.ok(m.blockedReason());m.resetRuns();assert.equal(m.blockedReason(),'')
  for(const id of Object.keys(m.snapshot().draft.ranges))m.chooseItem(id,false);assert.ok(m.blockedReason());m.chooseItem('step2',true);assert.equal(m.blockedReason(),'')
  m.setName(' ');assert.ok(m.blockedReason())
})
test('foreign module/profile/recipe/process run cannot enter selection',async()=>{
  const data=makeTrainingData(scope),run=data.runs[0];data.runs.push(...[{moduleId:'other'},{profileId:'other'},{recipe:'other'},{processType:'POST'}].map((extra,i)=>({...run,...extra,id:`foreign-${i}`})))
  const m=await loaded({load:async()=>data});assert.equal(m.snapshot().draft.runIds.length,6);for(let i=0;i<4;i++)m.chooseRun(`foreign-${i}`,true);assert.equal(m.snapshot().draft.runIds.length,6)
})
test('global percentage handles zero mean and reset clears errors; run changes recalculate',async()=>{
  const m=await loaded();m.chooseItem('retry',true);m.allPercent('0');assert.ok(m.blockedReason());m.allPercent('5');assert.ok(m.preview().find(r=>r.item.id==='retry').error);m.allAuto();assert.equal(m.blockedReason(),'')
  const old=m.preview()[0].mean;m.chooseRun(m.snapshot().draft.runIds[0],false);assert.notEqual(m.preview()[0].mean,old)
})
test('invalid or old load responses rejected; late failure and disposal ignored',async()=>{
  for(const change of [{scopeKey:'old'},{items:[makeTrainingData(scope).items[0],makeTrainingData(scope).items[0]]},{runs:[{...makeTrainingData(scope).runs[0],duration:-1}]}]){const m=await loaded({load:async()=>({...makeTrainingData(scope),...change})});assert.ok(m.blockedReason());assert.equal(m.snapshot().data,null)}
  const task=deferred();let call=0;const m=new CreationModel({...adapter,load:()=>call++?Promise.resolve(makeTrainingData(scope)):task.promise},scope);const first=m.load();await m.load();task.reject(Error('late'));await first;assert.equal(m.snapshot().error,'')
  const task2=deferred(),disposed=new CreationModel({...adapter,load:()=>task2.promise},scope);const pending=disposed.load();disposed.dispose();task2.resolve(makeTrainingData(scope));await pending;assert.equal(disposed.snapshot().data,null)
})
test('load/save errors retry preserving draft; saved result immutable and scoped',async()=>{
  let fail=true;const m=await loaded({load:async()=>{if(fail)throw Error('test');return makeTrainingData(scope)}});assert.ok(m.snapshot().error);fail=false;await m.load();m.setName('SYNTHETIC BASELINE');const result=await m.save();assert.equal(result.baseline.trainingCount,6);assert.equal(result.scopeKey,creationKey(scope));result.draft.runIds.push('changed');assert.equal(m.snapshot().draft.runIds.length,6)
  let failSave=true;const n=await loaded({save:async(...args)=>{if(failSave)throw Error('test');return adapter.save(...args)}});n.setName('KEEP');assert.equal(await n.save(),null);assert.equal(n.snapshot().draft.name,'KEEP');n.clearSaveError();failSave=false;assert.ok(await n.save())
})
test('mismatched save responses blocked; duplicate save only once and edits locked during save',async()=>{
  const invalid=await loaded({save:async(...args)=>({...await adapter.save(...args),scopeKey:'other'})});assert.equal(await invalid.save(),null);assert.ok(invalid.snapshot().error)
  let calls=0;const task=deferred();const m=await loaded({save:async()=>{calls++;return task.promise}});const draft=structuredClone(m.snapshot().draft),data=structuredClone(m.snapshot().data);const pending=m.save();assert.equal(await m.save(),null);m.chooseRun(draft.runIds[0],false);assert.equal(m.snapshot().draft.runIds.length,6);task.resolve(await adapter.save(scope,data,draft,new AbortController().signal));assert.ok(await pending);assert.equal(calls,1)
})
test('session store merges generated baseline and drops it in a new app store',async()=>{
  const m=await loaded();const result=await m.save();const store=createSessionBaselineStore(createMockBaselineAdapter());store.add(result);result.baseline.name='mutated';const list=await store.adapter.load(reading,new AbortController().signal);assert.equal(list.baselines.find(b=>b.id===result.baseline.id).name,m.snapshot().draft.name)
  assert.equal((await createSessionBaselineStore(createMockBaselineAdapter()).adapter.load(reading,new AbortController().signal)).baselines.some(b=>b.id===result.baseline.id),false)
})

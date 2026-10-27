import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ProgressModel, validSnapshot } from '../src/renderer/src/analysis-progress/model.ts'
import { STAGES } from '../src/renderer/src/analysis-progress/types.ts'
import { requestKey } from '../src/renderer/src/analysis-confirmation/types.ts'
import { LOG_TYPES, logKey } from '../src/renderer/src/parsing-profile/types.ts'
import { createMockProgressAdapter } from '../src/renderer/src/analysis-progress/mockAdapter.ts'

const logs={version:1,date:'20261014',moduleId:'module1',resolvedPath:'MOCK:/logs',pathSource:'browser-mock',dataSource:'mock',selectionRule:'process-start-date',summary:{date:'20261014',file_count:15,first_ts:null,last_ts:null,recipes:['TEST_RCP_03']}}
function receipt(){const request={version:1,source:'mock',rememberDefaults:false,aiRequested:false,selection:{version:1,dataSource:'mock',explicitErrorsOnly:true,reading:{version:1,logs:structuredClone(logs),dataSource:'mock',profile:{id:'ETCH-A-v3',name:'ETCH-A',version:3},alarm:{folder:'MOCK:/Alarm',include:true,pathSource:'fixture'},preview:{source:'mock',logKey:logKey(logs),profileId:'ETCH-A-v3',alarmFolder:'MOCK:/Alarm',rows:LOG_TYPES.map(kind=>({kind,fileName:`${kind}.log`,totalLines:500,sampledLines:200,readLines:200,failedLines:0}))}},choices:[{recipe:'TEST_RCP_03',processType:'PROC',baseline:null}]}};return {kind:'mock-request-preview',source:'mock',requestKey:requestKey(request),request}}
function snapshot(status='running',revision=0){return {source:'mock',runId:'mock-test',requestKey:receipt().requestKey,revision,status,percent:status==='completed'?100:0,elapsedMs:revision*100,stages:STAGES.map((id,i)=>({id,status:status==='completed'?'completed':status==='running'&&i===0?'running':'pending',elapsedMs:0})),resultAvailable:status==='completed'||status==='partial',failure:null}}
function adapter(overrides={}){return {source:'mock',start:async()=>snapshot(),read:async()=>snapshot('completed',1),cancel:async()=>snapshot('cancelled',1),...overrides}}
function deferred(){let resolve;const promise=new Promise(r=>resolve=r);return {resolve,promise}}
function model(a=adapter(),r=receipt()){return new ProgressModel(a,r,60000)}

test('duplicate start is blocked and success produces copied result handoff',async()=>{
  const task=deferred();let calls=0;const m=model(adapter({start:async()=>{calls++;return task.promise}}));try{const p=m.start();await m.start();assert.equal(calls,1);task.resolve(snapshot());await p;m.showResult();assert.equal(m.snapshot().handoff,null);await m.refresh();m.showResult();assert.equal(m.snapshot().handoff.kind,'mock-result-handoff');assert.equal(m.snapshot().handoff.request.aiRequested,false)}finally{m.dispose()}
})
test('start errors retry, receipt validation and source guard',async()=>{
  let failed=true;const m=model(adapter({start:async()=>{if(failed)throw Error();return snapshot()}}));try{await m.start();assert.ok(m.snapshot().error);failed=false;await m.start();assert.equal(m.snapshot().error,'')}finally{m.dispose()}
  const r=receipt();r.request.aiRequested=true;const n=model(adapter(),r);await n.start();assert.equal(n.snapshot().snapshot,null);assert.ok(n.snapshot().error);n.dispose()
})
test('polling failure preserves last state, blocks rerun and permits status retry',async()=>{
  let fail=true,calls=0;const m=model(adapter({start:async()=>{calls++;return snapshot()},read:async()=>{if(fail)throw Error();return snapshot('completed',1)}}));try{await m.start();await m.refresh();assert.equal(m.snapshot().snapshot.status,'running');assert.ok(m.snapshot().error);await m.start();assert.equal(calls,1);fail=false;await m.refresh();assert.equal(m.snapshot().snapshot.status,'completed')}finally{m.dispose()}
})
test('wrong run, stale revision, malformed progress and inconsistent results are rejected',async()=>{
  const first=snapshot();for(const edit of [s=>s.runId='other',s=>s.revision=0,s=>s.percent=101,s=>s.requestKey='other',s=>s.resultAvailable=true,s=>s.stages.pop(),s=>s.stages[0].elapsedMs=-1]){const value=snapshot('running',1);edit(value);assert.equal(validSnapshot(value,receipt().requestKey,first),false)}
  const m=model(adapter({read:async()=>({...snapshot('completed',1),requestKey:'other'})}));try{await m.start();await m.refresh();assert.equal(m.snapshot().snapshot.status,'running');assert.ok(m.snapshot().error)}finally{m.dispose()}
})
test('cancel supersedes late poll and prevents partial result access',async()=>{
  const task=deferred();const m=model(adapter({read:async()=>task.promise}));try{await m.start();const p=m.refresh();await m.cancel();task.resolve(snapshot('completed',2));await p;assert.equal(m.snapshot().snapshot.status,'cancelled');m.showResult();assert.equal(m.snapshot().handoff,null)}finally{m.dispose()}
})
test('cancel failure retains running state; completion racing cancellation stays completed',async()=>{
  let fail=true;const m=model(adapter({cancel:async()=>{if(fail)throw Error();return snapshot('completed',1)}}));try{await m.start();await m.cancel();assert.equal(m.snapshot().snapshot.status,'running');assert.ok(m.snapshot().error);fail=false;await m.cancel();assert.equal(m.snapshot().snapshot.status,'completed')}finally{m.dispose()}
})
test('partial failure enables handoff while fatal failure does not; scenario changes only when idle',async()=>{
  for(const status of ['partial','failed']){const s=snapshot(status,1);s.stages[0].status='failed';s.failure={stage:'files',file:'EXAMPLE.log',message:'Example'};const m=model(adapter({read:async()=>s}));try{await m.start();m.setScenario('failure');assert.equal(m.snapshot().scenario,'success');await m.refresh();m.showResult();assert.equal(Boolean(m.snapshot().handoff),status==='partial');m.setScenario('partial');assert.equal(m.snapshot().scenario,'partial')}finally{m.dispose()}}
})
test('dispose ignores late start and permits StrictMode effect setup to retry safely',async()=>{
  const task=deferred();let calls=0;const m=model(adapter({start:async()=>++calls===1?task.promise:snapshot()}));const p=m.start();m.dispose();await m.start();task.resolve({...snapshot(),runId:'mock-old'});await p;assert.equal(m.snapshot().snapshot.runId,'mock-test');m.dispose()
})
test('mock adapter cancellation, skip, terminal stability and failure scenarios use no real files',async()=>{
  const signal=new AbortController().signal;const a=createMockProgressAdapter({delay:0,stageMs:1});const r=receipt();let first=await a.start(r.request,'success',signal);await new Promise(resolve=>setTimeout(resolve,12));let done=await a.read(first.runId,signal);assert.equal(done.status,'completed');assert.equal(done.stages[4].status,'skipped');assert.deepEqual(await a.read(first.runId,signal),done)
  for(const scenario of ['partial','failure']){first=await a.start(r.request,scenario,signal);await new Promise(resolve=>setTimeout(resolve,4));done=await a.read(first.runId,signal);assert.equal(done.status,scenario==='partial'?'partial':'failed');assert.equal(done.failure.file,'Sequence.log')}
  const b=createMockProgressAdapter({delay:0,stageMs:10000});first=await b.start(r.request,'success',signal);assert.equal((await b.cancel(first.runId,signal)).status,'cancelled')
})
test('saved terminal summary restores without starting a new run and preserves handoff',()=>{
 const saved=snapshot('completed',3);const m=new ProgressModel(adapter({start:async()=>{throw Error('must not run')}}),receipt(),60000,saved);saved.percent=0;assert.equal(m.snapshot().snapshot.percent,100);m.showResult();assert.equal(m.snapshot().handoff.snapshot.status,'completed');m.dispose()
})

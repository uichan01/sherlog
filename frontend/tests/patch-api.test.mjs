import test from 'node:test'
import assert from 'node:assert/strict'
// -570: the code moved under "자세히"; the shown text stays the screen's wording.
import { errorInfo } from '../src/renderer/src/components/error-info.ts'
import {BackendPatchModel,patchBlocked,patchOptions,patchScope,patchIsLater} from '../src/renderer/src/results/patch-comparison/backendModel.ts'
import {byChange,byStepOrder,patchChanges,patchChartRows,patchReason,patchSeconds,patchPercent,patchWarning,stepLabel} from '../src/renderer/src/results/patch-comparison/presentation.ts'
const ok=data=>({ok:true,status:200,data,etag:null})
const job=(id,extra={})=>({job_id:id,module_id:'module',equipment_id:'EQ',pm:'PM1',profile_version:'profile',target_date:'20261106',created_at:'2026-11-06T08:00:00Z',status:'completed',mode:'full',...extra})
const a=job('a'),b=job('b',{target_date:'20261107',created_at:'2026-11-07T08:00:00Z'}),foreign=job('foreign',{module_id:'another',equipment_id:'EQ2'}),changed=job('changed',{target_date:'20261108',created_at:'2026-11-08T08:00:00Z'})
const attr=value=>({state:value?'confirmed':'missing',value,candidates:[]})
const run=(job_id,execution_id,extra={})=>({job_id,execution_id,execution_type:'process',pairing_status:'paired',end_status:'SUCCESS',process_type:'PROC',start_ts:'2026-11-06T01:00:00',attributes:{recipe:attr('R'),lot:attr(null),wafer:attr(null),slot:attr(null)},duration:{value_ms:1000,method:'run_end',reason:null},metrics:{},...extra})
const runs=job=>[run(job,'x-'+job),run(job,'y-'+job),run(job,'stop-'+job,{end_status:'ABORTED'}),run(job,'post-'+job,{process_type:'POST'}),run(job,'open-'+job,{pairing_status:'missing_end'})]
const list=items=>({items,page:{next_cursor:null,previous_cursor:null,provisional:false}})
const result={before_processes:1,after_processes:1,before_jobs:1,after_jobs:1,before_day_processes:1,after_day_processes:1,incidents:[{rule_id:'error',candidate_type:'error',pm:'PM1',submodule:null,function:null,template:'ERROR',before:0,after:2,before_per_process:0,after_per_process:2,change:'added'}],alarms:[],events:[{pm:'PM1',submodule:'Submodule12',level:'WARN',template:'Pressure settling',before:0,after:31,before_per_process:0,after_per_process:31,change:'added'}],steps:[{recipe:'R',process_type:'PROC',key:'step:2:heat',occurrence:1,before_count:0,after_count:1,before_ms:null,after_ms:10,delta_ms:null,delta_percent:null,band:'unavailable',reason:'not_in_before'}],warnings:['profile_changed','incidents_truncated:501']}
function setup(overrides={}){return new BackendPatchModel({listJobs:async()=>ok(list([a,b,foreign,changed])),listExecutions:async r=>ok(list(runs(r.path.job_id))),comparePatches:async()=>ok(result),...overrides})}
async function ready(m){await m.initialize(a);await m.choose('after','b');m.setScope('R · PROC');m.pick('before','x-a');m.pick('after','x-b')}

test('-492: bulk picks stay within the current recipe/type and side, invalidate results and send exactly those executions',async()=>{
 let sent;const m=setup({listExecutions:async r=>ok(list([...runs(r.path.job_id),run(r.path.job_id,'other-'+r.path.job_id,{attributes:{...run('','').attributes,recipe:attr('OTHER')}})])),comparePatches:async r=>{sent=r;return ok({...result,before_processes:r.body.before.executions.length,after_processes:r.body.after.executions.length})}})
 await ready(m);await m.compare();m.pickAll('before',true)
 assert.equal(m.snapshot().result,null);assert.deepEqual(m.snapshot().picked,{before:['x-a','y-a','stop-a'],after:['x-b']})
 m.pickAll('after',true);await m.compare()
 assert.deepEqual(sent.body,{before:{executions:['x-a','y-a','stop-a'].map(execution_id=>({job_id:'a',execution_id}))},after:{executions:['x-b','y-b','stop-b'].map(execution_id=>({job_id:'b',execution_id}))}})
 const compared=m.snapshot().result;m.pickAll('before',true);assert.equal(m.snapshot().result,compared)
 m.pickAll('before',false);assert.equal(m.snapshot().result,null);assert.deepEqual(m.snapshot().picked,{before:[],after:['x-b','y-b','stop-b']});assert.match(patchBlocked(m.snapshot()),/A 공정/)
 m.pickAll('before',true);m.pickAll('after',false);assert.deepEqual(m.snapshot().picked,{before:['x-a','y-a','stop-a'],after:[]});assert.match(patchBlocked(m.snapshot()),/B 공정/)
 m.setScope('R · POST');m.pickAll('before',true);assert.deepEqual(m.snapshot().picked,{before:['post-a'],after:[]})
})

test('-492: bulk actions cannot change pending comparisons or select unloaded/empty rows',async()=>{
 let finish;const m=setup({comparePatches:()=>new Promise(resolve=>finish=resolve)})
 m.pickAll('before',true);assert.deepEqual(m.snapshot().picked,{before:[],after:[]})
 await ready(m);const pending=m.compare();m.pickAll('before',true);m.pickAll('after',false)
 assert.deepEqual(m.snapshot().picked,{before:['x-a'],after:['x-b']});finish(ok(result));await pending;assert.ok(m.snapshot().result)
 let loaded;const loading=setup({listExecutions:r=>r.path.job_id==='a'?Promise.resolve(ok(list(runs('a')))):new Promise(resolve=>loaded=resolve)})
 await loading.initialize(a);loading.setScope('R · PROC');loading.pick('before','x-a');const waiting=loading.choose('after','b')
 loading.pickAll('after',true);assert.deepEqual(loading.snapshot().picked,{before:['x-a'],after:[]})
 loaded(ok(list([])));await waiting;loading.pickAll('after',true);assert.deepEqual(loading.snapshot().picked,{before:['x-a'],after:[]})
})
test('forwards A/B IDs, preserves server counts, null, reason, band and warnings',async()=>{let sent;const m=setup({comparePatches:async x=>{sent=x;return ok(result)}});await ready(m);await m.compare();assert.deepEqual(sent,{body:{before:{executions:[{job_id:'a',execution_id:'x-a'}]},after:{executions:[{job_id:'b',execution_id:'x-b'}]}}});assert.deepEqual(m.snapshot().result,result);assert.equal(m.snapshot().result.steps[0].delta_percent,null)})
test('same job, different module and missing selection block before requests',async()=>{let calls=0;const m=setup({comparePatches:async()=>{calls++;return ok(result)}});await m.initialize(a);assert.match(patchBlocked(m.snapshot()),/A/);m.choose('after','a');assert.match(m.snapshot().error,/서로 다른/);m.choose('after','foreign');assert.match(m.snapshot().error,/같은 모듈/);await m.compare();m.choose('after','');assert.match(patchBlocked(m.snapshot()),/선택/);assert.equal(calls,0)})
test('swapping a chronological pair is rejected',async()=>{const m=setup({comparePatches:async r=>ok({...result,...r.body})});await ready(m);await m.choose('after','changed');assert.match(patchBlocked(m.snapshot()),/B 공정/);m.pick('after','x-changed');assert.equal(patchBlocked(m.snapshot()),'');await m.compare();const compared=m.snapshot().result;m.swap();assert.equal(m.snapshot().result,compared);assert.match(m.snapshot().error,/이후/);assert.equal(m.snapshot().before.job_id,'a');assert.equal(m.snapshot().after.job_id,'changed')})
test('duplicate compare prevented and old response discarded after new input',async()=>{let resolve,calls=0;const m=setup({comparePatches:()=>{calls++;return new Promise(r=>resolve=r)}});await ready(m);const pending=m.compare();await m.compare();while(!calls)await new Promise(r=>setTimeout(r));assert.equal(calls,1);await m.choose('before','b');resolve(ok(result));await pending;assert.equal(m.snapshot().result,null);assert.equal(m.snapshot().before.job_id,'b')})
test('503 preserves selections and explicit retry works; response IDs checked',async()=>{let count=0;const m=setup({comparePatches:async()=>++count===1?{ok:false,status:503,error:{code:'QUERY_BUDGET_EXCEEDED'}}:count===2?ok({...result,after_jobs:2}):ok(result)});await ready(m);await m.compare();assert.equal(errorInfo(m.snapshot().error)?.code,'QUERY_BUDGET_EXCEEDED');assert.equal(m.snapshot().after.job_id,'b');await m.compare();assert.equal(m.snapshot().result,null);assert.match(m.snapshot().error, /A\/B/);await m.compare();assert.deepEqual(m.snapshot().result,result)})
test('cursor navigation retains A/B, clears old results and validates completed/full pages',async()=>{let cursor;const m=setup({listJobs:async r=>{cursor=r.query.cursor;return ok(list(cursor?[job('next')]:[a,b]))}});await ready(m);await m.compare();await m.jobs('cursor');assert.equal(cursor,'cursor');assert.equal(m.snapshot().before.job_id,'a');assert.equal(m.snapshot().after.job_id,'b');assert.equal(m.snapshot().result,null);const invalid=setup({listJobs:async()=>ok(list([job('bad',{mode:'process_index'})]))});await invalid.initialize();assert.equal(invalid.snapshot().jobs,null);assert.match(invalid.snapshot().error,/목록 범위/)})
test('-307: opening the screen again keeps A/B, picks and the result; an empty A takes the opened analysis',async()=>{let lists=0;const m=setup({listJobs:async()=>{lists++;return ok(list([a,b,foreign,changed]))}});await ready(m);await m.compare();await m.initialize(b);assert.equal(lists,1);assert.equal(m.snapshot().before.job_id,'a');assert.deepEqual(m.snapshot().picked,{before:['x-a'],after:['x-b']});assert.ok(m.snapshot().result);const fresh=setup();await fresh.initialize(null);assert.equal(fresh.snapshot().before,null);await fresh.initialize(b);assert.equal(fresh.snapshot().before.job_id,'b')})

test('preserves all event changes, zero counts and server order without inventing incident counts',async()=>{
 const kinds=['same','added','removed','decreased','increased'];const events=kinds.map((change,i)=>({pm:i===0?null:'PM1',submodule:null,level:i%2?'ERROR':'WARN',template:`Pattern ${i}`,before:[52,0,52,52,31][i],after:[52,31,0,31,52][i],change}));
 const m=setup({comparePatches:async()=>ok({...result,events,warnings:['events_truncated:1182']})});await ready(m);await m.compare();assert.deepEqual(m.snapshot().result.events,events);assert.deepEqual(kinds.map(x=>patchChanges[x]),['변화 없음','새로 생김','사라짐','감소','증가']);assert.equal(m.snapshot().result.incidents.length,1);
 events[1].after=999;assert.equal(m.snapshot().result.events[1].after,31);m.pick('before','x-a');assert.equal(m.snapshot().result,null)
})
test('empty event list remains empty, and truncation warning explains only returned patterns',async()=>{
 const m=setup({comparePatches:async()=>ok({...result,events:[],warnings:['events_truncated:1182']})});await ready(m);await m.compare();assert.deepEqual(m.snapshot().result.events,[]);
 assert.match(patchWarning('events_truncated:1182'),/^WARN·ERROR 로그 패턴 변화 큰 500종류만 표시$/);assert.match(patchWarning('alarm_unobserved:after'),/^B 날 알람/);assert.match(patchWarning('alarms_truncated:501'),/알람/);assert.match(patchWarning('incidents_truncated:501'),/사건/);assert.match(patchWarning('profile_changed'),/프로파일/);assert.equal(patchWarning('unknown_warning'),'unknown_warning');assert.equal(patchWarning('events_truncated:invalid'),'events_truncated:invalid')
})

test('-307: only completed processes of one recipe and type can be picked, and only the picked ones are sent',async()=>{
 let sent;const m=setup({comparePatches:async x=>{sent=x;return ok({...result,before_processes:2})}});await m.initialize(a);await m.choose('after','b')
 assert.deepEqual(runs('a').map(patchScope),['R · PROC','R · PROC','R · PROC','R · POST',''])
 assert.match(patchBlocked(m.snapshot()),/레시피/);m.setScope('R · PROC');assert.match(patchBlocked(m.snapshot()),/A 공정/)
 for(const id of ['open-a','post-a','x-b'])m.pick('before',id);assert.deepEqual(m.snapshot().picked.before,[])
 m.pick('before','x-a');m.pick('before','y-a');m.pick('after','y-b');assert.equal(patchBlocked(m.snapshot()),'')
 await m.compare();assert.deepEqual(sent.body,{before:{executions:[{job_id:'a',execution_id:'x-a'},{job_id:'a',execution_id:'y-a'}]},after:{executions:[{job_id:'b',execution_id:'y-b'}]}});assert.ok(m.snapshot().result)
 m.pick('before','y-a');assert.equal(m.snapshot().result,null);assert.deepEqual(m.snapshot().picked.before,['x-a'])
 m.setScope('R · POST');assert.deepEqual(m.snapshot().picked,{before:[],after:[]})
 m.pick('before','post-a');m.pick('after','post-b');await m.choose('after','changed');assert.deepEqual(m.snapshot().picked,{before:['post-a'],after:[]})
 m.setScope('R · PROC');m.pick('before','stop-a');assert.deepEqual(m.snapshot().picked.before,['stop-a'])  // 중단 공정도 고른다
})
test('changing A clears an incompatible B and old process replies stay discarded',async()=>{
 const pending={};const m=setup({listExecutions:r=>r.path.job_id==='a'?Promise.resolve(ok(list(runs('a')))):new Promise(r2=>pending[r.path.job_id]=()=>r2(ok(list(runs(r.path.job_id)))))});await m.initialize(a)
 const late=m.choose('after','b');const newer=m.choose('after','changed');pending.b();await late;assert.equal(m.snapshot().runs.after,null);pending.changed();await newer;assert.equal(m.snapshot().runs.after[0].job_id,'changed')
 m.setScope('R · PROC');m.pick('before','x-a');m.pick('after','x-changed');const next=m.choose('before','changed');pending.changed();await next
 assert.equal(m.snapshot().before.job_id,'changed');assert.equal(m.snapshot().after,null);assert.equal(m.snapshot().runs.after,null);assert.deepEqual(m.snapshot().picked,{before:[],after:[]})
})
test('B requires A and shows only later analyses of the same module; A can be changed freely',()=>{
 const s={jobs:list([a,b,foreign,changed]),before:a,after:null};assert.deepEqual(patchOptions(s,'after').map(x=>x.job_id),['b','changed'])
 assert.deepEqual(patchOptions({...s,before:null},'after'),[]);assert.deepEqual(patchOptions({...s,after:b},'before').map(x=>x.job_id),['a','b','foreign','changed'])
})
test('-347: duration rows follow numeric Step order and occurrence regardless of delta, without changing the response',()=>{
 const step=(key,occurrence,delta_percent)=>({key,occurrence,delta_percent})
 const rows=[step('step:10:heat',1,-100),step('step:2:cool',2,90),step('step:1:start',1,null),step('process',1,0),step('step:2:cool',1,1),step('unknown',1,500),step('step:2:renamed',1,-200)]
 const original=[...rows]
 assert.deepEqual(byStepOrder(rows).map(stepLabel),['공정 전체','Step 1 · start','Step 2 · cool','Step 2 · renamed','Step 2 · cool (#2)','Step 10 · heat','unknown'])
 assert.deepEqual(rows,original)
 assert.deepEqual(byStepOrder([]),[])
})

test('-307: duration formatting, patch limits and change order',()=>{
 const step=(key,delta_percent,occurrence=1)=>({recipe:'R',process_type:'PROC',key,occurrence,before_count:1,after_count:1,before_ms:1000,after_ms:1000,delta_ms:0,delta_percent,band:'none',reason:null})
 assert.deepEqual(byChange(['same','increased','removed','added','decreased','added'].map((change,i)=>({change,i}))).map(x=>x.i),[3,5,2,1,4,0])
 assert.deepEqual([step('process',0),step('step:2:STEPNAME4',0),step('step:3:Pressure',0,2)].map(stepLabel),['공정 전체','Step 2 · STEPNAME4','Step 3 · Pressure (#2)'])
 assert.deepEqual([patchSeconds(66579.881,true),patchSeconds(-86.8,true),patchSeconds(237520.286),patchSeconds(null),patchPercent(28.031),patchPercent(-0.29),patchPercent(-0.04),patchPercent(0.04),patchSeconds(-40,true)],['+66.6초','-0.1초','237.5초','—','+28%','-0.3%','0%','0%','0초'])
 const m=setup();m.setLimit('orange',2);m.setLimit('red',-1);m.setLimit('red',Number.NaN);assert.deepEqual(m.snapshot().limits,{orange:2,red:10})
 assert.equal(patchReason('not_in_before'),'A에 없음');assert.equal(patchReason('new_reason'),'new_reason')
})

test('chronology uses log date first, then strict creation time on the same day',()=>{
 const base=job('base',{created_at:'2026-11-10T10:00:00+09:00'})
 assert.equal(patchIsLater(base,job('later-day',{target_date:'20261107',created_at:'2026-11-01T00:00:00Z'})),true)
 assert.equal(patchIsLater(base,job('older-day',{target_date:'20261105',created_at:'2026-11-11T00:00:00Z'})),false)
 assert.equal(patchIsLater(base,job('later-time',{created_at:'2026-11-10T01:00:01Z'})),true)
 assert.equal(patchIsLater(base,job('same-time',{created_at:'2026-11-10T01:00:00Z'})),false)
 assert.equal(patchIsLater(base,job('bad-time',{created_at:'invalid'})),false)
 assert.equal(patchIsLater(base,job('bad-day',{target_date:'20260230'})),false)
})
test('invalid B is never selected or submitted, and moving A clears only incompatible B',async()=>{
 let calls=0;const m=setup({comparePatches:async()=>{calls++;return ok(result)}})
 await m.initialize(b);await m.choose('after','a');assert.equal(m.snapshot().after,null);assert.match(m.snapshot().error,/이후/);await m.compare();assert.equal(calls,0)
 await m.choose('after','changed');m.setScope('R · PROC');m.pick('after','x-changed')
 await m.choose('before','a');assert.equal(m.snapshot().after.job_id,'changed');assert.deepEqual(m.snapshot().picked.after,['x-changed'])
 await m.choose('before','changed');assert.equal(m.snapshot().after,null);assert.deepEqual(m.snapshot().picked.after,[])
 assert.match(patchBlocked({before:b,after:a,scope:'R · PROC',picked:{before:['x'],after:['y']}}),/이후/)
})


test('B excludes other profile versions and missing identities; direct selection and submit are guarded',async()=>{
 const other=job('other',{profile_version:'profile-v2',target_date:'20261108'}),missing=job('missing',{profile_version:'',target_date:'20261108'});let calls=0
 const m=setup({listJobs:async()=>ok(list([a,b,other,missing])),comparePatches:async()=>{calls++;return ok(result)}})
 await ready(m);assert.deepEqual(patchOptions(m.snapshot(),'after').map(x=>x.job_id),['b'])
 await m.choose('after','other');assert.equal(m.snapshot().after.job_id,'b');assert.match(m.snapshot().error,/같은 프로파일 버전/)
 for(const after of [other,missing])assert.match(patchBlocked({...m.snapshot(),after}),/같은 프로파일 버전/)
 assert.match(patchBlocked({...m.snapshot(),before:{...a,profile_version:''},after:missing}),/같은 프로파일 버전/)
 assert.deepEqual(patchOptions({...m.snapshot(),before:{...a,profile_version:''}},'after'),[])
 await m.compare();assert.equal(calls,1)
})

test('changing A to another profile clears B and its picks even when B is later on the same module',async()=>{
 const other=job('other',{profile_version:'profile-v2'}),m=setup({listJobs:async()=>ok(list([a,b,other]))})
 await ready(m);await m.compare();await m.choose('before','other')
 assert.equal(m.snapshot().after,null);assert.equal(m.snapshot().runs.after,null);assert.deepEqual(m.snapshot().picked.after,[]);assert.equal(m.snapshot().result,null)
 assert.deepEqual(patchOptions(m.snapshot(),'after'),[])
})
test('-603: the overlay chart draws steps only, never the process total',()=>{
 const row=(key,before_ms,after_ms)=>({recipe:'R',process_type:'PROC',key,occurrence:1,before_count:1,after_count:1,before_ms,after_ms,delta_ms:null,delta_percent:null,band:'none',reason:null})
 const rows=[row('process',2066600,2195700),row('step:1:Stabilize',203500,203900),row('step:2:Ramp1',142000,202400),row('step:3:Pressure',null,null)]
 assert.deepEqual(patchChartRows(rows).map(x=>x.key),['step:1:Stabilize','step:2:Ramp1'])
 assert.equal(Math.max(...patchChartRows(rows).flatMap(x=>[x.before_ms,x.after_ms])),203900)
 assert.equal(patchChartRows(Array.from({length:20},(_,i)=>row('step:'+(i+1)+':s',1,2))).length,16)
})

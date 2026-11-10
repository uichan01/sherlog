import {test} from 'node:test'
import assert from 'node:assert/strict'
import {BackendHistoryModel, historyMonth, calendarMonth} from '../src/renderer/src/home/backendHistory.ts'
const job=(id,status='completed',module_id='m1')=>({job_id:id,module_id,equipment_id:module_id==='m1'?'EQ-A':'EQ-B',pm:'PM1',target_date:'20261014',profile_version:'rules-v1',status,stage:status,progress:status==='completed'?100:0,created_at:'2026-10-30T01:00:00Z',started_at:null,finished_at:null,mode:'full'})
const ok=(items=[],page={})=>({ok:true,status:200,data:{items,page:{next_cursor:null,previous_cursor:null,provisional:false,...page}}})
const failed=(code,status=409,details=[])=>({ok:false,status,error:{code,details}})
const pending=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {resolve,promise}}
const tick=()=>new Promise(resolve=>setImmediate(resolve))
const api=(listJobs=async({query})=>query.status?ok():ok([job('server-only')]),deleteJob=async()=>({ok:true,status:204,data:null}))=>({getConnectionStatus:async()=>({state:'ready'}),listJobs,deleteJob})

test('loads server-only history without local IDs; explicit modes/filters reach the API',async()=>{
 const calls=[],m=new BackendHistoryModel(api(async({query})=>{calls.push(query);return query.status?ok():ok([job('server-only')])}));await m.refresh();assert.equal(m.snapshot().rows[0].id,'server-only');assert.deepEqual(calls[0],{mode:'full',limit:500})
 m.setFilter({start:'2026-10-01',end:'2026-10-31',module:'m2',mode:'process_index'});await tick();assert.deepEqual(calls[7],{mode:'process_index',limit:500,date_from:'20261001',date_to:'20261031',module_id:'m2'});m.dispose()
})
test('collects server cursor pages and paginates ten at a time in memory',async()=>{
 const first=Array.from({length:10},(_,index)=>job(`a${index}`)), second=[job('b0'),job('b1')]
 const calls=[],m=new BackendHistoryModel(api(async({query})=>{if(query.status)return ok();calls.push(query.cursor);return query.cursor==='next'?ok(second):ok(first,{next_cursor:'next'})}));await m.refresh()
 assert.deepEqual(calls,[undefined,'next']);assert.equal(m.snapshot().rows.length,12);m.page(2);assert.equal(m.snapshot().pageNumber,2);m.page(99);assert.equal(m.snapshot().pageNumber,2);m.page(1);assert.equal(m.snapshot().pageNumber,1);m.dispose()
})

test('calendar marks survive a completed date-filter read, including an empty date, and update after deletion',async()=>{
 let items=[{...job('early'),target_date:'20261006'},job('later'),job('active','queued')]
 const m=new BackendHistoryModel(api(async({query})=>{
  if(query.limit===10)return ok()
  return ok(items.filter(row=>(!query.date_from||row.target_date>=query.date_from)&&(!query.date_to||row.target_date<=query.date_to)))
 },async({path})=>{items=items.filter(row=>row.job_id!==path.job_id);return {ok:true,status:204,data:null}}))
 await m.refresh();assert.deepEqual(m.snapshot().calendarDates,['20261006','20261014'])
 m.setFilter({start:'2026-10-14',end:'2026-10-14'});await tick()
 assert.equal(m.snapshot().loading,false);assert.deepEqual(m.snapshot().rows.map(row=>row.id),['later','active'])
 assert.deepEqual(m.snapshot().calendarDates,['20261006','20261014'])
 m.setFilter({start:'2026-10-13',end:'2026-10-13'});await tick()
 assert.equal(m.snapshot().loading,false);assert.equal(m.snapshot().rows.length,0)
 assert.deepEqual(m.snapshot().calendarDates,['20261006','20261014'])
 m.setFilter({start:'2026-10-14',end:'2026-10-14'});await tick();assert.equal(await m.remove('later'),true)
 assert.deepEqual(m.snapshot().calendarDates,['20261006']);m.dispose()
})

test('calendar date queries retain module/status/mode and collect every cursor page',async()=>{
 const queries=[],late={...job('late','failed','m2'),mode:'process_index'},early={...late,job_id:'early',target_date:'20261006'}
 const m=new BackendHistoryModel(api(async({query})=>{
  if(query.limit===10)return ok()
  queries.push(query)
  if(query.date_from)return ok([late])
  return query.cursor?ok([early]):ok([late],{next_cursor:'calendar-next'})
 }))
 m.setFilter({start:'2026-10-14',end:'2026-10-14',module:'m2',status:'failed',mode:'process_index'});await tick()
 assert.deepEqual(m.snapshot().rows.map(row=>row.id),['late']);assert.deepEqual(m.snapshot().calendarDates,['20261014','20261006'])
 assert.deepEqual(queries[1],{mode:'process_index',limit:500,module_id:'m2',status:'failed'})
 assert.equal(queries[2].cursor,'calendar-next');m.dispose()
})

test('calendar-only budget, cursor, page, response and transport failures preserve a successful filtered list and recover',async()=>{
 const early={...job('early'),target_date:'20261006'},later=job('later')
 for(const failure of ['budget','cursor-stale','cursor-loop','page-limit','malformed','transport']){
  let broken=false
  const m=new BackendHistoryModel(api(async({query})=>{
   if(query.limit===10)return ok(query.mode==='full'&&query.status==='queued'?[job('waiting','queued','m2')]:[])
   if(query.date_from)return ok([later])
   if(!broken)return ok([early,later])
   if(failure==='budget')return failed('QUERY_BUDGET_EXCEEDED',503)
   if(failure==='cursor-stale')return query.cursor?failed('CURSOR_STALE'):ok([early],{next_cursor:'next'})
   if(failure==='cursor-loop')return ok([early],{next_cursor:'loop'})
   if(failure==='page-limit')return ok(Array.from({length:5001},(_,index)=>job(`many-${index}`)),{next_cursor:'more'})
   if(failure==='malformed')return ok([{...early,progress:200}])
   throw Error('private transport diagnostic')
  }))
  await m.refresh();broken=true;m.setFilter({start:'2026-10-14',end:'2026-10-14'});await tick()
  assert.equal(m.snapshot().loading,false,failure);assert.equal(m.snapshot().error,'',failure)
  assert.deepEqual(m.snapshot().rows.map(row=>row.id),['later'],failure)
  assert.deepEqual(m.snapshot().calendarDates,['20261006','20261014'],failure)
  assert.match(m.snapshot().calendarError,/갱신 실패/,failure)
  assert.doesNotMatch(m.snapshot().calendarError,/private|날짜나 모듈/,failure)
  assert.deepEqual(m.snapshot().activeRows.map(row=>row.job_id),['waiting'],failure)
  broken=false;await m.refresh();assert.equal(m.snapshot().calendarError,'',failure)
  assert.deepEqual(m.snapshot().rows.map(row=>row.id),['later'],failure);m.dispose()
 }
})

test('failed calendar reads never show dates cached for a different module/status/mode',async()=>{
 const filtered={...job('filtered','failed','m2'),target_date:'20261020',mode:'process_index'}
 const m=new BackendHistoryModel(api(async({query})=>{
  if(query.limit===10)return ok()
  if(query.date_from)return ok([filtered])
  return query.mode==='full'?ok([job('old')]):failed('QUERY_BUDGET_EXCEEDED',503)
 }))
 await m.refresh();m.setFilter({start:'2026-10-20',end:'2026-10-20',module:'m2',status:'failed',mode:'process_index'});await tick()
 assert.equal(m.snapshot().error,'');assert.deepEqual(m.snapshot().rows.map(row=>row.id),['filtered'])
 assert.deepEqual(m.snapshot().calendarDates,[]);assert.match(m.snapshot().calendarError,/불러오기 실패/);m.dispose()
})
test('stale server cursor restarts the full collection once',async()=>{
 let starts=0;const calls=[],m=new BackendHistoryModel(api(async({query})=>{if(query.status)return ok();calls.push(query.cursor);if(!query.cursor){starts++;return ok([job(`a${starts}`)],{next_cursor:'next'})}return starts===1?failed('CURSOR_STALE'):ok([job('b')])}));await m.refresh()
 assert.deepEqual(calls,[undefined,'next',undefined,'next']);assert.deepEqual(m.snapshot().rows.map(row=>row.id),['a2','b']);assert.match(m.snapshot().notice,/목록 갱신/);m.dispose()
})
test('filter changes and disposal ignore late responses; invalid ranges do not query',async()=>{
 const old=pending();let count=0;const m=new BackendHistoryModel(api(async({query})=>query.status?ok():++count===1?old.promise:ok([job('new')])));const reading=m.refresh();await tick();m.setFilter({module:'m1'});await tick();old.resolve(ok([job('old')]));await reading;assert.equal(m.snapshot().rows[0].id,'new');m.setFilter({start:'2026-11-01',end:'2026-10-01'});await tick();assert.match(m.snapshot().error,/끝 날짜/);assert.equal(count,2);m.dispose()
})
test('live terminal observation wins over an in-flight stale queued list and marks a new result until seen',async()=>{
 const old=pending(),m=new BackendHistoryModel(api(async({query})=>query.status?ok():old.promise));m.observe(job('a','queued'));const reading=m.refresh();await tick();m.observe(job('a'));old.resolve(ok([job('a','queued')]));await reading;assert.equal(m.snapshot().rows[0].job.status,'completed');assert.deepEqual(m.snapshot().freshCompleted,['a']);assert.equal(m.hasActive(),false);m.markSeen('a');assert.deepEqual(m.snapshot().freshCompleted,[]);m.dispose()
})
test('active server jobs outside the selected filter still block admission',async()=>{
 const m=new BackendHistoryModel(api(async({query})=>query.status==='queued'?ok([job('hidden','queued','m2')]):ok()));m.setFilter({module:'m1'});await tick();assert.equal(m.snapshot().rows.length,0);assert.equal(m.hasActive(),true);m.dispose()
})
test('failed and malformed reads preserve rows and never fabricate an empty success',async()=>{
 let broken=false;const m=new BackendHistoryModel(api(async({query})=>query.status?ok():broken?ok([{...job('a'),progress:200}]):ok([job('a')])));await m.refresh();broken=true;await m.refresh();assert.equal(m.snapshot().rows[0].id,'a');assert.match(m.snapshot().error,/응답/);m.dispose()
})
test('delete is single-flight, waits for 204, then refreshes from server',async()=>{
 const wait=pending();let deleted=false,writes=0;const m=new BackendHistoryModel(api(async({query})=>query.status?ok():ok(deleted?[]:[job('a')]),async()=>{writes++;await wait.promise;deleted=true;return {ok:true,status:204,data:null}}));await m.refresh();const removing=m.remove('a');assert.equal(m.snapshot().rows.length,1);assert.equal(await m.remove('a'),false);wait.resolve();assert.equal(await removing,true);assert.equal(writes,1);assert.equal(m.snapshot().rows.length,0);assert.equal(m.snapshot().notice,'');m.dispose()
})
test('reference protections, active jobs, missing jobs and uncertain failures retain rows',async()=>{
 for(const response of [failed('RESOURCE_IN_USE',409,[{field:'job_id',reason:'ai_evidence'}]),failed('JOB_ACTIVE'),failed('RESOURCE_NOT_FOUND',404),failed('NOT_READY',503)]){
  const m=new BackendHistoryModel(api(undefined,async()=>response));await m.refresh();assert.equal(await m.remove('server-only'),false);assert.equal(m.snapshot().rows.length,1);assert.ok(m.snapshot().deleteError);m.dispose()
 }
 let writes=0;const m=new BackendHistoryModel(api(async()=>ok([job('a','queued')]),async()=>{writes++;return {ok:true,status:204,data:null}}));await m.refresh();assert.equal(await m.remove('a'),false);assert.equal(writes,0);m.dispose()
})
test('a baseline sample asks first; confirming deletes with detach_baselines, cancelling sends nothing more (-372)',async()=>{
 const named=[{field:'job_id',reason:'baseline_sample'},{field:'baseline',reason:JSON.stringify({baseline_id:'b',module_id:'m1',recipe:'RCP',process_type:'PROC',version:2})},{field:'baseline',reason:'{broken'}]
 const calls=[];let deleted=false;const m=new BackendHistoryModel(api(async({query})=>query.status?ok():ok(deleted?[]:[job('a')]),async input=>{calls.push(input);if(input.query?.detach_baselines){deleted=true;return {ok:true,status:204,data:null}}return failed('RESOURCE_IN_USE',409,named)}))
 await m.refresh();assert.equal(await m.remove('a'),false);assert.deepEqual(m.snapshot().baselineWarning,{id:'a',baselines:['RCP · PROC · v2']});assert.equal(m.snapshot().deleteError,'')
 m.cancelBaselineWarning();assert.equal(m.snapshot().baselineWarning,null);assert.equal(calls.length,1);assert.equal(m.snapshot().rows.length,1)
 assert.equal(await m.remove('a'),false);assert.equal(await m.remove('a',true),true);assert.deepEqual(calls.map(x=>x.query),[undefined,undefined,{detach_baselines:true}]);assert.equal(m.snapshot().baselineWarning,null);assert.equal(m.snapshot().rows.length,0);m.dispose()
})
test('a refused detach shows the other reason instead of asking again',async()=>{
 const m=new BackendHistoryModel(api(undefined,async()=>failed('RESOURCE_IN_USE',409,[{field:'job_id',reason:'active_ai'}])));await m.refresh();assert.equal(await m.remove('server-only',true),false);assert.equal(m.snapshot().baselineWarning,null);assert.match(m.snapshot().deleteError,/AI 처리/);m.dispose()
})
test('remount drops a pre-cleanup list response',async()=>{
 const old=pending();let calls=0;const m=new BackendHistoryModel(api(async({query})=>query.status?ok():++calls===1?old.promise:ok([job('new')])));m.initialize();m.setVisible(true);await tick();m.dispose();m.initialize();m.setVisible(true);await tick();old.resolve(ok([job('old')]));await tick();assert.equal(m.snapshot().rows[0].id,'new');assert.equal(m.snapshot().loading,false);m.dispose()
})
test('same PM on different equipment remains two module choices',async()=>{
 const m=new BackendHistoryModel(api(async({query})=>query.status?ok():ok([job('a'),job('b','completed','m2')])));await m.refresh();assert.deepEqual(m.snapshot().modules.map(x=>x.label),['EQ-A / PM1','EQ-B / PM1']);m.dispose()
})

test('active process-index jobs remain visible to admission checks with a full-mode history filter',async()=>{
 const m=new BackendHistoryModel(api(async({query})=>query.mode==='process_index'&&query.status==='queued'?ok([{...job('index-active','queued'),mode:'process_index'}]):ok()));await m.refresh();assert.equal(m.snapshot().rows.length,0);assert.equal(m.hasActive(),true);m.dispose()
})
test('late delete response after disposal does not alter a remounted model',async()=>{
 const waiting=pending();const m=new BackendHistoryModel(api(undefined,()=>waiting.promise));await m.refresh();const removing=m.remove('server-only');m.dispose();m.initialize();await m.refresh();waiting.resolve({ok:true,status:204,data:null});assert.equal(await removing,false);assert.equal(m.snapshot().rows.length,1);assert.equal(m.snapshot().deletedId,'');m.dispose()
})

test('live completion while active-status queries are pending is not overwritten by a stale list row',async()=>{
 const waiting=pending();const m=new BackendHistoryModel(api(async({query})=>query.status==='queued'&&query.mode==='full'?waiting.promise:query.status?ok():ok([job('a','queued')])));m.observe(job('a','queued'));const reading=m.refresh();await tick();m.observe(job('a'));waiting.resolve(ok());await reading;assert.equal(m.snapshot().rows[0].job.status,'completed');m.dispose()
})


test('queue lists ten per active state independently of history filters and orders by admission',async()=>{
 const calls=[],q1={...job('q1','queued','m2'),created_at:'2026-10-30T01:00:01Z'},q2={...job('q2','queued'),created_at:'2026-10-30T01:00:02Z'},running={...job('run','parsing'),progress:42}
 const m=new BackendHistoryModel(api(async({query})=>{calls.push(query);return ['queued','parsing','analyzing'].includes(query.status)?ok(query.mode==='full'?[running,q2,q1].filter(row=>row.status===query.status):[]):ok([job('done')])}))
 m.setFilter({module:'m1',status:'completed'});await tick()
 assert.deepEqual(m.snapshot().activeRows.map(row=>row.job_id),['run','q1','q2'])
 const activeCalls=calls.filter(query=>query.limit===10);assert.equal(activeCalls.length,6);assert.ok(activeCalls.every(query=>!query.module_id&&!query.date_from))
 assert.equal(m.snapshot().rows.length,1);m.dispose()
})

test('queue failures preserve last confirmed rows and retry reads without retrying cancellation',async()=>{
 let broken=false,writes=0;const q=job('queue','queued')
 const a=api(async({query})=>query.status?broken?failed('ROOT_UNAVAILABLE',503):ok(query.mode==='full'&&query.status==='queued'?[q]:[]):ok())
 a.cancelJob=async()=>{writes++;return failed('BACKEND_REQUEST_TIMEOUT',0)}
 const m=new BackendHistoryModel(a);await m.refresh();assert.equal(m.snapshot().activeRows.length,1)
 broken=true;await m.refresh();assert.equal(m.snapshot().activeRows.length,1);assert.match(m.snapshot().queueError,/확인 실패/)
 assert.equal(await m.cancel('queue'),false);assert.equal(writes,1);assert.equal(m.snapshot().activeRows.length,1);m.dispose()
})

test('queue cancellation is single-flight, confirms the server job and refreshes remaining positions',async()=>{
 const first=job('first','queued'),second={...job('second','queued'),created_at:'2026-10-30T01:00:02Z'}
 let rows=[first,second],writes=0;const waiting=pending()
 const a=api(async({query})=>query.status?ok(query.mode==='full'&&query.status==='queued'?rows:[]):ok())
 a.cancelJob=async()=>{writes++;await waiting.promise;rows=[second];return {ok:true,status:200,data:{...first,status:'cancelled'}}}
 const m=new BackendHistoryModel(a);await m.refresh();const cancelled=m.cancel('first')
 assert.equal(await m.cancel('first'),false);waiting.resolve();assert.equal(await cancelled,true)
 assert.equal(writes,1);assert.deepEqual(m.snapshot().activeRows.map(row=>row.job_id),['second']);m.dispose()
})

test('polling marks a job that moved from active to completed as new, but not stored history',async()=>{
 let completed=false;const active=job('fresh','analyzing')
 const m=new BackendHistoryModel(api(async({query})=>query.status?ok(!completed&&query.mode==='full'&&query.status==='analyzing'?[active]:[]):ok(completed?[job('fresh')]:[])))
 await m.refresh();assert.deepEqual(m.snapshot().freshCompleted,[]);completed=true;await m.refresh();assert.deepEqual(m.snapshot().freshCompleted,['fresh']);m.dispose()
 const stored=new BackendHistoryModel(api());await stored.refresh();assert.deepEqual(stored.snapshot().freshCompleted,[]);stored.dispose()
})

test('late queue status cannot resurrect a job completed while the list was pending',async()=>{
 const waiting=pending();const a=api(async({query})=>query.mode==='full'&&query.status==='queued'?waiting.promise:ok())
 const m=new BackendHistoryModel(a);m.observe(job('a','queued'));const read=m.refresh();await tick();m.observe(job('a','completed'))
 waiting.resolve(ok([job('a','queued')]));await read;assert.equal(m.snapshot().activeRows.length,0);m.dispose()
})

test('-331: the history calendar opens on this month only when it has analyses, else on the latest month with some',()=>{
 assert.equal(historyMonth(['20261007','20261009','20260930'],'2026-11'),'2026-10')
 assert.equal(historyMonth(['20261007','20261105'],'2026-11'),'2026-11')
 // -331 AI review: a date filter or a reload empties the rows; the calendar must not jump to this month meanwhile
 assert.equal(calendarMonth('','2026-10-07',[],true,'','2026-11'),'2026-10')
 assert.equal(calendarMonth('','',[],true,'2026-10','2026-11'),'2026-10')
 assert.equal(calendarMonth('','',[],false,'2026-10','2026-11'),'2026-11')
 assert.equal(calendarMonth('2026-09','2026-10-07',['20261007'],false,'2026-10','2026-11'),'2026-09')
 assert.equal(historyMonth([],'2026-11'),'2026-11')
 assert.equal(historyMonth(['bad','2026-10-07'],'2026-11'),'2026-11')
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { BackendResultModel,attribute,duration,clockTime,shortDuration,jobLogTypes,pairTimelineRows,processSubmodules,displayTime,parseTime,inWaferTile } from '../src/renderer/src/results/backend/model.ts'
const ok=data=>({ok:true,status:200,data,etag:null}),fail=(code,status=409)=>({ok:false,status,error:{code}})
const page={next_cursor:null,previous_cursor:null,provisional:false}
const job={job_id:'j1',module_id:'Module1',equipment_id:'EQ1',pm:'Module1',target_date:'20261006',profile_version:'v1',mode:'full',status:'cancelled'}
const attr={state:'missing',value:null,candidates:[]},row=(id='p1',extra={})=>({job_id:'j1',execution_id:id,execution_type:'process',parent_execution_id:null,attributes:{recipe:attr,lot:attr,wafer:attr,slot:attr},duration:{value_ms:null,method:'unavailable',reason:'missing_end'},...extra})
const event=id=>({job_id:'j1',file_id:'f1',execution_id:'p1',event:{event_id:id,source_root:'Module1',source_file:'20261006/s.log',ts:null,message:'literal <script> & spaces',line_no:1}})
const summary=()=>({job:{...job,config:{mode:'full'}},results_available:false,execution_count:0,coverage:[]})
const defer=()=>{let resolve;return {promise:new Promise(r=>resolve=r),resolve:r=>resolve(r)}}
function fixture(){const calls=[];let sourceError=false;const api={getJobSummary:async input=>{calls.push(['summary',input]);return ok(summary())},listExecutions:async input=>{calls.push(['list',input]);return ok({items:[],page})},getExecution:async input=>{calls.push(['detail',input]);return ok(row(input.path.execution_id))},getTimeline:async input=>{calls.push(['timeline',input]);return ok({items:[event('e1')],page,untimed_count:1,previous_error_event_id:'earlier',next_error_event_id:'later'})},getEvent:async input=>{calls.push(['event',input]);return ok({record:event(input.query.event_id),links:[]})},getSource:async input=>{calls.push(['source',input]);return sourceError?fail('SOURCE_MISSING',410):ok({job_id:'j1',event_id:input.query.event_id,source_root:'Module1',source_file:'20261006/s.log',state:'appended',lines:[{line_no:1,text:'raw',is_target:true}],truncated_before:false,truncated_after:false})}};return {api,calls,model:new BackendResultModel(api,job),sourceError:()=>sourceError=true}}
test('read-only initialization preserves server empty result and distinguishes nonterminal summary error',async()=>{
 const f=fixture();await f.model.initialize();assert.equal(f.model.snapshot().summary.data.results_available,false);assert.deepEqual(f.model.snapshot().executions.data.items,[]);assert.deepEqual(f.calls.map(c=>c[0]),['list','summary']);f.api.getJobSummary=async()=>fail('JOB_NOT_TERMINAL');await f.model.summary();assert.equal(f.model.snapshot().summary.data,null);assert.match(f.model.snapshot().summary.error,/종료되지/);f.model.dispose()
})
test('initial list is visible before summary finishes and expensive reads do not overlap',async()=>{
 const f=fixture(),list=defer(),totals=defer();let listPending=true,summaryCalls=0
 f.api.listExecutions=()=>list.promise
 f.api.getJobSummary=()=>{assert.equal(listPending,false);summaryCalls++;return totals.promise}
 const initializing=f.model.initialize();assert.equal(summaryCalls,0)
 listPending=false;list.resolve(ok({items:[row()],page}));await new Promise(resolve=>setImmediate(resolve))
 assert.equal(summaryCalls,1);assert.equal(f.model.snapshot().executions.data.items[0].execution_id,'p1');assert.equal(f.model.snapshot().summary.loading,true)
 totals.resolve(ok(summary()));await initializing;assert.equal(f.model.snapshot().summary.error,'');f.model.dispose()
})
test('initial list failure still allows an independent summary',async()=>{
 const f=fixture();f.api.listExecutions=async()=>fail('QUERY_BUDGET_EXCEEDED',503)
 await f.model.initialize();assert.match(f.model.snapshot().executions.error,/조회 한도/);assert.equal(f.model.snapshot().summary.data.results_available,false);f.model.dispose()
})
test('disposed initialization cannot start a delayed summary after reopening',async()=>{
 const f=fixture(),old=defer();let lists=0,summaries=0
 f.api.listExecutions=()=>++lists===1?old.promise:Promise.resolve(ok({items:[row('new')],page}))
 f.api.getJobSummary=async()=>{summaries++;return ok(summary())}
 const previous=f.model.initialize();f.model.dispose();await f.model.initialize()
 old.resolve(ok({items:[row('old')],page}));await previous
 assert.equal(summaries,1);assert.equal(f.model.snapshot().executions.data.items[0].execution_id,'new');f.model.dispose()
})
test('summary wrong job/profile is rejected rather than mixing datasets',async()=>{for(const change of [{job_id:'other'},{profile_version:'v2'},{module_id:'Module2'}]){const f=fixture();f.api.getJobSummary=async()=>ok({...summary(),job:{...summary().job,...change}});await f.model.summary();assert.equal(f.model.snapshot().summary.data,null);assert.ok(f.model.snapshot().summary.error);f.model.dispose()}})
test('list uses server filters and exact cursor, fixes process scope and clears stale selection',async()=>{
 const f=fixture();await f.model.selectExecution('p1');await f.model.list({recipe:'A/B',process_type:'POST',pairing_status:'range_cut',execution_type:'function',limit:500,cursor:'old'},'signed');assert.deepEqual(f.calls.at(-1),['list',{path:{job_id:'j1'},query:{recipe:'A/B',process_type:'POST',pairing_status:'range_cut',execution_type:'process',limit:100,cursor:'signed'}}]);assert.equal(f.model.snapshot().detail.data,null);assert.equal(f.model.snapshot().eventId,'');f.model.dispose()
})
test('list rejects duplicate IDs, foreign jobs and incorrect child parents/types',async()=>{
 for(const items of [[row(),row()],[row('p1',{job_id:'j2'})],[row('p1',{execution_type:'step'})]]){const f=fixture();f.api.listExecutions=async()=>ok({items,page});await f.model.list();assert.equal(f.model.snapshot().executions.data,null);assert.ok(f.model.snapshot().executions.error);f.model.dispose()}
 const f=fixture();await f.model.selectExecution('p1');f.api.listExecutions=async()=>ok({items:[row('child',{execution_type:'step',parent_execution_id:'other'})],page});await f.model.children();assert.ok(f.model.snapshot().children.error);f.model.dispose()
})
test('children are bounded direct requests and timeline only opens for process',async()=>{
 const f=fixture();await f.model.selectExecution('p1');assert.deepEqual(f.calls.at(-1),['list',{path:{job_id:'j1'},query:{execution_type:'step',parent_execution_id:'p1',limit:100}}]);await f.model.children('function','signed-child');assert.equal(f.calls.at(-1)[1].query.cursor,'signed-child');f.api.getExecution=async()=>ok(row('s1',{execution_type:'step',parent_execution_id:'p1'}));await f.model.selectExecution('s1');await f.model.openTimeline();assert.equal(f.calls.some(([name])=>name==='timeline'),false);f.model.dispose()
})
test('list action opens a process timeline without an unnecessary detail request',async()=>{
 const f=fixture();await f.model.openExecutionTimeline('p1');assert.deepEqual(f.calls.at(-1),['timeline',{path:{job_id:'j1'},query:{execution_id:'p1',limit:500}}]);assert.equal(f.model.snapshot().view,'timeline');assert.equal(f.model.snapshot().processId,'p1');f.model.dispose()
})
test('timeline forwards exact filters/cursors and ERROR anchors without cursor; unknown times are retained',async()=>{
 const f=fixture();await f.model.selectExecution('p1');await f.model.openTimeline();const filters={log_type:'sequence',level:'ERROR',start:'2026-10-06T00:00:00',near_errors:true};await f.model.timeline(filters,'signed-time');assert.deepEqual(f.calls.at(-1)[1],{path:{job_id:'j1'},query:{...filters,execution_id:'p1',limit:500,cursor:'signed-time'}});assert.equal(f.model.snapshot().timeline.data.untimed_count,1);assert.equal(f.model.snapshot().timeline.data.items[0].event.ts,null);f.model.dispose()
})
test('event/source are separate reads; missing raw file never replaces stored event with mock content',async()=>{
 const f=fixture();f.sourceError();await f.model.selectEvent('Module1/x:1');assert.equal(f.model.snapshot().event.data.record.event.event_id,'Module1/x:1');assert.equal(f.model.snapshot().source.data,null);assert.match(f.model.snapshot().source.error,/원문 파일/);assert.deepEqual(f.calls.at(-1)[1].query,{event_id:'Module1/x:1',before:15,after:15});f.model.dispose()
})
test('late event/source/detail requests cannot overwrite current selection or disposed model',async()=>{
 const f=fixture(),pending=defer();f.api.getEvent=()=>pending.promise;const old=f.model.selectEvent('old');f.model.backToList();pending.resolve(ok({record:event('old'),links:[]}));await old;assert.equal(f.model.snapshot().event.data,null);assert.equal(f.calls.some(([name])=>name==='source'),false);
 const p=defer();f.api.getExecution=()=>p.promise;const detail=f.model.selectExecution('p1');f.model.dispose();p.resolve(ok(row()));await detail;assert.equal(f.model.snapshot().detail.data,null)
})
test('filter change rejects late timeline; stale cursor error is not a successful empty page',async()=>{
 const f=fixture();await f.model.selectExecution('p1');const p=defer();f.api.getTimeline=()=>p.promise;const old=f.model.openTimeline();f.api.getTimeline=async()=>fail('CURSOR_STALE');await f.model.timeline({level:'WARN'});p.resolve(ok({items:[event('old')],page,untimed_count:0}));await old;assert.equal(f.model.snapshot().timeline.data,null);assert.match(f.model.snapshot().timeline.error,/목록 변경/);f.model.dispose()
})
test('late raw excerpt cannot replace a newly selected event source',async()=>{
 const f=fixture(),pending=defer();f.api.getSource=async input=>input.query.event_id==='old'?pending.promise:ok({job_id:'j1',event_id:'new',source_root:'Module1',source_file:'20261006/s.log',state:'unchanged',lines:[]});const work=f.model.selectEvent('old');await new Promise(resolve=>setTimeout(resolve,0));await f.model.selectEvent('new');pending.resolve(ok({job_id:'j1',event_id:'old',source_root:'Module1',source_file:'20261006/s.log',state:'unchanged',lines:[]}));await work;assert.equal(f.model.snapshot().source.data.event_id,'new');assert.equal(f.model.snapshot().eventId,'new');f.model.dispose()
})
test('wrong source location is rejected and invalid context limits do not send HTTP',async()=>{
 const f=fixture();await f.model.selectEvent('e1');assert.equal(f.model.snapshot().source.data.state,'appended');const n=f.calls.length;await f.model.source(16,0);await f.model.source(-1,15);assert.equal(f.calls.length,n);f.api.getSource=async()=>ok({job_id:'j1',event_id:'e1',source_root:'Other',source_file:'x',state:'unchanged'});await f.model.source(0,0);assert.equal(f.model.snapshot().source.data,null);assert.match(f.model.snapshot().source.error,/원문 위치/);f.model.dispose()
})
test('missing/conflicting attributes and unavailable/zero microsecond durations are not converted to normal values',()=>{
 assert.equal(attribute(attr),'—');assert.match(attribute({state:'conflict',value:null,candidates:[{value:'R1'},{value:'R2'}]}),/충돌: R1 \/ R2/);assert.equal(duration({value_ms:0,method:'run_end',reason:null}),'0 ms · run_end');assert.match(duration({value_ms:0.001,method:'run_end',reason:null}),/0.001/);assert.match(duration({value_ms:null,method:'unavailable',reason:'timestamp_reverse'}),/timestamp_reverse/)
})
test('-319: back returns to the screen the user came from, with its filters, then to the list',async()=>{
 const f=fixture();await f.model.initialize();f.model.showIncidents()
 await f.model.openExecutionTimeline('p1');await f.model.timeline({level:'ERROR'});await f.model.selectExecution('p1');await f.model.selectExecution('child')
 assert.deepEqual(f.model.snapshot().history.map(s=>s.view),['incidents','timeline','detail'])
 await f.model.selectExecution('child');assert.equal(f.model.snapshot().history.length,3)  // retrying the same screen adds no step
 await f.model.back();assert.equal(f.model.snapshot().view,'detail');assert.equal(f.model.snapshot().executionId,'p1')
 await f.model.back();assert.equal(f.model.snapshot().view,'timeline');assert.deepEqual(f.model.snapshot().timelineFilters,{level:'ERROR'});assert.deepEqual(f.calls.at(-1)[1].query,{level:'ERROR',execution_id:'p1',limit:500})
 await f.model.back();assert.equal(f.model.snapshot().view,'incidents');assert.deepEqual(f.model.snapshot().history,[])
 await f.model.back();assert.equal(f.model.snapshot().view,'list')
 f.model.dispose()
})
test('-405: one process\'s candidates opened from the timeline go back to it, then to the list; the menu list starts fresh',async()=>{
 const f=fixture();await f.model.initialize()
 await f.model.openExecutionTimeline('p1');await f.model.timeline({level:'ERROR'});f.model.showIncidents('p1')
 assert.equal(f.model.snapshot().incidentProcessId,'p1');assert.deepEqual(f.model.snapshot().history.map(s=>s.view),['list','timeline'])
 f.model.showIncidents('p1');assert.equal(f.model.snapshot().history.length,2)  // same screen again adds no step
 await f.model.back();assert.equal(f.model.snapshot().view,'timeline');assert.equal(f.model.snapshot().processId,'p1');assert.deepEqual(f.model.snapshot().timelineFilters,{level:'ERROR'})
 await f.model.openExecutionTimeline('p1');f.model.showIncidents('p1');await f.model.openExecutionTimeline('p1')
 await f.model.back();assert.equal(f.model.snapshot().view,'incidents');assert.equal(f.model.snapshot().incidentProcessId,'p1')  // scope survives a round trip
 await f.model.back();assert.equal(f.model.snapshot().view,'timeline')
 await f.model.back();assert.equal(f.model.snapshot().view,'list')
 f.model.showIncidents('p1');f.model.showIncidents();assert.deepEqual(f.model.snapshot().history,[])
 f.model.dispose()
})
test('-497: internal result history supports forward and a new navigation clears the future',async()=>{
 const f=fixture();await f.model.initialize();await f.model.openExecutionTimeline('p1');await f.model.selectExecution('child')
 await f.model.back();assert.equal(f.model.snapshot().view,'timeline');assert.equal(f.model.canForward(),true)
 await f.model.forward();assert.equal(f.model.snapshot().view,'detail');assert.equal(f.model.snapshot().executionId,'child');assert.equal(f.model.canForward(),false)
 await f.model.back();await f.model.openExecutionTimeline('p2');assert.equal(f.model.snapshot().processId,'p2');assert.deepEqual(f.model.snapshot().future,[])
 f.model.dispose()
})

test('-535: opening and closing source evidence leaves page back/forward history unchanged',async()=>{
 const f=fixture()
 try{
  await f.model.initialize();await f.model.openExecutionTimeline('p1');await f.model.selectExecution('child');await f.model.back()
  const before=structuredClone({history:f.model.snapshot().history,future:f.model.snapshot().future})
  await f.model.selectEvent('e1');await f.model.selectEvent('e2');f.model.clearEvidence()
  assert.deepEqual({history:f.model.snapshot().history,future:f.model.snapshot().future},before)
  assert.equal(f.model.canForward(),true)
  await f.model.forward();assert.equal(f.model.snapshot().view,'detail');assert.equal(f.model.snapshot().executionId,'child');assert.equal(f.model.snapshot().eventId,'')
 }finally{f.model.dispose()}
})
test('-497: refreshing the current result reuses read APIs and preserves back/forward history',async()=>{
 const f=fixture();await f.model.initialize();await f.model.selectExecution('p1');await f.model.back()
 assert.equal(f.model.snapshot().view,'list');assert.equal(f.model.canForward(),true)
 const before=f.calls.length;await f.model.refresh()
 assert.deepEqual(f.calls.slice(before).map(([name])=>name).sort(),['list','summary']);assert.equal(f.model.canForward(),true)
 await f.model.forward();assert.equal(f.model.snapshot().view,'detail');assert.equal(f.model.snapshot().executionId,'p1')
 f.model.dispose()
})

test('-353 list cells show the start to the second and the duration as h/m/s',()=>{
 assert.equal(clockTime('2026-10-06T00:03:00.609'),'00:03:00')
 assert.equal(clockTime('2026-10-06T18:22:41'),'18:22:41')
 assert.equal(clockTime(null),'—')
 assert.equal(shortDuration(2068310),'34m 28s')
 assert.equal(shortDuration(360600),'6m 1s')
 assert.equal(shortDuration(3723000),'1h 2m 3s')
 assert.equal(shortDuration(3600000),'1h 0m 0s')
 assert.equal(shortDuration(45200),'45s')
 assert.equal(shortDuration(101),'101ms')
 assert.equal(shortDuration(999.6),'1s')  // rounds into seconds, never "1000ms"
 assert.equal(shortDuration(null),'—')
})

test('-359 the log type filter lists the distinct types of the job files across pages',async()=>{
 const pages={'':{items:[{log_type:'sequence'},{log_type:'submodule'},{log_type:null}],page:{next_cursor:'c2',previous_cursor:null,provisional:false}},
  c2:{items:[{log_type:'alarm'},{log_type:'sequence'}],page:{next_cursor:null,previous_cursor:'c1',provisional:false}}}
 const calls=[],api={listJobFiles:async input=>{calls.push(input);return {ok:true,data:pages[input.query.cursor||'']}}}
 assert.deepEqual(await jobLogTypes(api,'j1'),['alarm','sequence','submodule'])
 assert.deepEqual(calls.map(c=>[c.path.job_id,c.query.limit,c.query.cursor]),[['j1',100,undefined],['j1',100,'c2']])
 await assert.rejects(jobLogTypes({listJobFiles:async()=>({ok:false,error:{code:'RESOURCE_NOT_FOUND'}})},'j1'),/RESOURCE_NOT_FOUND/)
 let n=0;assert.deepEqual(await jobLogTypes({listJobFiles:async()=>({ok:true,data:{items:[{log_type:`t${n++}`}],page:{next_cursor:'again'}}})},'j1',3),['t0','t1','t2'])  // page cap
})

test('-370 the submodule filter lists the distinct submodules of the process across timeline pages',async()=>{
 const ev=submodule=>({event:{submodule}})
 const pages={'':{items:[ev('FUNC_FNC_PROC'),ev('AGN_GSP'),ev(null)],page:{next_cursor:'c2'}},c2:{items:[ev('PHY_GAS01'),ev('FUNC_FNC_PROC')],page:{next_cursor:null}}}
 const calls=[],api={getTimeline:async input=>{calls.push(input);return {ok:true,data:pages[input.query.cursor||'']}}}
 assert.deepEqual(await processSubmodules(api,'j1','p1'),['AGN_GSP','FUNC_FNC_PROC','PHY_GAS01'])
 assert.deepEqual(calls.map(c=>[c.path.job_id,c.query.execution_id,c.query.limit,c.query.cursor]),[['j1','p1',500,undefined],['j1','p1',500,'c2']])
 await assert.rejects(processSubmodules({getTimeline:async()=>({ok:false,error:{code:'RESOURCE_NOT_FOUND'}})},'j1','p1'),/RESOURCE_NOT_FOUND/)
 let n=0;assert.equal((await processSubmodules({getTimeline:async()=>({ok:true,data:{items:[ev(`s${n++}`)],page:{next_cursor:'x'}}})},'j1','p1',2)).length,2)  // page cap
})

test('-371 filter times show and parse as 24h YYYY-MM-DD HH:MM:SS',()=>{
 assert.equal(displayTime('2026-10-06T13:47:54.123'),'2026-10-06 13:47:54')
 assert.equal(displayTime('2026-10-06T13:47'),'2026-10-06 13:47:00')  // the native picker drops zero seconds
 assert.equal(displayTime(undefined),'')
 assert.equal(parseTime('2026-10-06 13:47:54'),'2026-10-06T13:47:54')
 assert.equal(parseTime(' 2026-10-06T13:47 '),'2026-10-06T13:47:00')
 assert.equal(parseTime(''),undefined)  // empty clears the bound
 for(const bad of ['2026-10-06','2026-13-01 00:00:00','2026-02-30 10:00:00','2026-10-06 24:00:00','2026/10/06 10:00:00','오후 04:00'])assert.equal(parseTime(bad),null,bad)
 assert.equal(parseTime('2028-02-29 23:59:59'),'2028-02-29T23:59:59')  // leap day
})
test('-405: a sequence line that repeats a submodule line becomes that row\'s twin; the rest stay as rows in order',()=>{
 const ev=(id,log_type,message,ts='2026-10-06T18:31:39.609',extra={})=>({job_id:'j1',file_id:id,execution_id:'p1',event:{event_id:id,log_type,ts,level:'INFO',submodule:'S8',event_type:'function_end',message,source_file:`${log_type}.log`,line_no:1,...extra}})
 const rows=pairTimelineRows([
  ev('q1','sequence','End A'),ev('s1','submodule','End A'),    // sequence first, same time: paired
  ev('s2','submodule','End A'),                                 // a second identical submodule line has no twin left
  ev('q2','sequence','only in sequence'),                       // no submodule copy: stays
  ev('s3','submodule','End B'),ev('q3','sequence','End B','2026-10-06T18:31:40.000'),  // other time: not a twin
  ev('s4','submodule','End C',undefined,{level:'ERROR'}),ev('q4','sequence','End C'),  // other level: not a twin
  ev('s5','submodule','x',null),ev('q5','sequence','x',null),   // no time: never paired
 ])
 assert.deepEqual(rows.map(r=>[r.record.event.event_id,r.twin?.event.event_id??null]),[['s1','q1'],['s2',null],['q2',null],['s3',null],['q3',null],['s4',null],['q4',null],['s5',null],['q5',null]])
 assert.deepEqual(pairTimelineRows([]),[])
})

test('-582: a wafer tile filters rows by the state that tile counted, candidates included',()=>{
 const states={w1:'attention',w2:'clear',w3:'interrupted',w4:'unknown'}
 const rows=[{id:'proc1',wafer_run_id:'w1'},{id:'post1',wafer_run_id:'w1'},{id:'proc2',wafer_run_id:'w2'},{id:'proc3',wafer_run_id:'w3'},
  {id:'proc4',wafer_run_id:'w4'},{id:'post-alone',wafer_run_id:null}]
 const pick=tile=>rows.filter(row=>inWaferTile(row,tile,states)).map(row=>row.id)
 // a wafer with a candidate is '주의' even when every row ended SUCCESS and paired (was filtered as '특이사항 없음')
 assert.deepEqual(pick('warning'),['proc1','post1'])
 assert.deepEqual(pick('normal'),['proc2'])
 assert.deepEqual(pick('stopped'),['proc3'])
 assert.deepEqual(pick('all'),rows.map(row=>row.id))
 assert.deepEqual(rows.filter(row=>inWaferTile(row,'warning',undefined)),[])  // summary not loaded yet
})

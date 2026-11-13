import test from 'node:test'
import { hasIncompleteParsing } from '../src/renderer/src/results/backend/followupModel.ts'
import assert from 'node:assert/strict'
test('AI parsing warning follows stored coverage, not baseline selection',()=>{
  assert.equal(hasIncompleteParsing(undefined),false)
  assert.equal(hasIncompleteParsing([{state:'observed',stats:{partial:0,unparsed:0}}]),false)
  assert.equal(hasIncompleteParsing([{state:'observed',stats:{partial:0,unparsed:1}}]),true)
  assert.equal(hasIncompleteParsing([{state:'partial',stats:null}]),true)
  assert.equal(hasIncompleteParsing([{state:'out_of_scope',stats:null}]),false)
})
import { FollowupModel, incidentTitle, byTime, executionLabel, metricRows, sourceLabel, alarmBars, analysisFailure } from '../src/renderer/src/results/backend/followupModel.ts'
const ok=data=>({ok:true,status:200,data}),fail=code=>({ok:false,status:503,error:{code}})
const page={provisional:false,next_cursor:null,previous_cursor:null},item=id=>({job_id:'j',incident_id:id,execution_id:'p',candidate_type:'error',classification:null,title:'code candidate'}),event={job_id:'j',event:{event_id:'e',source_file:'s.log',line_no:1}},detail=id=>({incident:{...item(id),metrics:{zero:0},feedback:[]},evidence:[{role:'trigger',record:event}],latest_analysis_id:null}),analysis=(extra={})=>({job_id:'j',incident_id:'i',analysis_id:'a',status:'queued',purpose:'explanation',response:null,validation:{},...extra})
function fixture(){const calls=[];const api={listIncidents:async input=>{calls.push(input);return ok({items:[item('i')],coverage:[{state:'partial'}],page})},getIncident:async input=>ok(detail(input.path.incident_id)),listAnalyses:async()=>ok({items:[],page}),getAnalysis:async()=>ok(analysis()),createAnalysis:async()=>fail('AI_UNAVAILABLE'),cancelAnalysis:async()=>ok(analysis({status:'cancelled'}))};return {api,calls,model:new FollowupModel(api,'j',false)}}
const defer=()=>{let resolve;return {promise:new Promise(r=>resolve=r),resolve:r=>resolve(r)}}

test('-583: unclassified, search and time filters reach the server with full distribution metadata',async()=>{
 const f=fixture(),histogram={bins:[{start:'2026-10-06T18:00:00',end:'2026-10-06T18:01:00',count:126}],untimed_count:1}
 f.api.listIncidents=async input=>{f.calls.push(input);return ok({items:[item('late')],page,histogram,total_count:1,classification_counts:{all:127,unclassified:127,core_error:0,anomaly:0,related_alarm:0,reference_alarm:0}})}
 const query={classification:'unclassified',candidate_type:'error',search:'needle',start:'2026-10-06T21:00:00',end:'2026-10-06T21:01:00'}
 await f.model.list(query)
 assert.deepEqual(f.calls[0].query,{...query,limit:100})
 assert.equal(f.model.snapshot().incidents.error,'')
 assert.equal(f.model.snapshot().incidents.data.total_count,1)
 assert.deepEqual(f.model.snapshot().incidents.data.histogram,histogram)
 f.model.dispose()
})

test('-583: a late previous-filter response cannot replace the current distribution',async()=>{
 const f=fixture(),old=defer()
 f.api.listIncidents=async input=>input.query.candidate_type==='error'?old.promise:ok({items:[{...item('alarm'),candidate_type:'alarm'}],page,total_count:1,histogram:{bins:[],untimed_count:1}})
 const pending=f.model.list({candidate_type:'error'})
 await f.model.list({candidate_type:'alarm'})
 old.resolve(ok({items:[item('error')],page,total_count:127,histogram:{bins:[],untimed_count:127}}));await pending
 assert.equal(f.model.snapshot().query.candidate_type,'alarm')
 assert.equal(f.model.snapshot().incidents.data.total_count,1)
 assert.equal(f.model.snapshot().incidents.data.histogram.untimed_count,1)
 f.model.dispose()
})

test('a transient status read failure resumes polling without making another AI request',async()=>{
 const f=fixture();let reads=0,creates=0
 f.api.createAnalysis=async()=>{creates++;return ok(analysis())}
 f.api.getAnalysis=async()=>++reads===1?fail('BACKEND_PROTOCOL_ERROR'):ok(analysis({status:'failed',error_message:'AI_TIMEOUT'}))
 const model=new FollowupModel(f.api,'j',true,5)
 try{
  await model.select('i');await model.mutate('create')
  for(let n=0;n<50&&model.snapshot().analysis.data?.status!=='failed';n++)await new Promise(r=>setTimeout(r,5))
  assert.equal(model.snapshot().analysis.data?.status,'failed');assert.equal(reads,2);assert.equal(creates,1)
 }finally{model.dispose()}
})

test('status read retries stop after three retries and selection clears them',async()=>{
 const f=fixture();let reads=0
 f.api.createAnalysis=async()=>ok(analysis())
 f.api.getAnalysis=async()=>{reads++;return fail('BACKEND_PROTOCOL_ERROR')}
 const model=new FollowupModel(f.api,'j',true,2)
 try{
  await model.select('i');await model.mutate('create')
  for(let n=0;n<50&&reads<4;n++)await new Promise(r=>setTimeout(r,5))
  await new Promise(r=>setTimeout(r,30));assert.equal(reads,4)
  await model.select('other');await new Promise(r=>setTimeout(r,30));assert.equal(reads,4)
 }finally{model.dispose()}
})
test('AI input failures distinguish unclassified anchors from ambiguous incidents',()=>{
 const prefix='AI_INPUT_INVALID: 로그의 필수 시각·소속 또는 사건 연결을 확인하지 못해 분석 입력을 만들 수 없습니다. '
 assert.match(analysisFailure(prefix+'INCIDENT_ANCHOR_NOT_CLASSIFIED: missing'),/AI 사건 후보로 분류 안 됨/)
 assert.match(analysisFailure(prefix+'INCIDENT_ANCHOR_AMBIGUOUS: duplicate'),/여러 사건 후보에 연결됨/)
 assert.match(analysisFailure(prefix+'timestamp missing'),/근거 시각 확인 실패/)
})
test('real incident filters and opaque cursors, partial coverage and null classification preserved; no AI auto-call',async()=>{const f=fixture();await f.model.list({execution_id:'p',candidate_type:'error'},'opaque');assert.deepEqual(f.calls[0].query,{execution_id:'p',candidate_type:'error',limit:100,cursor:'opaque'});assert.equal(f.model.snapshot().incidents.data.items[0].classification,null);await f.model.select('i');assert.equal(f.model.snapshot().incident.data.incident.metrics.zero,0);assert.equal(f.model.snapshot().analyses.data.items.length,0)})
test('opening a process-scoped anomaly view requests incidents for that process',async()=>{const f=fixture();await f.model.initialize({execution_id:'p'});assert.equal(f.calls[0].query.execution_id,'p');assert.equal(f.model.snapshot().query.execution_id,'p')})
test('empty/no-files and stale cursor errors never become a normal analysis',async()=>{const f=fixture();f.api.listIncidents=async()=>ok({items:[],coverage:[{state:'no_files'}],page});await f.model.list();assert.equal(f.model.snapshot().incidents.data.coverage[0].state,'no_files');f.api.listIncidents=async()=>fail('CURSOR_STALE');await f.model.list();assert.equal(f.model.snapshot().incidents.data,null);assert.match(f.model.snapshot().incidents.error,/목록 변경됨/)})
test('foreign incidents, duplicate IDs and wrong-filter response rejected',async()=>{for(const items of [[{...item('i'),job_id:'other'}],[item('i'),item('i')],[{...item('i'),candidate_type:'alarm'}]]){const f=fixture();f.api.listIncidents=async()=>ok({items,coverage:[],page});await f.model.list({candidate_type:'error'});assert.equal(f.model.snapshot().incidents.data,null);assert.ok(f.model.snapshot().incidents.error)}})
test('late incident/detail/history and disposed responses cannot replace new selection',async()=>{const f=fixture(),d=defer();f.api.getIncident=()=>d.promise;const wait=f.model.select('old');await f.model.list();d.resolve(ok(detail('old')));await wait;assert.equal(f.model.snapshot().incident.data,null);assert.equal(f.model.snapshot().incidentId,'');const d2=defer();f.api.listIncidents=()=>d2.promise;const pending=f.model.list();f.model.dispose();d2.resolve(ok({items:[item('i')],coverage:[],page}));await pending;assert.equal(f.model.snapshot().incidents.data,null)})
test('explicit AI unavailable failures retain incident and do not fabricate an accepted request',async()=>{for(const code of ['AI_UNAVAILABLE','ANALYSIS_IN_PROGRESS','TOKEN_BUDGET_EXCEEDED']){const f=fixture();f.api.createAnalysis=async()=>fail(code);await f.model.select('i');await f.model.mutate('create','selection');assert.ok(f.model.snapshot().actionError);assert.equal(f.model.snapshot().analysis.data,null);assert.equal(f.model.snapshot().incidentId,'i')}})
test('duplicate mutations suppressed; accepted queued is not completed; terminal cancel race follows server',async()=>{const f=fixture(),d=defer();let calls=0;f.api.createAnalysis=()=>{calls++;return d.promise};await f.model.select('i');const wait=f.model.mutate('create');await f.model.mutate('create');assert.equal(calls,1);d.resolve(ok(analysis()));await wait;assert.equal(f.model.snapshot().analysis.data.status,'queued');await f.model.mutate('cancel');assert.equal(f.model.snapshot().analysis.data.status,'cancelled');assert.equal(f.model.snapshot().working,false)})
test('queued AI analysis is polled automatically and polling stops after completion or failure',async()=>{
 const response={evidence:[{job_id:'j',event_id:'e'}],observed_facts:[],suspected_points:[],selection_evidence_refs:[]}
 const validation={schema:'passed',citations:'passed',numbers:'passed',claims:'passed',evidence_version:'evidence-v1'}
 for(const terminal of ['completed','failed']){
  const f=fixture();let calls=0
  f.api.createAnalysis=async()=>ok(analysis())
  f.api.getAnalysis=async()=>ok(analysis({status:++calls>=2?terminal:'queued',...(terminal==='completed'&&calls>=2?{response,validation}:{})}))
  const model=new FollowupModel(f.api,'j',true,10)
  try{
   await model.select('i');await model.mutate('create')
   for(let i=0;i<30&&model.snapshot().analysis.data?.status!==terminal;i++)await new Promise(resolve=>setTimeout(resolve,10))
   assert.equal(model.snapshot().analysis.data?.status,terminal)
   if(terminal==='completed')assert.deepEqual(model.snapshot().analysis.data.response,response)
   const completedCalls=calls
   await new Promise(resolve=>setTimeout(resolve,30))
   assert.equal(calls,completedCalls)
  }finally{model.dispose()}
 }
})
test('reopening an incident loads its latest completed explanation without starting AI',async()=>{
 const f=fixture(),response={evidence:[{job_id:'j',event_id:'e'}],observed_facts:[],suspected_points:[],selection_evidence_refs:[]}
 const validation={schema:'passed',citations:'passed',numbers:'passed',claims:'passed',evidence_version:'evidence-v1'}
 let reads=0,creates=0
 f.api.listAnalyses=async()=>ok({items:[analysis({status:'completed'})],page})
 f.api.getAnalysis=async()=>{reads++;return ok(analysis({status:'completed',response,validation}))}
 f.api.createAnalysis=async()=>{creates++;return ok(analysis())}
 await f.model.select('i')
 assert.equal(f.model.snapshot().analysis.data?.status,'completed')
 assert.equal(reads,1)
 assert.equal(creates,0)
})
test('wrong AI scope, failed response bodies and unvalidated completed content are not rendered',async()=>{for(const a of [analysis({incident_id:'other'}),analysis({status:'failed',response:{}}),analysis({status:'completed',response:{},validation:{schema:'failed'}})]){const f=fixture();await f.model.select('i');f.api.getAnalysis=async()=>ok(a);await f.model.analysis('a');assert.equal(f.model.snapshot().analysis.data,null);assert.ok(f.model.snapshot().analysis.error)}})
test('late AI response after disposal is ignored and reinitialize works for StrictMode',async()=>{const f=fixture(),d=defer();await f.model.select('i');f.api.createAnalysis=()=>d.promise;const wait=f.model.mutate('create');f.model.dispose();d.resolve(ok(analysis()));await wait;assert.equal(f.model.snapshot().analysis.data,null);await f.model.initialize();assert.equal(f.model.snapshot().working,false);assert.ok(f.model.snapshot().incidents.data)})

test('cleared optional filters are omitted from typed IPC requests',async()=>{const f=fixture();await f.model.list({execution_id:undefined,candidate_type:undefined});assert.deepEqual(f.calls[0].query,{limit:100})})

test('completed AI requires current provenance checks; legacy or failed validation stays hidden',async()=>{
 const response={evidence:[{job_id:'j',event_id:'e'}],observed_facts:[{text:'stored observation',evidence_refs:[{job_id:'j',event_id:'e'}]}],suspected_points:[],selection_evidence_refs:[]}
 const validation={schema:'passed',citations:'passed',numbers:'passed',claims:'passed',evidence_version:'evidence-v1'}
 for(const patch of [{}, {numbers:'failed'}, {claims:'not_checked'}, {evidence_version:'legacy'}]){
  const f=fixture();await f.model.select('i');f.api.getAnalysis=async()=>ok(analysis({status:'completed',response,validation:{...validation,...patch}}));await f.model.analysis('a')
  assert.equal(!!f.model.snapshot().analysis.data,Object.keys(patch).length===0)
 }
})

test('Toby response retains multiple candidates and rejects invalid roles or foreign sources',async()=>{
 const t={incident_kind:'ABORTED_EXECUTION',primary_event_id:'e',first_observed_signal_id:'e',last_observed_event_id:null,
  sources:[{job_id:'j',event_id:'e'}],abort_observation_event_ids:[],parallel_context_event_ids:[],
  findings:[{event_id:'e',evidence_event_ids:['e']}],cause_candidates:[{lead_event_id:'e',supporting_event_ids:['e'],counter_event_ids:[]},{lead_event_id:'e',supporting_event_ids:[],counter_event_ids:[]}]}
 const validation={schema:'passed',citations:'passed',roles:'passed',sources:'passed',evidence_version:'toby-v1',claims:'not_checked',numbers:'not_checked'}
 for(const change of [null,'missing_source','bad_counter','bad_parallel','bad_metric','bad_explanation','closed_tail','foreign','failed_validation']){
  const data=structuredClone(t), report={...validation}
  if(change==='missing_source')data.cause_candidates[0].lead_event_id='unknown'
  if(change==='bad_counter')data.findings[0].counter_event_ids=['unknown']
  if(change==='bad_parallel')data.parallel_assessments=[{signal_event_ids:['e'],supporting_event_ids:[],counter_event_ids:['unknown']}]
  if(change==='bad_metric')data.selected_observation={evidence_event_ids:['e'],metrics:[{evidence_event_ids:['unknown']}],explanations:[]}
  if(change==='bad_explanation')data.selected_observation={evidence_event_ids:['e'],metrics:[],explanations:[{supporting_event_ids:['unknown'],counter_event_ids:[]}]}
  if(change==='closed_tail')data.last_observed_event_id='e'
  if(change==='foreign')data.sources[0].job_id='other'
  if(change==='failed_validation')report.roles='failed'
  const f=fixture();await f.model.select('i')
  f.api.getAnalysis=async()=>ok(analysis({status:'completed',response:{engine:'toby',toby:data},validation:report}))
  await f.model.analysis('a')
  assert.equal(Boolean(f.model.snapshot().analysis.data),change===null)
  if(change===null)assert.equal(f.model.snapshot().analysis.data.response.toby.cause_candidates.length,2)
 }
})
test('-326: readable incident labels — no type prefix, no internal execution id, time-ordered evidence, metric rows',()=>{
 assert.equal(incidentTitle('alarm: [ACT][0164034][PM1]'),'[ACT][0164034][PM1]');assert.equal(incidentTitle('structure: End mode'),'End mode');assert.equal(incidentTitle('Sensor: alarm: x'),'Sensor: alarm: x')
 const row=(ts,file,line)=>({record:{event:{ts,source_file:file,line_no:line}}})
 assert.deepEqual(byTime([row('2026-10-06T10:55:00','a.log',1),row(null,'z.log',1),row('2026-10-06T10:51:00','b.log',9),row('2026-10-06T10:51:00','a.log',3)]).map(r=>`${r.record.event.source_file}:${r.record.event.line_no}`),['a.log:3','b.log:9','a.log:1','z.log:1'])
 const confirmed=value=>({state:'confirmed',value,candidates:[]}),missing={state:'missing',value:null,candidates:[]}
 const exec=(extra)=>({execution_id:'process:Module1%2F20261006%2FPM1%2FF.log:10',execution_type:'process',process_type:'PROC',name:null,step_no:null,attributes:{recipe:confirmed('TEST_RCP_01'),lot:missing,wafer:missing,slot:missing,process_key:confirmed('LOT1_PJ1@261006105154')},...extra})
 assert.equal(executionLabel(exec()),'LOT1_PJ1@261006105154 · PROC · TEST_RCP_01')
 assert.equal(executionLabel(exec({execution_type:'function',name:'FUNCTION28',process_type:null})),'Function FUNCTION28')
 assert.equal(executionLabel(null),null);assert.doesNotMatch(executionLabel(exec({attributes:{recipe:missing,lot:missing,wafer:missing,slot:missing,process_key:missing}})),/process:|%2F/)
 assert.deepEqual(metricRows({rule_id:'process_aborted',selection:{tier:1},items:[{metric_key:'execution.silence',value:900100,unit:'ms',null_reason:null},{metric_key:'alarm.window_count',value:null,unit:'count',null_reason:'alarm_not_observed'},{metric_key:'repeat.count',value:3,unit:'count'}]}),[['마지막 기록 뒤 공백','900.1초'],['같은 시간대 알람 수','알람 로그 없음'],['반복 수','3건']])
 assert.deepEqual(metricRows({zero:0}),[]);assert.equal(sourceLabel({submodule:null,log_type:'alarm'}),'알람 로그');assert.equal(sourceLabel({submodule:'Submodule3',log_type:'submodule'}),'Submodule3')
})
test('selected execution labels drop stale replies; AI has no settings switch',async()=>{
 const f=fixture();f.api.getSettings=async()=>ok({defaults:{}})
 let resolve;f.api.getExecution=input=>new Promise(r=>resolve=()=>r(ok({job_id:'j',execution_id:input.path.execution_id,execution_type:'process',process_type:'POST',name:null,step_no:null,attributes:{recipe:{state:'missing',value:null,candidates:[]},process_key:{state:'confirmed',value:'PJ1@261006012645',candidates:[]}}})))
 await f.model.initialize();await new Promise(r=>setTimeout(r,0));assert.equal('aiEnabled' in f.model.snapshot(),false)
 await f.model.select('i');assert.equal(f.model.snapshot().execution,null);resolve();await new Promise(r=>setTimeout(r,0))
 assert.equal(executionLabel(f.model.snapshot().execution),'PJ1@261006012645 · POST')
 const pending=f.api.getExecution;let late;f.api.getExecution=input=>new Promise(r=>late=()=>r(ok({job_id:'j',execution_id:input.path.execution_id,execution_type:'process',process_type:'PROC',name:null,step_no:null,attributes:{recipe:{state:'missing',value:null,candidates:[]},process_key:{state:'confirmed',value:'OLD',candidates:[]}}})))
 await f.model.select('i');f.api.getExecution=pending;await f.model.select('i');resolve();await new Promise(r=>setTimeout(r,0));late();await new Promise(r=>setTimeout(r,0))
 assert.equal(executionLabel(f.model.snapshot().execution),'PJ1@261006012645 · POST')  // the earlier selection's late reply never wins
 const g=fixture();await g.model.initialize();assert.equal('aiEnabled' in g.model.snapshot(),false)
})

test('-326: alarm minutes that would overlap share one bar and keep their total and range',()=>{
 const m=minute=>`2026-10-06T${minute}:00`,bin=(a,b,count)=>({start:m(a),end:m(b),count})
 const bars=alarmBars([bin('00:00','00:01',1),bin('00:05','00:06',2),bin('12:00','12:01',1),bin('23:58','23:59',3)],60)  // slot = 24 min
 assert.deepEqual(bars.map(b=>[b.start.slice(11,16),b.end.slice(11,16),b.count]),[['00:00','00:06',3],['12:00','12:01',1],['23:58','23:59',3]])
 assert.deepEqual(alarmBars([],60),[])
})


const executionRow=(id,type,parent=null)=>({job_id:'j',execution_id:id,execution_type:type,parent_execution_id:parent})
const settleTimeline=async model=>{for(let n=0;n<50&&model.snapshot().timelineProcess.loading;n++)await new Promise(resolve=>setImmediate(resolve));assert.equal(model.snapshot().timelineProcess.loading,false)}
test('incident timeline follows Function and Step parents to a process, retaining the incident label',async()=>{
 const f=fixture(),seen=[]
 f.api.getIncident=async()=>ok({...detail('i'),incident:{...item('i'),execution_id:'fn'}})
 const rows={fn:executionRow('fn','function','step'),step:executionRow('step','step','p'),p:executionRow('p','process')}
 f.api.getExecution=async input=>{seen.push(input.path.execution_id);return ok(rows[input.path.execution_id])}
 await f.model.select('i');await settleTimeline(f.model)
 assert.deepEqual(seen,['fn','step','p']);assert.equal(f.model.snapshot().execution.execution_id,'fn');assert.equal(f.model.snapshot().timelineProcess.data.execution_id,'p');f.model.dispose()
})
test('orphan executions and missing execution references explain why a process timeline is unavailable',async()=>{
 for(const id of ['fn',null]){
  const f=fixture();f.api.getIncident=async()=>ok({...detail('i'),incident:{...item('i'),execution_id:id}})
  f.api.getExecution=async()=>ok(executionRow('fn','function'))
  await f.model.select('i');await settleTimeline(f.model)
  assert.equal(f.model.snapshot().timelineProcess.data,null);assert.match(f.model.snapshot().timelineProcess.error,/공정 미연결/);f.model.dispose()
 }
})
test('invalid, cyclic, missing and foreign parent chains never become a timeline target',async()=>{
 for(const kind of ['cycle','foreign','missing','deep']){
  const f=fixture();let calls=0
  f.api.getExecution=async input=>{calls++;const id=input.path.execution_id;return kind==='missing'?fail('RESOURCE_NOT_FOUND'):ok({...executionRow(id,'step',kind==='deep'?id+'x':id),...(kind==='foreign'?{job_id:'other'}:{})})}
  await f.model.select('i');await settleTimeline(f.model)
  assert.equal(f.model.snapshot().timelineProcess.data,null);assert.ok(f.model.snapshot().timelineProcess.error);assert.ok(calls<=32);f.model.dispose()
 }
})
test('late parent lookup cannot change a newly selected incident, cleared list or disposed screen',async()=>{
 for(const destination of ['incident','list','dispose']){
  const f=fixture(),pending=defer();let calls=0
  f.api.getExecution=async input=>++calls===1?pending.promise:ok(executionRow(input.path.execution_id,'process'))
  await f.model.select('old')
  if(destination==='incident')await f.model.select('new');else if(destination==='list')await f.model.list();else f.model.dispose()
  pending.resolve(ok(executionRow('p','function','old-parent')));await new Promise(resolve=>setImmediate(resolve))
  assert.equal(calls,destination==='incident'?2:1)
  if(destination==='incident')assert.equal(f.model.snapshot().timelineProcess.data.execution_id,'p')
  else if(destination==='list')assert.equal(f.model.snapshot().timelineProcess.data,null)
  f.model.dispose()
 }
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { FollowupModel } from '../src/renderer/src/results/backend/followupModel.ts'
const ok=data=>({ok:true,status:200,data}),fail=code=>({ok:false,status:503,error:{code}})
const page={provisional:false,next_cursor:null,previous_cursor:null},item=id=>({job_id:'j',incident_id:id,execution_id:'p',candidate_type:'error',classification:null,title:'code candidate'}),event={job_id:'j',event:{event_id:'e',source_file:'s.log',line_no:1}},detail=id=>({incident:{...item(id),metrics:{zero:0},feedback:[]},evidence:[{role:'trigger',record:event}],latest_analysis_id:null}),analysis=(extra={})=>({job_id:'j',incident_id:'i',analysis_id:'a',status:'queued',purpose:'explanation',response:null,validation:{},...extra})
function fixture(){const calls=[];const api={listIncidents:async input=>{calls.push(input);return ok({items:[item('i')],coverage:[{state:'partial'}],page})},getIncident:async input=>ok(detail(input.path.incident_id)),listAnalyses:async()=>ok({items:[],page}),getAnalysis:async()=>ok(analysis()),createAnalysis:async()=>fail('AI_UNAVAILABLE'),cancelAnalysis:async()=>ok(analysis({status:'cancelled'}))};return {api,calls,model:new FollowupModel(api,'j',false)}}
const defer=()=>{let resolve;return {promise:new Promise(r=>resolve=r),resolve:r=>resolve(r)}}
test('real incident filters and opaque cursors, partial coverage and null classification preserved; no AI auto-call',async()=>{const f=fixture();await f.model.list({execution_id:'p',candidate_type:'error'},'opaque');assert.deepEqual(f.calls[0].query,{execution_id:'p',candidate_type:'error',limit:100,cursor:'opaque'});assert.equal(f.model.snapshot().incidents.data.items[0].classification,null);await f.model.select('i');assert.equal(f.model.snapshot().incident.data.incident.metrics.zero,0);assert.equal(f.model.snapshot().analyses.data.items.length,0)})
test('empty/no-files and stale cursor errors never become a normal analysis',async()=>{const f=fixture();f.api.listIncidents=async()=>ok({items:[],coverage:[{state:'no_files'}],page});await f.model.list();assert.equal(f.model.snapshot().incidents.data.coverage[0].state,'no_files');f.api.listIncidents=async()=>fail('CURSOR_STALE');await f.model.list();assert.equal(f.model.snapshot().incidents.data,null);assert.match(f.model.snapshot().incidents.error,/첫 페이지/)})
test('foreign incidents, duplicate IDs and wrong-filter response rejected',async()=>{for(const items of [[{...item('i'),job_id:'other'}],[item('i'),item('i')],[{...item('i'),candidate_type:'alarm'}]]){const f=fixture();f.api.listIncidents=async()=>ok({items,coverage:[],page});await f.model.list({candidate_type:'error'});assert.equal(f.model.snapshot().incidents.data,null);assert.ok(f.model.snapshot().incidents.error)}})
test('late incident/detail/history and disposed responses cannot replace new selection',async()=>{const f=fixture(),d=defer();f.api.getIncident=()=>d.promise;const wait=f.model.select('old');await f.model.list();d.resolve(ok(detail('old')));await wait;assert.equal(f.model.snapshot().incident.data,null);assert.equal(f.model.snapshot().incidentId,'');const d2=defer();f.api.listIncidents=()=>d2.promise;const pending=f.model.list();f.model.dispose();d2.resolve(ok({items:[item('i')],coverage:[],page}));await pending;assert.equal(f.model.snapshot().incidents.data,null)})
test('explicit AI unavailable/disabled failures retain incident and do not fabricate an accepted request',async()=>{for(const code of ['AI_UNAVAILABLE','AI_DISABLED','ANALYSIS_IN_PROGRESS','TOKEN_BUDGET_EXCEEDED']){const f=fixture();f.api.createAnalysis=async()=>fail(code);await f.model.select('i');await f.model.mutate('create','selection');assert.ok(f.model.snapshot().actionError);assert.equal(f.model.snapshot().analysis.data,null);assert.equal(f.model.snapshot().incidentId,'i')}})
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
 for(const change of [null,'missing_source','bad_counter','bad_parallel','closed_tail','foreign','failed_validation']){
  const data=structuredClone(t), report={...validation}
  if(change==='missing_source')data.cause_candidates[0].lead_event_id='unknown'
  if(change==='bad_counter')data.findings[0].counter_event_ids=['unknown']
  if(change==='bad_parallel')data.parallel_assessments=[{signal_event_ids:['e'],supporting_event_ids:[],counter_event_ids:['unknown']}]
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

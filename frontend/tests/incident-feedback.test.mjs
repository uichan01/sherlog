import test from 'node:test'
import assert from 'node:assert/strict'
import { IncidentFeedbackModel } from '../src/renderer/src/results/backend/feedbackModel.ts'
const ok = data => ({ok:true,status:200,data})
const fail = code => ({ok:false,status:409,error:{code}})
const entry = (action='confirmed',note=null,created_at='2026-11-02T05:00:00Z') => ({action,note,analysis_id:null,before:null,after:null,created_at})
const detail = (feedback=[]) => ({incident:{job_id:'j',incident_id:'i',feedback}})
const deferred = () => {let resolve;return {promise:new Promise(done=>resolve=done),resolve:value=>resolve(value)}}
function fixture(status='completed') {
  const calls=[], rows=[]
  const api={getJob:async()=>ok({job_id:'j',status}),getIncident:async()=>ok(detail(structuredClone(rows))),appendFeedback:async input=>{calls.push(input);const row=entry(input.body.action,input.body.note??null);if(!rows.some(x=>JSON.stringify(x)===JSON.stringify(row)))rows.push(row);return ok(row)}}
  const model=new IncidentFeedbackModel(api,'j','i')
  return {api,model,rows,calls}
}
test('terminal jobs allow judgments; POST is scoped and followed by authoritative detail, without AI fields',async()=>{
  for(const status of ['completed','failed','cancelled']){
    const f=fixture(status);await f.model.initialize();assert.equal(f.model.canWrite(),true);f.model.setNote('unsent draft')
    assert.equal(await f.model.save('confirmed'),true);assert.deepEqual(f.calls,[{path:{job_id:'j',incident_id:'i'},body:{action:'confirmed'}}]);assert.equal(f.model.snapshot().feedback[0].created_at,'2026-11-02T05:00:00Z');assert.equal(f.model.snapshot().note,'unsent draft')
    assert.equal(await f.model.save('irrelevant'),true);assert.equal(f.model.snapshot().feedback.length,2)
  }
})
test('active or unverified jobs never submit, while terminal race rejection keeps draft and requires refresh',async()=>{
  for(const status of ['queued','parsing','analyzing']){const f=fixture(status);await f.model.initialize();assert.equal(await f.model.save('confirmed'),false);assert.equal(f.calls.length,0)}
  const f=fixture();assert.equal(await f.model.save('confirmed'),false);await f.model.initialize();f.model.setNote('keep');f.api.appendFeedback=async()=>fail('JOB_ACTIVE');assert.equal(await f.model.save('note'),false);assert.equal(f.model.canWrite(),false);assert.match(f.model.snapshot().error,/분석 중/);assert.equal(f.model.snapshot().note,'keep')
})
test('blank and oversized memos do not write; trimmed note is cleared only after verified persistence',async()=>{
  const f=fixture();await f.model.initialize()
  for(const note of ['', ' \n ', 'x'.repeat(2001)]){f.model.setNote(note);assert.equal(await f.model.save('note'),false);assert.ok(f.model.snapshot().noteError)}
  assert.equal(f.calls.length,0);f.model.setNote('  <script>literal</script>\nsecond line  ');assert.equal(await f.model.save('note'),true);assert.equal(f.calls[0].body.note,'<script>literal</script>\nsecond line');assert.equal(f.model.snapshot().note,'')
})
test('saving blocks duplicate click and editing; failure never adds local history and retry is explicit',async()=>{
  const f=fixture(),d=deferred();await f.model.initialize();f.model.setNote('keep');let count=0;f.api.appendFeedback=()=>{count++;return d.promise}
  const pending=f.model.save('note');assert.equal(await f.model.save('confirmed'),false);f.model.setNote('changed');assert.equal(f.model.snapshot().note,'keep');d.resolve(fail('BACKEND_NOT_READY'));assert.equal(await pending,false);assert.equal(count,1);assert.equal(f.model.snapshot().feedback.length,0);assert.equal(await f.model.save('note'),false);await f.model.refresh();assert.equal(f.model.canWrite(),true);assert.equal(f.model.snapshot().note,'keep');assert.equal(count,1)
})
test('2000-character contract counts Unicode code points like the server, including existing emoji notes',async()=>{
  const f=fixture();f.rows.push(entry('note','😀'.repeat(2000)));await f.model.initialize();assert.equal(f.model.canWrite(),true)
  f.model.setNote('😀'.repeat(2001));assert.equal(await f.model.save('note'),false);assert.equal(f.calls.length,0)
  f.model.setNote('😀'.repeat(2000));assert.equal(await f.model.save('note'),true);assert.equal([...f.calls[0].body.note].length,2000)
})
test('successful POST with failed detail lookup is not claimed as verified, and saved draft survives reconciliation',async()=>{
  const f=fixture();await f.model.initialize();f.model.setNote('saved once');f.api.getIncident=async()=>fail('QUERY_BUDGET_EXCEEDED');assert.equal(await f.model.save('note'),false);assert.equal(f.calls.length,1);assert.equal(f.rows.length,1);assert.equal(f.model.snapshot().feedback.length,0);assert.equal(f.model.snapshot().note,'saved once');assert.match(f.model.snapshot().error,/이력 확인 실패/);assert.equal(f.model.canWrite(),false)
  f.api.getIncident=async()=>ok(detail(f.rows));await f.model.refresh();assert.equal(f.model.snapshot().feedback.length,1);assert.equal(f.model.snapshot().note,'saved once');assert.equal(f.calls.length,1)
})
test('wrong action, note, timestamp or AI provenance in append reply is rejected before rendering success',async()=>{
  for(const patch of [{action:'irrelevant'},{note:'unexpected'},{created_at:'invalid'},{analysis_id:'ai'},{before:'core_error'},{after:'anomaly'}]){const f=fixture();await f.model.initialize();f.api.appendFeedback=async()=>ok({...entry(),...patch});assert.equal(await f.model.save('confirmed'),false);assert.equal(f.model.snapshot().feedback.length,0);assert.equal(f.model.snapshot().notice,'');assert.equal(f.model.canWrite(),false)}
})
test('unrelated detail/empty or stale stored history after POST does not admit success',async()=>{
  for(const response of [{...detail(),incident:{job_id:'other',incident_id:'i',feedback:[]}},detail(),detail([entry('irrelevant')])]){const f=fixture();await f.model.initialize();f.api.getIncident=async()=>ok(response);assert.equal(await f.model.save('confirmed'),false);assert.equal(f.model.snapshot().feedback.length,0);assert.equal(f.model.snapshot().notice,'')}
})
test('read errors preserve previous feedback and draft, and unknown/foreign job or incident blocks input',async()=>{
  const f=fixture();f.rows.push(entry());await f.model.initialize();f.model.setNote('keep');f.api.getIncident=async()=>fail('RESOURCE_NOT_FOUND');await f.model.refresh();assert.equal(f.model.snapshot().feedback.length,1);assert.equal(f.model.snapshot().note,'keep');assert.equal(f.model.canWrite(),false)
  for(const job of [{job_id:'other',status:'completed'},{job_id:'j',status:'unknown'}]){const f=fixture();f.api.getJob=async()=>ok(job);await f.model.initialize();assert.equal(f.model.canWrite(),false);assert.ok(f.model.snapshot().error)}
})
test('disposal ignores late initial reads and writes; StrictMode reinitialize reads current server history',async()=>{
  const f=fixture(),d=deferred();f.api.getIncident=()=>d.promise;const initial=f.model.initialize();f.model.dispose();d.resolve(ok(detail([entry()])));await initial;assert.equal(f.model.snapshot().feedback.length,0)
  f.api.getIncident=async()=>ok(detail());await f.model.initialize();const post=deferred();f.api.appendFeedback=()=>post.promise;const pending=f.model.save('confirmed');f.model.dispose();post.resolve(ok(entry()));await pending;assert.equal(f.model.snapshot().feedback.length,0);assert.equal(f.model.snapshot().notice,'');await f.model.initialize();assert.equal(f.model.canWrite(),true)
})
test('server deduplication stays authoritative and existing classification overrides remain unchanged',async()=>{
  const f=fixture();const override={...entry('classification_override'),analysis_id:'old-ai',before:'core_error',after:'reference_alarm'};f.rows.push(override);await f.model.initialize();await f.model.save('confirmed');await f.model.save('confirmed');assert.equal(f.calls.length,2);assert.equal(f.model.snapshot().feedback.length,2);assert.deepEqual(f.model.snapshot().feedback[0],override)
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { BackendJobModel, allAdmitted } from '../src/renderer/src/analysis-progress/backend/model.ts'

const ok=data=>({ok:true,status:200,etag:null,data})
const fail=(status,code,details=[])=>({ok:false,status,error:{code,message:code,details}})
const root={path_template:'C:\\synthetic\\{날짜}',source_type:'SYNTHETIC',masking_scope:'test only'}
const choice={source:'backend',logs:{dataSource:'backend',moduleId:'Module1',date:'20261015',resolvedPath:'C:\\synthetic\\20261015'},profile_version:'opaque/profile:1',allow_alarm_unavailable:true,validation:{roots:{Module1:root}}}
const job=(change={})=>({job_id:'job-1',module_id:'Module1',equipment_id:'EQ1',pm:'Module1',target_date:'20261015',profile_version:choice.profile_version,mode:'full',status:'queued',stage:'awaiting_executor',progress:0,created_at:'2026-10-28T00:00:00Z',started_at:null,finished_at:null,files_done:null,files_total:null,lines_read:null,has_issues:false,...change})
const page={items:[],page:{next_cursor:null,previous_cursor:null,provisional:true}}
const defer=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}}
const tick=()=>new Promise(r=>setTimeout(r,0))

test('batch sends date-ordered requests once, retains success and classifies duplicate/full/other failures',async()=>{
 const f=fixture();const selected={...structuredClone(choice),logs:{...choice.logs,dates:['20261018','20261015','20261017','20261016']},baselines:[{recipe:'R',process_type:'PROC',baseline_id:'b'}]}
 const model=new BackendJobModel(f.api,selected,'',false),sent=[]
 f.api.createJob=async({body})=>{sent.push(body);if(body.target_date==='20261016')return fail(409,'JOB_IN_PROGRESS',[{field:'job_id',reason:'existing'}]);if(body.target_date==='20261017')return fail(503,'BUSY');if(body.target_date==='20261018')return fail(422,'VALIDATION_ERROR');return ok(job())}
 await model.submit(true);await model.submit(true)
 assert.deepEqual(sent.map(b=>b.target_date),['20261015','20261016','20261017','20261018'])
 for(const body of sent){assert.equal(body.module_id,choice.logs.moduleId);assert.equal(body.profile_version,choice.profile_version);assert.deepEqual(body.baselines,selected.baselines)}
 assert.deepEqual(model.snapshot().batchResults.map(row=>row.outcome),['accepted','duplicate','full','failed'])
 assert.equal(model.snapshot().batchResults[1].jobId,'existing');assert.equal(model.snapshot().job.job_id,'job-1');assert.equal(model.snapshot().batchComplete,true)
 assert.equal(allAdmitted(model.snapshot()),false)  // -317: 실패가 있으면 접수 결과 화면에 머문다
 model.dispose()
})

test('batch duplicate clicks are blocked and uncertain admission stops unsent dates without retrying successful ones',async()=>{
 const f=fixture(),pending=defer(),sent=[]
 const model=new BackendJobModel(f.api,{...choice,logs:{...choice.logs,dates:['20261015','20261016','20261017']}},'',false)
 f.api.createJob=async({body})=>{sent.push(body.target_date);return sent.length===1?pending.promise:fail(0,'CONNECTION_LOST')}
 const submitting=model.submit(true);await tick();await model.submit(true);assert.deepEqual(sent,['20261015'])
 pending.resolve(ok(job()));await submitting
 assert.deepEqual(sent,['20261015','20261016']);assert.deepEqual(model.snapshot().batchResults.map(row=>row.outcome),['accepted','uncertain','not_sent'])
 await model.submit(true);assert.equal(sent.length,2);model.dispose()
})

test('batch disposed response cannot start subsequent dates; invalid cap never posts',async()=>{
 const f=fixture(),pending=defer();let posts=0
 const selected={...choice,logs:{...choice.logs,dates:['20261015','20261016']}}
 const model=new BackendJobModel(f.api,selected,'',false);f.api.createJob=async()=>{posts++;return pending.promise}
 const submission=model.submit(true);await tick();model.dispose();pending.resolve(ok(job()));await submission
 assert.equal(posts,1);assert.equal(model.snapshot().batchComplete,false)
 const invalid=new BackendJobModel(f.api,{...selected,logs:{...selected.logs,dates:Array(11).fill('20261015')}},'',false)
 await invalid.submit(true);assert.equal(posts,1);assert.match(invalid.snapshot().error,/1~10/);invalid.dispose()
})

test('batch all failures still settle; changed templates cannot reuse a matching first-day path',async()=>{
 const f=fixture(),selected={...choice,logs:{...choice.logs,dates:['20261015','20261016']}}
 let posts=0;f.api.createJob=async()=>{posts++;return fail(503,'BUSY')}
 const model=new BackendJobModel(f.api,selected,'',false)
 await model.submit(false);assert.equal(posts,0);await model.submit(true)
 assert.equal(model.snapshot().batchComplete,true);assert.equal(model.snapshot().id,'');assert.deepEqual(model.snapshot().batchResults.map(row=>row.outcome),['full','full']);model.dispose()
 f.api.getSettings=async()=>ok({modules:[{module_id:'Module1',pm:'Module1',root:{...root,path_template:choice.logs.resolvedPath}}]})
 const changed=new BackendJobModel(f.api,selected,'',false);await changed.submit(true)
 assert.equal(posts,2);assert.equal(changed.snapshot().batchComplete,true);assert.ok(changed.snapshot().batchResults.every(row=>row.outcome==='not_sent'));changed.dispose()
})
function fixture(initialId='',auto=false){const calls=[];const api={getSettings:async()=>ok({modules:[{module_id:'Module1',equipment_id:'EQ1',pm:'Module1',root}]}),getConnectionStatus:async()=>({state:'ready',code:null}),createJob:async input=>{calls.push(['create',input]);return ok(job())},getJob:async input=>{calls.push(['get',input]);return ok(job())},cancelJob:async input=>{calls.push(['cancel',input]);return ok(job({status:'cancelled',stage:'cancelled',finished_at:'2026-10-28T00:01:00Z'}))},listJobFiles:async input=>{calls.push(['files',input]);return ok(page)}};return {calls,api,model:new BackendJobModel(api,choice,initialId,auto)}}

test('actual admission requires consent, exact validated scope and sends no baselines or invented counts',async()=>{
 const f=fixture(),m=f.model;await m.submit(false);assert.equal(f.calls.length,0);await m.submit(true);assert.deepEqual(f.calls[0],['create',{body:{module_id:'Module1',target_date:'20261015',profile_version:choice.profile_version,mode:'full',baselines:[],allow_alarm_unavailable:true}}]);assert.equal(m.snapshot().job.progress,0);assert.equal(m.snapshot().job.files_total,null);assert.equal(m.snapshot().job.lines_read,null);assert.equal(m.blocksNew(),true);await m.submit(true);assert.equal(f.calls.length,1);m.dispose()
 const g=fixture();g.api.getSettings=async()=>ok({modules:[{module_id:'Module1',equipment_id:'EQ1',pm:'Module1',root:{...root,masking_scope:'changed'}}]});await g.model.submit(true);assert.equal(g.calls.length,0);assert.match(g.model.snapshot().error,/변경/);g.model.dispose()
})

test('selected immutable baseline references are copied into admission without fabricated comparison results',async()=>{
 const f=fixture(),selected=[{recipe:'R',process_type:'PROC',baseline_id:'saved-v1'}],m=new BackendJobModel(f.api,{...choice,baselines:selected},'',false)
 selected[0].baseline_id='mutated';await m.submit(true);assert.deepEqual(f.calls[0][1].body.baselines,[{recipe:'R',process_type:'PROC',baseline_id:'saved-v1'}]);assert.equal('comparison' in f.calls[0][1].body,false);m.dispose();f.model.dispose()
})
test('duplicate click and late disposed admission do not issue duplicate POST or update disposed state',async()=>{
 const f=fixture(),pending=defer();let calls=0;f.api.createJob=async()=>{calls++;return pending.promise};const first=f.model.submit(true);await tick();await f.model.submit(true);assert.equal(calls,1);f.model.dispose();pending.resolve(ok(job()));await first;assert.equal(f.model.snapshot().job,null)
})
test('unknown admission outcome blocks retries, known duplicate offers lookup without another POST; BUSY can retry',async()=>{
 for(const [status,code] of [[0,'CONNECTION_LOST'],[500,'INTERNAL_ERROR']]){const f=fixture();let posts=0;f.api.createJob=async()=>{posts++;return fail(status,code)};await f.model.submit(true);assert.equal(f.model.snapshot().uncertain,true);assert.equal(f.model.blocksNew(),true);await f.model.submit(true);assert.equal(posts,1);assert.equal(f.model.snapshot().job,null);f.model.dispose()}
 const f=fixture();let posts=0;f.api.createJob=async()=>{posts++;return fail(409,'JOB_IN_PROGRESS',[{field:'job_id',reason:'job-1'}])};await f.model.submit(true);assert.equal(f.model.snapshot().suggestedId,'job-1');assert.equal(f.model.blocksNew(),true);await f.model.submit(true);assert.equal(posts,1);await f.model.resume('job-1');assert.equal(f.model.snapshot().job.job_id,'job-1');assert.equal(posts,1);f.model.dispose()
 const g=fixture();g.api.createJob=async()=>fail(503,'BUSY');await g.model.submit(true);assert.equal(g.model.snapshot().uncertain,false);assert.equal(g.model.blocksNew(),false);g.model.dispose()
})
test('restore only GETs an existing job; 404 is explicit and never creates a replacement',async()=>{
 const f=fixture('job-1');assert.equal(f.model.blocksNew(),true);await f.model.initialize();assert.deepEqual(f.calls,[['get',{path:{job_id:'job-1'}}]]);assert.equal(f.model.snapshot().job.status,'queued');f.model.dispose()
 const g=fixture('missing');g.api.getJob=async()=>fail(404,'RESOURCE_NOT_FOUND');await g.model.initialize();assert.equal(g.model.snapshot().notFound,true);assert.equal(g.model.blocksNew(),false);assert.equal(g.model.snapshot().job,null);assert.equal(g.calls.length,0);g.model.dispose()
})
test('polls are spaced by at least one second and a pending status cannot overwrite cancellation',async()=>{
 const f=fixture();await f.model.submit(true);await f.model.refresh();assert.equal(f.calls.some(([op])=>op==='get'),false);await new Promise(r=>setTimeout(r,1010));const pending=defer();let reads=0;f.api.getJob=async()=>{reads++;return pending.promise};const polling=f.model.refresh();await f.model.refresh();assert.equal(reads,1);await f.model.cancel();assert.equal(f.model.snapshot().job.status,'cancelled');pending.resolve(ok(job({status:'parsing',stage:'parsing',progress:20})));await polling;assert.equal(f.model.snapshot().job.status,'cancelled');assert.equal(f.model.blocksNew(),false);f.model.dispose()
})
test('running cancellation waits for server terminal state and completed race stays completed',async()=>{
 const f=fixture();await f.model.submit(true);let cancels=0;f.api.cancelJob=async()=>{cancels++;return ok(job({status:'parsing',stage:'cancel_requested',progress:12}))};await f.model.cancel();assert.equal(f.model.snapshot().cancelRequested,true);assert.equal(f.model.blocksNew(),true);await f.model.cancel();assert.equal(cancels,1);f.model.dispose()
 const g=fixture();await g.model.submit(true);g.api.cancelJob=async()=>ok(job({status:'completed',progress:100,finished_at:'done'}));await g.model.cancel();assert.equal(g.model.snapshot().job.status,'completed');assert.equal(g.model.snapshot().job.progress,100);assert.equal(g.model.blocksNew(),false);g.model.dispose()
})
test('file pages are merged for one scroll list and stale/late responses are not converted to empty success',async()=>{
 const f=fixture();await f.model.submit(true);f.api.listJobFiles=async input=>{f.calls.push(['files',input]);return ok({items:[],page:{next_cursor:input.query.cursor?null:'signed-cursor',previous_cursor:null,provisional:Boolean(input.query.cursor)}})};await f.model.loadFiles();assert.deepEqual(f.calls.slice(-2),[['files',{path:{job_id:'job-1'},query:{limit:100}}],['files',{path:{job_id:'job-1'},query:{limit:100,cursor:'signed-cursor'}}]]);assert.equal(f.model.snapshot().files.page.provisional,true);assert.equal(f.model.snapshot().files.page.next_cursor,null);f.api.listJobFiles=async()=>fail(409,'CURSOR_STALE');await f.model.loadFiles();assert.equal(f.model.snapshot().files,null);assert.match(f.model.snapshot().filesError,/다시 조회/);const pending=defer();f.api.listJobFiles=async()=>pending.promise;const loading=f.model.loadFiles();f.api.listJobFiles=async()=>ok({items:[],page:{next_cursor:null,previous_cursor:null,provisional:false}});await f.model.cancel();pending.resolve(ok({items:[{file_id:'stale'}],page:{next_cursor:null,previous_cursor:null,provisional:false}}));await loading;await new Promise(r=>setTimeout(r,0));assert.deepEqual(f.model.snapshot().files.items,[]);f.model.dispose()  // -327: the cancelled job's list is read again; the late reply from before is dropped
})
test('wrong admission scope is uncertain and wrong job ID is never displayed as current job',async()=>{
 const f=fixture();f.api.createJob=async()=>ok(job({module_id:'Module2'}));await f.model.submit(true);assert.equal(f.model.snapshot().uncertain,true);assert.equal(f.model.snapshot().job,null);assert.equal(f.model.snapshot().suggestedId,'job-1');f.model.dispose()
 const g=fixture('job-1');g.api.getJob=async()=>ok(job({job_id:'wrong'}));await g.model.initialize();assert.equal(g.model.snapshot().job,null);assert.match(g.model.snapshot().error,/ID/);g.model.dispose()
})
test('automatic polling stops on server terminal state and on read failure',async()=>{
 for(const response of [ok(job({status:'failed',finished_at:'done'})),fail(503,'BACKEND_NOT_READY')]){const f=fixture('',true);let reads=0;f.api.getJob=async()=>{reads++;return response};await f.model.submit(true);await new Promise(r=>setTimeout(r,1650));assert.equal(reads,1);await new Promise(r=>setTimeout(r,1600));assert.equal(reads,1);if(response.ok)assert.equal(f.model.snapshot().job.status,'failed');else{assert.equal(f.model.snapshot().job.status,'queued');assert.ok(f.model.snapshot().error)}f.model.dispose()}
})
import {progressView} from '../src/renderer/src/analysis-progress/backend/progress.ts'

test('live progress labels only known server stages, never invents running steps for queued or unknown values',()=>{
 for(const [stage,label] of [['catalog','로그 파일 확인'],['process_files','로그 읽기·파싱'],['parsing','로그 읽기·파싱'],['analysis','공정·특이사항 분석'],['saving','결과 저장']]){
  const view=progressView(job({status:stage==='analysis'||stage==='saving'?'analyzing':'parsing',stage,progress:30}));assert.equal(view.label,label);assert.equal(view.steps.filter(x=>x.state==='current').length,1)
 }
 assert.equal(progressView(job()).label,'실행기 연결 대기');assert.ok(progressView(job()).steps.every(x=>x.state==='pending'))
 const unknown=progressView(job({status:'analyzing',stage:'future-stage'}));assert.equal(unknown.label,'서버에서 처리 중');assert.ok(unknown.steps.every(x=>x.state==='pending'))
})
test('terminal progress prioritizes server status without turning failed or cancelled work into completion',()=>{
 const failed=progressView(job({status:'failed',stage:'analysis',progress:50}));assert.equal(failed.label,'분석 실패');assert.equal(failed.steps[2].state,'failed');assert.equal(failed.steps[3].state,'pending')
 const cancelled=progressView(job({status:'cancelled',stage:'catalog',progress:5}));assert.equal(cancelled.steps[0].state,'cancelled');assert.equal(cancelled.steps[1].state,'pending')
 const complete=progressView(job({status:'completed',stage:'saving',progress:100}));assert.equal(complete.label,'분석 완료');assert.ok(complete.steps.every(x=>x.state==='completed'))
})

test('-317: the wizard leaves on its own only when every date or the single job was accepted',async()=>{
 const f=fixture(),single=new BackendJobModel(f.api,choice,'',false);assert.equal(allAdmitted(single.snapshot()),false)
 await single.submit(true);assert.equal(allAdmitted(single.snapshot()),true);single.dispose()
 const g=fixture(),batch=new BackendJobModel(g.api,{...structuredClone(choice),logs:{...choice.logs,dates:['20261015','20261016']}},'',false)
 g.api.createJob=async({body})=>ok(job({job_id:'job-'+body.target_date,target_date:body.target_date}))
 await batch.submit(true);assert.deepEqual(batch.snapshot().batchResults.map(row=>row.outcome),['accepted','accepted']);assert.equal(allAdmitted(batch.snapshot()),true);batch.dispose()
})
test('-327: a finished job reads its file list on its own; a running one waits until it ends',async()=>{
 const done=fixture('job-1');done.api.getJob=async()=>ok(job({status:'completed',stage:'saving',progress:100,finished_at:'2026-10-28T00:01:00Z'}))
 await done.model.initialize();await new Promise(r=>setTimeout(r,0))
 assert.equal(done.calls.filter(c=>c[0]==='files').length,1);assert.ok(done.model.snapshot().files);assert.equal(done.model.snapshot().notice,'');done.model.dispose()
 const running=fixture('job-1');running.api.getJob=async()=>ok(job({status:'parsing',stage:'parsing'}))
 await running.model.initialize();await new Promise(r=>setTimeout(r,0))
 assert.equal(running.calls.filter(c=>c[0]==='files').length,0);assert.equal(running.model.snapshot().files,null);running.model.dispose()
})

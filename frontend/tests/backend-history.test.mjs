import {test} from 'node:test'
import assert from 'node:assert/strict'
import {BackendHistoryModel,HISTORY_IDS_KEY} from '../src/renderer/src/home/backendHistory.ts'
const job=(id,status='queued')=>({job_id:id,pm:'PM1',target_date:'20261014',profile_version:'rules-v1',status,stage:status==='queued'?'awaiting_executor':status,progress:status==='completed'?100:0,created_at:'2026-10-30T01:00:00Z',started_at:null,finished_at:null,mode:'full',files_done:null,files_total:null,lines_read:null,has_issues:false})
function storage(initial={}){const values=new Map(Object.entries(initial));return {getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,value)}}
const api=(getJob=async({path})=>({ok:true,status:200,data:job(path.job_id)}))=>({getConnectionStatus:async()=>({state:'ready',code:null}),getJob})
const pending=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {resolve,promise}}
const tick=()=>new Promise(resolve=>setImmediate(resolve))
test('actual admissions appear immediately and only IDs are persisted; reload fetches fresh server state',async()=>{
 const store=storage(),m=new BackendHistoryModel(api(),store);m.observe(job('first'));assert.equal(m.snapshot().rows[0].job.status,'queued');assert.equal(m.hasActive(),true)
 assert.deepEqual(JSON.parse(store.getItem(HISTORY_IDS_KEY)),['first']);m.dispose()
 const restored=new BackendHistoryModel(api(async()=>({ok:true,status:200,data:job('first','completed')})),store);assert.equal(restored.snapshot().rows[0].job,null);await restored.refresh();assert.equal(restored.snapshot().rows[0].job.status,'completed');assert.equal(restored.hasActive(),false);restored.dispose()
})
test('migrates the last job even if the index is corrupted; deduplicates and caps 50 tracked IDs',()=>{
 const m=new BackendHistoryModel(api(),storage({[HISTORY_IDS_KEY]:'{broken','sherlog.last-real-job':'last'}));assert.equal(m.snapshot().rows[0].id,'last')
 for(let n=0;n<55;n++)m.observe(job('job-'+n,'cancelled'));assert.equal(m.snapshot().rows.length,50);assert.equal(m.snapshot().rows[0].id,'job-54');m.dispose()
})
test('failed reads preserve last verified status; 404 and malformed replies never create success',async()=>{
 const store=storage({[HISTORY_IDS_KEY]:JSON.stringify(['known','missing','wrong'])})
 const m=new BackendHistoryModel(api(async({path})=>path.job_id==='wrong'?{ok:true,status:200,data:job('other')}:{ok:false,status:404,error:{code:'RESOURCE_NOT_FOUND'}}),store)
 m.observe(job('known'));await m.refresh();assert.equal(m.snapshot().rows.find(r=>r.id==='known').job.status,'queued');assert.ok(m.snapshot().rows.every(r=>r.error));assert.equal(m.hasActive(),false);assert.equal(m.snapshot().rows.find(r=>r.id==='missing').job,null);assert.equal(m.snapshot().rows.find(r=>r.id==='wrong').job,null);m.dispose()
})
test('late refresh cannot overwrite a newer status observed from the active job',async()=>{
 const task=pending(),m=new BackendHistoryModel(api(()=>task.promise),storage());m.observe(job('first'))
 const reading=m.refresh();await tick();m.observe(job('first','completed'));task.resolve({ok:true,status:200,data:job('first')});await reading
 assert.equal(m.snapshot().rows[0].job.status,'completed');m.dispose()
})
test('hiding and disposal suppress late responses and overlapping refreshes',async()=>{
 const task=pending();let calls=0;const m=new BackendHistoryModel(api(()=>{calls++;return task.promise}),storage({[HISTORY_IDS_KEY]:'["first"]'}))
 m.setVisible(true);await tick();await m.refresh();assert.equal(calls,1);m.setVisible(false);task.resolve({ok:true,status:200,data:job('first')});await tick();assert.equal(m.snapshot().rows[0].job,null);assert.equal(m.snapshot().loading,false);m.dispose();m.observe(job('late'));assert.equal(m.snapshot().rows.length,1)
})
test('storage failure warns without preventing the live admission row',()=>{
 const m=new BackendHistoryModel(api(),{getItem:()=>null,setItem:()=>{throw Error('quota')}});m.observe(job('first'));assert.equal(m.snapshot().rows[0].job.job_id,'first');assert.match(m.snapshot().persistenceError,/보관하지 못/);m.dispose()
})

test('transport errors keep the active admission gate until the server confirms a terminal state',async()=>{
 const m=new BackendHistoryModel(api(async()=>({ok:false,status:503,error:{code:'BUSY'}})),storage());m.observe(job('first'));await m.refresh();assert.equal(m.hasActive(),true);assert.ok(m.snapshot().rows[0].error);m.observe(job('first','cancelled'));assert.equal(m.hasActive(),false);m.dispose()
})

test('effect remount resumes real history polling and discards the pre-cleanup response',async()=>{
 const old=pending();let calls=0;const m=new BackendHistoryModel(api(()=>++calls===1?old.promise:Promise.resolve({ok:true,status:200,data:job('first','completed')})),storage({[HISTORY_IDS_KEY]:'["first"]'}));m.initialize();m.setVisible(true);await tick();m.dispose();m.initialize();m.setVisible(true);await tick();old.resolve({ok:true,status:200,data:job('first')});await tick();assert.equal(m.snapshot().rows[0].job.status,'completed');assert.equal(m.snapshot().loading,false);m.dispose()
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { createBackendCatalogAdapter } from '../src/renderer/src/log-selection/backendAdapter.ts'
import { SelectionModel } from '../src/renderer/src/log-selection/model.ts'
const ok=(data,etag=null)=>({ok:true,status:200,data,etag})
const setting=()=>({modules:[{module_id:'PM1',equipment_id:'EQ1',pm:'PM1',root:{path_template:'C:\\logs\\{날짜}'}},{module_id:'PM2',equipment_id:'EQ1',pm:'PM2',root:{path_template:'D:\\missing\\{날짜}'}}],default_module_id:'PM1'})
const page=(items,next=null,previous=null)=>({items,page:{next_cursor:next,previous_cursor:previous,provisional:false}})
const file=(name='a.log')=>({source_root:'PM1',source_file:name,date:'20261015',size:12,mtime:100,log_type:null,is_process_file:false})
function fixture(){let tag='"1"';const calls=[];const api={getConnectionStatus:async()=>({state:'ready'}),getSettings:async()=>ok(setting(),tag),checkModule:async({query})=>ok({module_id:query.module_id,state:query.module_id==='PM1'?'available':'missing'}),listLogDates:async input=>{calls.push(input);return ok(page([{date:'20261015',analyzed:true}]))},listCatalogFiles:async input=>{calls.push(input);const items=input.query.cursor?Array.from({length:100},(_,index)=>file(`page-2-${index}.log`)):[file()];return ok({...page(items,input.query.cursor?null:'next'),total_files:101})}};return {api,calls,change(){tag='"2"'},adapter(){return createBackendCatalogAdapter(api,()=>new Date(2026,9,28))}}}
test('registration loads canonical saved PMs/access/default and uses current month without fake paths',async()=>{
 const f=fixture(),a=f.adapter(),result=await a.loadRegistered(new AbortController().signal)
 assert.equal(result.initialMonth,'2026-10');assert.equal(result.defaultModuleId,'PM1');assert.equal(result.modules[0].pathTemplate,'C:\\logs\\{날짜}');assert.equal(result.modules[1].access,'missing');assert.equal(a.source,'backend')
 await assert.rejects(a.registerPath('C:\\new',new AbortController().signal),/분석 설정/)
})
test('calendar follows all snapshot pages and validates real month, duplicates and cursor cycles',async()=>{
 const f=fixture();f.api.listLogDates=async({query})=>ok(query.cursor?page([{date:'20261016',analyzed:false}]):page([{date:'20261015',analyzed:true}],'second'))
 const a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal);assert.deepEqual((await a.getMonth('PM1','2026-10',signal)).map(day=>day.date),['20261015','20261016'])
 f.api.listLogDates=async()=>ok(page([{date:'20261115',analyzed:false}]))
 await assert.rejects(a.getMonth('PM1','2026-10',signal),/다른 날짜/)
 f.api.listLogDates=async()=>ok(page([],'repeat'));await assert.rejects(a.getMonth('PM1','2026-10',signal),/반복/)
})
test('-316: a date summary is the final total from one one-item page, without fabricating timestamps/recipes',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal);const result=await a.getSummary('PM1','20261015',signal)
 assert.deepEqual(result,{date:'20261015',file_count:101,first_ts:null,last_ts:null,recipes:[]})
 assert.equal(f.calls.length,1);assert.equal(f.calls[0].query.limit,1);assert.equal(f.calls[0].query.cursor,undefined);assert.equal(f.calls[0].query.profile_version,undefined)
})
test('stale cursors and permissions are errors, never zero-file successes; a fresh full-list retry recovers',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal)
 const good=f.api.listCatalogFiles;f.api.listCatalogFiles=async()=>({ok:false,status:409,error:{code:'CURSOR_STALE'}})
 await assert.rejects(a.getSummary('PM1','20261015',signal),/처음부터/)
 f.api.listCatalogFiles=good;assert.equal((await a.getSummary('PM1','20261015',signal)).file_count,101)
 f.api.listLogDates=async()=>({ok:false,status:403,error:{code:'ROOT_ACCESS_DENIED'}});await assert.rejects(a.getMonth('PM1','2026-10',signal),/권한/)
})
test('changed settings reject list queries until a fresh registration; failed/aborted startup never falls back',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal);f.change();await assert.rejects(a.getSummary('PM1','20261015',signal),/설정 변경/);await a.loadRegistered(signal);assert.equal((await a.getSummary('PM1','20261015',signal)).file_count,101)
 f.api.getConnectionStatus=async()=>({state:'failed'});await assert.rejects(a.loadRegistered(signal),/백엔드/)
 const abort=new AbortController();abort.abort();await assert.rejects(a.loadRegistered(abort.signal),{name:'AbortError'})
})
test('real selection model returns backend-only metadata and clears stale page replies on module/date changes',async()=>{
 const f=fixture(),a=f.adapter(),model=new SelectionModel(a);await model.loadRegistered();await model.chooseDate('20261015');const selection=model.selection()
 assert.equal(selection.dataSource,'backend');assert.equal(selection.pathSource,'settings-api');assert.equal(selection.resolvedPath,'C:\\logs\\20261015');selection.summary.recipes.push('mutated');assert.deepEqual(model.selection().summary.recipes,[])
 let finish;f.api.listCatalogFiles=()=>new Promise(resolve=>finish=resolve);const pending=model.loadSummary('next');await new Promise(resolve=>setTimeout(resolve,0));const monthChange=model.changeMonth(1);finish(ok({...page([file()]),total_files:1}));await monthChange;await pending
 assert.equal(model.snapshot().summary,null);assert.equal(model.snapshot().date,'20261015');assert.deepEqual(model.snapshot().dates,['20261015']);assert.equal(model.selection(),null);model.dispose()
})
test('wrong dates, a page that disagrees with its total and provisional totals fail validation',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal)
 for(const [files,total] of [[[{...file(),date:'20261016'}],1],[[file(),file()],2],[[],3],[[file()],-1]]){f.api.listCatalogFiles=async()=>ok({...page(files),total_files:total});await assert.rejects(a.getSummary('PM1','20261015',signal),/응답/)}
 f.api.listCatalogFiles=async()=>ok({items:[file()],page:{next_cursor:null,previous_cursor:null,provisional:true},total_files:1});await assert.rejects(a.getSummary('PM1','20261015',signal),/응답/)
 f.api.listCatalogFiles=async()=>ok({...page([]),total_files:0});assert.equal((await a.getSummary('PM1','20261015',signal)).file_count,0)
})

test('aborted registration and its replacement stay within the two catalog worker slots',async()=>{
 const f=fixture(),a=f.adapter();let release,active=0,maximum=0
 const gate=new Promise(resolve=>release=resolve),original=f.api.checkModule
 f.api.checkModule=async input=>{active++;maximum=Math.max(maximum,active);await gate;active--;return original(input)}
 const first=new AbortController(),old=a.loadRegistered(first.signal)
 // Install a rejection handler before aborting; a real IPC worker is still running.
 const cancelled=assert.rejects(old,{name:'AbortError'})
 await new Promise(resolve=>setImmediate(resolve));first.abort()
 const latest=a.loadRegistered(new AbortController().signal)
 await new Promise(resolve=>setImmediate(resolve));const peak=maximum;release()
 await cancelled;const result=await latest
 assert.equal(peak,1);assert.equal(result.modules.length,2)
})

test('rapid month changes wait for uncancellable IPC and skip a cancelled queued request',async()=>{
 const f=fixture(),a=f.adapter();await a.loadRegistered(new AbortController().signal)
 let release;const gate=new Promise(resolve=>release=resolve),calls=[]
 f.api.listLogDates=async({query})=>{calls.push(query.month);if(query.month==='202610')await gate;return ok(page([{date:query.month+'15',analyzed:false}]))}
 const first=new AbortController(),skipped=new AbortController()
 const old=a.getMonth('PM1','2026-10',first.signal),cancelled=assert.rejects(old,{name:'AbortError'})
 await new Promise(resolve=>setImmediate(resolve));first.abort()
 const middle=a.getMonth('PM1','2026-11',skipped.signal),cancelledMiddle=assert.rejects(middle,{name:'AbortError'})
 await new Promise(resolve=>setImmediate(resolve));skipped.abort()
 const latest=a.getMonth('PM1','2026-12',new AbortController().signal)
 await new Promise(resolve=>setImmediate(resolve));assert.deepEqual(calls,['202610']);release()
 await cancelled;await cancelledMiddle;assert.deepEqual((await latest).map(day=>day.date),['20261215'])
 assert.deepEqual(calls,['202610','202612'])
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { createBackendCatalogAdapter } from '../src/renderer/src/log-selection/backendAdapter.ts'
import { SelectionModel } from '../src/renderer/src/log-selection/model.ts'
import { SettingsModel } from '../src/renderer/src/analysis-settings/model.ts'
import { createBackendSettingsAdapter, emptyBackendSettings } from '../src/renderer/src/analysis-settings/backendAdapter.ts'
const ok=(data,etag=null)=>({ok:true,status:200,data,etag})
const setting=()=>({modules:[{module_id:'PM1',equipment_id:'EQ1',pm:'PM1',root:{path_template:'C:\\logs\\{날짜}'}},{module_id:'PM2',equipment_id:'EQ1',pm:'PM2',root:{path_template:'D:\\missing\\{날짜}'}}],default_module_id:'PM1'})
const page=(items,next=null,previous=null)=>({items,page:{next_cursor:next,previous_cursor:previous,provisional:false}})
const file=(name='a.log')=>({source_root:'PM1',source_file:name,date:'20261015',size:12,mtime:100,log_type:null,is_process_file:false})
function fixture(){let tag='"1"';const calls=[];const api={getConnectionStatus:async()=>({state:'ready'}),getSettings:async()=>ok(setting(),tag),checkModule:async({query})=>ok({module_id:query.module_id,state:query.module_id==='PM1'?'available':'missing'}),listLogDates:async input=>{calls.push(input);return ok(page([{date:'20261015',analyzed:true}]))},listCatalogFiles:async input=>{calls.push(input);const items=input.query.cursor?Array.from({length:100},(_,index)=>file(`page-2-${index}.log`)):[file()];return ok({...page(items,input.query.cursor?null:'next'),total_files:101})}};return {api,calls,change(){tag='"2"'},adapter(){return createBackendCatalogAdapter(api,()=>new Date(2026,9,28))}}}
test('registration loads canonical saved PMs/access/default and uses current month without fake paths',async()=>{
 const f=fixture(),a=f.adapter(),result=await a.loadRegistered(new AbortController().signal)
 assert.equal(result.initialMonth,'2026-10');assert.equal(result.defaultModuleId,'PM1');assert.equal(result.modules[0].pathTemplate,'C:\\logs\\{날짜}');assert.equal(result.modules[1].access,'missing');assert.equal(a.source,'backend')
 assert.equal(result.modules[0].equipmentId,'EQ1');assert.equal(result.modules[0].pm,'PM1')
 await assert.rejects(a.registerPath('C:\\new',new AbortController().signal),/분석 설정/)
})
test('calendar follows all snapshot pages and validates real month, duplicates and cursor cycles',async()=>{
 const f=fixture();f.api.listLogDates=async({query})=>ok(query.cursor?page([{date:'20261016',analyzed:false}]):page([{date:'20261015',analyzed:true}],'second'))
 const a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal);assert.deepEqual((await a.getMonth('PM1','2026-10',signal)).map(day=>day.date),['20261015','20261016'])
 f.api.listLogDates=async()=>ok(page([{date:'20261115',analyzed:false}]))
 await assert.rejects(a.getMonth('PM1','2026-10',signal),/날짜 목록 오류/)
 f.api.listLogDates=async()=>ok(page([],'repeat'));await assert.rejects(a.getMonth('PM1','2026-10',signal),/날짜 목록 오류/)
})

test('alarm registration badges follow module roots and equipment fallback without implying access',async()=>{
 const f=fixture(),saved=setting()
 saved.modules[0].alarm_root={path_template:'C:\\alarm1\\{날짜}.log'}
 saved.alarm_roots={}
 f.api.getSettings=async()=>ok(saved,'"alarms"')
 let result=await f.adapter().loadRegistered(new AbortController().signal)
 assert.deepEqual(result.modules.map(row=>row.alarmRegistered),[true,false])
 saved.alarm_roots.EQ1={path_template:'C:\\legacy\\{날짜}.log'}
 result=await f.adapter().loadRegistered(new AbortController().signal)
 assert.deepEqual(result.modules.map(row=>row.alarmRegistered),[true,true])
 assert.equal(result.modules[1].access,'missing')
})
test('-316: a date summary is the final total from one one-item page, without fabricating timestamps/recipes',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal);const result=await a.getSummary('PM1','20261015',signal)
 assert.deepEqual(result,{date:'20261015',file_count:101,first_ts:null,last_ts:null,recipes:[]})
 assert.equal(f.calls.length,1);assert.equal(f.calls[0].query.limit,1);assert.equal(f.calls[0].query.cursor,undefined);assert.equal(f.calls[0].query.profile_version,undefined)
})
test('stale cursors and permissions are errors, never zero-file successes; a fresh full-list retry recovers',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal)
 const good=f.api.listCatalogFiles;f.api.listCatalogFiles=async()=>({ok:false,status:409,error:{code:'CURSOR_STALE'}})
 await assert.rejects(a.getSummary('PM1','20261015',signal),/목록 변경됨/)
 f.api.listCatalogFiles=good;assert.equal((await a.getSummary('PM1','20261015',signal)).file_count,101)
 f.api.listLogDates=async()=>({ok:false,status:403,error:{code:'ROOT_ACCESS_DENIED'}});await assert.rejects(a.getMonth('PM1','2026-10',signal),/권한/)
})
test('changed settings reject list queries until a fresh registration; failed/aborted startup never falls back',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal);f.change();await assert.rejects(a.getSummary('PM1','20261015',signal),/설정 변경/);await a.loadRegistered(signal);assert.equal((await a.getSummary('PM1','20261015',signal)).file_count,101)
 f.api.getConnectionStatus=async()=>({state:'failed'});await assert.rejects(a.loadRegistered(signal),/연결 확인/)
 const abort=new AbortController();abort.abort();await assert.rejects(a.loadRegistered(abort.signal),{name:'AbortError'})
})
test('real selection model returns backend-only metadata and clears stale page replies on module/date changes',async()=>{
 const f=fixture(),a=f.adapter(),model=new SelectionModel(a);await model.loadRegistered();await model.chooseDate('20261015');const selection=model.selection()
 assert.equal(selection.dataSource,'backend');assert.equal(selection.pathSource,'settings-api');assert.equal(selection.resolvedPath,'C:\\logs\\20261015');selection.summary.recipes.push('mutated');assert.deepEqual(model.selection().summary.recipes,[])
 let finish;f.api.listCatalogFiles=()=>new Promise(resolve=>finish=resolve);const pending=model.loadSummary('next');await new Promise(resolve=>setTimeout(resolve,0));const monthChange=model.changeMonth(1);finish(ok({...page([file()]),total_files:1}));await monthChange;await pending
 assert.equal(model.snapshot().summary,null);assert.equal(model.snapshot().date,'20261015');assert.equal(model.selection(),null);model.dispose()
})
test('wrong dates, a page that disagrees with its total and provisional totals fail validation',async()=>{
 const f=fixture(),a=f.adapter(),signal=new AbortController().signal;await a.loadRegistered(signal)
 for(const [files,total] of [[[{...file(),date:'20261016'}],1],[[file(),file()],2],[[],3],[[file()],-1]]){f.api.listCatalogFiles=async()=>ok({...page(files),total_files:total});await assert.rejects(a.getSummary('PM1','20261015',signal),/파일 목록 불일치/)}
 f.api.listCatalogFiles=async()=>ok({items:[file()],page:{next_cursor:null,previous_cursor:null,provisional:true},total_files:1});await assert.rejects(a.getSummary('PM1','20261015',signal),/파일 목록 불일치/)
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

// -341: the BE runs at most 2 path scans at once (CatalogRunner). Closing 모듈·경로 관리 after a save sends three:
// the dialog's check still running (IPC is not cancelled), the App settings reload's -315 check and the log selection reload.
const RETRY=20
const apiSettings=()=>({modules:[['PM1','C:\\logs\\{날짜}\\PM1'],['PM2','D:\\missing\\{날짜}']].map(([id,path])=>({module_id:id,equipment_id:'EQ1',pm:id,aliases:[],root:{path_template:path,source_type:'SYNTHETIC',masking_scope:''},alarm_root:null,default_profile_version:null,default_baselines:[]})),
 alarm_roots:{},default_module_id:'PM1',defaults:{missing_end_minutes:10,deviation_percent:5,max_evidence_lines:100,rules_version:'1'},result_directory:'C:\\results',retention_count:20,remember_last_selection:true})
function limitedBackend(){
 let settings=apiSettings(),tag=1,active=0,gate=null;const busy=[],calls=[]
 const BUSY={ok:false,status:503,error:{code:'BUSY',message:'경로 조회가 혼잡합니다.',retryable:true}}
 async function scan(name,answer){
  calls.push(name);if(active>=2){busy.push(name);return BUSY}
  active++;try{await (gate?gate.promise:new Promise(resolve=>setTimeout(resolve,2)));return answer()}finally{active--}
 }
 const api={getConnectionStatus:async()=>({state:'ready',code:null}),getSettings:async()=>ok(structuredClone(settings),`"${tag}"`),
  replaceSettings:async({if_match,body})=>{if(if_match!==`"${tag}"`)return {ok:false,status:412,error:{code:'EDIT_CONFLICT'}};settings=structuredClone(body);tag++;return ok(structuredClone(settings),`"${tag}"`)},
  checkModule:({query})=>scan(`check ${query.module_id}`,()=>ok({module_id:query.module_id,state:query.module_id==='PM1'?'available':'missing'})),
  listLogDates:({query})=>scan(`dates ${query.module_id}`,()=>query.module_id==='PM1'?ok(page([{date:`${query.month}15`,analyzed:false}])):{ok:false,status:404,error:{code:'ROOT_NOT_FOUND'}}),
  listCatalogFiles:({query})=>scan('files',()=>ok({...page([{...file(),date:query.target_date}]),total_files:1}))}
 return {api,busy,calls,get active(){return active},hold(){let release;gate={promise:new Promise(resolve=>release=resolve)};return ()=>{gate=null;release()}}}
}
async function until(done,label){const end=Date.now()+3000;while(!done()){if(Date.now()>end)throw Error(`timed out: ${label}`);await new Promise(resolve=>setTimeout(resolve,1))}}
const settled=model=>{const s=model.snapshot();return s.loaded&&!s.saving&&s.draft.modules.every(row=>!s.checking[row.id]&&(s.checks[row.id]||s.checkErrors[row.id]))}
const settingsModel=api=>new SettingsModel(createBackendSettingsAdapter(api,RETRY),emptyBackendSettings())
const selectionModel=api=>new SelectionModel(createBackendCatalogAdapter(api,()=>new Date(2026,10,6),RETRY))

for(const first of ['App settings','log selection'])test(`-341: a check that overlaps the reload after a module save is retried, so no module stays 확인 실패 (${first} reloads first)`,async()=>{
 const be=limitedBackend(),dialog=settingsModel(be.api);await dialog.load();await until(()=>settled(dialog),'dialog checks')
 const release=be.hold()
 assert.equal(await dialog.updateModule('PM2',{pathTemplate:'D:\\moved\\{날짜}'}),true)
 await until(()=>be.active===1,'check after the save');dialog.dispose()  // 로그 선택으로 돌아가기 while that check runs
 const app=settingsModel(be.api),selection=selectionModel(be.api),start=[()=>app.load(),()=>selection.loadRegistered()]
 if(first==='log selection')start.reverse()
 const reload=[start[0]()];await until(()=>be.active===2,'second scan');reload.push(start[1]())
 await until(()=>be.busy.length>0,'the third scan hits the limit');release()
 await Promise.all(reload);await until(()=>settled(app),'app checks')
 const [pm1,pm2]=selection.snapshot().modules
 assert.equal(pm1.access,'available');assert.equal(pm2.access,'missing')  // a real missing path still shows as missing
 assert.equal(app.snapshot().checks.PM1?.status,'available');assert.equal(app.snapshot().checks.PM2?.status,'missing')
 assert.deepEqual(Object.values(app.snapshot().checkErrors).filter(Boolean),[])
 assert.equal(selection.blockedReason(),'로그가 있는 날짜 선택 필요')
 app.dispose();selection.dispose()
})
test('-341: still busy after one retry says the path scan is busy, never 확인 실패 or 경로와 권한',async()=>{
 const be=limitedBackend(),app=settingsModel(be.api);await app.load();await until(()=>settled(app),'app checks')
 be.api.checkModule=async({query})=>{be.calls.push(`check ${query.module_id}`);return {ok:false,status:503,error:{code:'BUSY',message:'busy',retryable:true}}}
 be.calls.length=0;await app.updateModule('PM1',{pathTemplate:'C:\\other\\{날짜}\\PM1'});await until(()=>settled(app),'busy check')
 assert.deepEqual(be.calls.filter(call=>call.endsWith('PM1')),['check PM1','check PM1'])  // one retry, no more
 assert.equal(app.snapshot().checks.PM1,undefined);assert.equal(app.snapshot().checkErrors.PM1,'경로 조회가 바쁨 · 잠시 뒤 다시 확인')
 const selection=selectionModel(be.api);await selection.loadRegistered()
 assert.deepEqual(selection.snapshot().modules.map(row=>row.access),['busy','busy'])
 assert.equal(selection.blockedReason(),'조회 중 · 새로고침')
 app.dispose();selection.dispose()
})
test('-341: other check failures are not retried and still show as 확인 실패',async()=>{
 const be=limitedBackend();be.api.checkModule=async({query})=>{be.calls.push(`check ${query.module_id}`);return {ok:false,status:503,error:{code:'ROOT_UNAVAILABLE'}}}
 const selection=selectionModel(be.api);await selection.loadRegistered()
 assert.deepEqual(selection.snapshot().modules.map(row=>row.access),['error','error']);assert.deepEqual(be.calls,['check PM1','check PM2'])
 assert.equal(selection.blockedReason(),'접근 가능 모듈 없음')
 selection.dispose()
})

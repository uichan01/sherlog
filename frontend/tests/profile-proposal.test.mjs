import test from 'node:test'
import assert from 'node:assert/strict'
import {ProposalModel,MAX_PROPOSAL_FILES,proposalFor,keptProposal,forgetProposal,proposalKey,proposalRuns,subscribeProposalRuns,cancelProposal} from '../src/renderer/src/parsing-profile/backend/proposalModel.ts'
import {chooseSamples,suggestedKind,PROPOSAL_FILE_BYTES,PROPOSAL_ALARM_FILE_BYTES,PROPOSAL_TOTAL_BYTES} from '../src/renderer/src/parsing-profile/backend/proposalAutoSelect.ts'
const logs={moduleId:'PM1',date:'20261015',resolvedPath:'C:/logs/20261015',dataSource:'backend'}
const files=['sequence','submodule','alarm'].map(kind=>({source_root:'PM1',source_file:`20261015/${kind}.log`,date:logs.date,size:100,mtime:1}))
const ok=(data)=>({ok:true,status:200,data,etag:'"1"'}),failure=code=>({ok:false,status:503,error:{code}})
function fixture(){const calls=[],settings={modules:[{module_id:'PM1',equipment_id:'EQ1',pm:'PM1',root:{path_template:'C:/logs/{날짜}'}}],alarm_roots:{},defaults:{}}
 const api={getSettings:async()=>ok(settings),listProfiles:async()=>ok({items:[],page:{provisional:false}}),listCatalogFiles:async input=>{calls.push(['list',input]);return ok({items:files,page:{provisional:false,next_cursor:null,previous_cursor:null},total_files:3})},proposeProfile:async input=>{calls.push(['propose',input]);return ok({profile_version:'candidate-v1',profile:{name:'candidate',version:1,source:'llm',status:'draft'},validation:null,generation:{}})},getProfileProposalProgress:async()=>ok({progress_id:'unused',status:'running',stage:'generating',percent:30,completed_kinds:0,total_kinds:3,repair_attempt:0,max_repair_attempts:5}),validateProfile:async input=>{calls.push(['validate',input]);return ok({selection:{module_id:logs.moduleId,target_date:logs.date},full_trial:{can_approve:true}})}}
 const model=new ProposalModel(api,logs);return {api,model,calls,settings}
}
async function ready(f){await f.model.loadAll();f.model.edit({name:'candidate',version:1,instructions:'custom request'});for(let i=0;i<3;i++)f.model.choose(files[i],['sequence','submodule','alarm'][i])}
test('requires explicit types; forwards registered relative references and reproposal feedback',async()=>{
  const f=fixture();await f.model.loadAll();f.model.edit({name:'candidate'});assert.match(f.model.reason(),/종류별 표본/);assert.equal(await f.model.propose(),null);assert.equal(f.calls.length,1);for(let i=0;i<3;i++)f.model.choose(files[i],['sequence','submodule','alarm'][i]);assert.equal(f.model.reason(),'');f.model.edit({instructions:'custom request'});assert.equal(await f.model.propose(),'candidate-v1');const submitted=f.calls.find(([name])=>name==='propose')[1].body;assert.match(submitted.progress_id,/^[0-9a-f-]{36}$/);assert.deepEqual({...submitted,progress_id:undefined},{name:'candidate',version:1,samples:{module_id:'PM1',target_date:logs.date,files:files.map((file,i)=>({source_root:file.source_root,source_file:file.source_file,log_type:['sequence','submodule','alarm'][i]}))},instructions:'custom request',progress_id:undefined});assert.equal(f.calls.at(-1)[0],'validate');f.model.dispose()
})
test('-611: a candidate that arrives with the full-period check is not checked again; one without it still is',async()=>{
 const f=fixture();await ready(f)
 const checked={selection:{module_id:logs.moduleId,target_date:logs.date},full_trial:{can_approve:true}}
 f.api.proposeProfile=async input=>{f.calls.push(['propose',input]);return ok({profile_version:'candidate-v1',profile:{name:'candidate',version:1,source:'llm',status:'validated'},validation:checked,generation:{}})}
 assert.equal(await f.model.propose(),'candidate-v1')
 assert.equal(f.calls.filter(([name])=>name==='validate').length,0);assert.equal(f.model.snapshot().progressStage,'완료')
 f.api.proposeProfile=async input=>{f.calls.push(['propose',input]);return ok({profile_version:'candidate-v1',profile:{name:'candidate',version:1,source:'llm',status:'draft'},validation:{...checked,full_trial:null},generation:{}})}
 assert.equal(await f.model.propose(),'candidate-v1');assert.equal(f.calls.filter(([name])=>name==='validate').length,1);f.model.dispose()
})
test('unlisted files and unsupported kinds cannot become samples; reload clears all selections',async()=>{
 const f=fixture();await ready(f);f.model.choose({source_root:'PM1',source_file:'other'},'alarm');f.model.choose(files[0],'unknown');assert.equal(f.model.snapshot().selected.length,3);await f.model.loadAll();assert.equal(f.model.snapshot().selected.length,0);f.model.dispose()
})
test('settings changes prevent stale generation; current settings need no AI switch',async()=>{
 const f=fixture();await ready(f);f.settings.modules[0].root.path_template='C:/changed/{날짜}';assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,/변경됨/);assert.equal(f.calls.filter(([name])=>name==='propose').length,0);f.settings.modules[0].root.path_template='C:/logs/{날짜}';assert.equal(await f.model.propose(),'candidate-v1');assert.equal(f.model.snapshot().name,'candidate');assert.equal(f.model.snapshot().selected.length,3);f.model.dispose()
})
test('AI errors stay failures and preserve input without automatically retrying',async()=>{
 for(const code of ['AI_UNAVAILABLE','AI_TIMEOUT','RESOURCE_IN_USE','SOURCE_CHANGED','BUSY','UNSUPPORTED_PROFILE','TOKEN_BUDGET_EXCEEDED']){const f=fixture();await ready(f);f.api.proposeProfile=async()=>failure(code);assert.equal(await f.model.propose(),null);assert.ok(f.model.snapshot().error);assert.equal(f.model.snapshot().instructions,'custom request');assert.equal(f.model.snapshot().working,false);f.model.dispose()}
})
test('malformed, wrong identity, approved and non-LLM replies never become a candidate',async()=>{
 for(const change of [{name:'other'},{source:'manual'},{status:'approved'},{version:2}]){const f=fixture();await ready(f);f.api.proposeProfile=async()=>ok({profile_version:'candidate-v1',profile:{name:'candidate',version:1,status:'draft',source:'llm',...change},validation:null});assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,/응답/);f.model.dispose()}
})
test('busy guards duplicate submissions and edits; disposal suppresses a late candidate',async()=>{
 const f=fixture();await ready(f);let resolve;f.api.proposeProfile=()=>new Promise(r=>resolve=r);const request=f.model.propose();await new Promise(r=>setImmediate(r));assert.equal(f.model.snapshot().working,true);assert.equal(await f.model.propose(),null);f.model.edit({name:'changed'});assert.equal(f.model.snapshot().name,'candidate');f.model.dispose();resolve(ok({profile_version:'candidate-v1',profile:{name:'candidate',version:1,source:'llm',status:'draft'},validation:null}));assert.equal(await request,null)
})
test('stale/provisional catalogs clear prior choices and never admit a partial list',async()=>{
 const f=fixture();await ready(f);f.api.listCatalogFiles=async()=>failure('CURSOR_STALE');await f.model.load('module','next');assert.equal(f.model.snapshot().catalogs.module.page,null);assert.equal(f.model.snapshot().selected.length,0);assert.ok(f.model.reason());f.api.listCatalogFiles=async()=>ok({items:files,page:{provisional:true}});await f.model.loadAll();assert.match(f.model.snapshot().catalogs.module.error,/확정/);f.model.dispose()
})

test('React effect cleanup and remount can initialize the model again without accepting the old response',async()=>{
 const f=fixture();let finish;f.api.listCatalogFiles=()=>new Promise(resolve=>finish=resolve);f.model.initialize();await new Promise(resolve=>setImmediate(resolve));f.model.dispose();const oldFinish=finish;f.api.listCatalogFiles=async()=>ok({items:files,page:{provisional:false}});f.model.initialize();await new Promise(resolve=>setImmediate(resolve));oldFinish(ok({items:[],page:{provisional:false}}));await new Promise(resolve=>setImmediate(resolve));assert.equal(f.model.snapshot().catalogs.module.page.items.length,3);assert.equal(f.model.snapshot().catalogs.module.loading,false);f.model.dispose()
})

function alarmFixture(){
 const f=fixture(),alarmFile={...files[2],source_root:'alarm'}
 f.settings.alarm_roots.EQ1={path_template:'C:/alarm/{날짜}.log'}
 f.api.listCatalogFiles=async input=>{f.calls.push(['list',input]);const alarm=input.query.source==='alarm';return ok({items:alarm?[alarmFile]:files.slice(0,2),page:{provisional:false,next_cursor:alarm?'alarm-next':'module-next',previous_cursor:null},total_files:alarm?2:106})}
 return {...f,alarmFile}
}
async function readyAlarm(f){await f.model.loadAll();f.model.edit({name:'candidate'});f.model.choose(files[0],'sequence');f.model.choose(files[1],'submodule');f.model.choose(f.alarmFile,'alarm','alarm')}

test('-572: Alarm is required only when the alarm folder lists files',async()=>{
 const plain=fixture();await plain.model.loadAll();plain.model.edit({name:'candidate'})        // no alarm folder
 plain.model.choose(files[0],'sequence');plain.model.choose(files[1],'submodule')
 assert.deepEqual(plain.model.requiredKinds(),['sequence','submodule']);assert.equal(plain.model.reason(),'')
 assert.equal(await plain.model.propose(),'candidate-v1')
 assert.deepEqual(plain.calls.find(([name])=>name==='propose')[1].body.samples.files.map(f=>f.log_type),['sequence','submodule'])
 plain.model.dispose()
 const listed=alarmFixture();await listed.model.loadAll();listed.model.edit({name:'candidate'})  // alarm folder with files
 listed.model.choose(files[0],'sequence');listed.model.choose(files[1],'submodule')
 assert.match(listed.model.reason(),/종류별 표본/);listed.model.dispose()
 const empty=alarmFixture(),list=empty.api.listCatalogFiles                                      // alarm folder, nothing that day
 empty.api.listCatalogFiles=async input=>input.query.source==='alarm'?ok({items:[],page:{provisional:false},total_files:0}):list(input)
 await empty.model.loadAll();empty.model.edit({name:'candidate'});empty.model.choose(files[0],'sequence');empty.model.choose(files[1],'submodule')
 assert.equal(empty.model.reason(),'');empty.model.dispose()
})

test('separate alarm references are forwarded unchanged; module files cannot impersonate the alarm root',async()=>{
 const f=alarmFixture();await readyAlarm(f)
 assert.equal(f.model.snapshot().catalogs.module.page.total_files,106)
 assert.equal(f.model.snapshot().catalogs.alarm.page.total_files,2)
 f.model.choose(files[0],'alarm');assert.equal(f.model.snapshot().selected[0].log_type,'sequence')
 f.model.choose(f.alarmFile,'sequence','alarm');assert.equal(f.model.snapshot().selected.at(-1).log_type,'alarm')
 assert.equal(await f.model.propose(),'candidate-v1')
 assert.deepEqual(f.calls.find(([name])=>name==='propose')[1].body.samples.files.at(-1),{source_root:'alarm',source_file:files[2].source_file,log_type:'alarm'})
 f.model.dispose()
})

test('paging and refresh keep the other source selection; cursors go only to their own source',async()=>{
 const f=alarmFixture();await readyAlarm(f)
 await f.model.load('module','module-next')
 assert.equal(f.calls.at(-1)[1].query.cursor,'module-next');assert.equal(f.calls.at(-1)[1].query.source,undefined)
 await f.model.load('alarm','alarm-next')
 assert.deepEqual(f.calls.at(-1)[1].query,{module_id:'PM1',target_date:logs.date,limit:100,source:'alarm',cursor:'alarm-next'})
 assert.equal(f.model.snapshot().selected.length,3)
 await f.model.load('alarm');assert.equal(f.model.snapshot().selected.length,2)
 f.model.choose(f.alarmFile,'alarm','alarm');await f.model.load('module')
 assert.deepEqual(f.model.snapshot().selected.map(row=>row.source_root),['alarm']);f.model.dispose()
})

test('alarm errors stay distinct from empty results and leave module choices intact',async()=>{
 for(const code of ['ALARM_ROOT_NOT_CONFIGURED','ROOT_NOT_FOUND','ROOT_ACCESS_DENIED','ROOT_UNAVAILABLE','CURSOR_STALE','VALIDATION_ERROR']){
  const f=alarmFixture();await readyAlarm(f)
  f.api.listCatalogFiles=async()=>failure(code)
  await f.model.load('alarm','alarm-next')
  assert.equal(f.model.snapshot().selected.length,2)
  assert.equal(f.model.snapshot().catalogs.alarm.page,null)
  assert.ok(f.model.snapshot().catalogs.alarm.error);assert.match(f.model.reason(),/알람 파일 목록/)
  assert.equal(await f.model.propose(),null);assert.equal(f.calls.filter(([name])=>name==='propose').length,0);f.model.dispose()
 }
 const f=alarmFixture();await f.model.loadAll();f.api.listCatalogFiles=async()=>ok({items:[],page:{provisional:false},total_files:0})
 await f.model.load('alarm');assert.equal(f.model.snapshot().catalogs.alarm.error,'');assert.equal(f.model.snapshot().catalogs.alarm.page.total_files,0);f.model.dispose()
})

test('an unregistered alarm path permits same-folder alarms without making an unsupported source request',async()=>{
 const f=fixture();await ready(f);assert.equal(f.model.snapshot().alarmConfigured,false)
 assert.equal(f.calls.filter(([name,input])=>name==='list'&&input.query.source==='alarm').length,0)
 assert.equal(await f.model.propose(),'candidate-v1');f.model.dispose()
})

test('alarm path changes block submission; mismatched source and duplicate rows are rejected',async()=>{
 const f=alarmFixture();await readyAlarm(f);f.settings.alarm_roots.EQ1.path_template='C:/other/{날짜}.log'
 assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,/변경됨/)
 for(const items of [[files[2]],[f.alarmFile,f.alarmFile]]){
  f.api.listCatalogFiles=async()=>ok({items,page:{provisional:false}});await f.model.load('alarm')
  assert.equal(f.model.snapshot().catalogs.alarm.page,null);assert.ok(f.model.snapshot().catalogs.alarm.error)
 }
 f.model.dispose()
})

test('one pending source does not block the other; old alarm replies cannot overwrite a new settings load',async()=>{
 const f=alarmFixture();let finish
 const listing=f.api.listCatalogFiles
 f.api.listCatalogFiles=input=>input.query.source==='alarm'?new Promise(resolve=>finish=resolve):listing(input)
 const pending=f.model.loadAll();await new Promise(resolve=>setImmediate(resolve))
 assert.equal(f.model.snapshot().catalogs.module.page.items.length,2);assert.equal(f.model.snapshot().catalogs.alarm.loading,true)
 f.model.choose(files[0],'sequence');assert.equal(f.model.snapshot().selected.length,1)
 const oldFinish=finish;f.api.listCatalogFiles=listing;await f.model.loadAll()
 oldFinish(ok({items:[],page:{provisional:false},total_files:0}));await pending
 assert.equal(f.model.snapshot().catalogs.alarm.page.items.length,1);f.model.dispose()
})

test('the combined selection limit permits more than twenty files and caps both sources at 500',async()=>{
 assert.equal(MAX_PROPOSAL_FILES,500)
 const f=alarmFixture();const many=Array.from({length:500},(_,i)=>({...files[0],source_file:`file${i}.log`}))
 f.api.listCatalogFiles=async input=>ok({items:input.query.source==='alarm'?[f.alarmFile]:many,page:{provisional:false},total_files:500})
 await f.model.loadAll();for(const file of many)f.model.choose(file,'sequence')
 f.model.choose(f.alarmFile,'alarm','alarm');assert.equal(f.model.snapshot().selected.length,500);assert.match(f.model.snapshot().error,/500개/);f.model.dispose()
})

test('AI unavailable distinguishes public failure stages without showing the request id',async()=>{
 for(const [message,expected] of [['AI 프로파일 생성기가 연결되지 않았습니다.',/초기화/],['AI 제공자 또는 토크나이저를 사용할 수 없습니다.',/입력 준비/],['AI 제공자를 사용할 수 없습니다.',/요청 처리 오류/],['PRIVATE_PROVIDER_TEXT',/AI 기능 준비 실패/]]){
  const f=fixture();await ready(f);f.api.proposeProfile=async()=>({ok:false,status:503,error:{code:'AI_UNAVAILABLE',message,request_id:'safe-id_123'}})
  assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,expected);assert.ok(!f.model.snapshot().error.includes('safe-id_123'));assert.ok(!f.model.snapshot().error.includes('PRIVATE_PROVIDER_TEXT'));assert.equal(f.model.snapshot().selected.length,3);f.model.dispose()
 }
})

test('unsafe diagnostic text stays hidden and alarm source validation has specific guidance',async()=>{
 const f=fixture();await ready(f);f.api.proposeProfile=async()=>({ok:false,status:422,error:{code:'VALIDATION_ERROR',message:'PRIVATE_TEXT',details:[{field:'samples.files.source_root',reason:'PRIVATE_REASON'}],request_id:'bad id PRIVATE_KEY'}})
 assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,/표본 출처/);assert.ok(!f.model.snapshot().error.includes('PRIVATE'));f.model.dispose()
})


test('AI diagnostics retain actual server stage, kind and request id across reopening and clear on retry',async()=>{
 const f=fixture();await ready(f);let calls=0
 f.api.proposeProfile=async()=>{calls++;return {ok:false,status:503,error:{code:'AI_UNAVAILABLE',message:'PRIVATE RESPONSE',request_id:'a'.repeat(32),details:[{field:'ai.reason',reason:'AI_ACCESS_DENIED'},{field:'ai.http_status',reason:'403'},{field:'generation.stage',reason:'generating'},{field:'generation.log_type',reason:'submodule'}]}}}
 await f.model.propose();const state=f.model.snapshot()
 assert.equal(state.diagnostic.stage,'AI 규칙 생성');assert.equal(state.diagnostic.httpStatus,'403');assert.equal(state.diagnostic.logType,'Submodule');assert.equal(state.diagnostic.requestId,'a'.repeat(32));assert.match(state.error,/IP 허용/);assert.doesNotMatch(state.error,/PRIVATE|요청 준비 단계/);assert.equal(calls,1)
 const detach=f.model.attach();detach();assert.equal(f.model.snapshot().diagnostic,state.diagnostic)
 f.model.edit({instructions:'retry'});assert.equal(f.model.snapshot().diagnostic,null);assert.equal(f.model.snapshot().selected.length,3);f.model.dispose()
})


test('batch assignment is atomic, deduplicates files and moves existing samples without increasing count',async()=>{
 const f=fixture();await f.model.loadAll();const refs=files.map(file=>({...file,source:'module'}))
 assert.equal(f.model.assign([refs[0],refs[0],refs[1]],'sequence'),true)
 assert.equal(f.model.snapshot().selected.length,2)
 assert.equal(f.model.assign([refs[1]],'submodule'),true)
 assert.equal(f.model.snapshot().selected.length,2)
 assert.equal(f.model.snapshot().selected.find(file=>file.source_file===refs[1].source_file).log_type,'submodule')
 const before=structuredClone(f.model.snapshot().selected)
 assert.equal(f.model.assign([refs[2],{...refs[0],source_file:'unlisted.log'}],'alarm'),false)
 assert.deepEqual(f.model.snapshot().selected,before)
 f.api.listCatalogFiles=async()=>ok({items:[files[2]],page:{provisional:false}})
 await f.model.load('module','next')
 assert.equal(f.model.assign([refs[0]],'submodule'),true)
 f.model.remove([refs[0]]);assert.equal(f.model.snapshot().selected.length,1)
 assert.equal(f.model.sourceOf(refs[0]),undefined);f.model.dispose()
})

test('batch source guards and combined 500-file limit never apply a partial selection',async()=>{
 const f=alarmFixture(),many=Array.from({length:501},(_,i)=>({...files[0],source_file:`bulk${i}.log`}))
 f.api.listCatalogFiles=async input=>ok({items:input.query.source==='alarm'?[f.alarmFile]:many,page:{provisional:false}})
 await f.model.loadAll();const refs=many.map(file=>({...file,source:'module'})),alarm={...f.alarmFile,source:'alarm'}
 assert.equal(f.model.assign(refs,'sequence'),false);assert.equal(f.model.snapshot().selected.length,0)
 assert.equal(f.model.assign(refs.slice(0,499),'sequence'),true)
 assert.equal(f.model.assign([refs[499],refs[500]],'submodule'),false);assert.equal(f.model.snapshot().selected.length,499)
 assert.equal(f.model.assign([alarm],'submodule'),false)
 assert.equal(f.model.assign([refs[499]],'alarm'),false)
 assert.equal(f.model.assign([{...refs[0],source:'alarm'}],'alarm'),false)
 assert.equal(f.model.assign([alarm],'alarm'),true);assert.equal(f.model.snapshot().selected.length,500)
 f.model.dispose();assert.equal(f.model.assign([refs[0]],'submodule'),false)
 f.model.remove([alarm]);assert.equal(f.model.snapshot().selected.length,500)
})

test('reviewed profile diagnostics identify kind, stage and sample without echoing provider text',async()=>{
 const f=fixture();await ready(f)
 f.api.proposeProfile=async()=>({ok:false,status:422,error:{code:'UNSUPPORTED_PROFILE',message:'PRIVATE_TEXT',request_id:'safe-id',details:[
  {field:'generation.stage',reason:'settings'},{field:'generation.log_type',reason:'submodule'},
  {field:'samples.files.1',reason:'missing_or_wrong_file_capture:submodule'},
  {field:'samples.files.1',reason:'PRIVATE_REASON'},{field:'PRIVATE_PATH',reason:'file_pattern_mismatch'}]}})
 assert.equal(await f.model.propose(),null)
 assert.match(f.model.snapshot().error,/submodule \/ 파일·머리말 설정/)
 assert.match(f.model.snapshot().error,/표본 2: 파일에서 하위 모듈 소속/)
 assert.ok(!f.model.snapshot().error.includes('safe-id'))
 assert.ok(!f.model.snapshot().error.includes('PRIVATE'))
 assert.equal(f.model.snapshot().selected.length,3);f.model.dispose()
})

test('unknown file type failure explains why automatic repair stopped',async()=>{
 const f=fixture();await ready(f)
 f.api.proposeProfile=async()=>({ok:false,status:422,error:{code:'UNSUPPORTED_PROFILE',message:'PRIVATE_TEXT',request_id:'safe-id',details:[
  {field:'generation.stage',reason:'full_trial_file'},{field:'generation.log_type',reason:'unknown_log_type'}]}})
 assert.equal(await f.model.propose(),null)
 assert.match(f.model.snapshot().error,/종류 모르는 파일로 중단됨/)
 assert.ok(!f.model.snapshot().error.includes('safe-id'))
 assert.ok(!f.model.snapshot().error.includes('PRIVATE'))
 f.model.dispose()
})

test('byte budget failure explains the retained sampling budget',async()=>{
 const f=fixture();await ready(f)
 f.api.proposeProfile=async()=>({ok:false,status:503,error:{code:'QUERY_BUDGET_EXCEEDED',details:[{field:'samples.files',reason:'sample_read_budget'}]}})
 assert.equal(await f.model.propose(),null)
 assert.match(f.model.snapshot().error,/표본 용량 초과/);f.model.dispose()
})

test('automatic selection follows both catalogs across pages and preserves manual types without AI calls',async()=>{
 const f=alarmFixture();await readyAlarm(f)
 const auto=[{...files[0],source_file:'20261015/sequence_00.log'},
  {...files[1],source_file:'20261015/FUNC_PROC_00.log'},
  {...files[1],source_file:'20261015/Submodule21_00.log'},
  {...files[1],source_file:'20261015/unknown.log'}]
 const requests=[]
 f.api.listCatalogFiles=async input=>{requests.push(input.query);return ok(input.query.source==='alarm'?{items:[f.alarmFile],page:{provisional:false}}:input.query.cursor?{items:auto.slice(1),page:{provisional:false}}:{items:[files[0],files[1],auto[0]],page:{provisional:false,next_cursor:'next-page'}})}
 await f.model.autoSelect()
 assert.equal(f.model.snapshot().selected.length,6)
 assert.equal(f.model.snapshot().selected.find(x=>x.source_file===files[0].source_file).log_type,'sequence')
 assert.equal(f.model.snapshot().selected.find(x=>x.source_file===auto[1].source_file).log_type,'submodule')
 assert.match(f.model.snapshot().selectionNote,/종류 미확인 1개/)
 assert.equal(requests.length,3);assert.equal(requests[1].cursor,'next-page')
 assert.equal(f.calls.filter(([name])=>name==='propose').length,0);f.model.dispose()
})

test('automatic selection uses the built-in profile file types for names it does not know (-610)',async()=>{
 const f=alarmFixture();await readyAlarm(f)
 const gas={...files[1],source_file:'20261015/AGN_GSP_09.log'},requests=[]
 f.api.listProfiles=async()=>ok({items:[{profile_version:'mine-v1',builtin:null},{profile_version:'base-v11',builtin:'latest'}],page:{provisional:false}})
 f.api.listCatalogFiles=async input=>{requests.push(input.query);const alarm=input.query.source==='alarm'
  return ok({items:alarm?[f.alarmFile]:[...files.slice(0,2),{...gas,log_type:input.query.profile_version?'submodule':null}],page:{provisional:false}})}
 await f.model.autoSelect()
 assert.deepEqual(requests.map(q=>q.profile_version),['base-v11',undefined])
 assert.equal(f.model.snapshot().selected.find(x=>x.source_file===gas.source_file)?.log_type,'submodule')
 assert.doesNotMatch(f.model.snapshot().selectionNote,/종류 미확인/)
 f.api.listProfiles=async()=>failure('BUSY');requests.length=0
 await f.model.autoSelect()  // no profile list: filenames only, as before
 assert.deepEqual(requests.map(q=>q.profile_version),[undefined,undefined]);f.model.dispose()
})

test('automatic selection rejects partial, changed and repeating catalogs atomically',async()=>{
 for(const bad of ['failure','duplicate','loop','settings']){
  const f=fixture();await ready(f);const before=structuredClone(f.model.snapshot().selected)
  f.api.listCatalogFiles=async()=>bad==='failure'?failure('ROOT_UNAVAILABLE'):ok({items:bad==='duplicate'?[...files,files[0]]:files,page:{provisional:false,...(bad==='loop'?{next_cursor:'loop'}:{})}})
  if(bad==='settings')f.settings.modules[0].root.path_template='C:/changed/{날짜}'
  await f.model.autoSelect();assert.deepEqual(f.model.snapshot().selected,before)
  assert.ok(f.model.snapshot().error);assert.equal(f.model.snapshot().selecting,false);f.model.dispose()
 }
})

test('automatic selection does not guess arbitrary module filenames and respects byte and count budgets',()=>{
 const sample=(name,size=100,extra={})=>({...files[0],source:'module',source_file:name,size,...extra})
 assert.equal(suggestedKind(sample('notes.txt'),false),null)
 assert.equal(suggestedKind(sample('20261006.log'),false),null)
 assert.equal(suggestedKind(sample('20261006.log',100,{source:'alarm'}),true),'alarm')
 assert.equal(suggestedKind(sample('pressure.log',100,{log_type:'submodule'}),true),'submodule')
 const many=[sample('sequence_00.log',PROPOSAL_FILE_BYTES),sample('FUNC_PROC_00.log',PROPOSAL_FILE_BYTES),
  sample('20261006.log',100,{source:'alarm',source_root:'alarm'}),sample('sequence_01.log',PROPOSAL_FILE_BYTES),
  sample('sequence_02.log',PROPOSAL_FILE_BYTES),sample('Submodule1_00.log',PROPOSAL_FILE_BYTES+1),sample('unknown.log')]
 const picked=chooseSamples(many,[],true,500)
 assert.ok(picked.bytes<=PROPOSAL_TOTAL_BYTES);assert.equal(picked.oversize,1);assert.equal(picked.unknown,1)
 assert.deepEqual(new Set(picked.selected.map(x=>x.log_type)),new Set(['sequence','submodule','alarm']))
 assert.equal(chooseSamples(many,[],true,3).selected.length,3)
})
test('maximum alarm and total bytes are accepted by automatic and manual selection',async()=>{
 const f=alarmFixture(),largeAlarm={...f.alarmFile,size:PROPOSAL_ALARM_FILE_BYTES}
 const extraAlarm={...largeAlarm,source_file:'20261015/alarm_extra.log',size:8*1024*1024}
 const moduleFiles=files.slice(0,2).map(file=>({...file,size:PROPOSAL_FILE_BYTES}))
 f.api.listCatalogFiles=async input=>ok({items:input.query.source==='alarm'?[largeAlarm,extraAlarm]:moduleFiles,page:{provisional:false}})
 await f.model.loadAll();f.model.edit({name:'candidate'})
 await f.model.autoSelect()
 assert.equal(f.model.selectedBytes(),PROPOSAL_TOTAL_BYTES)
 assert.equal(f.model.snapshot().selected.filter(file=>file.log_type==='alarm').length,2)
 assert.equal(f.model.reason(),'')
 assert.equal(await f.model.propose(),'candidate-v1')
 assert.equal(f.calls.find(([name])=>name==='propose')[1].body.samples.files.length,4)
 f.model.remove(f.model.snapshot().selected)
 f.model.choose(largeAlarm,'alarm','alarm')
 assert.equal(f.model.selectedBytes(),PROPOSAL_ALARM_FILE_BYTES)
 assert.equal(f.model.assign([{...extraAlarm,source:'alarm'}],'alarm'),true)
 for(const [i,kind] of ['sequence','submodule'].entries())f.model.choose(moduleFiles[i],kind)
 assert.equal(f.model.selectedBytes(),PROPOSAL_TOTAL_BYTES)
 assert.equal(f.model.snapshot().error,'');f.model.dispose()
})

test('one byte above the alarm limit is rejected by auto, individual and batch selection',async()=>{
 const f=alarmFixture(),tooLarge={...f.alarmFile,size:PROPOSAL_ALARM_FILE_BYTES+1}
 f.api.listCatalogFiles=async input=>ok({items:input.query.source==='alarm'?[tooLarge]:files.slice(0,2),page:{provisional:false}})
 await f.model.loadAll();await f.model.autoSelect()
 assert.equal(f.model.snapshot().selected.some(file=>file.log_type==='alarm'),false)
 assert.match(f.model.snapshot().selectionNote,/1개 제외/)
 f.model.choose(tooLarge,'alarm','alarm');assert.match(f.model.snapshot().error,/Alarm 파일당 16 MiB/)
 assert.equal(f.model.assign([{...tooLarge,source:'alarm'}],'alarm'),false)
 assert.equal(f.model.snapshot().selected.some(file=>file.log_type==='alarm'),false)
 f.model.dispose()
})

test('an additional byte above the total limit is excluded without losing the maximum alarm',()=>{
 const file=(name,size,source='module')=>({...files[0],source_file:name,size,source,source_root:source==='alarm'?'alarm':'PM1'})
 const inputs=[file('sequence.log',PROPOSAL_FILE_BYTES),file('submodule.log',PROPOSAL_FILE_BYTES),
  file('alarm.log',PROPOSAL_ALARM_FILE_BYTES,'alarm'),file('alarm_extra.log',8*1024*1024,'alarm')]
 const initial=chooseSamples(inputs,[],true,500)
 assert.equal(initial.bytes,PROPOSAL_TOTAL_BYTES)
 const result=chooseSamples([...inputs,file('alarm_last.log',1,'alarm')],initial.selected,true,500)
 assert.equal(result.bytes,PROPOSAL_TOTAL_BYTES);assert.equal(result.omitted,1)
 assert.deepEqual(result.selected,initial.selected)
})

test('non-alarm picks stay within 4 MiB per file and 32 MiB in all, and the selection shows its bytes',async()=>{
 const f=fixture(),four=PROPOSAL_FILE_BYTES,extra=[1,2,3,4,5,6].map(n=>({...files[0],source_file:`20261015/sequence${n}.log`}))
 f.api.listCatalogFiles=async()=>ok({items:[{...files[0],size:four+1},...files.slice(1).map(file=>({...file,size:four})),...extra.map(file=>({...file,size:four}))],page:{provisional:false}})
 await f.model.loadAll();f.model.choose(files[0],'sequence');assert.match(f.model.snapshot().error,/4 MiB/);assert.equal(f.model.snapshot().selected.length,0)
 f.model.choose(files[1],'submodule');f.model.choose(files[2],'alarm');for(const file of extra)f.model.choose(file,'sequence')
 assert.equal(f.model.selectedBytes(),PROPOSAL_TOTAL_BYTES);assert.equal(f.model.snapshot().selected.length,8)           // exactly 32 MiB is allowed
 f.api.listCatalogFiles=async()=>ok({items:[...files.slice(1),...extra,{...files[0],source_file:'20261015/sequence7.log'}].map(file=>({...file,size:four})),page:{provisional:false}})
 await f.model.load('module','next')
 assert.equal(f.model.assign([{source:'module',source_root:'PM1',source_file:'20261015/sequence7.log'}],'sequence'),false);assert.match(f.model.snapshot().error,/32 MiB/)
})
test('-313: one proposal per module and date outlives its dialog; the result and start time stay until reviewed',async()=>{
 const f=fixture(),first=proposalFor(f.api,logs);assert.equal(proposalFor(f.api,logs),first);assert.equal(keptProposal(logs),first)
 first.initialize();await new Promise(resolve=>setImmediate(resolve));first.edit({name:'candidate',version:1});for(let i=0;i<3;i++)first.choose(files[i],['sequence','submodule','alarm'][i])
 first.initialize();assert.equal(first.snapshot().selected.length,3)                 // reopening keeps the picks
 const done=first.propose();assert.equal(first.snapshot().working,true);assert.equal(typeof first.snapshot().startedAt,'number')
 assert.equal(proposalFor(f.api,logs,'other',2,'again'),first)                        // a running one is not replaced
 assert.equal(await done,'candidate-v1');assert.equal(first.snapshot().created,'candidate-v1')
 assert.equal(proposalFor(f.api,logs,'candidate',1,''),first)                          // reopening the same one
 const next=proposalFor(f.api,logs,'candidate',2,'more rules');assert.notEqual(next,first) // a re-proposal starts fresh
 assert.deepEqual([next.snapshot().name,next.snapshot().version,next.snapshot().instructions,next.snapshot().selected.length],['candidate',2,'more rules',0])
 forgetProposal(logs);assert.equal(keptProposal(logs),undefined);assert.notEqual(proposalFor(f.api,logs),next);forgetProposal(logs)
})
test('-313: only a failed generation request counts as a failure; a picking error does not',async()=>{
 const f=fixture();f.api.listCatalogFiles=async()=>ok({items:[{...files[0],size:PROPOSAL_FILE_BYTES+1}],page:{provisional:false}});await f.model.loadAll();f.model.choose(files[0],'sequence')
 assert.match(f.model.snapshot().error,/4 MiB/);assert.equal(f.model.snapshot().failed,'')
 const g=fixture();await ready(g);g.api.proposeProfile=async()=>failure('AI_TIMEOUT');assert.equal(await g.model.propose(),null);assert.ok(g.model.snapshot().failed)
 g.api.proposeProfile=()=>new Promise(()=>{});void g.model.propose();assert.equal(g.model.snapshot().failed,'');f.model.dispose();g.model.dispose()
})
test('-528: kept proposals are listed as background runs; cancel stops only the AI request and drops the run',async()=>{
 const f=fixture(),key=proposalKey(logs),seen=[];const stop=subscribeProposalRuns(()=>seen.push(proposalRuns().length))
 let release;f.api.proposeProfile=input=>{f.calls.push(['propose',input]);return new Promise(resolve=>release=resolve)}
 const model=proposalFor(f.api,logs);assert.deepEqual(proposalRuns().map(run=>[run.key,run.model]),[[key,model]])
 await ready({model});const done=model.propose();await new Promise(resolve=>setImmediate(resolve))
 assert.equal(proposalRuns()[0].state.working,true);assert.equal(model.canCancel(),false)            // no cancel path (e.g. mock): ✕ stays hidden
 assert.equal(await cancelProposal(key),false);assert.equal(proposalRuns().length,1)
 const cancelled=[];f.api.cancelProfileProposal=async id=>{cancelled.push(id);release(failure('REQUEST_CANCELLED'))}
 assert.equal(model.canCancel(),true);const detach=model.attach();assert.equal(model.watched(),true);detach();assert.equal(model.watched(),false)
 assert.equal(await cancelProposal(key),true)
 assert.deepEqual(cancelled,[f.calls.find(([name])=>name==='propose')[1].body.progress_id])        // the same request is closed
 assert.equal(await done,null);assert.equal(proposalRuns().length,0);assert.equal(keptProposal(logs),undefined)
 assert.ok(!f.calls.some(([name])=>name==='validate'));stop();assert.ok(seen.length>2)
})

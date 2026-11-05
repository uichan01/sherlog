import test from 'node:test'
import assert from 'node:assert/strict'
import {ProposalModel} from '../src/renderer/src/parsing-profile/backend/proposalModel.ts'
const logs={moduleId:'PM1',date:'20261015',resolvedPath:'C:/logs/20261015',dataSource:'backend'}
const files=['sequence','submodule','alarm'].map(kind=>({source_root:'PM1',source_file:`20261015/${kind}.log`,date:logs.date,size:100,mtime:1}))
const ok=(data)=>({ok:true,status:200,data,etag:'"1"'}),failure=code=>({ok:false,status:503,error:{code}})
function fixture(){const calls=[],settings={modules:[{module_id:'PM1',equipment_id:'EQ1',pm:'PM1',root:{path_template:'C:/logs/{날짜}'}}],alarm_roots:{},defaults:{ai_enabled:true}}
 const api={getSettings:async()=>ok(settings),listCatalogFiles:async input=>{calls.push(['list',input]);return ok({items:files,page:{provisional:false,next_cursor:null,previous_cursor:null},total_files:3})},proposeProfile:async input=>{calls.push(['propose',input]);return ok({profile_version:'candidate-v1',profile:{name:'candidate',version:1,source:'llm',status:'draft'},validation:null,generation:{}})}}
 const model=new ProposalModel(api,logs);return {api,model,calls,settings}
}
async function ready(f){await f.model.loadAll();f.model.edit({name:'candidate',version:1,consent:true,instructions:'custom request'});for(let i=0;i<3;i++)f.model.choose(files[i],['sequence','submodule','alarm'][i])}
test('requires explicit types and consent; forwards registered relative references and feedback only',async()=>{
 const f=fixture();await f.model.loadAll();f.model.edit({name:'candidate'});assert.match(f.model.reason(),/각각/);for(let i=0;i<3;i++)f.model.choose(files[i],['sequence','submodule','alarm'][i]);assert.match(f.model.reason(),/동의/);assert.equal(await f.model.propose(),null);assert.equal(f.calls.length,1);f.model.edit({consent:true,instructions:'custom request'});assert.equal(await f.model.propose(),'candidate-v1');assert.deepEqual(f.calls.at(-1)[1].body,{name:'candidate',version:1,samples:{module_id:'PM1',target_date:logs.date,files:files.map((file,i)=>({source_root:file.source_root,source_file:file.source_file,log_type:['sequence','submodule','alarm'][i]}))},instructions:'custom request'});f.model.dispose()
})
test('unlisted files and unsupported kinds cannot become samples; reload clears all selections',async()=>{
 const f=fixture();await ready(f);f.model.choose({source_root:'PM1',source_file:'other'},'alarm');f.model.choose(files[0],'unknown');assert.equal(f.model.snapshot().selected.length,3);await f.model.loadAll();assert.equal(f.model.snapshot().selected.length,0);f.model.dispose()
})
test('settings changes and AI disabled prevent generation; input survives failures',async()=>{
 const f=fixture();await ready(f);f.settings.modules[0].root.path_template='C:/changed/{날짜}';assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,/바뀌/);assert.equal(f.calls.filter(([name])=>name==='propose').length,0);f.settings.modules[0].root.path_template='C:/logs/{날짜}';f.settings.defaults.ai_enabled=false;await f.model.propose();assert.match(f.model.snapshot().error,/꺼져/);assert.equal(f.model.snapshot().name,'candidate');assert.equal(f.model.snapshot().selected.length,3);f.model.dispose()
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
async function readyAlarm(f){await f.model.loadAll();f.model.edit({name:'candidate',consent:true});f.model.choose(files[0],'sequence');f.model.choose(files[1],'submodule');f.model.choose(f.alarmFile,'alarm','alarm')}

test('separate alarm references are forwarded unchanged; module files cannot impersonate the alarm root',async()=>{
 const f=alarmFixture();await readyAlarm(f)
 assert.equal(f.model.snapshot().catalogs.module.page.total_files,106)
 assert.equal(f.model.snapshot().catalogs.alarm.page.total_files,2)
 f.model.choose(files[0],'alarm');assert.equal(f.model.snapshot().selected[0].log_type,'sequence')
 f.model.choose(f.alarmFile,'sequence','alarm');assert.equal(f.model.snapshot().selected.at(-1).log_type,'alarm')
 assert.equal(await f.model.propose(),'candidate-v1')
 assert.deepEqual(f.calls.at(-1)[1].body.samples.files.at(-1),{source_root:'alarm',source_file:files[2].source_file,log_type:'alarm'})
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
 assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,/바뀌/)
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

test('the combined selection limit is twenty across both sources',async()=>{
 const f=alarmFixture();const many=Array.from({length:20},(_,i)=>({...files[0],source_file:`file${i}.log`}))
 f.api.listCatalogFiles=async input=>ok({items:input.query.source==='alarm'?[f.alarmFile]:many,page:{provisional:false},total_files:20})
 await f.model.loadAll();for(const file of many)f.model.choose(file,'sequence')
 f.model.choose(f.alarmFile,'alarm','alarm');assert.equal(f.model.snapshot().selected.length,20);assert.match(f.model.snapshot().error,/20개/);f.model.dispose()
})

test('AI unavailable distinguishes public failure stages and preserves a safe request id',async()=>{
 for(const [message,expected] of [['AI 프로파일 생성기가 연결되지 않았습니다.',/초기화/],['AI 제공자 또는 토크나이저를 사용할 수 없습니다.',/입력 준비/],['AI 제공자를 사용할 수 없습니다.',/요청 처리 중/],['PRIVATE_PROVIDER_TEXT',/AI 생성 요청을 처리하지 못했어요/]]){
  const f=fixture();await ready(f);f.api.proposeProfile=async()=>({ok:false,status:503,error:{code:'AI_UNAVAILABLE',message,request_id:'safe-id_123'}})
  assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,expected);assert.match(f.model.snapshot().error,/safe-id_123/);assert.ok(!f.model.snapshot().error.includes('PRIVATE_PROVIDER_TEXT'));assert.equal(f.model.snapshot().selected.length,3);f.model.dispose()
 }
})

test('unsafe diagnostic text stays hidden and alarm source validation has specific guidance',async()=>{
 const f=fixture();await ready(f);f.api.proposeProfile=async()=>({ok:false,status:422,error:{code:'VALIDATION_ERROR',message:'PRIVATE_TEXT',details:[{field:'samples.files.source_root',reason:'PRIVATE_REASON'}],request_id:'bad id PRIVATE_KEY'}})
 assert.equal(await f.model.propose(),null);assert.match(f.model.snapshot().error,/표본의 출처/);assert.ok(!f.model.snapshot().error.includes('PRIVATE'));f.model.dispose()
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

test('batch source guards and combined twenty-file limit never apply a partial selection',async()=>{
 const f=alarmFixture(),many=Array.from({length:21},(_,i)=>({...files[0],source_file:`bulk${i}.log`}))
 f.api.listCatalogFiles=async input=>ok({items:input.query.source==='alarm'?[f.alarmFile]:many,page:{provisional:false}})
 await f.model.loadAll();const refs=many.map(file=>({...file,source:'module'})),alarm={...f.alarmFile,source:'alarm'}
 assert.equal(f.model.assign(refs,'sequence'),false);assert.equal(f.model.snapshot().selected.length,0)
 assert.equal(f.model.assign(refs.slice(0,19),'sequence'),true)
 assert.equal(f.model.assign([refs[19],refs[20]],'submodule'),false);assert.equal(f.model.snapshot().selected.length,19)
 assert.equal(f.model.assign([alarm],'submodule'),false)
 assert.equal(f.model.assign([refs[19]],'alarm'),false)
 assert.equal(f.model.assign([{...refs[0],source:'alarm'}],'alarm'),false)
 assert.equal(f.model.assign([alarm],'alarm'),true);assert.equal(f.model.snapshot().selected.length,20)
 f.model.dispose();assert.equal(f.model.assign([refs[0]],'submodule'),false)
 f.model.remove([alarm]);assert.equal(f.model.snapshot().selected.length,20)
})

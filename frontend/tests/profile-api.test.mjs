import test from 'node:test'
import assert from 'node:assert/strict'
import { BackendProfileModel, reportAllows } from '../src/renderer/src/parsing-profile/backend/model.ts'
import { manualError } from '../src/renderer/src/parsing-profile/backend/manualErrors.ts'
import { profileDetails } from '../src/renderer/src/parsing-profile/backend/profileDetails.ts'
import { warningDetails } from '../src/renderer/src/parsing-profile/backend/validationNotes.ts'

test('-476: manual editor keeps diagnostics separate from concise field guidance',async()=>{
 const error={code:'VALIDATION_ERROR',message:'untrusted message',details:[{field:'body.profile.log_types[0].rules[3].regex',reason:'정규식 문법을 확인해 주세요.'}],request_id:'diagnostic-only',retryable:false}
 const display=manualError(error,[{log_type:'sequence'}])
 assert.deepEqual(display.hints,['Sequence → 메시지 규칙 4 → 정규식: 정규식 문법을 확인해 주세요.'])
 assert.ok(!display.summary.includes('diagnostic-only'));assert.ok(display.details.join(' ').includes('diagnostic-only'))
 const f=fixture(),model=f.model();await model.load();const before=model.snapshot()
 f.api.createProfile=async()=>({ok:false,status:422,error})
 await model.create(profile())
 assert.equal(model.snapshot().selectedId,before.selectedId);assert.equal(model.snapshot().live,before.live)
 assert.equal(model.snapshot().manualError.hints[0],display.hints[0])
 model.clearManualError();assert.equal(model.snapshot().manualError,null);model.dispose()
})
const logs={version:1,moduleId:'Module1',date:'20261015',resolvedPath:'C:\\logs\\20261015',dataSource:'backend',pathSource:'settings-api',selectionRule:'process-start-date',summary:{date:'20261015',file_count:2,first_ts:null,last_ts:null,recipes:[]}}
const id='수동/규칙:테스트@v1',root={path_template:'C:\\logs\\{날짜}',source_type:'SYNTHETIC',masking_scope:'test'}
const profile=()=>({name:'수동/규칙:테스트',version:1,status:'draft',source:'manual',description:'preserve',log_types:[{log_type:'sequence',file_patterns:['^s[.]log$'],header:{regex:'x'},rules:[],continuation:true}]})
const validation=(allow=false)=>({selection:{module_id:'Module1',target_date:'20261015'},roots:{Module1:root},files:[],checked_at:'2026-10-28',allow_alarm_unavailable:allow,warnings:allow?['ALARM_UNAVAILABLE_ACCEPTED']:['ALARM_UNAVAILABLE_NOT_ACCEPTED'],report:{profile_version:id,can_proceed:true,max_lines:200,log_types:['sequence','submodule'].map(log_type=>({log_type,verdict:'all',files:1,total:200,passed:200,info:200,rate:1,rules:[]}))}})
const ok=(data,etag='"1"')=>({ok:true,status:200,data,etag})
function fixture(){let record={profile_version:id,profile:profile(),validation:null,generation:{}},tag='"1"';const calls=[]
 const api={getSettings:async()=>ok({modules:[{module_id:'Module1',equipment_id:'EQ1',pm:'Module1',root}]}),listProfiles:async()=>ok({items:[{profile_version:id,...record.profile,can_proceed:null}],page:{next_cursor:null,previous_cursor:null,provisional:false}}),getProfile:async input=>{calls.push(['get',input]);return ok(structuredClone(record),tag)},createProfile:async input=>{calls.push(['create',input]);record={...record,profile:structuredClone(input.body.profile),validation:null};tag='"new"';return ok(structuredClone(record),tag)},replaceProfileDraft:async input=>{calls.push(['replace',input]);record={...record,profile:structuredClone(input.body.profile),validation:null};tag='"edit"';return ok(structuredClone(record),tag)},validateProfile:async input=>{calls.push(['validate',input]);const value=validation(input.body.allow_alarm_unavailable);record.validation=value;if(record.profile.status!=='approved')record.profile.status=input.body.allow_alarm_unavailable?'validated':'draft';tag='"validated"';return ok(structuredClone(value),tag)},approveProfile:async input=>{calls.push(['approve',input]);record.profile.status='approved';tag='"approved"';return ok(structuredClone(record),tag)}}
 return {api,calls,record:()=>record,model:()=>new BackendProfileModel(api,logs)}
}
test('-348: without a module default the latest built-in profile is picked before other approved ones',async()=>{
 const f=fixture(),row=(name,version,builtin)=>({profile_version:`${name}-v${version}`,name,version,status:'approved',source:'manual',log_types:['sequence'],can_proceed:null,builtin})
 f.api.listProfiles=async()=>ok({items:[row('A',1,null),row('기본',7,'previous'),row('기본',8,'latest')],page:{next_cursor:null,previous_cursor:null,provisional:false}})
 f.api.getProfile=async input=>ok({profile_version:input.query.profile_version,profile:{...profile(),status:'approved'},validation:null,generation:{}})
 const model=f.model();await model.load();assert.equal(model.snapshot().selectedId,'기본-v8');model.dispose()
})
test('-349: deleting refreshes the list, a refusal shows the reasons and keeps the selection, the selected one is cleared',async()=>{
 const f=fixture(),row=(name,builtin=null)=>({profile_version:`${name}-v1`,name,version:1,status:'approved',source:'manual',log_types:['sequence'],can_proceed:null,builtin})
 let items=[row('기본','latest'),row('used'),row('spare')];const deleted=[],lists=[]
 f.api.listProfiles=async()=>{lists.push(1);return ok({items:structuredClone(items),page:{next_cursor:null,previous_cursor:null,provisional:false}})}
 f.api.getProfile=async input=>{f.calls.push(['get',input]);return ok({profile_version:input.query.profile_version,profile:{...profile(),status:'approved'},validation:null,generation:{}},`"${input.query.profile_version}"`)}
 f.api.deleteProfile=async input=>{deleted.push(input);if(input.query.profile_version==='used-v1')return {ok:false,status:409,error:{code:'PROFILE_IN_USE',message:'사용 중인 프로파일은 삭제할 수 없습니다.',details:[{field:'analysis_job',reason:'이 프로파일로 접수한 분석이 2건 있습니다.'}]}};items=items.filter(x=>x.profile_version!==input.query.profile_version);return {ok:true,status:204,data:null,etag:null}}
 const model=f.model();await model.load();assert.equal(model.snapshot().selectedId,'기본-v1');const fresh=model.snapshot().fresh
 assert.equal(await model.remove({profile_version:'used-v1'}),'사용 중인 프로파일은 삭제할 수 없습니다. 이 프로파일로 접수한 분석이 2건 있습니다.')
 assert.deepEqual(deleted.at(-1),{query:{profile_version:'used-v1'},if_match:'"used-v1"'});assert.equal(model.snapshot().selectedId,'기본-v1');assert.equal(model.snapshot().fresh,fresh);assert.equal(model.snapshot().working,false)
 const before=lists.length;assert.equal(await model.remove({profile_version:'spare-v1'}),'');assert.equal(lists.length,before+1)
 assert.deepEqual(model.snapshot().page.items.map(x=>x.profile_version),['기본-v1','used-v1']);assert.equal(model.snapshot().selectedId,'기본-v1')
 items=[row('기본','latest'),row('mine')];await model.select('mine-v1');const etag=model.snapshot().etag,gets=f.calls.length
 assert.equal(await model.remove({profile_version:'mine-v1'}),'');assert.equal(deleted.at(-1).if_match,etag);assert.equal(f.calls[gets][1].query.profile_version,'기본-v1')  // no extra read: the selected ETag is used
 assert.equal(model.snapshot().selectedId,'기본-v1');assert.notEqual(model.snapshot().record?.profile_version,'mine-v1');model.dispose()
})
test('opaque profile IDs and stored reports are rechecked against current files on selection',async()=>{
 const f=fixture();f.record().profile.status='validated';f.record().validation=validation(true);const model=f.model();await model.load();assert.equal(model.snapshot().selectedId,id);assert.equal(model.snapshot().record.profile.description,'preserve');assert.equal(model.snapshot().fresh,true);assert.equal(f.calls.filter(([name])=>name==='validate').length,1);assert.ok(model.approvalReason());assert.equal(model.selection(),null);assert.equal(f.calls[0][1].query.profile_version,id);model.dispose()
})
test('actual validation forwards scope/ETag/explicit alarm consent and raw DATA counts',async()=>{
 const f=fixture(),model=f.model();await model.load();const call=f.calls.find(([name])=>name==='validate')[1];assert.equal(call.if_match,'"1"');assert.deepEqual(call.body,{selection:{module_id:'Module1',target_date:'20261015'},allow_alarm_unavailable:false});assert.equal(model.snapshot().live.report.log_types[0].total,200);assert.equal(model.snapshot().fresh,true);assert.equal(reportAllows(model.snapshot().live),false);assert.ok(model.approvalReason());model.dispose()
})
test('changing alarm consent invalidates validation; informational warnings do not block approval or handoff',async()=>{
 const f=fixture(),model=f.model();await model.load();await model.validate();model.allowAlarm(true);assert.equal(model.snapshot().fresh,false);await model.approve();assert.equal(f.calls.filter(([name])=>name==='approve').length,0);await model.validate();assert.equal(model.approvalReason(),'');await model.approve();assert.equal(model.snapshot().record.profile.status,'approved');const call=f.calls.find(([name])=>name==='approve')[1];assert.deepEqual(call,{query:{profile_version:id},if_match:'"validated"'});assert.equal(model.selection().source,'backend');model.selection().validation.warnings.push('mutated');assert.equal(model.snapshot().live.warnings.length,1);model.dispose()
})
test('-394: a refused manual registration keeps the current selection and says why; a saved one is selected and checked',async()=>{
 const f=fixture(),model=f.model();await model.load();const before=model.snapshot();assert.equal(before.fresh,true)
 for(const [code,reason] of [['RESOURCE_IN_USE',/같은 이름·버전/],['VALIDATION_ERROR',/규칙 JSON 검사 실패/]]){
  f.api.createProfile=async()=>({ok:false,status:code==='RESOURCE_IN_USE'?409:422,error:{code,message:'server text'}})
  assert.match(await model.create({...profile(),name:'새 규칙'}),reason)
  const after=model.snapshot();assert.equal(after.fresh,true);assert.equal(after.live,before.live);assert.equal(after.selectedId,id);assert.equal(after.error,'');assert.equal(after.working,false)
 }
 const validations=f.calls.filter(([name])=>name==='validate').length;f.api.createProfile=fixture().api.createProfile
 assert.equal(await model.create(profile()),'');assert.equal(model.snapshot().selectedId,id);assert.equal(f.calls.filter(([name])=>name==='validate').length,validations+1);assert.equal(model.snapshot().fresh,true);model.dispose()
})
test('draft replacement preserves optional fields and invalidates old proof; approved profiles cannot be edited',async()=>{
 const f=fixture(),model=f.model();await model.load();const changed={...profile(),description:'updated'};assert.equal(await model.save(changed,true),true);assert.equal(f.calls.find(([name])=>name==='replace')[1].if_match,'"validated"');assert.equal(model.snapshot().record.profile.log_types[0].continuation,true);assert.equal(model.snapshot().fresh,true);assert.ok(model.snapshot().record.validation);f.record().profile.status='approved';await model.select(id);assert.equal(await model.save(changed,true),false);model.dispose()
})
test('412 and revalidation failures never become success or admit stale approval',async()=>{
 const f=fixture(),model=f.model();await model.load();f.api.replaceProfileDraft=async()=>({ok:false,status:412,error:{code:'EDIT_CONFLICT'}});assert.equal(await model.save(profile(),true),false);assert.equal(model.snapshot().conflict,true);assert.match(model.snapshot().error,/규칙 변경됨/);assert.equal(model.snapshot().record.profile.name,profile().name);await model.select(id);model.allowAlarm(true);await model.validate();model.acceptWarnings(true);f.api.approveProfile=async()=>({ok:false,status:409,error:{code:'REVALIDATION_REQUIRED'}});await model.approve();assert.equal(model.snapshot().fresh,false);assert.equal(model.selection(),null);assert.match(model.snapshot().error,/다시 검증/);model.dispose()
})
test('late detail and disposed responses cannot replace current selection',async()=>{
 const f=fixture(),model=f.model();let finish;f.api.getProfile=async input=>input.query.profile_version==='old'?await new Promise(resolve=>finish=resolve):ok({...f.record(),profile_version:'new'});const old=model.select('old');await model.select('new');finish(ok({...f.record(),profile_version:'old'}));await old;assert.equal(model.snapshot().record.profile_version,'new');const pending=model.select('old');model.dispose();finish(ok({...f.record(),profile_version:'old'}));await pending;assert.equal(model.snapshot().record,null)
})
test('mismatched scope and response profile block validation and no AI endpoint is called',async()=>{
 const f=fixture(),model=f.model();await model.load();const validated=f.calls.filter(([name])=>name==='validate').length;f.api.getSettings=async()=>ok({modules:[{module_id:'Module1',equipment_id:'EQ1',pm:'Module1',root:{...root,path_template:'C:\\changed\\{날짜}'}}]});await model.validate();assert.match(model.snapshot().error,/경로 변경됨/);assert.equal(f.calls.filter(([name])=>name==='validate').length,validated);model.dispose()
})
test('duplicate validation click starts once and approval remains blocked while working',async()=>{
 const f=fixture(),model=f.model();await model.load();let finish,count=0;f.api.validateProfile=async()=>{count++;return new Promise(resolve=>finish=resolve)};const pending=model.validate();await new Promise(resolve=>setTimeout(resolve,0));await model.validate();await model.approve();assert.equal(f.calls.filter(([name])=>name==='approve').length,0);assert.equal(count,1);model.dispose();finish(ok(validation()));await pending;assert.equal(model.snapshot().fresh,false)
})
test('-575: the picker reads a profile for its details without changing the selection',async()=>{
 const f=fixture(),model=f.model();await model.load();const before=model.snapshot()
 const other={...f.record(),profile_version:'other-v2',profile:{...profile(),name:'other',version:2}}
 f.api.getProfile=async input=>{f.calls.push(['get',input]);return input.query.profile_version==='other-v2'?ok(structuredClone(other),'"o"'):ok(structuredClone(f.record()),'"1"')}
 const record=await model.details('other-v2')
 assert.equal(record.profile.name,'other');record.profile.name='changed';assert.equal(other.profile.name,'other')
 assert.equal(model.snapshot().selectedId,before.selectedId);assert.equal(model.snapshot().record,before.record);assert.equal(model.snapshot().live,before.live)
 f.api.getProfile=async()=>({ok:false,status:404,error:{code:'RESOURCE_NOT_FOUND',message:'x',details:[],request_id:'r',retryable:false}})
 await assert.rejects(model.details('gone-v1'),/프로파일·모듈 없음/);assert.equal(model.snapshot().error,before.error)
 f.api.getProfile=async()=>ok(structuredClone(other))
 await assert.rejects(model.details('another-v3'),/불일치/);model.dispose()
})
test('-575: details show each kind\'s files, header, rule shapes and process names in plain words',()=>{
 const view=profileDetails({name:'기본',version:11,status:'approved',source:'manual',description:'built-in',log_types:[
  {log_type:'sequence',file_patterns:['^(?i:sequence)_(?P<hour>\\d{2})\\.log$'],header:{regex:'^\\[(?P<ts>[^\\]]+)\\]',ts_format:'%Y/%m/%d %H:%M:%S.%f'},encodings:['utf-8'],
   rules:[{id:'process_run',regex:'x',template:'[<*>] ===> Run PROCESS <*>',event_type:'process_run'},{id:'oops',regex:'y',template:'<*> ERROR <*>',event_type:'error',level:'ERROR'}],
   process_type_map:{FUNC_FNC_PROC:'PROC',FUNC_FNC_POST:'POST'}},
  {log_type:'alarm',file_patterns:['^\\d{8}\\.log$'],header:{regex:'^'},rules:[{id:'act',regex:'z',template:'[ACT]<*>',event_type:'alarm_act'}],continuation:true}]})
 assert.equal(view.title,'기본 v11');assert.equal(view.status,'승인됨');assert.equal(view.source,'수동 작성');assert.equal(view.description,'built-in')
 const [sequence,alarm]=view.kinds
 assert.equal(sequence.label,'Sequence');assert.equal(sequence.tsFormat,'%Y/%m/%d %H:%M:%S.%f');assert.equal(sequence.encodings,'utf-8')
 assert.equal(sequence.continuation,'붙이지 않음');assert.equal(sequence.processTypes,'FUNC_FNC_PROC → PROC · FUNC_FNC_POST → POST')
 assert.deepEqual(sequence.rules.map(r=>[r.id,r.kind,r.level]),[['process_run','공정 시작','기본'],['oops','오류','ERROR']])
 assert.equal(alarm.label,'Alarm');assert.equal(alarm.tsFormat,'시각 없음');assert.equal(alarm.continuation,'앞 줄에 붙임');assert.equal(alarm.processTypes,'')
 assert.equal(alarm.encodings,'utf-8 · cp949')  // the profile default when a kind names none
 assert.equal(profileDetails({name:'후보',version:1,status:'draft',source:'llm',log_types:[]}).source,'AI 생성')
 assert.equal(profileDetails({name:'기본',version:10,status:'approved',source:'manual',log_types:[]},'previous').source,'앱 기본(이전)')
})

test('-579: validation notices name the log types and line counts they are about',()=>{
 const kind=(log_type,total,passed,failed_files)=>({log_type,verdict:passed===total?'all':'partial',files:1,total,passed,info:0,rate:passed/total,rules:[],failed_files})
 const value={selection:{module_id:'Module1',target_date:'20261015'},roots:{},checked_at:'2026-11-13',allow_alarm_unavailable:false,warnings:['PARTIAL_PARSE_COVERAGE','FULL_PARSE_FAILURE'],
  files:[{source_root:'Module1',source_file:'20261015/sequence.log',log_type:'sequence'},{source_root:'Module1',source_file:'20261015/sub_1.log',log_type:'submodule'},{source_root:'Module1',source_file:'20261015/sub_2.log',log_type:'submodule'}],
  report:{profile_version:'p',can_proceed:true,max_lines:200,log_types:[kind('sequence',200,200),kind('submodule',2400,2397,{'20261015/sub_2.log':'locked'})]},
  full_trial:{files:3,checked_files:2,lines:12000,unparsed_lines:3,partial_lines:2,failed_files:{'20261015/sub_2.log':'locked'},pair_statuses:{},missing_metadata:{},file_captures:{},examples:{},can_approve:false,
   kind_lines:{submodule:{lines:9000,unparsed:3,partial:2},sequence:{lines:3000,unparsed:0,partial:0}}}}
 assert.deepEqual(warningDetails('PARTIAL_PARSE_COVERAGE',value),['Submodule: 표본 2,400줄 중 3줄 못 읽음 · 읽기 실패 파일 1개'])
 assert.deepEqual(warningDetails('FULL_PARSE_FAILURE',value),['Submodule: 전체 9,000줄 중 미파싱 3 · 부분 파싱 2 · 읽기 실패 파일 1개'])
 const old=structuredClone(value);delete old.full_trial.kind_lines  // checks saved before -579
 assert.deepEqual(warningDetails('FULL_PARSE_FAILURE',old),['전체 12,000줄 중 미파싱 3 · 부분 파싱 2 · 읽기 실패 파일 1개'])
 const lost=structuredClone(value);lost.files.push({source_root:'alarm',source_file:'20261015.log',log_type:'alarm'});lost.full_trial.failed_files['20261015.log']='locked'
 assert.deepEqual(warningDetails('FULL_PARSE_FAILURE',lost),['Submodule: 전체 9,000줄 중 미파싱 3 · 부분 파싱 2 · 읽기 실패 파일 1개','Alarm: 읽기 실패 파일 1개'])
 assert.deepEqual(warningDetails('UNKNOWN_FILES',value),[]);assert.deepEqual(warningDetails('PARTIAL_PARSE_COVERAGE',null),[])
})

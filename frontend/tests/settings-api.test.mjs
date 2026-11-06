import test from 'node:test'
import assert from 'node:assert/strict'
import { createBackendSettingsAdapter, settingsView, settingsWrite, emptyBackendSettings } from '../src/renderer/src/analysis-settings/backendAdapter.ts'
import { SettingsModel } from '../src/renderer/src/analysis-settings/model.ts'
const fixture=()=>({modules:[{module_id:'mod-1',equipment_id:'EQ1',aliases:['PM6'],pm:'Module1',root:{path_template:'C:\\logs\\{날짜}',source_type:'REAL_MASKED',masking_scope:'PM alias'},default_profile_version:'approved-v2',default_baselines:['base-v1']}],alarm_roots:{},default_module_id:'mod-1',defaults:{missing_end_minutes:10,deviation_percent:5,ai_enabled:false,max_evidence_lines:100,rules_version:'rules-demo-v1'},result_directory:'C:\\results',retention_count:20,remember_last_selection:true})
function fake(){let stored=fixture(),etag='"1"';const writes=[];return {writes,get stored(){return structuredClone(stored)},change(){stored.retention_count=60;etag='"external"'},api:{getConnectionStatus:async()=>({state:'ready',code:null}),getSettings:async()=>({ok:true,status:200,data:structuredClone(stored),etag}),replaceSettings:async input=>{writes.push(structuredClone(input));if(input.if_match!==etag)return {ok:false,status:412,error:{code:'EDIT_CONFLICT',message:'conflict'}};stored=structuredClone(input.body);stored.modules=stored.modules.map((row,i)=>({...row,module_id:row.module_id??'issued-'+i}));etag='"next"';return {ok:true,status:200,data:structuredClone(stored),etag}},checkModule:async({query})=>({ok:true,status:200,data:{module_id:query.module_id,state:'available',checked_at:'2026-10-28',message:null},etag:null})}}}
test('whole DTO translation preserves hidden references, aliases, root metadata, policy version and result directory',()=>{
 const original=fixture(),data=settingsView(original);data.deviationPercent=9;data.modules[0].pathTemplate='C:\\new\\{날짜}'
 const updated=settingsWrite(data,original)
 assert.equal(updated.defaults.deviation_percent,9);assert.equal(updated.defaults.rules_version,original.defaults.rules_version);assert.equal(updated.result_directory,original.result_directory)
 assert.deepEqual(updated.modules[0].aliases,original.modules[0].aliases);assert.deepEqual(updated.modules[0].default_baselines,['base-v1']);assert.equal(updated.modules[0].default_profile_version,'approved-v2');assert.equal(updated.modules[0].root.source_type,'REAL_MASKED')
 assert.equal(original.modules[0].root.path_template,'C:\\logs\\{날짜}')
 assert.equal(settingsWrite({...data,modules:[{...data.modules[0],name:'Renamed'}]},original).modules[0].module_id,'mod-1')
 assert.equal(settingsWrite({...data,modules:[{...data.modules[0],sourceType:undefined,maskingScope:undefined}]},original).modules[0].root.source_type,'REAL')
})
test('real model load/save uses ETag and returns normalized new PM identity without mock fallback',async()=>{
 const server=fake(),model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());assert.equal(model.busy(),true)
 await model.load();assert.equal(model.capture().source,'backend');assert.equal(model.dirty(),false)
 model.addModule({equipmentId:'EQ1',aliases:[],name:'Module2',pathTemplate:'D:\\dummy\\{날짜}',sourceType:'SYNTHETIC',maskingScope:'synthetic'})
 await model.save();assert.equal(model.snapshot().error,'');assert.equal(model.capture().data.modules[1].id,'issued-1');assert.equal(server.writes[0].if_match,'"1"');assert.match(model.snapshot().notice,/설정 저장됨/);model.dispose()
})

test('new module and alarm roots default to equipment logs with optional masking, preserving legacy roots',async()=>{
 const previous=fixture(),view=settingsView(previous)
 view.modules.push({id:'new',equipmentId:'EQ2',aliases:[],name:'PM2',pathTemplate:'D:\\equipment\\{날짜}'})
 view.alarmRoots={EQ1:{path_template:'D:\\alarm\\{날짜}.log'}}
 const body=settingsWrite(view,previous)
 assert.deepEqual(body.modules[0].root,previous.modules[0].root)
 assert.equal(body.modules[1].root.source_type,'REAL');assert.equal(body.modules[1].root.masking_scope,'')
 assert.equal(body.alarm_roots.EQ1.source_type,'REAL');assert.equal(body.alarm_roots.EQ1.masking_scope,'')
 const server=fake(),model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());await model.load()
 assert.equal(await model.registerModule({equipmentId:'EQ2',name:'PM2',pathTemplate:'D:\\equipment\\{날짜}'}),true)
 assert.equal(model.capture().data.modules[1].sourceType,'REAL');assert.equal(model.capture().data.modules[1].maskingScope,'');model.dispose()
})
test('412 retains draft and old snapshot, blocks stale retry, and explicit reload admits latest server settings',async()=>{
 const server=fake(),model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());await model.load();model.edit('retentionCount',30);server.change();await model.save()
 assert.equal(model.snapshot().conflict,true);assert.equal(model.snapshot().draft.retentionCount,30);assert.equal(model.capture().data.retentionCount,20);await model.save();assert.equal(server.writes.length,1)
 await model.load();assert.equal(model.snapshot().conflict,false);assert.equal(model.snapshot().draft.retentionCount,60);model.edit('retentionCount',40);await model.save();assert.equal(server.writes[1].if_match,'"external"');assert.equal(model.capture().data.retentionCount,40);model.dispose()
})
test('saved path check reports actual access; unsaved path must be saved first',async()=>{
 const server=fake(),model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());await model.load();await new Promise(r=>setTimeout(r,20));assert.ok(model.snapshot().checks['mod-1'],'-315: checked on its own after load');await model.check('mod-1');assert.equal(model.snapshot().checks['mod-1'].source,'backend')
 model.editModule('mod-1',{pathTemplate:'D:\\new\\{날짜}'});await model.check('mod-1');assert.match(model.snapshot().checkErrors['mod-1'],/먼저 저장/);assert.equal(model.snapshot().checks['mod-1'],undefined);model.dispose()
})
test('write failure retains draft and no successful notice, startup failure leaves editing locked',async()=>{
 const server=fake();server.api.replaceSettings=async()=>({ok:false,status:500,error:{code:'SETTINGS_WRITE_FAILED',message:'failure'}})
 const model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());await model.load();model.edit('retentionCount',30);await model.save();assert.equal(model.capture().data.retentionCount,20);assert.equal(model.snapshot().draft.retentionCount,30);assert.match(model.snapshot().error,/저장 실패/);assert.equal(model.snapshot().notice,'');model.dispose()
 server.api.getConnectionStatus=async()=>({state:'failed',code:'failed'});const other=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());await other.load();assert.equal(other.snapshot().loaded,false);assert.equal(other.busy(),true);assert.deepEqual(other.snapshot().draft.modules,[]);assert.equal(other.requestLeave(),true);other.dispose()
})
test('empty first-install settings load and save policies without creating fake PMs or alarm paths',async()=>{
 const server=fake();server.api.getSettings=async()=>({ok:true,status:200,data:{...fixture(),modules:[],default_module_id:null,alarm_roots:{}},etag:'"empty"'});server.api.replaceSettings=async input=>({ok:true,status:200,data:input.body,etag:'"saved"'})
 const model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());await model.load();assert.equal(model.snapshot().loaded,true);assert.deepEqual(model.snapshot().draft.modules,[]);model.edit('retentionCount',35);await model.save();assert.equal(model.snapshot().error,'');assert.equal(model.capture().data.retentionCount,35);model.dispose()
})
test('-351: deleting the last module saves an empty list and clears the default module',async()=>{
 const server=fake(),model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());await model.load();assert.equal(model.snapshot().draft.defaultModule,'mod-1')
 assert.equal(await model.removeModule('mod-1'),true);assert.equal(model.snapshot().error,'')
 assert.deepEqual(server.writes.at(-1).body.modules,[]);assert.equal(server.writes.at(-1).body.default_module_id,null);assert.deepEqual(server.stored.modules,[])
 assert.deepEqual(model.capture().data.modules,[]);assert.equal(model.capture().data.defaultModule,'');assert.equal(model.dirty(),false);model.dispose()
})
test('disposed and superseded loads cannot populate the screen',async()=>{
 let resolve;const server=fake();server.api.getSettings=()=>new Promise(r=>resolve=r);const model=new SettingsModel(createBackendSettingsAdapter(server.api),emptyBackendSettings());const pending=model.load();await new Promise(r=>setTimeout(r,0));model.dispose();resolve({ok:true,status:200,data:fixture(),etag:'"1"'});await pending;assert.equal(model.snapshot().loaded,false)
})

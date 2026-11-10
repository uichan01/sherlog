import test from 'node:test'
import assert from 'node:assert/strict'
import { settingsView, settingsWrite, savedSettingsMatch, createBackendSettingsAdapter, emptyBackendSettings } from '../src/renderer/src/analysis-settings/backendAdapter.ts'
import { settingsProblems, SettingsModel, alarmFileRule } from '../src/renderer/src/analysis-settings/model.ts'
import { PmCandidatesModel } from '../src/renderer/src/analysis-settings/pmCandidates.ts'
const root={path_template:'C:\\logs\\{날짜}',source_type:'SYNTHETIC',masking_scope:'unit'}
const module=(id,equipment)=>({module_id:id,equipment_id:equipment,pm:'Module1',aliases:['PM6'],root,alarm_root:null,default_profile_version:null,default_baselines:[]})
const fixture=()=>({modules:[module('id-1','EQ1'),module('id-2','EQ2')],alarm_roots:{EQ1:root,EQ2:{...root,path_template:'D:\\alarms\\{날짜}.log'}},default_module_id:'id-2',defaults:{missing_end_minutes:10,deviation_percent:5,max_evidence_lines:100,rules_version:'rules-demo-v1'},result_directory:'C:\\results',retention_count:20,remember_last_selection:true})
test('equipment-scoped PM/alias identity and alarms round-trip independently of labels',()=>{
 const original=fixture(),view=settingsView(original)
 assert.equal(settingsProblems(view,true).length,0);assert.equal(view.modules[0].id,'id-1');assert.equal(view.defaultModule,'id-2')
 assert.deepEqual(settingsWrite(view,original),original)
 view.modules[0].name='PM-renamed';view.modules[0].pathTemplate='E:\\new\\{날짜}'
 assert.equal(settingsWrite(view,original).modules[0].module_id,'id-1')
 view.modules[0].equipmentId='EQ3';assert.throws(()=>settingsWrite(view,original),/변경 불가/)
})
test('same equipment PM/alias collision is blocked; removing last module of equipment clears only its alarm',()=>{
 const original=fixture(),view=settingsView(original)
 view.modules[1].equipmentId='EQ1';assert.ok(settingsProblems(view,true).length)
 view.modules[1].equipmentId='EQ2';view.modules[0].aliases=['Module1'];assert.ok(settingsProblems(view,true).length)
 const filtered={...settingsView(original),modules:[settingsView(original).modules[0]],defaultModule:''}
 assert.deepEqual(Object.keys(settingsWrite(filtered,original).alarm_roots),['EQ1'])
})
test('only fresh unique server IDs may differ from a settings PUT; no unrequested mutations accepted',()=>{
 const previous=fixture(),view=settingsView(previous);view.modules.push({...view.modules[0],id:'local-new',equipmentId:'EQ3'})
 const body=settingsWrite(view,previous);assert.equal(body.modules[2].module_id,null)
 const saved=structuredClone(body);saved.modules[2].module_id='issued-3'
 assert.equal(savedSettingsMatch(body,saved,previous),true)
 for(const mutate of [s=>s.modules[2].module_id='id-1',s=>s.modules[2].module_id=null,s=>s.modules[0].module_id='unexpected',s=>s.modules[2].equipment_id='other',s=>s.alarm_roots={},s=>s.defaults.max_evidence_lines=99]){const bad=structuredClone(saved);mutate(bad);assert.equal(savedSettingsMatch(body,bad,previous),false)}
 view.defaultModule='local-new';assert.throws(()=>settingsWrite(view,previous),/모듈 등록 후 선택/)
})
const single={state:'single',sampled_files:1,sampled_lines:20,candidates:[{pm:'PM1',line_count:5,evidence:[{source_file:'sequence.log',line_no:4}]}]}
test('PM candidates preserve evidence, distinguish none/error and discard late replies after path/date change',async()=>{
 let resolve,calls=0
 const m=new PmCandidatesModel(async()=>{calls++;if(calls===1)return single;if(calls===2)return {state:'none',sampled_files:0,sampled_lines:0,candidates:[]};if(calls===3)throw Error('ROOT_ACCESS_DENIED');return new Promise(r=>resolve=r)})
 await m.load(root.path_template,'20261006');assert.deepEqual(m.snapshot().result,single)
 await m.load(root.path_template,'20261007');assert.equal(m.snapshot().result.state,'none')
 await m.load(root.path_template,'20261008');assert.equal(m.snapshot().result,null);assert.match(m.snapshot().error,/ROOT_ACCESS_DENIED/)
 const pending=m.load(root.path_template,'20261009');m.reset();resolve(single);await pending;assert.equal(m.snapshot().result,null);assert.equal(m.snapshot().loading,false)
})
test('equipment alarm picker blocks navigation/save and updates only the selected equipment, preserving cancel',async()=>{
 const api={getConnectionStatus:async()=>({state:'ready'}),getSettings:async()=>({ok:true,data:fixture(),etag:'"1"'})}
 const m=new SettingsModel(createBackendSettingsAdapter(api),emptyBackendSettings());await m.load()
 let resolve;const pending=m.pickAlarm(()=>new Promise(r=>resolve=r),false,'EQ1')
 assert.equal(m.busy(),true);assert.equal(m.requestLeave('home'),false)
 resolve({status:'cancelled'});await pending;assert.equal(m.dirty(),false)
 await m.pickAlarm(async()=>({status:'selected',path:'D:\\Alarm\\20261028.log'}),false,'EQ1')
 assert.equal(m.snapshot().draft.alarmRoots.EQ1.path_template,'D:\\Alarm\\{날짜}.log')
 assert.deepEqual(m.snapshot().draft.alarmRoots.EQ2,fixture().alarm_roots.EQ2);m.dispose()
})

test('-234: each PM keeps its own alarm root; folder pick means YYYYMMDD.log inside the folder; -351: a saved file-named template still loads',async()=>{
 const original=fixture();original.modules[0].alarm_root={...root,path_template:'D:\\pm1-alarm\\{날짜}.log'}
 const view=settingsView(original);assert.equal(view.modules[0].alarmRoot.path_template,'D:\\pm1-alarm\\{날짜}.log');assert.equal(view.modules[1].alarmRoot,null)
 assert.deepEqual(settingsWrite(view,original),original)
 view.modules[1].alarmRoot={path_template:'relative\\{날짜}.log',source_type:'REAL',masking_scope:''};assert.ok(settingsProblems(view,true).some(x=>/알람/.test(x)))
 const saved=fixture();saved.modules[0].alarm_root={...root,path_template:'D:\\Alarm\\PM1\\alarm_{날짜}.txt'}  // made by the removed 파일로 지정
 const api={getConnectionStatus:async()=>({state:'ready'}),getSettings:async()=>({ok:true,data:saved,etag:'"1"'})}
 const m=new SettingsModel(createBackendSettingsAdapter(api),emptyBackendSettings());await m.load()
 assert.equal(m.snapshot().error,'');assert.equal(alarmFileRule(m.snapshot().draft.modules[0].alarmRoot.path_template),'alarm_{날짜}.txt')
 await m.pickModuleAlarm('id-2',async()=>({status:'selected',path:'E:\\SCAMS\\PM2_alarm\\'}))
 assert.equal(m.snapshot().draft.modules[1].alarmRoot.path_template,'E:\\SCAMS\\PM2_alarm\\{날짜}.log');assert.equal(m.snapshot().draft.modules[0].alarmRoot.path_template,'D:\\Alarm\\PM1\\alarm_{날짜}.txt')
 assert.equal(await m.pickModuleAlarm('id-2',async()=>({status:'cancelled'})),false);assert.equal(m.snapshot().draft.modules[1].alarmRoot.path_template,'E:\\SCAMS\\PM2_alarm\\{날짜}.log')
})

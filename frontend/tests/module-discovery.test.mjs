import test from 'node:test'
import assert from 'node:assert/strict'
// -570: the code moved under "자세히"; the shown text stays the screen's wording.
import { errorInfo } from '../src/renderer/src/components/error-info.ts'
import { ModuleDiscoveryModel, candidateLabel, displayModuleName, validateDiscovery } from '../src/renderer/src/analysis-settings/moduleDiscovery.ts'
import { createMockDiscovery } from '../src/renderer/src/analysis-settings/mockDiscovery.ts'
import { SettingsModel } from '../src/renderer/src/analysis-settings/model.ts'
import { createBackendSettingsAdapter, emptyBackendSettings } from '../src/renderer/src/analysis-settings/backendAdapter.ts'
const pause=()=>new Promise(resolve=>setTimeout(resolve,0))
const fixture=()=>({state:'found',root:'C:\\logs',date_count:2,oldest_date:'20261006',newest_date:'20261014',scanned_dates:['20261006','20261014'],sampled_files:1,sampled_lines:5,modules:[{folder:'PM1',path_template:'C:\\logs\\{날짜}\\PM1',first_date:'20261006',last_date:'20261014',date_count:2,log_names:[{pm:'Module1',line_count:5,evidence:[{source_file:'20261014/PM1/a.log',line_no:1}]}]}]})
const registration=(name,path)=>({name,equipmentId:'EQ1',aliases:[],pathTemplate:path,sourceType:'SYNTHETIC',maskingScope:'synthetic'})
function settings(save){return new SettingsModel({source:'backend',save,check:async()=>{throw Error('not called')}},emptyBackendSettings())}
const snapshot=(data,revision)=>({version:1,source:'backend',revision:revision+1,data:structuredClone(data)})
test('first lookup omits date; explicit date clears old results and defaults PM from log, not folder',async()=>{
 const calls=[],model=new ModuleDiscoveryModel(async input=>{calls.push(input);return fixture()})
 model.setPath('C:\\logs');await model.load();assert.deepEqual(calls[0],{selected_path:'C:\\logs',recent:30});assert.equal(model.snapshot().choices[0].pm,'Module1');assert.equal(model.snapshot().choices[0].selected,false)
 model.toggle(0,true);model.setDate('2026-10-06');assert.equal(model.snapshot().result,null);assert.equal(model.snapshot().choices.length,0);await model.load(true);assert.deepEqual(calls[1],{selected_path:'C:\\logs',target_date:'20261006'})
})
test('path/date changes and disposal reject late responses even when adapter ignores abort',async()=>{
 const pending=[],model=new ModuleDiscoveryModel(()=>new Promise(resolve=>pending.push(resolve)))
 model.setPath('C:\\old');const first=model.load();model.setPath('C:\\new');const second=model.load();pending[1]({...fixture(),root:'C:\\new'});await second;pending[0](fixture());await first;assert.equal(model.snapshot().result.root,'C:\\new')
 const last=model.load();model.dispose();pending[2](fixture());await last;assert.equal(model.snapshot().result,null)
})
test('invalid dates never request; actual failure stays failure and retry is explicit',async()=>{
 let calls=0;const model=new ModuleDiscoveryModel(async()=>{calls++;if(calls===1)throw Error('ROOT_FORBIDDEN');return fixture()})
 model.setPath('C:\\logs');model.setDate('2026-02-30');await model.load(true);assert.equal(calls,0);await model.load();assert.equal(model.snapshot().error,'ROOT_FORBIDDEN');assert.equal(model.snapshot().result,null);await model.load();assert.equal(model.snapshot().error,'')
})
test('-315: picks under an earlier root stay when another root is scanned and register together',async()=>{
 const other={...fixture(),root:'\\\\pc2\\logs',modules:[{...fixture().modules[0],folder:'PM2',path_template:'\\\\pc2\\logs\\{날짜}\\PM2',log_names:[{pm:'Module2',line_count:3,evidence:[{source_file:'x.log',line_no:1}]}]}]}
 const model=new ModuleDiscoveryModel(async input=>input.selected_path==='C:\\logs'?fixture():other)
 model.setPath('C:\\logs');await model.load();model.toggle(0,true);model.keepSelected();model.setPath('\\\\pc2\\logs');await model.load();model.toggle(0,true)
 assert.deepEqual(model.selected().map(row=>row.pm),['Module1','Module2'])
 model.unkeep('C:\\logs\\{날짜}\\PM1');assert.deepEqual(model.selected().map(row=>row.pm),['Module2'])
 model.keepSelected();model.setPath('C:\\logs');await model.load();assert.deepEqual(model.selected().map(row=>row.pm),['Module2'])  // rescanning a root shows its rows unticked; kept rows of other roots stay
})
test('all empty states preserve their meaning; malformed evidence and duplicate paths are rejected',()=>{
 for(const state of ['no_modules','no_dates','date_missing'])assert.equal(validateDiscovery({...fixture(),state,modules:[]}).state,state)
 assert.throws(()=>validateDiscovery({...fixture(),state:'found',modules:[]}))
 const bad=fixture();bad.modules[0].log_names[0].evidence[0].line_no=0;assert.throws(()=>validateDiscovery(bad));assert.throws(()=>validateDiscovery({...fixture(),modules:[...fixture().modules,...fixture().modules]}))
})
test('folder display and log identity remain independent, including folderless roots',()=>{
 assert.equal(candidateLabel(fixture().modules[0]),'PM1');assert.equal(candidateLabel({...fixture().modules[0],folder:null}),'Module1')
 assert.equal(displayModuleName({name:'Module1',pathTemplate:'C:\\logs\\{날짜}\\PM1'}),'PM1');assert.equal(displayModuleName({name:'Module1',pathTemplate:'C:\\logs\\{날짜}'}),'Module1');assert.equal(displayModuleName({name:'Module1',pathTemplate:'//server/logs/{날짜}/PM1/'}),'PM1')
})
test('batch registration saves all selected modules once; duplicate click creates no second write',async()=>{
 let calls=0,resolve;const model=settings(async(data,rev)=>{calls++;await new Promise(done=>resolve=done);return snapshot(data,rev)})
 const rows=[registration('Module1','C:\\logs\\{날짜}\\PM1'),registration('Module2','C:\\logs\\{날짜}\\PM2')]
 const saved=model.registerModules(rows);assert.equal(await model.registerModules(rows),false);assert.equal(calls,1);resolve();assert.equal(await saved,true);assert.equal(model.snapshot().saved.data.modules.length,2)
})
test('batch duplicate names and invalid paths never call save; a failed save preserves entire previous snapshot',async()=>{
 let calls=0;const model=settings(async()=>{calls++;throw Error('SAVE_FAILED')});assert.equal(await model.registerModules([registration('Same','C:\\{날짜}\\a'),registration('Same','C:\\{날짜}\\b')]),false);assert.equal(calls,0)
 assert.equal(await model.registerModules([registration('One','relative')]),false);assert.equal(calls,0);assert.equal(await model.registerModules([registration('One','C:\\{날짜}\\a'),registration('Two','C:\\{날짜}\\b')]),false);assert.equal(calls,1);assert.equal(model.snapshot().saved.data.modules.length,0);assert.equal(model.snapshot().draft.modules.length,0)
})
test('missing saved candidates and late disposed saves are rejected without claiming success',async()=>{
 const rows=[registration('One','C:\\{날짜}\\a'),registration('Two','C:\\{날짜}\\b')]
 const partial=settings(async(data,rev)=>snapshot({...data,modules:data.modules.slice(0,1)},rev));assert.equal(await partial.registerModules(rows),false);assert.equal(partial.snapshot().saved.data.modules.length,0)
 let resolve;const model=settings(async(data,rev)=>{await new Promise(done=>resolve=done);return snapshot(data,rev)});const pending=model.registerModules(rows);model.dispose();resolve();assert.equal(await pending,false);assert.equal(model.snapshot().saved.data.modules.length,0)
})
test('backend adapter detects only an existing fixed bridge operation and forwards the exact body',async()=>{
 const absent=createBackendSettingsAdapter({});assert.equal(absent.discoverModules,undefined)
 let body;const adapter=createBackendSettingsAdapter({discoverModules:async input=>{body=input;return {ok:true,status:200,data:fixture(),etag:null}}});await adapter.discoverModules({selected_path:'C:\\logs',recent:30},new AbortController().signal);assert.deepEqual(body,{body:{selected_path:'C:\\logs',recent:30}})
 const failure=createBackendSettingsAdapter({discoverModules:async()=>({ok:false,status:403,error:{code:'ROOT_FORBIDDEN'}})});await assert.rejects(failure.discoverModules({selected_path:'C:\\logs'},new AbortController().signal),error=>errorInfo(error.message)?.code==='ROOT_FORBIDDEN')
})
test('synthetic mock is explicit and supports multiple names, no names, empty dates and no dates',async()=>{
 const discover=createMockDiscovery(),signal=new AbortController().signal
 const result=await discover({selected_path:'C:\\mock'},signal);assert.equal(result.modules[1].log_names.length,2);assert.equal(result.modules[2].log_names.length,0)
 assert.equal((await discover({selected_path:'C:\\mock',target_date:'20261001'},signal)).state,'date_missing');assert.equal((await discover({selected_path:'C:\\no-dates'},signal)).state,'no_dates')
})

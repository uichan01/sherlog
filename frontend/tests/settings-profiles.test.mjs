import test from 'node:test'
import assert from 'node:assert/strict'
import {ProfileManagementModel} from '../src/renderer/src/analysis-settings/profileManagementModel.ts'
import {settingsView,settingsWrite,createBackendSettingsAdapter,emptyBackendSettings} from '../src/renderer/src/analysis-settings/backendAdapter.ts'
import {SettingsModel} from '../src/renderer/src/analysis-settings/model.ts'
import {BackendProfileModel} from '../src/renderer/src/parsing-profile/backend/model.ts'
const ok=(data,etag='"1"')=>({ok:true,status:200,data,etag}),fail=code=>({ok:false,status:409,error:{code}}),page={next_cursor:null,previous_cursor:null,provisional:false}
const root={path_template:'C:\\logs\\{날짜}',source_type:'SYNTHETIC',masking_scope:'unit only'},logs={dataSource:'backend',moduleId:'Module1',date:'20261006',resolvedPath:'C:\\logs\\20261006'}
const data=()=>({modules:[{module_id:'Module1',equipment_id:'EQ1',pm:'Module1',aliases:['PM1'],root,default_profile_version:'old',default_baselines:[]}],alarm_roots:{},default_module_id:'Module1',defaults:{missing_end_minutes:10,deviation_percent:5,ai_enabled:false,max_evidence_lines:100,rules_version:'r1'},result_directory:'C:\\results',retention_count:20,remember_last_selection:true})
const profile=id=>({profile_version:id,profile:{name:id,version:1,status:'approved',source:'manual',log_types:[]},validation:null,generation:{}})
const defer=()=>{let resolve;return {promise:new Promise(r=>resolve=r),resolve:value=>resolve(value)}}
test('default profile round-trip changes only explicit preference and preserves hidden settings/legacy fields',()=>{
 const original=data(),view=settingsView(original);assert.equal(view.modules[0].defaultProfileVersion,'old');view.modules[0].defaultProfileVersion='new/opaque:v1';const next=settingsWrite(view,original);assert.equal(next.modules[0].default_profile_version,'new/opaque:v1');assert.deepEqual(next.modules[0].aliases,original.modules[0].aliases);assert.deepEqual(next.defaults,original.defaults);view.modules[0].defaultProfileVersion=null;assert.equal(settingsWrite(view,original).modules[0].default_profile_version,null);delete view.modules[0].defaultProfileVersion;assert.equal(settingsWrite(view,original).modules[0].default_profile_version,'old')
})
test('default baseline references prohibit profile change without clearing those references',()=>{
 const original=data();original.modules[0].default_baselines=['base-1'];const view=settingsView(original);assert.equal(view.modules[0].defaultBaselineCount,1);view.modules[0].defaultProfileVersion=null;assert.throws(()=>settingsWrite(view,original),/기본 정상 기준 참조/);assert.deepEqual(original.modules[0].default_baselines,['base-1'])
})
test('management list/detail read-only calls preserve filters, cursors and opaque version IDs',async()=>{
 const calls=[],m=new ProfileManagementModel({listProfiles:async input=>{calls.push(input);return ok({items:[],page})},getProfile:async input=>{calls.push(input);return ok(profile(input.query.profile_version))}});await m.filter('approved');await m.load('signed');await m.select('한글/버전:2');assert.deepEqual(calls[1],{query:{limit:100,status:'approved',cursor:'signed'}});assert.equal(m.snapshot().record.profile_version,'한글/버전:2');m.dispose()
})
test('management rejects stale/invalid pages and ignores details after filter or disposal',async()=>{
 const pending=defer(),m=new ProfileManagementModel({listProfiles:async()=>ok({items:[],page}),getProfile:()=>pending.promise});const old=m.select('old');await m.filter('draft');pending.resolve(ok(profile('old')));await old;assert.equal(m.snapshot().record,null);m.dispose()
 const bad=new ProfileManagementModel({listProfiles:async()=>ok({items:[{profile_version:'same',status:'draft'},{profile_version:'same',status:'draft'}],page}),getProfile:async()=>ok(profile('wrong'))});await bad.load();assert.ok(bad.snapshot().listError);await bad.select('wanted');assert.ok(bad.snapshot().error);bad.dispose()
})
function datesFixture(){let tag='"1"';const calls=[],api={getConnectionStatus:async()=>({state:'ready'}),getSettings:async()=>ok(data(),tag),listLogDates:async input=>{calls.push(input);return ok({items:[{date:'20261006',analyzed:false},{date:'20261008',analyzed:true}],page})},replaceSettings:async input=>ok(input.body,'"2"')};const model=new SettingsModel(createBackendSettingsAdapter(api),emptyBackendSettings());return {api,model,calls,change:()=>tag='"external"'}}
test('dates use saved module, exact month/cursor and actual days, never an invented contiguous period',async()=>{
 const f=datesFixture();await f.model.load();f.model.setDatesMonth('2026-10');await f.model.dates('Module1','signed');assert.deepEqual(f.calls.at(-1),{query:{module_id:'Module1',month:'202610',limit:100,cursor:'signed'}});assert.deepEqual(f.model.snapshot().dates.Module1.page.items.map(row=>row.date),['20261006','20261008']);f.model.editModule('Module1',{pathTemplate:'C:\\other\\{날짜}'});await f.model.dates('Module1');assert.match(f.model.snapshot().dates.Module1.error,/먼저 저장/);f.model.dispose()
})
test('-315: an immediate save reads the log days again for modules it did not touch',async()=>{
 const f=datesFixture(),two=data();two.modules.push({...two.modules[0],module_id:'Module2',pm:'Module2',aliases:['PM2'],root:{...root,path_template:'C:\\logs2\\{날짜}'}})
 let stored=structuredClone(two),tag='"1"';f.api.getSettings=async()=>ok(structuredClone(stored),tag);f.api.replaceSettings=async input=>{stored=structuredClone(input.body);tag='"2"';return ok(input.body,tag)};f.api.checkModule=async({query})=>ok({module_id:query.module_id,state:'available'});f.api.listLogDates=async input=>{f.calls.push(input);return ok({items:[{date:input.query.month+'07',analyzed:false}],page})}
 const settle=async()=>{for(let i=0;i<20;i++)await new Promise(r=>setTimeout(r,0))}
 await f.model.load();await settle();assert.ok(f.model.snapshot().dates.Module2?.page)
 assert.equal(await f.model.updateModule('Module1',{aliases:['PM1','PMX']}),true);await settle()
 assert.ok(f.model.snapshot().dates.Module2?.page,'untouched module keeps showing its log days after the save')
})
test('-315: an empty current month falls back to the latest month with logs, at most 12 months back',async()=>{
 const f=datesFixture();f.api.listLogDates=async input=>{f.calls.push(input);return ok({items:input.query.month==='202610'?[{date:'20261007',analyzed:false}]:[],page})}
 await f.model.load();f.model.setDatesMonth('2026-12');await f.model.dates('Module1')
 assert.deepEqual(f.calls.map(c=>c.query.month),['202612','202611','202610']);assert.equal(f.model.snapshot().dates.Module1.month,'2026-10');assert.deepEqual(f.model.snapshot().dates.Module1.page.items.map(row=>row.date),['20261007'])
 const g=datesFixture();g.api.listLogDates=async input=>{g.calls.push(input);return ok({items:[],page})};await g.model.load();g.model.setDatesMonth('2026-12');await g.model.dates('Module1')
 assert.equal(g.calls.length,13);assert.equal(g.model.snapshot().dates.Module1.page.items.length,0);assert.equal(g.model.snapshot().dates.Module1.error,'')
})
test('dates reject changed settings, wrong month, invalid days and duplicate days without empty-success fallback',async()=>{
 const f=datesFixture();await f.model.load();f.model.setDatesMonth('2026-10');const before=f.calls.length;f.change();await f.model.dates('Module1');assert.match(f.model.snapshot().dates.Module1.error,/서버 설정 변경됨/);assert.equal(f.calls.length,before);f.model.dispose()
 for(const items of [[{date:'20261101'}],[{date:'20261032'}],[{date:'20261006'},{date:'20261006'}]]){const f=datesFixture();f.api.listLogDates=async()=>ok({items,page});await f.model.load();f.model.setDatesMonth('2026-10');await f.model.dates('Module1');assert.equal(f.model.snapshot().dates.Module1.page,null);assert.ok(f.model.snapshot().dates.Module1.error);f.model.dispose()}
})
test('month change/disposal invalidates late dates even if API ignores cancellation',async()=>{
 const f=datesFixture(),pending=defer();f.api.listLogDates=()=>pending.promise;await f.model.load();f.model.setDatesMonth('2026-10');const old=f.model.dates('Module1');await new Promise(r=>setTimeout(r,0));f.model.setDatesMonth('2026-11');pending.resolve(ok({items:[{date:'20261006',analyzed:false}],page}));await old;assert.equal(f.model.snapshot().dates.Module1,undefined);assert.equal(f.model.snapshot().datesMonth,'2026-11');f.model.dispose()
})
test('saved default outside current page is preferred; stored approval never grants fresh validation',async()=>{
 const calls=[],api={getSettings:async()=>ok(data()),listProfiles:async()=>ok({items:[{profile_version:'first',status:'approved'}],page}),getProfile:async input=>{calls.push(input.query.profile_version);return ok(profile(input.query.profile_version))},validateProfile:async()=>fail('VALIDATION_REQUIRED')};const m=new BackendProfileModel(api,logs);await m.load();assert.equal(m.snapshot().selectedId,'old');assert.deepEqual(calls,['old']);assert.equal(m.snapshot().fresh,false);assert.equal(m.selection(),null);await m.select('manual');await m.load();assert.equal(m.snapshot().selectedId,'manual');m.dispose()
})
test('late default settings cannot override manual profile selection and scope changes stop auto-selection',async()=>{
 const pending=defer(),api={getSettings:()=>pending.promise,listProfiles:async()=>ok({items:[{profile_version:'first',status:'approved'}],page}),getProfile:async input=>ok(profile(input.query.profile_version)),validateProfile:async()=>fail('VALIDATION_REQUIRED')};const m=new BackendProfileModel(api,logs),old=m.load();await new Promise(r=>setTimeout(r,0));const manual=m.select('manual');pending.resolve(ok(data()));await manual;await old;assert.equal(m.snapshot().selectedId,'manual');m.dispose()
 const other=new BackendProfileModel({...api,getSettings:async()=>ok({...data(),modules:[{...data().modules[0],root:{...root,path_template:'D:\\changed\\{날짜}'}}]})},logs);await other.load();assert.match(other.snapshot().listError,/경로가 바뀌/);assert.equal(other.snapshot().record,null);other.dispose()
})

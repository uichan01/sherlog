import test from 'node:test'
import assert from 'node:assert/strict'
import { PathTemplateModel,dateValue } from '../src/renderer/src/analysis-settings/pathTemplate.ts'
import { createBackendSettingsAdapter } from '../src/renderer/src/analysis-settings/backendAdapter.ts'
const path='D:\\logs\\20261014\\PM1',candidate='D:\\logs\\{날짜}\\PM1',matched={state:'matched',candidates:[candidate]}
const deferred=()=>{let resolve;return {promise:new Promise(r=>resolve=r),resolve:value=>resolve(value)}}
function fixture(){const calls=[],model=new PathTemplateModel(async(...args)=>{calls.push(args);return structuredClone(matched)},'Module1','2026-10-14');model.edit('path',path);return {model,calls}}
test('real date validation rejects invalid dates and supports leap days',()=>{assert.equal(dateValue('2024-02-29'),'20240229');for(const s of ['2026-02-29','2026-13-01','2026-02-30','','20261014'])assert.equal(dateValue(s),'')})
test('actual adapter forwards PM, selected path, date and never writes settings',async()=>{
 const calls=[],adapter=createBackendSettingsAdapter({inferPathTemplate:async input=>{calls.push(input);return {ok:true,status:200,data:matched}}});const signal=new AbortController();assert.deepEqual(await adapter.inferPathTemplate('NewModule',path,'20261014',signal.signal),matched);assert.deepEqual(calls,[{query:{pm:'NewModule'},body:{selected_path:path,target_date:'20261014'}}]);signal.abort();await assert.rejects(()=>adapter.inferPathTemplate('NewModule',path,'20261014',signal.signal),/Aborted/);assert.equal(calls.length,1)
})
test('one candidate still requires explicit choice; selection never saves or replaces the existing editor',async()=>{
 const {model,calls}=fixture();await model.lookup();assert.deepEqual(calls[0].slice(0,3),['Module1',path,'20261014']);assert.equal(model.selected('Module1'),null);model.choose('unreturned');assert.equal(model.selected('Module1'),null);model.choose(candidate);assert.equal(model.selected('Module1'),candidate);assert.equal(model.selected('Other'),null);model.dispose()
})
test('ambiguous candidates preserve returned positions and not_found offers no selection',async()=>{
 const selected='D:\\20261014\\logs\\20261014\\PM1',candidates=['D:\\{날짜}\\logs\\20261014\\PM1','D:\\20261014\\logs\\{날짜}\\PM1'];const model=new PathTemplateModel(async()=>({state:'ambiguous',candidates}),'NewModule','2026-10-14');model.edit('path',selected);await model.lookup();assert.deepEqual(model.snapshot().result.candidates,candidates);assert.equal(model.selected('NewModule'),null);model.choose(candidates[1]);assert.equal(model.selected('NewModule'),candidates[1]);model.edit('date','2026-10-15');await model.lookup();assert.ok(model.snapshot().error);assert.equal(model.selected('NewModule'),null);model.dispose()
 const other=new PathTemplateModel(async()=>({state:'not_found',candidates:[]}),'Module1','2026-10-14');other.edit('path','D:\\logs');await other.lookup();assert.match(other.snapshot().notice,/찾지 못/);assert.equal(other.selected('Module1'),null);other.dispose()
})
test('folder cancel preserves old path and candidate, selection error is not success',async()=>{
 const {model}=fixture();await model.lookup();model.choose(candidate);await model.pick(async()=>({status:'cancelled'}));assert.equal(model.snapshot().path,path);assert.equal(model.selected('Module1'),candidate);await model.pick(async()=>({status:'error',message:'native failed'}));assert.equal(model.snapshot().error,'native failed');assert.equal(model.selected('Module1'),candidate);model.dispose()
})
test('duplicate lookup is suppressed, and changes/disposal ignore late results even without transport abort',async()=>{
 const pending=deferred();let count=0;const model=new PathTemplateModel(async()=>{count++;return pending.promise},'Module1','2026-10-14');model.edit('path',path);const work=model.lookup();await model.lookup();assert.equal(count,1);model.edit('date','2026-10-15');pending.resolve(matched);await work;assert.equal(model.snapshot().result,null);assert.equal(model.snapshot().date,'2026-10-15');model.dispose()
 const q=deferred(),other=new PathTemplateModel(()=>q.promise,'Module1','2026-10-14');other.edit('path',path);const task=other.lookup();other.dispose();q.resolve(matched);await task;assert.equal(other.snapshot().result,null)
})
test('PM change and late native folder response cannot repopulate another editor scope',async()=>{
 const {model,calls}=fixture(),pending=deferred(),work=model.pick(()=>pending.promise);model.configure('Module2');pending.resolve({status:'selected',path});await work;assert.equal(calls.length,0);assert.equal(model.snapshot().pm,'Module2');assert.equal(model.snapshot().result,null);model.dispose()
})
test('invalid scope, malformed/unrelated responses and real failures never fabricate a candidate',async()=>{
 for(const response of [{state:'matched',candidates:[]},{state:'ambiguous',candidates:[candidate]},{state:'matched',candidates:['D:\\other\\{날짜}']},{state:'not_found',candidates:[candidate]}]){const model=new PathTemplateModel(async()=>response,'Module1','2026-10-14');model.edit('path',path);await model.lookup();assert.ok(model.snapshot().error);assert.equal(model.selected('Module1'),null);model.dispose()}
 const m=new PathTemplateModel(async()=>{throw Error('ROOT_UNAVAILABLE')},'','2026-10-14');m.edit('path',path);await m.lookup();assert.match(m.snapshot().error,/모듈 이름/);m.configure('Module1');await m.lookup();assert.equal(m.snapshot().error,'ROOT_UNAVAILABLE');assert.equal(m.snapshot().result,null);m.dispose()
})

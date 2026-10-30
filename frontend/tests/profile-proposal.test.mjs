import test from 'node:test'
import assert from 'node:assert/strict'
import {ProposalModel} from '../src/renderer/src/parsing-profile/backend/proposalModel.ts'
const logs={moduleId:'PM1',date:'20261015',resolvedPath:'C:/logs/20261015',dataSource:'backend'}
const files=['sequence','submodule','alarm'].map(kind=>({source_root:'PM1',source_file:`20261015/${kind}.log`,date:logs.date,size:100,mtime:1}))
const ok=(data)=>({ok:true,status:200,data,etag:'"1"'}),failure=code=>({ok:false,status:503,error:{code}})
function fixture(){const calls=[],settings={modules:[{module_id:'PM1',equipment_id:'EQ1',pm:'PM1',root:{path_template:'C:/logs/{날짜}'}}],defaults:{ai_enabled:true}}
 const api={getSettings:async()=>ok(settings),listCatalogFiles:async input=>{calls.push(['list',input]);return ok({items:files,page:{provisional:false,next_cursor:null,previous_cursor:null},total_files:3})},proposeProfile:async input=>{calls.push(['propose',input]);return ok({profile_version:'candidate-v1',profile:{name:'candidate',version:1,source:'llm',status:'draft'},validation:null,generation:{}})}}
 const model=new ProposalModel(api,logs);return {api,model,calls,settings}
}
async function ready(f){await f.model.load();f.model.edit({name:'candidate',version:1,consent:true,instructions:'custom request'});for(let i=0;i<3;i++)f.model.choose(files[i],['sequence','submodule','alarm'][i])}
test('requires explicit types and consent; forwards registered relative references and feedback only',async()=>{
 const f=fixture();await f.model.load();f.model.edit({name:'candidate'});assert.match(f.model.reason(),/각각/);for(let i=0;i<3;i++)f.model.choose(files[i],['sequence','submodule','alarm'][i]);assert.match(f.model.reason(),/동의/);assert.equal(await f.model.propose(),null);assert.equal(f.calls.length,1);f.model.edit({consent:true,instructions:'custom request'});assert.equal(await f.model.propose(),'candidate-v1');assert.deepEqual(f.calls.at(-1)[1].body,{name:'candidate',version:1,samples:{module_id:'PM1',target_date:logs.date,files:files.map((file,i)=>({source_root:file.source_root,source_file:file.source_file,log_type:['sequence','submodule','alarm'][i]}))},instructions:'custom request'});f.model.dispose()
})
test('unlisted files and unsupported kinds cannot become samples; reload clears all selections',async()=>{
 const f=fixture();await ready(f);f.model.choose({source_root:'PM1',source_file:'other'},'alarm');f.model.choose(files[0],'unknown');assert.equal(f.model.snapshot().selected.length,3);await f.model.load();assert.equal(f.model.snapshot().selected.length,0);f.model.dispose()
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
 const f=fixture();await ready(f);f.api.listCatalogFiles=async()=>failure('CURSOR_STALE');await f.model.load('next');assert.equal(f.model.snapshot().page,null);assert.equal(f.model.snapshot().selected.length,0);assert.ok(f.model.reason());f.api.listCatalogFiles=async()=>ok({items:files,page:{provisional:true}});await f.model.load();assert.match(f.model.snapshot().error,/확정/);f.model.dispose()
})

test('React effect cleanup and remount can initialize the model again without accepting the old response',async()=>{
 const f=fixture();let finish;f.api.listCatalogFiles=()=>new Promise(resolve=>finish=resolve);f.model.initialize();f.model.dispose();const oldFinish=finish;f.api.listCatalogFiles=async()=>ok({items:files,page:{provisional:false}});f.model.initialize();await new Promise(resolve=>setImmediate(resolve));oldFinish(ok({items:[],page:{provisional:false}}));await new Promise(resolve=>setImmediate(resolve));assert.equal(f.model.snapshot().page.items.length,3);assert.equal(f.model.snapshot().loading,false);f.model.dispose()
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { BackendBaselineModel, sampleInvalidReasons } from '../src/renderer/src/baseline-selection/backend/model.ts'
const ok=data=>({ok:true,status:200,data}),fail=(code,status=409)=>({ok:false,status,error:{code}}),page={next_cursor:null,previous_cursor:null,provisional:false}
const scope={module_id:'m',profile_version:'v',recipe:'R',process_type:'PROC'},item={key:'process',occurrence:1,kind:'duration',unit:'ms',range:{mode:'min_max'},sample_count:1,mean:100,stddev:0,min:100,max:100,lower:100,upper:100,sample_refs:[]}
const row={job_id:'j',execution_id:'p',execution_type:'process',process_type:'PROC',attributes:{recipe:{state:'confirmed',value:'R'}},ordinal:1,step_no:null,start_event_id:'e'}
const baseline={...scope,baseline_id:'b',version:1,items:[item],samples:[{job_id:'j',execution_id:'p',included:true,reason:null}],rules_version:'v'}
function fixture(){const calls=[];const api={discoverBaselineParameters:async()=>ok({...scope,candidates:[],total_candidates:0,truncated:false}),listBaselines:async x=>{calls.push(['list',x]);return ok({items:[{...baseline,item_count:1,included_samples:1}],page})},getBaseline:async()=>ok(baseline),listJobs:async()=>ok({items:[{job_id:'j',module_id:'m',profile_version:'v',status:'completed',mode:'full'}],page}),listExecutions:async x=>ok({items:x.query.execution_type==='process'?[row]:[{...row,execution_id:'s',execution_type:'step',parent_execution_id:'p',step_no:1}],page}),getEvent:async()=>ok({record:{job_id:'j',event:{event_id:'e',attrs:{step_name:'Etch'}}}}),previewBaseline:async x=>{calls.push(['preview',x]);return ok({...scope,items:[item],samples:x.body.samples,warnings:['low_sample_count']})},createBaseline:async x=>{calls.push(['save',x]);return ok(baseline)}};return {api,calls,model:new BackendBaselineModel(api,'m','v')}}
const idle=async m=>{while(m.snapshot().busy)await new Promise(r=>setTimeout(r))}  // 표본을 담으면 Step 항목을 자동으로 읽는다
const sensor=(key='param:submodule1:Pressure',units=['Pa'])=>({key,units,sample_count:5,observation_count:30,sample_refs:[],selectable:units.length===1,reason:units.length===1?null:'unit_conflict'})
const discovered=candidates=>ok({...scope,candidates,total_candidates:candidates.length,truncated:false})

test('sensors are discovered on sample selection; edits and deliberate removal survive refresh',async()=>{
 const f=fixture(),a=sensor(),b=sensor('param:submodule2:Flow',['sccm'])
 f.api.discoverBaselineParameters=async input=>{assert.equal(input.body.samples[0].job_id,'j');assert.equal('items' in input.body,false);return discovered([a,b])}
 await ready(f);assert.equal(f.model.snapshot().items.filter(x=>x.kind==='parameter').length,2)
 assert.deepEqual(f.model.snapshot().items.find(x=>x.key===a.key).range,{mode:'percent',percent:5})
 f.model.parameterPolicy(a.key,{mode:'manual',lower:9,upper:11});f.model.item(b.key,1,false)
 await f.model.discoverParameters();assert.deepEqual(f.model.snapshot().items.find(x=>x.key===a.key).range,{mode:'manual',lower:9,upper:11})
 assert.equal(f.model.snapshot().items.some(x=>x.key===b.key),false)
 f.model.clearSamples();assert.equal(f.model.snapshot().items.filter(x=>x.kind==='parameter').length,0)
})

test('unit conflicts are shown but not auto-added; obsolete auto sensors drop and manual entries stay',async()=>{
 const f=fixture(),a=sensor();f.api.discoverBaselineParameters=async()=>discovered([a]);await ready(f)
 f.model.parameter('manual','voltage','V')
 f.api.discoverBaselineParameters=async()=>discovered([sensor(a.key,['Pa','kPa'])])
 await f.model.discoverParameters();assert.equal(f.model.snapshot().items.some(x=>x.key===a.key),false)
 assert.equal(f.model.snapshot().parameterDiscovery.candidates[0].reason,'unit_conflict')
 assert.equal(f.model.snapshot().items.some(x=>x.key==='param:manual:voltage'),true)
})

test('discovery errors preserve edited values, are visible, and can be retried',async()=>{
 const f=fixture(),a=sensor();f.api.discoverBaselineParameters=async()=>discovered([a]);await ready(f)
 f.model.parameterPolicy(a.key,{mode:'percent',percent:8})
 f.api.discoverBaselineParameters=async()=>fail('QUERY_BUDGET_EXCEEDED',503)
 await f.model.discoverParameters();assert.ok(f.model.snapshot().parameterDiscoveryError)
 assert.equal(f.model.snapshot().items.find(x=>x.key===a.key).range.percent,8)
 f.api.discoverBaselineParameters=async()=>discovered([a]);await f.model.discoverParameters()
 assert.equal(f.model.snapshot().parameterDiscoveryError,'');assert.equal(f.model.snapshot().items.find(x=>x.key===a.key).range.percent,8)
})

test('automatic sensors respect the 200-item cap and expose skipped items',async()=>{
 const f=fixture();f.api.discoverBaselineParameters=async()=>discovered(Array.from({length:240},(_,i)=>sensor(`param:channel${i}:Pressure`)))
 await ready(f);assert.equal(f.model.snapshot().items.length,200);assert.match(f.model.snapshot().parameterNotice,/42/)
})

test('late sensor discovery cannot change a disposed and reopened model',async()=>{
 const f=fixture();await ready(f);let finish
 f.api.discoverBaselineParameters=()=>new Promise(r=>finish=r)
 const pending=f.model.discoverParameters();f.model.dispose();await f.model.initialize()
 finish(discovered([sensor()]));await pending
 assert.equal(f.model.snapshot().items.some(x=>x.kind==='parameter'),false);assert.equal(f.model.snapshot().parameterDiscoveryError,'')
})
test('-412: creation from a selected analysis finds its page and loads only that analysis',async()=>{
 const f=fixture(),calls=[]
 f.api.listJobs=async input=>{calls.push(input.query);return ok(input.query.cursor?{items:[{job_id:'j',module_id:'m',profile_version:'v',status:'completed',mode:'full'}],page}:{items:[],page:{...page,next_cursor:'older'}})}
 await f.model.initialize('j');assert.equal(f.model.snapshot().jobId,'j');assert.equal(f.model.snapshot().executions.items[0].job_id,'j');assert.equal(calls[1].cursor,'older')
 const wrong=fixture();wrong.api.listJobs=async()=>ok({items:[{job_id:'j',module_id:'m',profile_version:'other',status:'completed',mode:'full'}],page});await wrong.model.initialize('j');assert.equal(wrong.model.snapshot().executions,null);assert.match(wrong.model.snapshot().error,/완료 작업 선택 필요/)
})
async function ready(f){await f.model.initialize();await f.model.executions('j');f.model.scope(JSON.stringify(['R','PROC']));f.model.sample('p','included','reviewed');await idle(f.model)}
test('real scope and cursor requests, immutable server version and checked selection',async()=>{const f=fixture();await ready(f);await f.model.catalog('signed');assert.equal(f.calls.at(-1)[1].query.cursor,'signed');await f.model.choose('b');assert.deepEqual(f.model.choices(),[{recipe:'R',process_type:'PROC',baseline_id:'b'}]);await f.model.preview();await f.model.save();assert.equal(f.calls.some(x=>x[0]==='save'),false);f.model.accept(true);await f.model.save();assert.equal(f.model.snapshot().saved.version,1);assert.equal('version' in f.calls.find(x=>x[0]==='save')[1].body,false)})
test('sample/policy changes invalidate preview and require warning acknowledgement again',async()=>{const f=fixture();await ready(f);await f.model.preview();f.model.accept(true);f.model.sample('p','included','changed');await idle(f.model);assert.equal(f.model.snapshot().preview,null);assert.equal(f.model.snapshot().warningsAccepted,false);await f.model.preview();f.model.policy({mode:'manual',lower:10,upper:1});assert.equal(f.model.snapshot().preview,null);await f.model.preview();assert.match(f.model.snapshot().error,/범위 값 확인/);assert.equal(f.calls.filter(x=>x[0]==='preview').length,2)})
test('step keys come from actual start event attrs and occurrence, not synthesized durations',async()=>{const f=fixture();await ready(f);await f.model.stepItems('j p');assert.deepEqual(f.model.snapshot().items.map(x=>[x.key,x.occurrence]),[['process',1],['step:1:Etch',1]])})
test('foreign list/detail and job scopes cannot become a chosen baseline or samples',async()=>{const f=fixture();await f.model.initialize();f.api.getBaseline=async()=>ok({...baseline,module_id:'other'});await f.model.choose('b');assert.equal(f.model.choices().length,0);assert.ok(f.model.snapshot().error);f.api.listExecutions=async()=>ok({items:[{...row,job_id:'other'}],page});await f.model.executions('j');assert.equal(f.model.snapshot().executions,null);assert.ok(f.model.snapshot().error)})
test('ambiguous save and malformed success block duplicate save until explicit reconciliation',async()=>{for(const response of [fail('BACKEND_REQUEST_TIMEOUT',0),ok({...baseline,version:0})]){const f=fixture();await ready(f);await f.model.preview();f.model.accept(true);let calls=0;f.api.createBaseline=async()=>{calls++;return response};await f.model.save();assert.equal(f.model.snapshot().uncertain,true);await f.model.save();assert.equal(calls,1);f.model.retryAfterChecking();assert.equal(f.model.snapshot().preview,null);assert.equal(f.model.snapshot().uncertain,false)}})
test('duplicate preview/save calls are suppressed and disposed/StrictMode old replies are ignored',async()=>{const f=fixture();await ready(f);let finish;let calls=0;f.api.previewBaseline=()=>{calls++;return new Promise(r=>finish=r)};const pending=f.model.preview();await f.model.preview();assert.equal(calls,1);f.model.dispose();finish(ok({...scope,items:[item],samples:[],warnings:[]}));await pending;assert.equal(f.model.snapshot().preview,null);await f.model.initialize();assert.equal(f.model.snapshot().busy,false);assert.ok(f.model.snapshot().catalog)})
test('excluded samples retain reasons and can be removed',async()=>{const f=fixture();await ready(f);f.model.sample('p','excluded','bad run');assert.equal(f.model.snapshot().samples['j p'].included,false);assert.equal(f.model.snapshot().samples['j p'].reason,'bad run');assert.throws(()=>f.model.body(),/표본 1~200개/);f.model.sample('p','');assert.deepEqual(f.model.snapshot().samples,{})})

test('frozen preload API methods can be called through the lifecycle guard',async()=>{const f=fixture();Object.freeze(f.api);await f.model.initialize();assert.equal(f.model.snapshot().error,'');assert.ok(f.model.snapshot().catalog);assert.ok(f.model.snapshot().jobs)})

test('draft baseline references are re-read and checked before restoring selection',async()=>{const f=fixture(),m=new BackendBaselineModel(f.api,'m','v',[{recipe:'R',process_type:'PROC',baseline_id:'b'}]);await m.initialize();assert.equal(m.choices()[0].baseline_id,'b');m.dispose();const wrong=new BackendBaselineModel(f.api,'m','v',[{recipe:'other',process_type:'PROC',baseline_id:'b'}]);await wrong.initialize();assert.equal(wrong.choices().length,0);assert.match(wrong.snapshot().error,/임시 기준 확인 실패/);wrong.dispose()})

test('-311: samples from several analyses stay when the list refreshes or another analysis opens',async()=>{
 const f=fixture(),jobs=[{job_id:'j',module_id:'m',profile_version:'v',status:'completed',mode:'full'},{job_id:'k',module_id:'m',profile_version:'v',status:'completed',mode:'full'}]
 f.api.listJobs=async()=>ok({items:jobs,page});f.api.listExecutions=async x=>ok({items:x.query.execution_type==='process'?[{...row,job_id:x.path.job_id,pairing_status:'paired',end_status:'SUCCESS'}]:[{...row,job_id:x.path.job_id,execution_id:'s',execution_type:'step',parent_execution_id:'p',step_no:1}],page})
 await ready(f);await f.model.preview();assert.ok(f.model.snapshot().preview);await f.model.jobs()
 assert.deepEqual(Object.keys(f.model.snapshot().samples),['j p']);assert.ok(f.model.snapshot().preview)  // 목록 다시 읽기는 표본·미리보기를 지우지 않는다
 await f.model.executions('k');assert.equal(f.model.snapshot().scope.recipe,'R');f.model.includeAll();await idle(f.model)
 assert.deepEqual(Object.keys(f.model.snapshot().samples),['j p','k p']);assert.deepEqual(f.model.body().samples.map(x=>x.job_id),['j','k'])
 f.model.clearSamples();assert.deepEqual(f.model.snapshot().samples,{})
})
test('-317: one included sample uses a ±5% range, two or more go back to min~max; a range the user chose stays',async()=>{
 const f=fixture();f.api.listJobs=async()=>ok({items:[{job_id:'j',module_id:'m',profile_version:'v',status:'completed',mode:'full'},{job_id:'k',module_id:'m',profile_version:'v',status:'completed',mode:'full'}],page})
 f.api.listExecutions=async x=>ok({items:x.query.execution_type==='process'?[{...row,job_id:x.path.job_id,pairing_status:'paired',end_status:'SUCCESS'}]:[{...row,job_id:x.path.job_id,execution_id:'s',execution_type:'step',parent_execution_id:'p',step_no:1}],page})
 const modes=()=>[...new Set(f.model.snapshot().items.filter(x=>x.kind==='duration').map(x=>x.range.mode))]
 await ready(f);assert.deepEqual(modes(),['percent'])  // 표본 1개 → 대표 하나, 평균 대비 5%
 await f.model.executions('k');f.model.includeAll();await idle(f.model);assert.equal(Object.keys(f.model.snapshot().samples).length,2);assert.deepEqual(modes(),['min_max'])  // 2개 → 평균
 f.model.sample('p','');await idle(f.model);assert.deepEqual(modes(),['percent'])  // 다시 1개
 await f.model.stepItems('j p');assert.deepEqual(modes(),['percent'])  // 다시 읽은 Step 항목도 비율
 f.model.policy({mode:'manual',lower:1,upper:2});f.model.sample('p','included');await idle(f.model);assert.deepEqual(modes(),['manual'])  // 사용자가 고른 범위는 그대로
 f.model.clearSamples();assert.throws(()=>f.model.body(),/표본 1~200개/)
})


test('parameter keys, unit defaults, duplicates and per-item ranges stay separate from durations',async()=>{
 const f=fixture();await ready(f)
 assert.equal(f.model.parameter('submodule2','temp','C'),true)
 assert.deepEqual(f.model.body().items.find(x=>x.kind==='parameter'),{key:'param:submodule2:temp',kind:'parameter',unit:'C',occurrence:1,range:{mode:'min_max'}})
 assert.equal(f.model.parameter('submodule2','temp','V'),false);assert.match(f.model.snapshot().parameterError,/이미 추가/);assert.equal(f.model.snapshot().error,'')
 assert.equal(f.model.parameter('','', ''),false);assert.equal(f.model.parameter('sub:2','temp','C'),false)
 assert.equal(f.model.parameter('','voltage',''),true);assert.equal(f.model.body().items.find(x=>x.key==='param:voltage').unit,'unknown')
 f.model.parameterPolicy('param:submodule2:temp',{mode:'manual',lower:-20,upper:5})
 f.model.policy({mode:'manual',lower:100,upper:200})
 assert.deepEqual(f.model.body().items.find(x=>x.key==='param:submodule2:temp').range,{mode:'manual',lower:-20,upper:5})
 await f.model.stepItems('j p');assert.equal(f.model.body().items.filter(x=>x.kind==='parameter').length,2)
 assert.deepEqual(f.model.body().items.find(x=>x.key==='param:submodule2:temp').range,{mode:'manual',lower:-20,upper:5})
 await f.model.preview();f.model.accept(true);f.model.parameterPolicy('param:voltage',{mode:'mean_3sigma'})
 assert.equal(f.model.snapshot().preview,null);assert.equal(f.model.snapshot().warningsAccepted,false)
 f.model.item('param:voltage',1,false);assert.equal(f.model.body().items.some(x=>x.key==='param:voltage'),false)
 f.model.scope(JSON.stringify(['R','PROC']));assert.equal(f.model.snapshot().items.some(x=>x.kind==='parameter'),false)
})
test('parameter range validation blocks empty, equal, reversed and infinite bounds before transport',async()=>{
 const f=fixture();await ready(f);f.model.parameter('submodule2','temp','C')
 for(const range of [{mode:'manual',lower:NaN,upper:5},{mode:'manual',lower:5,upper:5},{mode:'manual',lower:6,upper:5},{mode:'manual',lower:-Infinity,upper:5},{mode:'percent',percent:0},{mode:'percent',percent:51}]){
 f.model.parameterPolicy('param:submodule2:temp',range);await f.model.preview();assert.equal(f.calls.filter(x=>x[0]==='preview').length,0);assert.match(f.model.snapshot().error,/범위 값 확인/)
 }
 f.model.parameterPolicy('param:submodule2:temp',{mode:'manual',lower:-10,upper:0});await f.model.preview();assert.equal(f.calls.filter(x=>x[0]==='preview').length,1)
 f.model.policy({mode:'manual',lower:-1,upper:0});assert.throws(()=>f.model.body(),/^Error: process: 범위 값 확인$/)
})

test('server missing or mismatched sensor samples preserve input and never enable save',async()=>{
 const f=fixture();await ready(f);f.model.parameter('submodule1','temp','wrong-unit');f.api.previewBaseline=async()=>fail('BASELINE_ITEMS_INVALID',422)
 await f.model.preview();assert.match(f.model.snapshot().error,/기준 항목 확인 필요/);assert.equal(f.model.snapshot().items.find(x=>x.kind==='parameter').unit,'wrong-unit');assert.equal(f.model.snapshot().preview,null)
 await f.model.save();assert.equal(f.calls.some(x=>x[0]==='save'),false)
})
test('-471: deleting a baseline drops it from the selection and list; an in-use refusal comes back with its reasons',async()=>{
 const f=fixture();await f.model.initialize();await f.model.choose('b');assert.equal(f.model.choices().length,1)
 const deleted=[];f.api.deleteBaseline=async x=>{deleted.push(x.path.baseline_id);return {ok:true,status:204,data:null}}
 f.api.listBaselines=async()=>ok({items:[],page})
 assert.equal(await f.model.deleteBaseline('b'),'');assert.deepEqual(deleted,['b']);assert.deepEqual(f.model.choices(),[]);assert.deepEqual(f.model.snapshot().catalog.items,[]);assert.equal(f.model.snapshot().busy,false)
 f.api.deleteBaseline=async()=>({ok:false,status:409,error:{code:'BASELINE_IN_USE',message:'사용 중인 정상 기준은 삭제할 수 없습니다.',details:[{field:'analysis_job',reason:'이 기준을 고른 분석이 2건 있습니다. 그 분석을 먼저 삭제하세요.'}]}})
 assert.match(await f.model.deleteBaseline('b'),/분석이 2건/);assert.equal(f.model.snapshot().busy,false)
 f.api.deleteBaseline=async()=>fail('BACKEND_NOT_READY',0);assert.equal(await f.model.deleteBaseline('b'),'분석 엔진 연결 확인 필요')
})
test('-471: a draft choice whose baseline was deleted meanwhile is dropped without blocking the step',async()=>{
 const f=fixture();f.api.getBaseline=async()=>({ok:false,status:404,error:{code:'RESOURCE_NOT_FOUND',message:'',details:[]}})
 const m=new BackendBaselineModel(f.api,'m','v',[{recipe:'R',process_type:'PROC',baseline_id:'gone'}]);await m.initialize()
 assert.equal(m.snapshot().error,'');assert.deepEqual(m.choices(),[]);assert.ok(m.snapshot().catalog)
})

test('-564: a refused sample says why instead of only "부적합 표본"',async()=>{
 assert.equal(sampleInvalidReasons([{field:'samples',reason:'partial_evidence,required_file_incomplete'}]),'공정 안에 해석하지 못한 줄 있음 · 그날 끝까지 읽지 못한 필수 로그 파일 있음')
 assert.equal(sampleInvalidReasons([{field:'samples',reason:'recipe_mismatch'}]),'recipe 불일치')
 assert.equal(sampleInvalidReasons(undefined),'')
 const f=fixture();f.api.discoverBaselineParameters=async()=>({ok:false,status:409,error:{code:'BASELINE_SAMPLE_INVALID',details:[{field:'samples',reason:'required_file_incomplete'}]}})
 await ready(f);await f.model.discoverParameters()
 assert.equal(f.model.snapshot().parameterDiscoveryError,'부적합 표본 · 그날 끝까지 읽지 못한 필수 로그 파일 있음')
})

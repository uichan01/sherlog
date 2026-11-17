import test from 'node:test'
import assert from 'node:assert/strict'
// -570: the code moved under "자세히"; the shown text stays the screen's wording.
import { errorInfo } from '../src/renderer/src/components/error-info.ts'
import { ComparisonModel, moduleComparisonModel } from '../src/renderer/src/results/comparison-api/model.ts'
import { modulePresentation } from '../src/renderer/src/results/comparison-api/modulePresentation.ts'
const ok=data=>({ok:true,status:200,data,etag:null})
const page=items=>({items,page:{next_cursor:null,previous_cursor:null,provisional:false}})
const job=id=>({job_id:id,module_id:'module',equipment_id:'EQ',pm:'PM',target_date:'20261103',profile_version:'opaque-v1',status:'completed',mode:'full'})
const execution=(id,j='a',extra={})=>({execution_id:id,job_id:j,execution_type:'process',process_type:'PROC',pairing_status:'paired',end_status:'SUCCESS',attributes:{recipe:{state:'confirmed',value:'R'}},duration:{value_ms:1},...extra})
// -377: 분석 → 레시피·공정 → 공정 체크(체크하면 바로 비교할 공정에 들어간다)
async function pickRun(m,j,id='x',key='R · PROC'){await m.pickJob(j);m.pickScope(key);m.pickToggle(id)}
const picked=m=>m.snapshot().picks.map(p=>[p.job.job_id,p.run.execution_id])
const reply=input=>ok({recipe:'R',process_type:'PROC',reference:input.body.reference,groups:input.body.groups.map(g=>({selected_count:g.executions.length,used_count:g.executions.length})),cells:[],top_items:[]})
const baseline={baseline_id:'b',module_id:'module',profile_version:'opaque-v1',recipe:'R',process_type:'PROC',version:1,items:[{key:'process',occurrence:1,kind:'duration',unit:'ms'}]}
const harness=(overrides={})=>new ComparisonModel({listJobs:async()=>ok(page([job('a'),job('b')])),listExecutions:async r=>ok(page([execution('x',r.path.job_id)])),listBaselines:async()=>ok(page([baseline])),getBaseline:async()=>ok(baseline),...overrides})
async function ready(m){await m.jobs();await m.job('a');await m.baseline('b')}

test('-584: limits reclassify existing cells and the four worst distinct steps without another API call',async()=>{
 const row=(key,group_index,delta_percent,band,occurrence=1)=>({key,group_index,delta_percent,band,occurrence})
 const cells=[
  row('process',0,0,'none'),row('process',1,12,'red'),row('step:1:Load',0,7,'orange'),
  row('step:1:Load',1,-8,'orange'),row('step:2:Heat',1,-20,'red'),
  row('step:3:Cool',1,7,'orange'),row('step:3:Cool',1,7,'orange',2),
  row('step:4:Unload',1,null,'unavailable'),row('step:5:Check',1,50,'unavailable'),
 ]
 let calls=0
 const m=harness({compareModules:async input=>{calls++;return ok({...reply(input).data,cells})}})
 await m.jobs();await pickRun(m,'a');await pickRun(m,'b');await m.modules()
 const result=m.snapshot().modules
 const view=()=>modulePresentation(result.cells,m.snapshot().limits)
 assert.deepEqual(cells.map(c=>view().bands.get(c)),cells.map(c=>c.band))
 assert.deepEqual(view().top,[cells[4],cells[1],cells[3],cells[5]])
 m.setLimit('orange',11);m.setLimit('red',4);m.setLimit('orange',-1);m.setLimit('red',NaN)
 assert.deepEqual(m.snapshot().limits,{orange:5,red:10})
 m.setLimit('red',25);m.setLimit('orange',10)
 const updated=view()
 assert.deepEqual(cells.map(c=>updated.bands.get(c)),['none','orange','none','none','orange','none','none','unavailable','unavailable'])
 assert.deepEqual(updated.top,[cells[4],cells[1]])
 assert.equal(updated.largest,cells[4]);assert.equal(calls,1);assert.equal(m.snapshot().modules,result)
 await m.refreshJobs()
 assert.deepEqual(m.snapshot().limits,{orange:10,red:25})
})

test('-412: a newly saved baseline is selected even outside the first catalog page, without another save',async()=>{
 const saved={...baseline,baseline_id:'new',version:2},calls=[]
 const m=harness({getBaseline:async r=>{calls.push(r.path.baseline_id);return ok(saved)}})
 await m.jobs();await m.job('a');await m.createdBaseline(saved)
 assert.equal(m.snapshot().baseline.baseline_id,'new');assert.equal(m.snapshot().catalog.items[0].baseline_id,'b');assert.equal(m.snapshot().executions.items[0].job_id,'a');assert.deepEqual(calls,['new'])
 await m.createdBaseline({...saved,module_id:'other'});assert.match(m.snapshot().error,/모듈/);assert.deepEqual(calls,['new'])
})

test('-412: a late saved-baseline refresh cannot replace another analysis, and refresh failure can be retried',async()=>{
 let finish;const saved={...baseline,baseline_id:'new',version:2},m=harness({getBaseline:()=>new Promise(r=>finish=r)})
 await m.jobs();await m.job('a');const pending=m.createdBaseline(saved);await new Promise(r=>setTimeout(r,0));await m.job('b');finish(ok(saved));await pending;assert.equal(m.snapshot().job.job_id,'b');assert.equal(m.snapshot().baseline,null)
 let failing=true;const retry=harness({getBaseline:async()=>failing?{ok:false,status:503,error:{code:'BACKEND_NOT_READY'}}:ok(saved)})
 await retry.jobs();await retry.job('a');await retry.createdBaseline(saved);assert.ok(retry.snapshot().error);assert.equal(retry.snapshot().baseline,null)
 failing=false;await retry.createdBaseline(saved);assert.equal(retry.snapshot().baseline.baseline_id,'new');assert.equal(retry.snapshot().error,'')
})
test('baseline select all spans pages, deduplicates and excludes previous-day ends; clear removes every selection',async()=>{
 const calls=[],m=harness({listExecutions:async r=>{calls.push(r.query);return ok(r.query.cursor?page([execution('x'),execution('y'),execution('orphan','a',{pairing_status:'orphan_end'})]):{...page([execution('x')]),page:{next_cursor:'next',previous_cursor:null}})}})
 await ready(m);m.toggle(execution('old'));await m.selectAll()
 assert.deepEqual(m.snapshot().selected.map(x=>x.execution_id),['x','y']);assert.equal(calls.at(-1).cursor,'next');assert.equal(calls.at(-1).recipe,'R');assert.equal(m.snapshot().busy,false)
 m.clearSelection();assert.deepEqual(m.snapshot().selected,[])
})
test('baseline select all refuses more than 200 without silently truncating or losing existing selection; accepts exactly 200',async()=>{
 let size=201;const m=harness({listExecutions:async()=>ok(page(Array.from({length:size},(_,i)=>execution('x'+i))))});await ready(m);m.toggle(execution('old'));await m.selectAll()
 assert.deepEqual(m.snapshot().selected.map(x=>x.execution_id),['old']);assert.match(m.snapshot().error,/200/)
 size=200;await m.selectAll();assert.equal(m.snapshot().selected.length,200);assert.equal(m.snapshot().error,'')
})
test('baseline select all is atomic on a page failure and discards a late response after changing the analysis',async()=>{
 let later=false,release;const m=harness({listExecutions:async r=>r.query.cursor?later?new Promise(resolve=>release=resolve):{ok:false,status:503,error:{code:'QUERY_BUDGET_EXCEEDED'}}:ok({...page([execution('x')]),page:{next_cursor:'next',previous_cursor:null}})})
 await ready(m);m.toggle(execution('old'));await m.selectAll();assert.deepEqual(m.snapshot().selected.map(x=>x.execution_id),['old']);assert.equal(errorInfo(m.snapshot().error)?.code,'QUERY_BUDGET_EXCEEDED')
 later=true;const pending=m.selectAll();while(!release)await new Promise(resolve=>setTimeout(resolve));await m.job('b');release(ok(page([execution('y')])));await pending;assert.equal(m.snapshot().job.job_id,'b');assert.deepEqual(m.snapshot().selected,[])
})
test('heatmap forwards real IDs and preserves null/reason without fabricating zeros',async()=>{let sent;const m=harness({compareBaseline:async input=>{sent=input;return ok({baseline_id:'b',cells:[{execution:{job_id:'a',execution_id:'x'},key:'process',occurrence:1,value:1,sigma:null,reason:'zero_stddev'}],warnings:['zero_stddev']})}});await ready(m);m.toggle(execution('x'));await m.heat();assert.deepEqual(sent,{path:{baseline_id:'b'},body:{executions:[{job_id:'a',execution_id:'x'}]}});assert.equal(m.snapshot().heat.cells[0].sigma,null);assert.equal(m.snapshot().heat.cells[0].reason,'zero_stddev');m.toggle(execution('x'));assert.equal(m.snapshot().heat,null)})
test('late comparison cannot restore results after input change or disposal',async()=>{let finish;const m=harness({compareBaseline:()=>new Promise(r=>finish=r)});await ready(m);m.toggle(execution('x'));const request=m.heat();m.reference('first');finish(ok({baseline_id:'b',cells:[],warnings:[]}));await request;assert.equal(m.snapshot().heat,null);const request2=m.heat();m.dispose();finish(ok({baseline_id:'b',cells:[],warnings:[]}));await request2;assert.equal(m.snapshot().heat,null)})
test('job switch clears selection, baseline and old comparison data',async()=>{const m=harness();await ready(m);m.toggle(execution('x'));await m.job('b');assert.equal(m.snapshot().baseline,null);assert.equal(m.snapshot().selected.length,0);assert.equal(m.snapshot().job.job_id,'b')})
test('-377: only paired SUCCESS processes of the first pick\'s recipe·type are picked; ticking again removes; fewer than 2 are refused',async()=>{
 const m=harness({listExecutions:async r=>ok(page([execution('x',r.path.job_id),execution('y',r.path.job_id),execution('stop',r.path.job_id,{end_status:'ABORTED'}),execution('open',r.path.job_id,{pairing_status:'missing_end'}),execution('post',r.path.job_id,{process_type:'POST'})]))})
 await m.jobs();await m.pickJob('a');m.pickScope('R · PROC');for(const id of ['stop','open','post'])m.pickToggle(id);assert.deepEqual(picked(m),[])
 m.pickToggle('x');assert.deepEqual(picked(m),[['a','x']]);await m.modules();assert.match(m.snapshot().error,/2~6/)
 m.pickToggle('x');assert.deepEqual(picked(m),[]);m.pickToggle('x')
 await m.pickJob('b');assert.equal(m.snapshot().pick.scope,'R · PROC');m.pickScope('R · POST');assert.equal(m.snapshot().pick.scope,'R · PROC');m.pickToggle('post');assert.deepEqual(picked(m),[['a','x']])
 m.pickToggle('y');m.pickToggle('x');assert.deepEqual(picked(m),[['a','x'],['b','y'],['b','x']])
 m.remove(0);assert.deepEqual(picked(m),[['b','y'],['b','x']])
})
test('-377: two processes of one equipment are two columns, each sent as a one-process group',async()=>{
 let sent;const m=harness({listExecutions:async r=>ok(page([execution('x',r.path.job_id),execution('y',r.path.job_id)])),compareModules:async input=>{sent=input;return reply(input)}});await m.jobs()
 await pickRun(m,'a','x');m.pickToggle('y');await m.modules()
 assert.deepEqual(sent.body,{groups:[{executions:[{job_id:'a',execution_id:'x'}]},{executions:[{job_id:'a',execution_id:'y'}]}],reference:'first'});assert.equal(m.snapshot().modules.groups.length,2)
 const wrong=harness({listExecutions:async r=>ok(page([execution('x',r.path.job_id),execution('y',r.path.job_id)])),compareModules:async()=>ok({recipe:'R',process_type:'PROC',reference:'first',groups:[{selected_count:2,used_count:2},{selected_count:1,used_count:1}],cells:[],top_items:[]})});await wrong.jobs()
 await pickRun(wrong,'a','x');wrong.pickToggle('y');await wrong.modules();assert.equal(wrong.snapshot().modules,null);assert.match(wrong.snapshot().error,/불일치/)
})
test('-377: a process from an analysis with another parsing profile is refused with a message',async()=>{
 const m=harness({listJobs:async()=>ok(page([job('a'),{...job('b'),profile_version:'opaque-v2'}]))});await m.jobs()
 await pickRun(m,'a');await pickRun(m,'b');assert.deepEqual(picked(m),[['a','x']]);assert.match(m.snapshot().error,/프로파일/)
})
test('-312: opening an analysis never picks a process by itself',async()=>{const m=harness();await m.jobs();await m.pickJob('a');assert.equal(m.snapshot().picks.length,0);assert.deepEqual(m.snapshot().pick.runs.map(x=>x.execution_id),['x']);assert.equal(m.snapshot().pick.scope,'')})
test('module reference, null and server color/top_items survive transport; input change clears output',async()=>{let sent;const m=harness({compareModules:async input=>{sent=input;return ok({recipe:'R',process_type:'PROC',reference:input.body.reference,groups:input.body.groups.map(g=>({selected_count:g.executions.length,used_count:g.executions.length})),cells:[{group_index:0,key:'process',occurrence:1,mean_ms:0,reference_ms:0,delta_ms:0,delta_percent:null,band:'unavailable',reason:'zero_reference',sample_count:1}],top_items:[]})}});await m.jobs();await pickRun(m,'a');await pickRun(m,'b');m.reference('first');await m.modules();assert.equal(sent.body.reference,'first');assert.deepEqual(sent.body.groups,[{executions:[{job_id:'a',execution_id:'x'}]},{executions:[{job_id:'b',execution_id:'x'}]}]);assert.equal(m.snapshot().modules.cells[0].delta_percent,null);assert.equal(m.snapshot().modules.cells[0].band,'unavailable');m.remove(0);assert.equal(m.snapshot().modules,null)})
test('-312: picking an analysis while a module comparison runs keeps that result',async()=>{let finish;const m=harness({compareModules:()=>new Promise(r=>finish=r)});await m.jobs();await pickRun(m,'a');await pickRun(m,'b');const run=m.modules();const pick=m.pickJob('a');finish(ok({recipe:'R',process_type:'PROC',reference:'first',groups:[{selected_count:1,used_count:1},{selected_count:1,used_count:1}],cells:[],top_items:[]}));await Promise.all([run,pick]);assert.ok(m.snapshot().modules);assert.equal(m.snapshot().pick.runs.length,1)})
test('error preserves inputs for retry; mismatched response is not displayed',async()=>{let calls=0;const m=harness({compareBaseline:async()=>++calls===1?{ok:false,status:503,error:{code:'QUERY_BUDGET_EXCEEDED'}}:ok({baseline_id:'wrong',cells:[],warnings:[]})});await ready(m);m.toggle(execution('x'));await m.heat();assert.equal(errorInfo(m.snapshot().error)?.code,'QUERY_BUDGET_EXCEEDED');assert.equal(m.snapshot().selected.length,1);await m.heat();assert.equal(m.snapshot().heat,null);assert.match(m.snapshot().error,/다른 히트맵 응답/)})
test('-410: a common error code shows a Korean reason and keeps the code; an unknown code stays visible',async()=>{let code='BACKEND_NOT_READY';const m=harness({listJobs:async()=>({ok:false,status:503,error:{code}})});await m.jobs();assert.equal(m.snapshot().error,'백엔드 연결 확인');assert.equal(errorInfo(m.snapshot().error)?.code,'BACKEND_NOT_READY');code='SOMETHING_NEW';await m.jobs();assert.equal(m.snapshot().error,'비교 요청 실패');assert.equal(errorInfo(m.snapshot().error)?.code,'SOMETHING_NEW')})
test('selection limit 200, list cursors forwarded, source identity checked',async()=>{let cursor;const m=harness({listExecutions:async x=>{cursor=x.query.cursor;return ok(page([execution('x')]))},getSource:async()=>ok({job_id:'wrong',event_id:'e',lines:[]})});await ready(m);for(let i=0;i<201;i++)m.toggle(execution('x'+i));assert.equal(m.snapshot().selected.length,200);assert.match(m.snapshot().error,/200/);await m.executionPage('next');assert.equal(cursor,'next');await m.source('a','e');assert.equal(m.snapshot().source,null);assert.match(m.snapshot().error,/원문/)})

test('-494: the previous source stays on screen until the next one arrives and loading it never sets the screen busy',async()=>{let finish;const m=harness({getSource:x=>x.query.event_id==='e1'?Promise.resolve(ok({job_id:'a',event_id:'e1',lines:[]})):new Promise(r=>finish=r)});await ready(m);await m.source('a','e1');assert.equal(m.snapshot().source.event_id,'e1');const next=m.source('a','e2');assert.equal(m.snapshot().source.event_id,'e1');assert.equal(m.snapshot().busy,false);finish(ok({job_id:'a',event_id:'e2',lines:[]}));await next;assert.equal(m.snapshot().source.event_id,'e2')})
test('-494: a baseline sample source loads beside the cell source; clearing drops both and late answers stay out',async()=>{let finish;const m=harness({getSource:x=>x.query.event_id==='late'?new Promise(r=>finish=r):Promise.resolve(ok({job_id:x.path.job_id,event_id:x.query.event_id,lines:[]}))});await ready(m);await m.source('a','cell');await m.sampleSource('s','sample');assert.deepEqual([m.snapshot().source.event_id,m.snapshot().sample.event_id],['cell','sample']);const late=m.sampleSource('s','late');m.clearSource();finish(ok({job_id:'s',event_id:'late',lines:[]}));await late;assert.deepEqual([m.snapshot().source,m.snapshot().sample,m.snapshot().busy],[null,null,false])})
test('StrictMode reinitialization and cell changes discard stale source responses',async()=>{let finish;const m=harness({getSource:()=>new Promise(r=>finish=r)});await ready(m);m.dispose();await m.jobs();assert.equal(m.snapshot().jobs.items.length,2);const read=m.source('a','event');m.clearSource();finish(ok({job_id:'a',event_id:'event',lines:[]}));await read;assert.equal(m.snapshot().source,null)})

test('picks stop at six and late old job pages cannot overwrite current input',async()=>{const many=Array.from({length:7},(_,i)=>job(String(i)));const m=harness({listJobs:async()=>ok(page(many))});await m.jobs();for(let i=0;i<7;i++)await pickRun(m,String(i));assert.equal(m.snapshot().picks.length,6);assert.match(m.snapshot().error,/2~6/);let release;const race=harness({listExecutions:r=>r.path.job_id==='a'?new Promise(resolve=>release=resolve):Promise.resolve(ok(page([execution('b','b')])))});await race.jobs();await race.job('a');const old=race.baseline('b');await race.job('b');await race.baseline('b');release(ok(page([execution('a','a')])));await old;assert.equal(race.snapshot().job.job_id,'b');assert.equal(race.snapshot().executions.items[0].job_id,'b');const late=harness({listExecutions:r=>r.path.job_id==='a'?new Promise(resolve=>release=resolve):Promise.resolve(ok(page([execution('b','b')])))});await late.jobs();const slow=late.pickJob('a');await late.pickJob('b');release(ok(page([execution('a','a')])));await slow;assert.equal(late.snapshot().pick.job.job_id,'b');assert.equal(late.snapshot().pick.runs[0].job_id,'b')})

test('parameter observation occurrences remain separate from one stored training item',async()=>{const param={...baseline,items:[{key:'param:submodule2:temp',occurrence:1,kind:'parameter',unit:'unknown'}]};const m=harness({getBaseline:async()=>ok(param),compareBaseline:async()=>ok({baseline_id:'b',cells:[1,2].map(occurrence=>({execution:{job_id:'a',execution_id:'x'},key:'param:submodule2:temp',occurrence,value:10+occurrence,sigma:occurrence,reason:null})),warnings:[]})});await ready(m);m.toggle(execution('x'));await m.heat();assert.deepEqual(m.snapshot().heat.cells.map(x=>x.occurrence),[1,2]);assert.equal(m.snapshot().baseline.items[0].unit,'unknown')})
test('-324/-377: two processes compare against the first process, three or more against the median, unless the user chose',async()=>{
 const many=['a','b','c'].map(job)
 const sent=[],m=harness({listJobs:async()=>ok(page(many)),compareModules:async input=>{sent.push(input.body.reference);return reply(input)}});await m.jobs()
 await pickRun(m,'a');await pickRun(m,'b');assert.equal(m.snapshot().reference,'first');await m.modules();assert.equal(m.snapshot().modules.reference,'first')
 await pickRun(m,'c');assert.equal(m.snapshot().reference,'median');m.remove(2);assert.equal(m.snapshot().reference,'first')
 m.reference('median');await pickRun(m,'c');m.remove(2);assert.equal(m.snapshot().reference,'median');await m.modules();assert.deepEqual(sent,['first','median'])
})
test('-324: refreshing the analysis list keeps a running or finished module comparison',async()=>{
 let finish,lists=0;const m=harness({listJobs:async()=>{lists++;return ok(page([job('a'),job('b'),...(lists>1?[job('new')]:[])]))},compareModules:()=>new Promise(r=>finish=r)});await m.jobs();await pickRun(m,'a');await pickRun(m,'b')
 const run=m.modules(),list=m.refreshJobs();finish(ok({recipe:'R',process_type:'PROC',reference:'first',groups:[{selected_count:1,used_count:1},{selected_count:1,used_count:1}],cells:[],top_items:[]}));await Promise.all([run,list])
 assert.ok(m.snapshot().modules);assert.deepEqual(m.snapshot().jobs.items.map(x=>x.job_id),['a','b','new']);await m.refreshJobs();assert.ok(m.snapshot().modules)
})
test('-324: the module comparison model outlives its screen for the same API',()=>{
 const api={listJobs:async()=>ok(page([]))};assert.equal(moduleComparisonModel(api),moduleComparisonModel(api));assert.notEqual(moduleComparisonModel({...api}),moduleComparisonModel(api))
})
test('-312: a failed process list clears the pick so the analysis can be chosen again',async()=>{let fail=true;const m=harness({listExecutions:async r=>fail?{ok:false,status:503,error:{code:'BACKEND_NOT_READY'}}:ok(page([execution('x',r.path.job_id)]))});await m.jobs();await m.pickJob('a');assert.equal(m.snapshot().pick.job,null);assert.ok(m.snapshot().error);fail=false;await m.pickJob('a');assert.deepEqual(m.snapshot().pick.runs.map(x=>x.execution_id),['x'])})
test('-325: processes load only after a baseline, filtered to its recipe·type, without previous-day ends',async()=>{const calls=[];const m=harness({listExecutions:async r=>{calls.push(r.query);return ok(page([execution('x',r.path.job_id),execution('o',r.path.job_id,{pairing_status:'orphan_end'})]))}});await m.jobs();await m.job('a');assert.equal(m.snapshot().executions,null);assert.equal(calls.length,0)
 await m.baseline('b');assert.deepEqual(calls.at(-1),{execution_type:'process',recipe:'R',process_type:'PROC',limit:100});assert.deepEqual(m.snapshot().executions.items.map(x=>x.execution_id),['x'])
 const other=harness({listExecutions:async r=>ok(page([execution('y',r.path.job_id,{attributes:{recipe:{state:'confirmed',value:'Other'}}})]))});await ready(other);assert.equal(other.snapshot().executions,null);assert.equal(other.snapshot().baseline,null);assert.match(other.snapshot().error,/다른 공정/)})
test('-545: the heatmap keeps the alarms and lines the baseline samples never had; a row from another analysis is refused',async()=>{
 const row={pm:'PM',alarm_id:'160697',count:2,processes:1,job_id:'a',event_id:'alarm.log:3'}
 let reply={baseline_id:'b',cells:[],baseline_processes:5,new_alarms:[row],new_events:[],warnings:[]}
 const m=harness({compareBaseline:async()=>ok(reply)});await ready(m);m.toggle(execution('x'));await m.heat()
 assert.deepEqual(m.snapshot().heat.new_alarms,[row]);assert.equal(m.snapshot().heat.baseline_processes,5)
 reply={...reply,new_alarms:[{...row,job_id:'other'}]};await m.heat()
 assert.equal(m.snapshot().heat,null);assert.match(m.snapshot().error,/다른 히트맵 응답/)
})

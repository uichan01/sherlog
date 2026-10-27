import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ConfirmationModel, selectionProblem } from '../src/renderer/src/analysis-confirmation/model.ts'
import { requestKey } from '../src/renderer/src/analysis-confirmation/types.ts'
import { LOG_TYPES, logKey } from '../src/renderer/src/parsing-profile/types.ts'

const logs={version:1,date:'20261014',moduleId:'module1',resolvedPath:'MOCK:/logs',pathSource:'browser-mock',dataSource:'mock',selectionRule:'process-start-date',summary:{date:'20261014',file_count:15,first_ts:null,last_ts:null,recipes:['TEST_RCP_03','TEST_RCP_05']}}
function selection(){return {version:1,dataSource:'mock',explicitErrorsOnly:false,reading:{version:1,logs:structuredClone(logs),dataSource:'mock',profile:{id:'ETCH-A-v3',name:'ETCH-A',version:3},alarm:{folder:'MOCK:/Alarm',include:true,pathSource:'fixture'},preview:{source:'mock',logKey:logKey(logs),profileId:'ETCH-A-v3',alarmFolder:'MOCK:/Alarm',rows:LOG_TYPES.map(kind=>({kind,fileName:`${kind}.log`,totalLines:500,sampledLines:200,readLines:200,failedLines:0}))}},choices:[{recipe:'TEST_RCP_03',processType:'PROC',baseline:{id:'baseline1',name:'Normal',version:1}},{recipe:'TEST_RCP_05',processType:'PROC',baseline:null}]}}
const adapter={source:'mock',previewStart:async request=>({kind:'mock-request-preview',source:'mock',requestKey:requestKey(request),request:structuredClone(request)})}
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}

test('mixed baseline and unknown period are valid; request is a mock preview and AI is never requested',async()=>{
  const value=selection();assert.equal(selectionProblem(value),'');const m=new ConfirmationModel(adapter,value);assert.equal(m.snapshot().remember,false);m.setRemember(true);await m.start();const receipt=m.snapshot().receipt;assert.equal(receipt.kind,'mock-request-preview');assert.equal(receipt.request.aiRequested,false);assert.equal(receipt.request.rememberDefaults,true);assert.equal(receipt.request.selection.choices[1].baseline,null);assert.ok(m.blockedReason());assert.equal('job_id' in receipt,false)
})
test('skipped all comparisons, no known recipes, and PROC/POST scopes remain distinct',async()=>{
  const value=selection();value.choices=value.choices.map(row=>({...row,baseline:null}));value.explicitErrorsOnly=true;assert.equal(selectionProblem(value),'')
  value.reading.logs.summary.recipes=[];value.reading.preview.logKey=logKey(value.reading.logs);value.choices=[];assert.equal(selectionProblem(value),'')
  const mixed=selection();mixed.choices.push({...structuredClone(mixed.choices[0]),processType:'POST'});assert.equal(selectionProblem(mixed),'')
})
test('Alarm zero only permits excluded Alarm; missing required kinds or zero required parse blocks',()=>{
  const value=selection();const alarm=value.reading.preview.rows.find(row=>row.kind==='Alarm');alarm.readLines=0;alarm.failedLines=200;assert.ok(selectionProblem(value));value.reading.alarm.include=false;assert.equal(selectionProblem(value),'')
  value.reading.preview.rows[0].readLines=0;value.reading.preview.rows[0].failedLines=200;assert.ok(selectionProblem(value))
})
test('mismatched dates, invalid calendar date, file count, profile, and source cannot start',async()=>{
  const edits=[s=>s.reading.logs.date='20261015',s=>{s.reading.logs.date='20260231';s.reading.logs.summary.date='20260231'},s=>s.reading.logs.summary.file_count=0,s=>s.reading.preview.profileId='other',s=>s.dataSource='api',s=>s.reading.preview.rows.pop()]
  for(const edit of edits){const value=selection();edit(value);assert.ok(selectionProblem(value));const m=new ConfirmationModel(adapter,value);await m.start();assert.equal(m.snapshot().receipt,null)}
})
test('duplicate or unrelated recipe scopes and inconsistent skip summary rejected',()=>{
  const value=selection();value.choices.push(value.choices[0]);assert.ok(selectionProblem(value))
  for(const edit of [s=>s.choices[0].recipe='OTHER',s=>s.choices[0].processType='OTHER',s=>s.explicitErrorsOnly=true,s=>s.choices.pop(),s=>s.choices[0].baseline.version=0]){const v=selection();edit(v);assert.ok(selectionProblem(v))}
})
test('duplicate clicks call adapter only once; options cannot change during pending request',async()=>{
  const task=deferred();let count=0;let request;const m=new ConfirmationModel({...adapter,previewStart:async r=>{count++;request=r;return task.promise}},selection());const pending=m.start();m.setRemember(true);assert.equal(m.snapshot().remember,false);await m.start();task.resolve(await adapter.previewStart(request));await pending;assert.equal(count,1);await m.start();assert.equal(count,1)
})
test('adapter cannot mutate the expected request or return a receipt for another selection',async()=>{
  const m=new ConfirmationModel({...adapter,previewStart:async r=>{r.rememberDefaults=true;return adapter.previewStart(r)}},selection());await m.start();assert.equal(m.snapshot().receipt,null);assert.ok(m.snapshot().error)
  const n=new ConfirmationModel({...adapter,previewStart:async r=>({...await adapter.previewStart(r),requestKey:'other'})},selection());await n.start();assert.ok(n.snapshot().error)
})
test('retry preserves choices and remember option; reset permits an explicit fresh preview',async()=>{
  let fail=true;const m=new ConfirmationModel({...adapter,previewStart:async r=>{if(fail)throw Error('test');return adapter.previewStart(r)}},selection());m.setRemember(true);await m.start();assert.ok(m.snapshot().error);fail=false;await m.start();assert.equal(m.snapshot().receipt.request.rememberDefaults,true);m.resetReceipt();assert.equal(m.blockedReason(),'');await m.start();assert.ok(m.snapshot().receipt)
})
test('changing an option clears old receipt; original selection and returned data are copied',async()=>{
  const original=selection();const m=new ConfirmationModel(adapter,original);original.reading.profile.name='changed';await m.start();assert.equal(m.snapshot().receipt.request.selection.reading.profile.name,'ETCH-A');m.setRemember(true);assert.equal(m.snapshot().receipt,null);await m.start();assert.equal(m.snapshot().receipt.request.rememberDefaults,true)
})
test('disposed responses ignored and changed confirmation input starts with fresh options/state',async()=>{
  const task=deferred();let request;const m=new ConfirmationModel({...adapter,previewStart:async r=>{request=r;return task.promise}},selection());const pending=m.start();m.dispose();task.resolve(await adapter.previewStart(request));await pending;assert.equal(m.snapshot().receipt,null)
  const value=selection();value.choices[0].baseline=null;value.explicitErrorsOnly=true;const fresh=new ConfirmationModel(adapter,value);assert.equal(fresh.snapshot().remember,false);await fresh.start();assert.equal(fresh.snapshot().receipt.request.selection.explicitErrorsOnly,true)
})

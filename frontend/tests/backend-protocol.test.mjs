import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { prepareOperation, validate, OperationInputError, inputIssues } from '../src/main/backend-protocol.ts'
import { registerBackendIpc, trustedFrame } from '../src/main/backend-ipc.ts'
import { operationIds } from '../src/shared/api-types.ts'
import { operationChannel, CANCEL_PROPOSAL_CHANNEL } from '../src/shared/backend.ts'

test('-476: bridge validation reports contract-owned fields without echoing input', () => {
  const profile={name:'private-log-text',version:1,source:'manual',status:'draft',log_types:[{log_type:'sequence'}]}
  assert.throws(()=>prepareOperation('createProfile',{body:{profile}}),error=>{
    assert.ok(error instanceof OperationInputError)
    assert.ok(error.details.some(d=>d.field==='body.profile.log_types[0].file_patterns'))
    assert.ok(error.details.some(d=>d.field==='body.profile.log_types[0].header'))
    assert.ok(!JSON.stringify(error.details).includes('private-log-text'))
    return true
  })
  const details=inputIssues({type:'object',properties:{},additionalProperties:false},{'secret-key':'secret-value'})
  assert.ok(!JSON.stringify(details).includes('secret'))
  assert.ok(inputIssues({type:'array',items:{type:'integer'}},Array(20).fill('bad')).length<=8)
  assert.equal(inputIssues({type:'string'},'valid').length,0)
})

test('only implemented operations and declared input fields can reach HTTP', () => {
  assert.equal(validate({not:{type:'null'}},null),false)
  assert.equal(validate({type:'array',uniqueItems:true},[{a:1,b:2},{b:2,a:1}]),false)
  assert.equal(new Set(operationIds).size,operationIds.length)
  assert.ok(operationIds.includes('getProfileProposalProgress'))
  assert.ok(operationIds.includes('deleteProfile'))
  for (const [operation, input] of [
    ['getHealth',{url:'http://outside'}],['getHealth',{headers:{'X-Sherlog-Session':'forged'}}],
    ['getSource',{path:{job_id:'j1'},query:{event_id:'e',before:16}}],
    ['getEvent',{path:{job_id:'j1'},query:{event_id:'e',path:'C:/private'}}],
    ['getSource',{path:{job_id:'j1'},query:{event_id:'e',before:1.2}}],
    ['getEvent',{path:{job_id:'j1'},query:{event_id:'e'},body:{}}],
    ['discoverModules',{body:{selected_path:'D:/logs',recent:0}}],
    ['discoverModules',{body:{selected_path:'D:/logs',recent:true}}],
    ['discoverModules',{body:{selected_path:'D:/logs',profile_version:'extra'}}],
    ['discoverModules',{body:{selected_path:'D:/logs'},query:{module_id:'extra'}}],
    ['replaceSettings',{body:{},if_match:'"tag"\r\nOrigin: evil'}], ['getJobSummary',{}], ['toString',{}]
  ]) assert.throws(()=>prepareOperation(operation,input))
  const source=prepareOperation('getSource',{path:{job_id:'job ?/'},query:{event_id:'Module1/dir:name/log:9',before:0,after:15}})
  assert.equal(source.path,'/api/jobs/job%20%3F%2F/source?event_id=Module1%2Fdir%3Aname%2Flog%3A9&before=0&after=15')
  assert.equal(source.method,'GET')
  const alarm=prepareOperation('listCatalogFiles',{query:{module_id:'mod-1',target_date:'20261006',source:'alarm',limit:2}})
  assert.equal(alarm.path,'/api/modules/files?module_id=mod-1&target_date=20261006&source=alarm&limit=2')
  assert.throws(()=>prepareOperation('listCatalogFiles',{query:{module_id:'mod-1',target_date:'20261006',source:'EQ1'}}))
  const discovery=prepareOperation('discoverModules',{body:{selected_path:'D:/logs',target_date:null,recent:30}})
  assert.equal(discovery.path,'/api/modules/discover')
  assert.equal(discovery.method,'POST')
  assert.deepEqual(JSON.parse(discovery.body),{selected_path:'D:/logs',target_date:null,recent:30})
  const incidents=prepareOperation('listIncidents',{path:{job_id:'j1'},query:{candidate_type:'error',classification:'anomaly',limit:2}})
  assert.equal(incidents.path,'/api/jobs/j1/incidents?candidate_type=error&classification=anomaly&limit=2')
  assert.throws(()=>prepareOperation('listIncidents',{path:{job_id:'j1'},query:{classification:'normal'}}))
  const incident=prepareOperation('getIncident',{path:{job_id:'j1',incident_id:'incident ?/'}})
  assert.equal(incident.path,'/api/jobs/j1/incidents/incident%20%3F%2F')
  const analysis=prepareOperation('createAnalysis',{path:{job_id:'j1',incident_id:'i/1'},body:{purpose:'selection'}})
  assert.equal(analysis.path,'/api/jobs/j1/incidents/i%2F1/analyses')
  assert.equal(analysis.method,'POST')
  assert.throws(()=>prepareOperation('createAnalysis',{path:{job_id:'j1',incident_id:'i1'},body:{purpose:'selection',model:'forged'}}))
  assert.throws(()=>prepareOperation('cancelAnalysis',{path:{job_id:'j1',analysis_id:'a1'},body:{}}))
  const history=prepareOperation('listJobs',{query:{status:'failed',date_from:'20261030',mode:'full',limit:2}})
  assert.equal(history.path,'/api/jobs?status=failed&date_from=20261030&mode=full&limit=2')
  const deletion=prepareOperation('deleteJob',{path:{job_id:'job ?/'}})
  assert.equal(deletion.path,'/api/jobs/job%20%3F%2F')
  assert.equal(deletion.method,'DELETE')
  assert.throws(()=>prepareOperation('deleteJob',{path:{job_id:'j1'},body:{}}))
  assert.equal(prepareOperation('deleteJob',{path:{job_id:'j1'},query:{detach_baselines:true}}).path,'/api/jobs/j1?detach_baselines=true')  // -372
  assert.throws(()=>prepareOperation('deleteJob',{path:{job_id:'j1'},query:{detach_baselines:'yes'}}))
  const removal=prepareOperation('deleteProfile',{query:{profile_version:'수동/규칙 ?-v1'},if_match:'"t"'})
  assert.deepEqual([removal.method,removal.path,removal.ifMatch,removal.body],['DELETE','/api/profiles/detail?profile_version=%EC%88%98%EB%8F%99%2F%EA%B7%9C%EC%B9%99+%3F-v1','"t"',undefined])
  assert.throws(()=>prepareOperation('deleteProfile',{query:{profile_version:'a-v1'}}))  // -349: If-Match is required
  const feedback=prepareOperation('appendFeedback',{path:{job_id:'j1',incident_id:'incident ?/'},body:{action:'note',note:'사용자 메모'}})
  assert.equal(feedback.path,'/api/jobs/j1/incidents/incident%20%3F%2F/feedback')
  assert.equal(feedback.method,'POST')
  assert.throws(()=>prepareOperation('appendFeedback',{path:{job_id:'j1',incident_id:'i1'},body:{action:'classification_override',classification:'anomaly'}}))
  assert.throws(()=>prepareOperation('appendFeedback',{path:{job_id:'j1',incident_id:'i1'},body:{action:'confirmed',created_at:'2026-10-30T00:00:00Z'}}))
  const baselines=prepareOperation('listBaselines',{query:{module_id:'mod-1',recipe:'R1',limit:2}})
  assert.equal(baselines.path,'/api/normal-baselines?module_id=mod-1&recipe=R1&limit=2')
  const baseline=prepareOperation('getBaseline',{path:{baseline_id:'baseline ?/'}})
  assert.equal(baseline.path,'/api/normal-baselines/baseline%20%3F%2F')
  assert.throws(()=>prepareOperation('getBaseline',{path:{baseline_id:'b1'},query:{job_id:'foreign'}}))
  assert.throws(()=>prepareOperation('compareBaseline',{path:{baseline_id:'b1'},body:{executions:[]}}))
})

test('shared contract request examples survive bridge validation, without changing DATA fields', () => {
  const contract=JSON.parse(readFileSync(new URL('../../docs/api/API_CONTRACT.json',import.meta.url),'utf8'))
  const examples=JSON.parse(readFileSync(new URL('../../docs/api/EXAMPLES.json',import.meta.url),'utf8'))
  const definitions=Object.values(contract.paths).flatMap(Object.values)
  for (const example of examples.valid.filter(item=>item.part==='request' && operationIds.includes(item.operation_id))) {
    const definition=definitions.find(op=>op.operationId===example.operation_id)
    const input={body:example.body}
    for (const parameter of definition.parameters || []) {
      if (parameter.in==='header') input.if_match='"synthetic"'
      else if(parameter.required) (input[parameter.in] ||= {})[parameter.name]=parameter.name==='job_id'?'j1':'synthetic-v1'
    }
    assert.doesNotThrow(()=>prepareOperation(example.operation_id,input),example.name)
  }
})

test('analysis transport accepts typed provenance and requires current completion validation', () => {
  const examples=JSON.parse(readFileSync(new URL('../../docs/api/EXAMPLES.json',import.meta.url),'utf8'))
  const sample=examples.valid.find(item=>item.name==='AI 수치 근거: 파라미터 값과 단위 선언').body
  const schema={$ref:'#/components/schemas/Analysis'}
  assert.equal(validate(schema,sample),true)
  const legacy=structuredClone(sample);delete legacy.validation.numbers
  assert.equal(validate(schema,legacy),false)
  const forged=structuredClone(sample);forged.response.observed_facts[0].measurements[0].value=true
  assert.equal(validate(schema,forged),false)
  const claimSchema={$ref:'#/components/schemas/CitedText'}
  const statistics={text:'정상 평균10 ms',evidence_refs:[],
    statistic_refs:[{baseline_id:'baseline-demo-1',key:'process:duration',occurrence:1}],
    measurements:[{kind:'baseline_statistic',baseline_id:'baseline-demo-1',key:'process:duration',occurrence:1,field:'mean',value:10,unit:'ms'}]}
  assert.equal(validate(claimSchema,statistics),true)
  assert.equal(validate(claimSchema,{...statistics,statistic_refs:[]}),false)
  const state={execution_id:'execution-demo-1',field:'end_status',value:'ABORTED'}
  const raw=structuredClone(sample.response.observed_facts[0]);raw.states=[state]
  assert.equal(validate(claimSchema,raw),true)
  raw.states[0].field='invented_status'
  assert.equal(validate(claimSchema,raw),false)
})

test('IPC exposes fixed operation handlers and rejects foreign windows/subframes/extra arguments', async () => {
  const handlers=new Map();const calls=[],cancelled=[]
  registerBackendIpc({handle:(name,fn)=>handlers.set(name,fn)},
    {getStatus:()=>({state:'ready',code:null}),restart:async()=>({state:'ready',code:null}),invoke:(...args)=>{calls.push(args);return {ok:true}},cancelProposal:id=>{cancelled.push(id);return true}}, event=>event.allowed)
  assert.equal(handlers.size,operationIds.length+3)
  // -528: proposal cancel takes exactly one progress id from the trusted window
  const cancel=handlers.get(CANCEL_PROPOSAL_CHANNEL),id='3f2c5a8e-1b7d-4c2e-9a6f-0d1e2f3a4b5c'
  cancel({allowed:false},id);cancel({allowed:true},'../x');cancel({allowed:true},id,'extra');cancel({allowed:true},id)
  assert.deepEqual(cancelled,[id])
  assert.equal(handlers.has('sherlog:backend:fetch'),false)
  const handler=handlers.get(operationChannel('getHealth'))
  assert.equal(handler({allowed:false},{}).error.code,'CALLER_NOT_ALLOWED')
  assert.equal(handler({allowed:true},{},'extra').error.code,'VALIDATION_ERROR')
  await handler({allowed:true},{})
  assert.deepEqual(calls,[['getHealth',{}]])
  const frame={url:'file:///synthetic/index.html'}, contents={mainFrame:frame}
  const win={isDestroyed:()=>false,webContents:contents}
  assert.equal(trustedFrame({sender:contents,senderFrame:frame},win,frame.url),true)
  assert.equal(trustedFrame({sender:contents,senderFrame:{...frame}},win,frame.url),false)
  assert.equal(trustedFrame({sender:contents,senderFrame:frame},win,'http://127.0.0.1:1'),false)
})

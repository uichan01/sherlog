import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ReviewModel } from '../src/renderer/src/profile-review/model.ts'
import { createMockReviewAdapter } from '../src/renderer/src/profile-review/mockAdapter.ts'
import { createSessionProfileStore } from '../src/renderer/src/profile-review/sessionProfiles.ts'
import { createMockProfileAdapter } from '../src/renderer/src/parsing-profile/mockAdapter.ts'
import { ProfileModel } from '../src/renderer/src/parsing-profile/model.ts'
import { candidateKey } from '../src/renderer/src/profile-review/types.ts'

const logs={version:1,date:'20261014',moduleId:'module1',resolvedPath:'MOCK:/test',pathSource:'browser-mock',dataSource:'mock',selectionRule:'process-start-date',summary:{date:'20261014',file_count:15,first_ts:null,last_ts:null,recipes:['TEST_RCP_03']}}
const launch={id:'test-review',name:'SYNTHETIC PROFILE',samples:{Sequence:['Sequence.log'],Submodule:['Submodule.log'],Alarm:['Alarm.log']},logs}
const signal=()=>new AbortController().signal
const base=createMockReviewAdapter()
const fast={source:'mock',propose:(...args)=>base.propose(args[0],args[1],args[2],signal()),validate:(...args)=>base.validate(args[0],signal()),approve:(...args)=>base.approve(args[0],args[1],args[2],signal())}
async function ready(extra={}){const model=new ReviewModel({...fast,...extra},launch);await model.propose();return model}
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}

test('requires current report and explicit warning acknowledgement; approval immutable and session-only',async()=>{
  const model=await ready();assert.ok(model.blockedReason());assert.equal(await model.approve(),null)
  await model.validate();assert.ok(model.blockedReason());model.acceptWarnings(true);assert.equal(model.blockedReason(),'')
  const approval=await model.approve();assert.equal(approval.profile.status,'approved');assert.ok(approval.profile.id.startsWith('MOCK-APPROVED-'))
  approval.profile.name='mutated';assert.equal(model.snapshot().candidate.name,launch.name)
})
test('editing or ignoring rules invalidates validation and acknowledgement, empty extraction blocks validation',async()=>{
  const model=await ready();await model.validate();model.acceptWarnings(true)
  model.editRule('Alarm-response',{pattern:'changed'});assert.equal(model.snapshot().report,null);assert.equal(model.snapshot().accepted,false);assert.equal(await model.approve(),null)
  model.editRule('Alarm-response',{pattern:''});assert.ok(model.draftProblem());await model.validate();assert.equal(model.snapshot().report,null)
  model.editRule('Alarm-response',{mode:'ignore'});await model.validate();assert.ok(model.snapshot().report.warnings.length>1)
})
test('ignored required field cannot approve; restoring extraction then validating recovers',async()=>{
  const model=await ready();model.editRule('Sequence-timestamp',{mode:'ignore'});await model.validate();model.acceptWarnings(true)
  assert.equal(model.snapshot().report.canProceed,false);assert.equal(await model.approve(),null)
  model.editRule('Sequence-timestamp',{mode:'extract'});await model.validate();model.acceptWarnings(true);assert.equal(model.blockedReason(),'')
})
test('regeneration gets a new version, invalidates old approval, and preserves bounded feedback',async()=>{
  const model=await ready();await model.validate();model.acceptWarnings(true);const old=model.snapshot().candidate.id
  model.setFeedback('x'.repeat(1100));assert.equal(model.snapshot().feedback.length,1000)
  await model.propose();assert.notEqual(model.snapshot().candidate.id,old);assert.equal(model.snapshot().candidate.version,2);assert.equal(model.snapshot().report,null);assert.equal(model.snapshot().accepted,false)
})
test('late validation success and failure after an edit cannot restore old validation',async()=>{
  for(const fail of [false,true]){const task=deferred();const model=await ready({validate:()=>task.promise});const old=structuredClone(model.snapshot().candidate);const pending=model.validate();model.editRule('Alarm-response',{pattern:'new pattern'})
    if(fail)task.reject(Error('late'));else task.resolve(await fast.validate(old))
    await pending;assert.equal(model.snapshot().report,null);assert.equal(model.snapshot().error,'');assert.equal(model.snapshot().candidate.rules.find(r=>r.id==='Alarm-response').pattern,'new pattern')}
})
test('late proposals and disposed/cancelled responses cannot replace current state',async()=>{
  const tasks=[deferred(),deferred()];let i=0;const model=new ReviewModel({...fast,propose:()=>tasks[i++].promise},launch)
  const a=model.propose(),b=model.propose();tasks[1].resolve(await fast.propose(launch,1,''));await b;tasks[0].resolve(await fast.propose(launch,1,''));await a;assert.equal(model.snapshot().candidate.version,1)
  const task=deferred();const cancelled=await ready({validate:()=>task.promise});const pending=cancelled.validate();cancelled.cancelPending();task.resolve(await fast.validate(cancelled.snapshot().candidate));await pending;assert.equal(cancelled.snapshot().report,null);assert.equal(cancelled.snapshot().busy,'idle')
  const task2=deferred();const disposed=new ReviewModel({...fast,propose:()=>task2.promise},launch);const p=disposed.propose();disposed.dispose();task2.resolve(await fast.propose(launch,1,''));await p;assert.equal(disposed.snapshot().candidate,null)
})
test('mismatched candidate/report, invalid counts and duplicate result IDs stay blocked',async()=>{
  const wrong=await ready({propose:async(...args)=>({...await fast.propose(...args),launchKey:'other'})});assert.equal(wrong.snapshot().candidate,null);assert.ok(wrong.snapshot().error)
  for(const mutate of [r=>({...r,candidateKey:'old'}),r=>({...r,counts:{...r.counts,Alarm:{sampled:200,parsed:201}}}),r=>({...r,rules:r.rules.map(()=>r.rules[0])})]){const model=await ready({validate:async c=>mutate(await fast.validate(c))});await model.validate();assert.equal(model.snapshot().report,null);assert.ok(model.snapshot().error)}
})
test('proposal, validation and approval failures retry without admitting unvalidated approval',async()=>{
  for(const operation of ['propose','validate','approve']){let failed=false;const adapter={...fast,[operation]:async(...args)=>{if(!failed){failed=true;throw Error('test')};return fast[operation](...args)}}
    const model=await ready(adapter);if(operation==='propose'){assert.ok(model.snapshot().error);await model.retry()}
    await model.validate();if(operation==='validate'){assert.ok(model.snapshot().error);await model.retry()}
    model.acceptWarnings(true);const approval=await model.approve();if(operation==='approve'){assert.equal(approval,null);assert.ok(model.snapshot().error);await model.retry();assert.ok(await model.approve())}else assert.ok(approval)
  }
})
test('approval response must echo exact candidate and approved profile counts; concurrent approve only once',async()=>{
  const model=await ready({approve:async(c,r,a,s)=>({...await fast.approve(c,r,a,s),candidateKey:'other'})});await model.validate();model.acceptWarnings(true);assert.equal(await model.approve(),null)
  let calls=0;const task=deferred();const second=await ready({approve:async()=>{calls++;return task.promise}});await second.validate();second.acceptWarnings(true);const c=structuredClone(second.snapshot().candidate),r=structuredClone(second.snapshot().report)
  const pending=second.approve();assert.equal(await second.approve(),null);second.editRule('Alarm-response',{pattern:'changed while saving'});assert.equal(candidateKey(second.snapshot().candidate),candidateKey(c));task.resolve(await fast.approve(c,r,true));assert.ok(await pending);assert.equal(calls,1)
})
test('sample setup needs three kinds; session approval appears in step 2 and does not persist to a new store',async()=>{
  const invalid=new ReviewModel(fast,{...launch,samples:{...launch.samples,Alarm:[]}});await invalid.propose();assert.equal(invalid.snapshot().candidate,null)
  const model=await ready();await model.validate();model.acceptWarnings(true);const approval=await model.approve()
  const store=createSessionProfileStore(createMockProfileAdapter());store.add(approval.profile);approval.profile.name='mutated'
  const profileModel=new ProfileModel(store.adapter,logs);await profileModel.load();const stored=(await store.adapter.listProfiles(logs,signal())).profiles.find(p=>p.id===approval.profile.id)
  assert.equal(stored.name,launch.name);await profileModel.useReviewedProfile(stored);assert.equal(profileModel.selection().profile.id,stored.id)
  assert.equal((await createSessionProfileStore(createMockProfileAdapter()).adapter.listProfiles(logs,signal())).profiles.some(p=>p.id===stored.id),false)
})

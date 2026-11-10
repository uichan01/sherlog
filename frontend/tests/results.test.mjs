import { test } from 'node:test'
import assert from 'node:assert/strict'
import { makeResultDataset, createMockResultAdapter } from '../src/renderer/src/results/mockAdapter.ts'
import { waferCounts, waferStatus, filterEvents, initialFilter, nextError, csv } from '../src/renderer/src/results/model.ts'

const handoff = { runId:'mock-run', snapshot:{requestKey:'request'}, request:{selection:{reading:{logs:{date:'20261014',moduleId:'module1'}}, choices:[{recipe:'RCP03'},{recipe:'RCP05'}]}} }
const dataset = makeResultDataset(handoff)
test('confirmed PROC/POST counted once; process ABORTED is separate from pairing and AI classification',()=>{
  assert.equal(dataset.executions.length,24)
  assert.deepEqual(waferCounts(dataset.executions),{total:12,stopped:3,unknown:1,warning:3,normal:5})
  const row=dataset.executions.find(row=>row.slot===7&&row.process==='PROC')
  assert.equal(row.pairing,'paired');assert.equal(row.endStatus,'aborted')
  assert.ok(row.candidates.length>0);assert.ok(row.candidates.every(candidate=>candidate.classification===null&&candidate.evidence.every(id=>row.events.some(event=>event.id===id))))
  assert.equal(waferStatus([{status:'unknown'},{status:'warning'}]),'unknown')
  assert.equal(waferStatus([{status:'stopped'},{status:'unknown'}]),'stopped')
  for(const execution of dataset.executions)assert.ok(execution.completedSteps<=execution.totalSteps)
})
test('filter uses original +/-15 context positions then intersects independent filters without mutating source',()=>{
  const row=dataset.executions.find(row=>row.slot===7&&row.process==='PROC'), events=row.events
  assert.equal(filterEvents(events,initialFilter()).length,54)
  assert.deepEqual(filterEvents(events,{...initialFilter(),kinds:[]}),[])
  assert.ok(filterEvents(events,{...initialFilter(),levels:['ERROR']}).every(event=>event.level==='ERROR'))
  assert.equal(filterEvents(events,{...initialFilter(),query:'timeout'}).length,1)
  const only=filterEvents(events,{...initialFilter(),types:['parameter'],submodule:'Submodule1'})
  assert.equal(only.length,1)
  const context=filterEvents(events,{...initialFilter(),context:true})
  assert.equal(context[0].id,events[28].id)
  assert.equal(events.length,54)
})
test('error traversal wraps, empty error sets are safe; CSV quotes and protects spreadsheet formulas',()=>{
  const events=dataset.executions.find(row=>row.slot===7&&row.process==='PROC').events
  const first=nextError(events,'',1),last=nextError(events,'',-1)
  assert.notEqual(first,last);assert.equal(nextError(events,last,1),first)
  assert.equal(nextError([],first,1),null)
  const output=csv([{...events[0],message:'=SUM(1,2)\n"text"'}])
  assert.ok(output.startsWith('\uFEFF'));assert.ok(output.includes("'=SUM(1,2)"));assert.ok(output.includes('""text""'))
})
test('aborted adapter request does not return a dataset',async()=>{
  const controller=new AbortController(), request=createMockResultAdapter().load(handoff,controller.signal)
  controller.abort();await assert.rejects(request,{name:'AbortError'})
})

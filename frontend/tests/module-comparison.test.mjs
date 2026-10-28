import { test } from 'node:test'
import assert from 'node:assert/strict'
import { compareGroups, difference, eligibility, groupProblem, topDifferences } from '../src/renderer/src/results/module-comparison/model.ts'
import { comparisonFixture, createMockComparisonAdapter } from '../src/renderer/src/results/module-comparison/mockAdapter.ts'
import { seedKey } from '../src/renderer/src/results/module-comparison/types.ts'

const seed={runId:'mock-job',executionId:'execution',module:'Module1',date:'20261014',recipe:'RCP03',process:'PROC',profileId:'profile',profileVersion:3}
const sample=(value,key='Step01',occurrence=1,unit='s')=>({value,key,occurrence,unit,label:key})
const group=(id,values)=>({id,jobKey:id,module:id,date:seed.date,recipe:seed.recipe,process:seed.process,profileId:seed.profileId,profileVersion:3,access:'available',runs:values.map((value,index)=>({id:`${id}-${index}`,pairing:'paired',endStatus:'normal',steps:[sample(value)]}))})

test('two to six compatible unique groups; deny mismatch, inaccessible, empty complete groups and duplicates',()=>{
 const a=group('a',[1]),b=group('b',[2]);assert.equal(groupProblem([a,b],seed),'')
 assert.ok(groupProblem([a],seed));assert.ok(groupProblem(Array.from({length:7},(_,i)=>group(String(i),[1])),seed))
 for(const changed of [{recipe:'other'},{process:'POST'},{profileVersion:4},{profileId:'other'},{access:'denied'},{runs:[]},{runs:[{...b.runs[0],endStatus:'aborted'}]},{runs:[b.runs[0],b.runs[0]]}])assert.ok(eligibility({...b,...changed},seed))
 assert.ok(groupProblem([a,{...a,id:'copy'}],seed))
})
test('aggregate complete process samples with population stddev; median and first-group references differ',()=>{
 const a=group('a',[1,3]),b=group('b',[3,5]);a.runs.push({...a.runs[0],id:'aborted',endStatus:'aborted',steps:[sample(999)]})
 const median=compareGroups([a,b],seed,'median');assert.equal(median.problem,'');assert.equal(median.rows[0].reference,3)
 assert.equal(median.rows[0].cells[0].mean,2);assert.equal(median.rows[0].cells[0].count,2);assert.equal(median.rows[0].cells[0].excluded,1)
 assert.ok(Math.abs(median.rows[0].cells[0].stddev-1)<1e-12)
 const first=compareGroups([a,b],seed,'first');assert.equal(first.rows[0].reference,2);assert.equal(first.rows[0].cells[1].deltaPercent,100)
 assert.equal(compareGroups([a],seed,'first').rows.length,0)
})
test('signed deviation, exact 5/10 percent coloring, zero denominator and overflow do not invent 0 percent',()=>{
 for(const [value,tone] of [[104.999,'none'],[105,'orange'],[109.999,'orange'],[110,'red'],[95,'orange'],[90,'red']])assert.equal(difference(value,100).tone,tone)
 assert.equal(difference(95,100).deltaPercent,-5)
 assert.equal(difference(1,0).deltaPercent,null);assert.equal(difference(1,0).deltaSeconds,1);assert.ok(difference(1,0).deltaReason)
 assert.equal(difference(null,1).deltaPercent,null)
 assert.equal(difference(1e308,1e-308).deltaPercent,null)
 assert.equal(difference(.315,.3).tone,'orange')
})
test('occurrences stay distinct; missing, unit mismatch, duplicate samples and invalid values are explicit',()=>{
 const a=group('a',[2]),b=group('b',[4]);a.runs[0].steps.push(sample(3,'Step01',2));b.runs[0].steps.push(sample(6,'Step01',2))
 assert.equal(compareGroups([a,b],seed,'median').rows.length,2)
 const mismatch=structuredClone(b);mismatch.runs[0].steps[0].unit='ms'
 const cell=compareGroups([a,mismatch],seed,'first').rows[0].cells[1];assert.equal(cell.mean,null);assert.match(cell.reason,/단위/)
 const missing=group('c',[null]);const empty=compareGroups([a,missing],seed,'first').rows[0].cells[1];assert.equal(empty.mean,null);assert.equal(empty.missing,1)
 const duplicate=structuredClone(a);duplicate.runs[0].steps.push(sample(5))
 assert.match(compareGroups([duplicate,b],seed,'median').rows[0].cells[0].reason,/중복/)
 const partial=group('partial',[null,4]);const stats=compareGroups([a,partial],seed,'median').rows[0].cells[1];assert.equal(stats.mean,4);assert.equal(stats.count,1);assert.equal(stats.missing,1)
 assert.equal(compareGroups([group('z',[0]),group('y',[0])],seed,'median').rows[0].cells[0].deltaPercent,null)
})
test('top four rows rank absolute deviation then key and occurrence without sorting source rows',()=>{
 const row=(key,occurrence,delta)=>({id:`${key}-${occurrence}`,key,occurrence,cells:[{deltaPercent:delta}]})
 const rows=[row('b',1,10),row('a',2,-10),row('z',1,50),row('a',1,10),row('d',1,5),row('missing',1,null)],before=JSON.stringify(rows)
 assert.deepEqual(topDifferences(rows).map(item=>item.row.id),['z-1','a-1','a-2','b-1']);assert.equal(JSON.stringify(rows),before)
})
test('fixture separates PROC/POST, excludes aborted samples, preserves seed identity and supports abort',async()=>{
 const fixture=comparisonFixture(seed);assert.equal(fixture.seedKey,seedKey(seed));assert.equal(fixture.groups.filter(item=>!eligibility(item,seed)).length,6)
 assert.equal(compareGroups(fixture.groups.slice(0,4),seed,'median').rows.length,8)
 assert.equal(compareGroups(comparisonFixture({...seed,process:'POST'}).groups.slice(0,4),{...seed,process:'POST'},'median').rows.length,2)
 const controller=new AbortController(),pending=createMockComparisonAdapter().load(seed,controller.signal);controller.abort();await assert.rejects(pending,{name:'AbortError'})
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { heatCell, stats, trainingProblem } from '../src/renderer/src/results/baseline-heatmap/model.ts'
import { makeHeatmapData, createMockHeatmapAdapter } from '../src/renderer/src/results/baseline-heatmap/mockAdapter.ts'

const item={key:'step',label:'PROC 2',unit:'s',category:'duration',occurrence:1}
const run=(id,value,unit='s',complete=true)=>({id,label:id,complete,values:{step:{value,unit,evidence:'mock'}}})
test('population statistics use selected complete valid samples without mutating inputs',()=>{
 const rows=[run('a',1),run('b',3),run('c',100,'s',false),run('d',null),run('e',-2),run('f',5,'ms')],copy=structuredClone(rows)
 const result=stats(rows,rows.map(row=>row.id),item)
 assert.deepEqual(result,{mean:2,sigma:1,count:2,missing:3});assert.deepEqual(rows,copy)
 assert.deepEqual(stats(rows,[],item),{mean:null,sigma:null,count:0,missing:0})
})
test('signed sigma and strict three sigma range do not confuse display with detection',()=>{
 const ref={mean:10,sigma:2,count:8,missing:0}
 assert.equal(heatCell(run('a',4).values.step,item,ref).sigma,-3)
 assert.equal(heatCell(run('a',4).values.step,item,ref).outside,false)
 assert.equal(heatCell(run('a',3).values.step,item,ref).outside,true)
 assert.equal(heatCell(run('a',17).values.step,item,ref).tone,'high')
 assert.equal(heatCell(run('a',9).values.step,item,ref).tone,'low')
})
test('zero variance, missing, invalid and unit mismatch preserve reasons instead of zero deviations',()=>{
 for(const [measurement,ref,reason] of [
  [run('a',10).values.step,{mean:10,sigma:0},'σ가'],
  [undefined,{mean:10,sigma:1},'항목 결측'],
  [run('a',5,'ms').values.step,{mean:10,sigma:1},'단위 불일치'],
  [run('a',-1).values.step,{mean:10,sigma:1},'유효하지 않은'],
  [run('a',Infinity).values.step,{mean:10,sigma:1},'항목 결측'],
  [run('a',2).values.step,{mean:null,sigma:null},'학습 표본 없음'],
 ]) { const cell=heatCell(measurement,item,{count:1,missing:0,...ref});assert.equal(cell.sigma,null);assert.match(cell.reason,new RegExp(reason));assert.equal(cell.tone,'missing') }
})
test('training selection rejects none, duplicates, unknown and incomplete runs',()=>{
 const data={items:[item],training:[run('a',1),run('b',2,'s',false)]}
 assert.equal(trainingProblem(data,['a'],'test'),'')
 for(const ids of [[],['a','a'],['b'],['missing']])assert.notEqual(trainingProblem(data,ids,'test'),'')
 assert.notEqual(trainingProblem(data,['a'],'  '),'');assert.notEqual(trainingProblem(data,['a'],'x'.repeat(61)),'')
})
test('fixture keeps recipe/process scope and excludes aborted and range cut comparison rows',()=>{
 const results={executions:[{id:'a',waferId:'W1',recipe:'R',process:'PROC',pairing:'paired',endStatus:'normal',status:'normal',events:[]},{id:'b',waferId:'W2',recipe:'R',process:'PROC',pairing:'paired',endStatus:'aborted',status:'stopped',events:[]},{id:'c',recipe:'other',process:'PROC',pairing:'paired',events:[]},{id:'d',recipe:'R',process:'POST',pairing:'paired',events:[]}]}
 const data=makeHeatmapData('context',results,'R','PROC')
 assert.equal(data.training.length,8);assert.equal(data.items.length,8);assert.equal(data.targets.length,2);assert.equal(data.targets.filter(row=>row.complete).length,1)
 assert.equal(trainingProblem(data,data.training.map(row=>row.id),'baseline'),'')
})
test('mock adapter honors cancellation',async()=>{
 const controller=new AbortController();controller.abort()
 await assert.rejects(createMockHeatmapAdapter({executions:[]},'R','PROC').load('key',controller.signal),{name:'AbortError'})
})

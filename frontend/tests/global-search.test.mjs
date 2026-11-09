import test from 'node:test'
import assert from 'node:assert/strict'
import { filterGlobalSearch, globalSearchItems } from '../src/renderer/src/components/global-search.ts'

const modules=[{id:'pm-1',name:'PM 1',pathTemplate:'C:\\logs\\PM1\\{날짜}'},{id:'vision',name:'Vision',pathTemplate:'C:\\logs\\Vision\\{날짜}'}]

test('화면명과 별칭으로 검색한다',()=>{
  const items=globalSearchItems(modules,new Set(['results','anomaly']))
  assert.equal(filterGlobalSearch(items,'웨이퍼')[0].destination,'results')
  assert.equal(filterGlobalSearch(items,'알람')[0].destination,'anomaly')
})

test('등록 모듈 이름과 경로로 검색해 설정으로 이동한다',()=>{
  const items=globalSearchItems(modules,new Set())
  const result=filterGlobalSearch(items,'vision')[0]
  assert.equal(result.id,'module:vision')
  assert.equal(result.destination,'settings')
  assert.equal(filterGlobalSearch(items,'pm1')[0].label,'PM 1')
})

test('결과가 없거나 준비되지 않은 화면을 구분한다',()=>{
  const items=globalSearchItems(modules,new Set())
  assert.equal(filterGlobalSearch(items,'모듈 비교')[0].unavailable,true)
  assert.deepEqual(filterGlobalSearch(items,'존재하지 않음'),[])
})

test('-383: same PM names show equipment identity and equipment/alias searches find the right module',()=>{
  const modules=[{id:'a',name:'Module1',equipmentId:'EQ-A',aliases:['PM1'],pathTemplate:'C:/a/{날짜}'},{id:'b',name:'Module1',equipmentId:'EQ-B',aliases:['CH1'],pathTemplate:'C:/b/{날짜}'}]
  const items=globalSearchItems(modules,new Set())
  assert.deepEqual(filterGlobalSearch(items,'Module1').map(i=>i.description),['설비: EQ-A','설비: EQ-B'])
  assert.equal(filterGlobalSearch(items,'eq-b')[0].id,'module:b')
  assert.equal(filterGlobalSearch(items,'CH1')[0].id,'module:b')
  assert.equal(filterGlobalSearch(items,'PM1')[0].id,'module:a')
  assert.equal(items.find(i=>i.id==='module:b').destination,'settings')
  assert.equal(globalSearchItems([{id:'legacy',name:'Legacy',pathTemplate:'C:/logs'}],new Set()).at(-1).description,'등록 모듈 경로 설정')
})

test('-383: many modules stay limited to eight suggestions without changing the source',()=>{
  const items=globalSearchItems(Array.from({length:30},(_,i)=>({id:String(i),name:`Module${i}`,equipmentId:`EQ-${i}`,pathTemplate:`C:/logs/${i}`})),new Set())
  const before=structuredClone(items)
  assert.equal(filterGlobalSearch(items,'Module').length,8)
  assert.deepEqual(items,before)
  assert.equal(filterGlobalSearch(items,'EQ-29')[0].id,'module:29')
})

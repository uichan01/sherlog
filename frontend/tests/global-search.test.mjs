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

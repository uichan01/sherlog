import test from 'node:test'
import assert from 'node:assert/strict'
import { chartPoints, durationDelta, evidenceCount, patchSummary } from '../src/renderer/src/results/patch-comparison/model.ts'
import { patchComparisonFixture } from '../src/renderer/src/results/patch-comparison/fixture.ts'

test('패치 전후 합성 묶음의 요약은 원본 이벤트와 수행 시간을 계산한다',()=>{
  const data=patchComparisonFixture('Module2','20261014'),summary=patchSummary(data)
  assert.equal(data.module,'Module2')
  assert.equal(data.before.date,'20261007')
  assert.deepEqual({added:summary.added,removed:summary.removed},{added:3,removed:1})
  assert.deepEqual(summary.changedDurations.map(row=>row.step),['PROC 5'])
  assert.ok(evidenceCount(data)>=data.events.length)
})

test('비교 묶음의 날짜·실행 수·근거 실행 ID가 함께 바뀌고 월 경계를 계산한다',()=>{
  const data=patchComparisonFixture('Module2','20261021',{before:8,after:10})
  assert.deepEqual({before:data.before.date,after:data.after.date,runs:[data.before.runs,data.after.runs]},{before:'20261014',after:'20261021',runs:[8,10]})
  assert.deepEqual([data.parameters.voltage.before.length,data.parameters.voltage.after.length],[8,10])
  assert.equal(data.events[0].firstObserved,'WR-1021-07')
  assert.equal(data.events[3].evidence[0].executionId,'WR-1014-03')
  assert.equal(data.events[4].firstObserved,'패치 후 10회 모두')

  const monthBoundary=patchComparisonFixture('Module2','20261003')
  assert.equal(monthBoundary.before.date,'20260926')
  assert.equal(monthBoundary.events[3].evidence[0].executionId,'WR-0926-03')
})

test('수행 시간 경계와 부호를 명시하고 작은 차이는 과장하지 않는다',()=>{
  assert.deepEqual(durationDelta({step:'x',before:1,after:1.5}),{delta:.5,notable:true,label:'+0.5s'})
  assert.equal(durationDelta({step:'x',before:2,after:1.6}).notable,false)
  assert.equal(durationDelta({step:'x',before:2,after:1}).label,'-1.0s')
})

test('차트 좌표는 빈 값과 동일 범위를 안전하게 처리한다',()=>{
  assert.equal(chartPoints([],0,1),'')
  const points=chartPoints([1,1],1,1,100,20).split(' ')
  assert.equal(points.length,2)
  assert.ok(points.every(point=>!point.includes('NaN')&&!point.includes('Infinity')))
})

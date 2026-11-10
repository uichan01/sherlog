import { test } from 'node:test'
import assert from 'node:assert/strict'
import { alarmHistogram, anomalyGroups, logMinute, visibleGroups } from '../src/renderer/src/results/anomalyModel.ts'
import { makeResultDataset } from '../src/renderer/src/results/mockAdapter.ts'
const handoff={runId:'mock',snapshot:{requestKey:'key'},request:{selection:{reading:{logs:{date:'20261014',moduleId:'module1'}},choices:[{recipe:'TEST'}]}}}
const data=makeResultDataset(handoff)
test('minute bins are half-open and zero-filled; only ACT events counted; duplicate references counted once',()=>{
 const event=data.executions[0].events.find(event=>event.kind==='Alarm')
 const rows=[{...event,id:'a',time:'2026/10/14 10:00:59.999'},{...event,id:'b',time:'2026/10/14 10:02:00.000'},{...event,id:'rcv',time:'2026/10/14 10:01:00.000',message:'[RCV] response'}, {...event,id:'clr',time:'2026/10/14 10:02:01.000',message:'[CLR] clear'}]
 const bins=alarmHistogram([...rows,rows[0]])
 assert.deepEqual(bins.map(bin=>bin.count),[1,0,1]);assert.deepEqual(bins.map(bin=>bin.label),['10:00','10:01','10:02'])
 assert.equal(bins[0].end,bins[1].start)
 assert.deepEqual(alarmHistogram([]),[])
 assert.equal(alarmHistogram([{...event,time:'invalid'}]).length,0)
 assert.equal(logMinute('2026/02/30 10:00:00.000'),null);assert.equal(logMinute('2026/10/14 24:00:00.000'),null)
 assert.equal(logMinute('2026/10/15 00:00:00.000')-logMinute('2026/10/14 23:59:59.999'),1)
 assert.throws(()=>alarmHistogram([{...event,time:'2026/10/14 10:00:00.000'},{...event,id:'far',time:'2026/10/17 10:00:00.000'}]))
})
test('groups stay inside confirmed execution and signal; final AI classification remains null',()=>{
 const groups=anomalyGroups(data)
 assert.equal(groups.length,15);assert.equal(groups.filter(group=>group.kind==='interruption').length,3)
 assert.ok(groups.every(group=>group.classification===null&&group.evidence.every(event=>group.execution.events.some(own=>own.id===event.id))))
 const stop=groups.find(group=>group.execution.slot===7)
 assert.equal(stop.evidence.length,5);assert.equal(stop.execution.process,'PROC');assert.ok(stop.representative.message.includes('ABORTED'))
 assert.equal(new Set(groups.map(group=>group.id)).size,groups.length)
 const allEvents=data.executions.flatMap(row=>row.events)
 assert.equal(new Set(allEvents.map(event=>`${event.file}:${event.line}`)).size,allEvents.length)
 assert.equal(alarmHistogram(allEvents).reduce((sum,bin)=>sum+bin.count,0),40)
})
test('kind/query/minute filters intersect without retaining a stale selected group or changing original data',()=>{
 const groups=anomalyGroups(data),copy=JSON.stringify(groups)
 const minute=logMinute(groups[0].evidence[0].time)
 assert.equal(visibleGroups(groups,'interruption','',null).length,3)
 assert.equal(visibleGroups(groups,'','no-match',null).length,0)
 assert.equal(visibleGroups(groups,'interruption','WR-1014-07',null).length,1)
 assert.ok(visibleGroups(groups,'','',minute).every(group=>group.evidence.some(event=>logMinute(event.time)===minute)))
 assert.equal(visibleGroups(groups,'','',minute-200).length,0)
 assert.equal(JSON.stringify(groups),copy)
 const broken={...data,executions:[{...data.executions[0],candidates:[{...groups[0].candidates[0],evidence:['missing']}]}]}
 assert.equal(anomalyGroups(broken).length,0)
})

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { activeEntry, addHistory, emptyFilter, entryStatus, filteredHistory, pageHistory, updateHistory } from '../src/renderer/src/home/model.ts'
import { historyPageItems } from '../src/renderer/src/home/paginationRange.ts'
const entry=(id,date='20261014',module='module1',status='completed')=>({id,startedAt:Number(id)||0,receipt:{requestKey:id,request:{selection:{reading:{logs:{date,moduleId:module}}}}},update:{starting:false,cancelling:false,error:'',snapshot:{status,requestKey:id}}})
test('inclusive date/module/status and exact calendar filter compose on log date',()=>{
 const rows=[entry('1'),entry('2','20261015','module2','partial'),entry('3','20261016')]
 assert.deepEqual(filteredHistory(rows,{...emptyFilter(),start:'2026-10-14',end:'2026-10-15'}).map(e=>e.id),['2','1'])
 assert.deepEqual(filteredHistory(rows,{...emptyFilter(),date:'20261015',module:'module2',status:'partial'}).map(e=>e.id),['2'])
 assert.equal(filteredHistory(rows,{...emptyFilter(),start:'2026-10-16',end:'2026-10-14'}).length,0)
})
test('empty/reset filters restore newest first without mutating input',()=>{const rows=[entry('1'),entry('3'),entry('2')];assert.deepEqual(filteredHistory(rows,emptyFilter()).map(e=>e.id),['3','2','1']);assert.deepEqual(rows.map(e=>e.id),['1','3','2'])})
test('session history retains latest 50 entries and deep copies caller data',()=>{let rows=[];for(let i=1;i<=55;i++)rows=addHistory(rows,entry(String(i)));assert.equal(rows.length,50);assert.equal(rows[0].id,'55');assert.equal(rows.at(-1).id,'6');const original=entry('99');rows=addHistory(rows,original);original.update.error='changed';assert.equal(rows[0].update.error,'');assert.equal(addHistory(rows,entry('99')).filter(e=>e.id==='99').length,1)})
test('unknown or mismatched updates ignored; valid updates copied',()=>{const rows=[entry('1')];assert.equal(updateHistory(rows,'other',rows[0].update),rows);assert.equal(updateHistory(rows,'1',{...rows[0].update,snapshot:{requestKey:'other'}}),rows);const value={...rows[0].update,snapshot:{requestKey:'1',status:'running'}};const next=updateHistory(rows,'1',value);value.snapshot.status='failed';assert.equal(next[0].update.snapshot.status,'running')})
test('active state includes starting/cancelling/unknown status but not terminal failure',()=>{const value=entry('1');assert.equal(activeEntry(value),false);value.update.snapshot=null;value.update.starting=true;assert.equal(activeEntry(value),true);value.update.starting=false;value.update.error='start failed';assert.equal(activeEntry(value),false);assert.equal(entryStatus(value),'failed');value.update.snapshot={status:'running'};assert.equal(activeEntry(value),true);value.update.snapshot={status:'cancelled'};assert.equal(activeEntry(value),false)})
test('pagination clamps after filtering and supports empty/large sets',()=>{const rows=Array.from({length:23},(_,i)=>entry(String(i)));assert.equal(pageHistory(rows,3).items.length,3);assert.equal(pageHistory(rows,99).page,3);assert.equal(pageHistory([],5).page,1);assert.equal(pageHistory(rows,-1).page,1)})
test('pagination shows compact first, middle and last page ranges',()=>{
 assert.deepEqual(historyPageItems(1,10),[1,2,3,4,5,'ellipsis',10])
 assert.deepEqual(historyPageItems(6,10),[1,'ellipsis',5,6,7,'ellipsis',10])
 assert.deepEqual(historyPageItems(10,10),[1,'ellipsis',6,7,8,9,10])
 assert.deepEqual(historyPageItems(2,5),[1,2,3,4,5])
})

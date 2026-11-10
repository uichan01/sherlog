import { test } from 'node:test'
import assert from 'node:assert/strict'
import { extendSource } from '../src/renderer/src/results/backend/SourceWindow.ts'

const page=(start,count=15)=>({job_id:'j',event_id:'event',source_root:'module',source_file:'log',state:'unchanged',before_cursor:`before${start}`,after_cursor:`after${start+count}`,lines:Array.from({length:count},(_,i)=>({line_no:start+i,text:`line ${start+i}`,is_target:start+i===50}))})
test('source pages join only adjacent rows for the same historical file and event',()=>{
  assert.deepEqual(extendSource([page(35,31)],page(20),'before').flatMap(x=>x.lines).map(x=>x.line_no),Array.from({length:46},(_,i)=>i+20))
  assert.equal(extendSource([page(35,31)],page(66),'after').at(-1).lines.at(-1).line_no,80)
  for(const bad of [page(65),page(67),{...page(66),job_id:'other'},{...page(66),event_id:'other'},{...page(66),source_file:'other'},page(66,16)])assert.throws(()=>extendSource([page(35,31)],bad,'after'))
})
test('source window bounds memory and keeps reverse cursors when dropping distant pages',()=>{
  let pages=[page(1)]
  for(let n=16;n<=900;n+=15)pages=extendSource(pages,page(n),'after')
  assert.equal(pages.length,40)
  assert.equal(pages[0].before_cursor,`before${pages[0].lines[0].line_no}`)
  const start=pages[0].lines[0].line_no
  pages=extendSource(pages,page(start-15),'before')
  assert.equal(pages.length,40);assert.equal(pages[0].lines[0].line_no,start-15)
  const huge=page(pages.at(-1).lines.at(-1).line_no+1);huge.lines[0].text='x'.repeat(2100000)
  assert.equal(extendSource(pages,huge,'after').length,1)
})

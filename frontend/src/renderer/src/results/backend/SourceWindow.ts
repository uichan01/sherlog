import type { ApiSourceExcerpt } from '../../../../shared/api-types.ts'

export type Direction = 'before' | 'after'
/** Keep bounded pages; a discarded end remains reloadable through its signed cursor. */
export function extendSource(pages:ApiSourceExcerpt[], page:ApiSourceExcerpt, direction:Direction):ApiSourceExcerpt[] {
  const edge=direction==='before'?pages[0]:pages.at(-1)!
  if(page.job_id!==edge.job_id||page.event_id!==edge.event_id||page.source_root!==edge.source_root||page.source_file!==edge.source_file
    ||!page.lines.length||page.lines.length>15||page.lines.some((line,i)=>i>0&&line.line_no!==page.lines[i-1].line_no+1)
    ||(direction==='before'?page.lines.at(-1)!.line_no!==edge.lines[0].line_no-1:page.lines[0].line_no!==edge.lines.at(-1)!.line_no+1))
    throw Error('원문 행이 이어지지 않아요. 처음부터 다시 조회해 주세요.')
  const next=direction==='before'?[page,...pages]:[...pages,page]
  // Both row and text budgets: context lines can be much longer than a typical log line.
  const bytes=()=>next.reduce((sum,item)=>sum+item.lines.reduce((n,line)=>n+line.text.length*2,0),0)
  while(next.length>1&&(next.length>40||bytes()>4*1024*1024))direction==='before'?next.pop():next.shift()
  return next
}

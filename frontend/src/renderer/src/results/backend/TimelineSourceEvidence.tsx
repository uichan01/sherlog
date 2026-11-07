import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ApiEventDetail, ApiSourceExcerpt } from '../../../../shared/api-types.ts'
import type { BackendApi } from '../../../../shared/backend.ts'
import { Button } from '../../components/ui/button'
import { extendSource, type Direction } from './SourceWindow'

type Load<T>={data:T|null;loading:boolean;error:string}
type Props={api:BackendApi;eventId:string;event:Load<ApiEventDetail>;source:Load<ApiSourceExcerpt>;onEvent:(id:string)=>void;retry:()=>void}
const fileName=(file:string)=>file.split(/[\\/]/).at(-1)||file
const linkLabel=(id:string)=>{const index=id.lastIndexOf(':');return index<0?fileName(id):`${fileName(id.slice(0,index))} (${id.slice(index+1)}행)`}

export function TimelineSourceEvidence(props:Props){
  return <section role="region" aria-label="실제 이벤트·원문 근거" className="timeline-source-evidence">
    {(props.event.loading||props.source.loading)&&<p role="status">원문을 불러오는 중…</p>}
    {(props.event.error||props.source.error)&&<div role="alert"><p>{props.event.error||props.source.error}</p><Button variant="outline" onClick={props.retry}>원문 다시 조회</Button></div>}
    {props.event.data&&<>
      <div className="source-identity"><strong title={props.event.data.record.event.source_file}>{fileName(props.event.data.record.event.source_file)}</strong><span>{props.event.data.record.event.line_no}행</span><time>{props.event.data.record.event.ts??'시각 정보 없음'}</time></div>
      {props.event.data.record.event.parse_status!=='ok'&&<p role="status">일부 항목을 읽지 못한 기록입니다. {props.event.data.record.event.unparsed_reason}</p>}
      {props.event.data.links.length>0&&<section className="source-related" aria-label={`연결된 기록 ${props.event.data.links.length}개`}>
        <div className="source-related-heading"><strong>연결된 기록</strong><span>{props.event.data.links.length}개</span></div>
        <div className="source-related-list">{props.event.data.links.map((link,i)=>{
          const other=link.from_event_id===props.eventId?link.to_event_id:link.from_event_id
          return <div key={i}><span>{link.link_type==='duplicate'?'같은 기록':link.link_type==='call'?'호출 관계':'관련 기록'}{link.certainty==='inferred'?' (추정)':''}</span><Button variant="link" title={other} onClick={()=>props.onEvent(other)}>{linkLabel(other)}</Button></div>
        })}</div>
      </section>}
    </>}
    {props.source.data&&!props.source.loading&&!props.source.error&&<SourceLines key={props.eventId} api={props.api} initial={props.source.data} retry={props.retry}/>}
  </section>
}

function SourceLines({api,initial,retry}:{api:BackendApi;initial:ApiSourceExcerpt;retry:()=>void}){
  const [pages,setPages]=useState([initial]),[busy,setBusy]=useState<Direction|null>(null),[error,setError]=useState(''),[blocked,setBlocked]=useState(false)
  const scroll=useRef<HTMLDivElement>(null),epoch=useRef(0),inflight=useRef(false)
  const anchor=useRef<{line:number;y:number}|null>(null)
  const lines=pages.flatMap(page=>page.lines),first=pages[0],last=pages.at(-1)!
  const beforeStatus=busy==='before'?'앞 15줄을 불러오는 중…':first.before_cursor===null?'파일의 처음입니다.':first.before_cursor===undefined?'이 서버는 추가 행 조회를 지원하지 않아요.':''
  const afterStatus=busy==='after'?'뒤 15줄을 불러오는 중…':last.after_cursor===null?'분석 당시 파일의 마지막입니다.':''
  useEffect(()=>()=>{epoch.current++},[])
  useEffect(()=>{
    const frame=requestAnimationFrame(()=>{
      const node=scroll.current,target=node?.querySelector<HTMLElement>('.is-target')
      if(node&&target)node.scrollTop+=target.getBoundingClientRect().top-node.getBoundingClientRect().top-(node.clientHeight-target.offsetHeight)/2
    })
    return ()=>cancelAnimationFrame(frame)
  },[])
  useLayoutEffect(()=>{
    const current=anchor.current,node=scroll.current
    if(current&&node){const row=node.querySelector<HTMLElement>(`[data-line-no="${current.line}"]`);if(row)node.scrollTop+=row.getBoundingClientRect().top-node.getBoundingClientRect().top-current.y;anchor.current=null}
  },[pages])
  async function load(direction:Direction){
    const cursor=direction==='before'?first.before_cursor:last.after_cursor
    if(!cursor||inflight.current||blocked)return
    inflight.current=true;setBusy(direction);setError('');const serial=epoch.current
    try{
      const response=await api.getSource({path:{job_id:initial.job_id},query:{event_id:initial.event_id,cursor}})
      if(serial!==epoch.current)return
      if(!response.ok){
        const code=response.error.code
        if(['SOURCE_CHANGED','SOURCE_MISSING','SOURCE_ACCESS_DENIED'].includes(code))setBlocked(true)
        throw Error(code==='CURSOR_STALE'?'조회 시간이 지났어요. 선택한 행부터 다시 조회해 주세요.':code==='SOURCE_CHANGED'?'원문 파일이 저장 당시와 달라졌어요.':code==='SOURCE_MISSING'?'원문 파일을 찾을 수 없어요.':code==='SOURCE_ACCESS_DENIED'?'원문 파일 접근 권한이 없어요.':`추가 행을 불러오지 못했어요 (${code}).`)
      }
      const next=extendSource(pages,response.data,direction),node=scroll.current
      if(node){const top=node.getBoundingClientRect().top;const row=Array.from(node.querySelectorAll<HTMLElement>('[data-line-no]')).find(row=>row.getBoundingClientRect().bottom>top);if(row)anchor.current={line:Number(row.dataset.lineNo),y:row.getBoundingClientRect().top-top}}
      setPages(next)
    }catch(cause){if(serial===epoch.current)setError(cause instanceof Error?cause.message:'추가 행을 불러오지 못했어요.')}
    finally{if(serial===epoch.current){inflight.current=false;setBusy(null)}}
  }
  function more(){const node=scroll.current;if(!node||error||blocked)return;if(node.scrollTop<18)void load('before');else if(node.scrollHeight-node.clientHeight-node.scrollTop<18)void load('after')}
  return <>
    <div className="source-window-toolbar"><span>{lines[0]?.line_no}–{lines.at(-1)?.line_no}행{pages.some(page=>page.state==='appended')?' · 추가 기록 있음 (분석 당시 범위)':''}</span><Button variant="outline" size="sm" onClick={retry}>선택한 행으로</Button></div>
    {error&&<div className="source-page-error" role="alert"><p>{error}</p><Button variant="outline" size="sm" onClick={retry}>처음부터 다시 조회</Button>{!blocked&&<Button variant="outline" size="sm" onClick={()=>{setError('');void load(scroll.current&&scroll.current.scrollTop<18?'before':'after')}}>추가 행 다시 조회</Button>}</div>}
    {!blocked&&<>{beforeStatus&&<p className="source-boundary" role="status">{beforeStatus}</p>}
      <div ref={scroll} className="actual-source source-window" role="region" aria-label="실제 원문 행" tabIndex={0} onScroll={more}>
        {lines.map(line=><div key={line.line_no} data-line-no={line.line_no} className={line.is_target?'is-target':''}><span>{line.line_no}</span><code>{line.text}</code></div>)}
      </div>{afterStatus&&<p className="source-boundary" role="status">{afterStatus}</p>}</>}
  </>
}

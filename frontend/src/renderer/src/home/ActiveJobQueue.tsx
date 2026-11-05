import { useRef, useState, useSyncExternalStore } from 'react'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { formatDate } from '../log-selection/calendar.ts'
import { progressView } from '../analysis-progress/backend/progress.ts'
import type { BackendHistoryModel } from './backendHistory.ts'
import './backend-history.css'

export function ActiveJobQueue({model,onOpen}:{model:BackendHistoryModel;onOpen:(job:ApiJobListItem,result:boolean)=>Promise<void>}){
  const state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [cancelId,setCancelId]=useState(''),[opening,setOpening]=useState(''),[openError,setOpenError]=useState('')
  const cancelTrigger=useRef<HTMLButtonElement|null>(null),heading=useRef<HTMLHeadingElement|null>(null)
  const queued=state.activeRows.filter(job=>job.status==='queued')
  const running=state.activeRows.filter(job=>job.status!=='queued')
  const target=state.activeRows.find(job=>job.job_id===cancelId)
  async function open(job:ApiJobListItem){
    if(opening)return
    setOpening(job.job_id);setOpenError('')
    try{await onOpen(job,false)}catch(error){setOpenError(error instanceof Error?error.message:'작업 상태를 열지 못했어요.')}finally{setOpening('')}
  }
  return <Card className="home-job-queue" role="region" aria-label="진행·대기 중인 분석">
    <div className="home-queue-heading"><div><h2 ref={heading} tabIndex={-1} className="title-3">진행·대기 중</h2><p className="caption">진행 {running.length}개 / 대기 {queued.length}개 · 한 번에 하나씩 실행해요.</p></div><Button variant="outline" size="sm" disabled={state.loading||Boolean(state.cancelling)} onClick={()=>void model.refresh()}>작업 상태 새로고침</Button></div>
    {(state.queueError||openError)&&<p role="alert" className="home-queue-error">{openError||state.queueError}</p>}
    {!state.activeRows.length&&!state.loading&&!state.queueError&&<p className="caption" role="status">진행하거나 기다리는 분석이 없어요.</p>}
    {state.loading&&!state.activeRows.length&&<p role="status" className="caption">작업 상태를 확인하고 있어요…</p>}
    <ul className="home-queue-list">{[...running,...queued].map(job=>{
      const waiting=job.status==='queued',position=queued.findIndex(item=>item.job_id===job.job_id)+1
      const label=waiting?job.stage==='awaiting_executor'?'실행기 연결 대기':`대기 ${position}번째`:progressView(job).label
      const pending=state.cancelRequested.includes(job.job_id)
      return <li key={job.job_id} data-queue-job-id={job.job_id} className={waiting?'is-waiting':'is-running'}>
        <div className="home-queue-identity"><strong>{job.equipment_id} / {job.pm}</strong><span className="caption">{formatDate(job.target_date)} / {job.mode==='full'?'전체 분석':'공정 색인'}</span></div>
        <div className="home-queue-progress"><div><Badge variant="outline">{label}</Badge>{!waiting&&<strong>{job.progress}%</strong>}</div>{!waiting&&<div className="sl-progress" role="progressbar" aria-label={`${job.equipment_id} ${job.pm} ${formatDate(job.target_date)} 분석 진행률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}><i style={{width:`${job.progress}%`}}/></div>}{pending&&<span className="caption" role="status">취소 요청됨 · 서버 확정 대기</span>}</div>
        <div className="home-queue-actions"><Button variant="outline" size="sm" disabled={Boolean(opening)} aria-label={`${job.job_id} 상태 보기`} onClick={()=>void open(job)}>{opening===job.job_id?'여는 중…':'상태 보기'}</Button><Button variant="outline" size="sm" disabled={Boolean(state.cancelling)||pending} aria-label={`${job.job_id} 취소`} onClick={event=>{cancelTrigger.current=event.currentTarget;setCancelId(job.job_id)}}>취소</Button></div>
      </li>
    })}</ul>
    <Dialog open={Boolean(cancelId)} onOpenChange={value=>{if(!value&&!state.cancelling)setCancelId('')}}><DialogContent onCloseAutoFocus={event=>{event.preventDefault();const button=cancelTrigger.current;if(button?.isConnected&&!button.disabled)button.focus();else heading.current?.focus()}} showCloseButton={!state.cancelling} onEscapeKeyDown={event=>{if(state.cancelling)event.preventDefault()}} onPointerDownOutside={event=>{if(state.cancelling)event.preventDefault()}}><DialogHeader><DialogTitle>분석을 취소할까요?</DialogTitle><DialogDescription>{target?`${target.equipment_id} / ${target.pm} / ${formatDate(target.target_date)} — 대기 작업은 실행하지 않고 취소하며, 진행 작업은 서버가 안전한 지점에서 종료해요.`:'작업 상태가 바뀌었어요. 목록에서 다시 확인해 주세요.'}</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={Boolean(state.cancelling)} onClick={()=>setCancelId('')}>계속 유지</Button><Button disabled={!target||Boolean(state.cancelling)} onClick={()=>void model.cancel(cancelId).then(done=>{if(done)setCancelId('')})}>{state.cancelling?'취소 요청 중…':'분석 취소'}</Button></DialogFooter></DialogContent></Dialog>
  </Card>
}

import { useRef, useState, useSyncExternalStore } from 'react'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { ActivityIcon, LoaderCircleIcon, XIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Badge } from '../components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '../components/ui/tooltip'
import { Card } from '../components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { formatDate } from '../log-selection/calendar.ts'
import type { BackendHistoryModel } from './backendHistory.ts'
import './backend-history.css'

export function ActiveJobQueue({model,onOpen}:{model:BackendHistoryModel;onOpen:(job:ApiJobListItem,result:boolean)=>Promise<void>}){
  const state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [cancelId,setCancelId]=useState(''),[cancelError,setCancelError]=useState(''),[opening,setOpening]=useState(''),[openError,setOpenError]=useState('')
  const cancelTrigger=useRef<HTMLButtonElement|null>(null),heading=useRef<HTMLHeadingElement|null>(null)
  const queued=state.activeRows.filter(job=>job.status==='queued')
  const running=state.activeRows.filter(job=>job.status!=='queued')
  const target=state.activeRows.find(job=>job.job_id===cancelId)
  if(!state.activeRows.length)return null
  async function open(job:ApiJobListItem){
    if(opening)return
    setOpening(job.job_id);setOpenError('')
    try{await onOpen(job,false)}catch(error){setOpenError(error instanceof Error?error.message:'작업 상태 열기 실패')}finally{setOpening('')}
  }
  async function cancel(){
    setCancelError('')
    if(await model.cancel(cancelId))setCancelId('')
    else setCancelError(model.snapshot().queueError||'작업 상태 변경됨')
  }
  return <Card className="home-job-queue" role="region" aria-label="진행·대기 중인 분석">
    <div className="home-queue-heading"><div><h2 ref={heading} tabIndex={-1} className="title-3">진행·대기 중</h2><p className="caption">진행 {running.length}개 / 대기 {queued.length}개</p></div></div>
    {(state.queueError||openError)&&<p role="alert" className="home-queue-error">{openError||state.queueError}</p>}
    <ul className="home-queue-list">{[...running,...queued].map(job=>{
      const waiting=job.status==='queued'
      const pending=state.cancelRequested.includes(job.job_id)
      return <li key={job.job_id} data-queue-job-id={job.job_id} className={waiting?'is-waiting':'is-running'}>
        <div className="home-queue-identity"><Badge variant="outline" className={`job-state ${waiting?'is-wait':'is-run'}`}>{waiting?'대기':'진행'}</Badge><strong>{job.equipment_id} / {job.pm}</strong><span>{formatDate(job.target_date)}{job.mode==='full'?'':' · 공정 색인'}</span></div>
        <div className="home-queue-progress">{!waiting&&<div className="sl-progress is-live" role="progressbar" aria-label={`${job.equipment_id} ${job.pm} ${formatDate(job.target_date)} 분석 진행률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}><i style={{width:`${job.progress}%`}}/></div>}{pending&&<span className="caption" role="status">취소 요청됨</span>}</div>
        <span className="home-queue-pct">{waiting?'':`${job.progress}%`}</span>
        <div className="home-queue-actions"><Tooltip><TooltipTrigger asChild><Button variant="outline" size="icon-sm" disabled={Boolean(opening)} aria-label={`${job.job_id} 상태 보기`} onClick={()=>void open(job)}>{opening===job.job_id?<LoaderCircleIcon className="job-spin" aria-hidden="true"/>:<ActivityIcon aria-hidden="true"/>}</Button></TooltipTrigger><TooltipContent>상태 보기</TooltipContent></Tooltip><Tooltip><TooltipTrigger asChild><Button variant="outline" size="icon-sm" disabled={Boolean(state.cancelling)||pending} aria-label={`${job.job_id} 취소`} onClick={event=>{cancelTrigger.current=event.currentTarget;setCancelError('');setCancelId(job.job_id)}}><XIcon aria-hidden="true"/></Button></TooltipTrigger><TooltipContent>취소</TooltipContent></Tooltip></div>
      </li>
    })}</ul>
    <Dialog open={Boolean(cancelId)} onOpenChange={value=>{if(!value&&!state.cancelling)setCancelId('')}}><DialogContent onCloseAutoFocus={event=>{event.preventDefault();const button=cancelTrigger.current;if(button?.isConnected&&!button.disabled)button.focus();else heading.current?.focus()}} showCloseButton={!state.cancelling} onEscapeKeyDown={event=>{if(state.cancelling)event.preventDefault()}} onPointerDownOutside={event=>{if(state.cancelling)event.preventDefault()}}><DialogHeader><DialogTitle>분석 취소</DialogTitle><DialogDescription>{target?`${target.equipment_id} / ${target.pm} / ${formatDate(target.target_date)}`:'작업 상태 변경됨'}</DialogDescription></DialogHeader>{cancelError&&<p role="alert" className="home-queue-error">{cancelError}</p>}<DialogFooter><Button variant="outline" disabled={Boolean(state.cancelling)} onClick={()=>setCancelId('')}>계속 유지</Button><Button disabled={!target||Boolean(state.cancelling)} onClick={()=>void cancel()}>{state.cancelling?'취소 요청 중…':'분석 취소'}</Button></DialogFooter></DialogContent></Dialog>
  </Card>
}

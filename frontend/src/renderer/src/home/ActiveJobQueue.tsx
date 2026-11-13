import { useRef, useState, useSyncExternalStore } from 'react'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { ActivityIcon, ArrowRightIcon, LoaderCircleIcon, XIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Badge } from '../components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '../components/ui/tooltip'
import { Card } from '../components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { formatDate } from '../log-selection/calendar.ts'
import { runPlace, shownRuns, useProposalRuns, useWatch, type OpenRun } from '../components/JobActivity'
import { runId, type JobWatchModel } from '../components/jobWatch.ts'
import { cancelProposal } from '../parsing-profile/backend/proposalModel.ts'
import type { BackendHistoryModel } from './backendHistory.ts'
import { ErrorNotice } from '../components/ErrorNotice'
import './backend-history.css'

// -528: the queue holds two kinds of background work under their own subheadings (an empty one is hidden):
// 로그 분석 (analysis jobs) and 프로파일 생성 (running AI profile generations)
// -536: finished work stays as 완료 / 실패 rows (after the running and waiting ones) until opened (→) or dismissed (✕);
// the job watch holds them, so the job panel on other screens drops them too
export function ActiveJobQueue({model,watch,onOpen,onOpenRun}:{model:BackendHistoryModel;watch:JobWatchModel|null;onOpen:(job:ApiJobListItem,result:boolean)=>Promise<void>;onOpenRun:OpenRun}){
  const state=useSyncExternalStore(model.subscribe,model.snapshot)
  const {finished,clearedRuns}=useWatch(watch)
  const shown=shownRuns(useProposalRuns(),clearedRuns),runs=[...shown.filter(run=>run.state.working),...shown.filter(run=>!run.state.working)]
  // the watch can learn of the end before the history's next read: show the finished row, not a stale running one
  const ended=new Set(finished.map(item=>item.job.job_id)),activeRows=state.activeRows.filter(job=>!ended.has(job.job_id))
  const [cancelId,setCancelId]=useState(''),[cancelError,setCancelError]=useState(''),[opening,setOpening]=useState(''),[openError,setOpenError]=useState('')
  const [stopKey,setStopKey]=useState(''),[stopping,setStopping]=useState(false)
  const cancelTrigger=useRef<HTMLButtonElement|null>(null),heading=useRef<HTMLHeadingElement|null>(null)
  const queued=activeRows.filter(job=>job.status==='queued')
  const running=activeRows.filter(job=>job.status!=='queued')
  const target=state.activeRows.find(job=>job.job_id===cancelId)
  const stopTarget=runs.find(run=>run.key===stopKey&&run.state.working)
  if(!activeRows.length&&!finished.length&&!runs.length)return null
  async function open(id:string,action:()=>Promise<void>|void){
    if(opening)return
    setOpening(id);setOpenError('')
    try{await action()}catch(error){setOpenError(error instanceof Error?error.message:'작업 상태 열기 실패')}finally{setOpening('')}
  }
  async function cancel(){
    setCancelError('')
    if(await model.cancel(cancelId))setCancelId('')
    else setCancelError(model.snapshot().queueError||'작업 상태 변경됨')
  }
  async function stop(){setStopping(true);try{await cancelProposal(stopKey)}finally{setStopping(false);setStopKey('')}}
  const restoreFocus=(event:Event)=>{event.preventDefault();const button=cancelTrigger.current;if(button?.isConnected&&!button.disabled)button.focus();else heading.current?.focus()}
  // done: a finished row opens with → (its result, failure status or ② review); running and waiting rows keep the status icon
  const statusButton=(id:string,label:string,action:()=>Promise<void>|void,tip='상태 보기',done=false)=><Tooltip><TooltipTrigger asChild><Button variant="outline" size="icon-sm" disabled={Boolean(opening)} aria-label={label} onClick={()=>void open(id,action)}>{opening===id?<LoaderCircleIcon className="job-spin" aria-hidden="true"/>:done?<ArrowRightIcon aria-hidden="true"/>:<ActivityIcon aria-hidden="true"/>}</Button></TooltipTrigger><TooltipContent>{tip}</TooltipContent></Tooltip>
  const cancelButton=(label:string,disabled:boolean,choose:()=>void)=><Tooltip><TooltipTrigger asChild><Button variant="outline" size="icon-sm" disabled={disabled} aria-label={label} onClick={event=>{cancelTrigger.current=event.currentTarget;choose()}}><XIcon aria-hidden="true"/></Button></TooltipTrigger><TooltipContent>취소</TooltipContent></Tooltip>
  // no confirmation: only the row goes, the analysis or profile stays
  const dismissButton=(label:string,dismiss:()=>void)=><Tooltip><TooltipTrigger asChild><Button variant="outline" size="icon-sm" aria-label={label} onClick={()=>{dismiss();heading.current?.focus()}}><XIcon aria-hidden="true"/></Button></TooltipTrigger><TooltipContent>목록에서 지우기</TooltipContent></Tooltip>
  const endedBadge=(failed:boolean)=><Badge variant="outline" className={`job-state ${failed?'is-fail':'is-done'}`}>{failed?'실패':'완료'}</Badge>
  return <Card className="home-job-queue" role="region" aria-label="진행·대기 중인 분석">
    {(state.queueError||openError)&&<ErrorNotice className="home-queue-error" text={openError||state.queueError}/>}
    {(activeRows.length>0||finished.length>0)&&<section className="home-queue-group" aria-label="로그 분석">
      <h2 ref={heading} tabIndex={-1} className="home-queue-group-title">로그 분석</h2>
      <ul className="home-queue-list">{[...running,...queued].map(job=>{
        const waiting=job.status==='queued'
        const pending=state.cancelRequested.includes(job.job_id)
        return <li key={job.job_id} data-queue-job-id={job.job_id} className={waiting?'is-waiting':'is-running'}>
          <div className="home-queue-identity"><Badge variant="outline" className={`job-state ${waiting?'is-wait':'is-run'}`}>{waiting?'대기':'진행'}</Badge><strong>{job.equipment_id} / {job.pm}</strong><span>{formatDate(job.target_date)}{job.mode==='full'?'':' · 공정 색인'}</span></div>
          <div className="home-queue-progress">{!waiting&&<div className="sl-progress is-live" role="progressbar" aria-label={`${job.equipment_id} ${job.pm} ${formatDate(job.target_date)} 분석 진행률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}><i style={{width:`${job.progress}%`}}/></div>}{pending&&<span className="caption" role="status">취소 요청됨</span>}</div>
          <span className="home-queue-pct">{waiting?'':`${job.progress}%`}</span>
          <div className="home-queue-actions">{statusButton(job.job_id,`${job.job_id} 상태 보기`,()=>onOpen(job,false))}{cancelButton(`${job.job_id} 취소`,Boolean(state.cancelling)||pending,()=>{setCancelError('');setCancelId(job.job_id)})}</div>
        </li>
      })}{finished.map(({job,status})=>{
        const done=status==='completed'
        return <li key={job.job_id} data-queue-job-id={job.job_id} className={`is-${status}`}>
          <div className="home-queue-identity">{endedBadge(!done)}<strong>{job.equipment_id} / {job.pm}</strong><span>{formatDate(job.target_date)}{job.mode==='full'?'':' · 공정 색인'}</span></div>
          <div className="home-queue-progress"/><span className="home-queue-pct"/>
          <div className="home-queue-actions">{statusButton(job.job_id,`${job.job_id} ${done?'결과':'상태'} 보기`,()=>onOpen(job,done),done?'결과 보기':'상태 보기',true)}{dismissButton(`${job.job_id} 목록에서 지우기`,()=>watch?.dismissJob(job.job_id))}</div>
        </li>
      })}</ul>
    </section>}
    {runs.length>0&&<section className="home-queue-group" aria-label="프로파일 생성">
      <h2 ref={activeRows.length||finished.length?undefined:heading} tabIndex={-1} className="home-queue-group-title">프로파일 생성</h2>
      <ul className="home-queue-list">{runs.map(run=>{
        const {state:s}=run,failed=Boolean(s.failed)
        return s.working?<li key={run.key} className="is-running">
          <div className="home-queue-identity"><Badge variant="outline" className="job-state is-run">진행</Badge><strong>{s.name}</strong><span>{runPlace(run)}</span></div>
          <div className="home-queue-progress"><div className="sl-progress is-live" role="progressbar" aria-label={`${s.name} 생성 진행률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={s.progressPercent}><i style={{width:`${s.progressPercent}%`}}/></div></div>
          <span className="home-queue-pct">{s.progressPercent}%</span>
          <div className="home-queue-actions">{statusButton(run.key,`${s.name} 상태 보기`,()=>onOpenRun(run.key))}{run.model.canCancel()&&cancelButton(`${s.name} 생성 취소`,stopping,()=>setStopKey(run.key))}</div>
        </li>:<li key={run.key} className={failed?'is-failed':'is-completed'}>
          <div className="home-queue-identity">{endedBadge(failed)}<strong>{s.name}</strong><span>{runPlace(run)}</span></div>
          <div className="home-queue-progress"/><span className="home-queue-pct"/>
          <div className="home-queue-actions">{statusButton(run.key,`${s.name} ${failed?'확인':'검토'}`,()=>onOpenRun(run.key),failed?'확인':'검토',true)}{dismissButton(`${s.name} 목록에서 지우기`,()=>watch?.dismissRun(runId(run.key,s)))}</div>
        </li>
      })}</ul>
    </section>}
    <Dialog open={Boolean(cancelId)} onOpenChange={value=>{if(!value&&!state.cancelling)setCancelId('')}}><DialogContent onCloseAutoFocus={restoreFocus} showCloseButton={!state.cancelling} onEscapeKeyDown={event=>{if(state.cancelling)event.preventDefault()}} onPointerDownOutside={event=>{if(state.cancelling)event.preventDefault()}}><DialogHeader><DialogTitle>분석 취소</DialogTitle><DialogDescription>{target?`${target.equipment_id} / ${target.pm} / ${formatDate(target.target_date)}`:'작업 상태 변경됨'}</DialogDescription></DialogHeader>{cancelError&&<ErrorNotice className="home-queue-error" text={cancelError}/>}<DialogFooter><Button variant="outline" disabled={Boolean(state.cancelling)} onClick={()=>setCancelId('')}>계속 유지</Button><Button disabled={!target||Boolean(state.cancelling)} onClick={()=>void cancel()}>{state.cancelling?'취소 요청 중…':'분석 취소'}</Button></DialogFooter></DialogContent></Dialog>
    <Dialog open={Boolean(stopKey)} onOpenChange={value=>{if(!value&&!stopping)setStopKey('')}}><DialogContent onCloseAutoFocus={restoreFocus} showCloseButton={!stopping} onEscapeKeyDown={event=>{if(stopping)event.preventDefault()}} onPointerDownOutside={event=>{if(stopping)event.preventDefault()}}><DialogHeader><DialogTitle>생성을 멈출까요?</DialogTitle><DialogDescription>{stopTarget?`${stopTarget.state.name} · 지금까지 만든 내용은 저장되지 않아요`:'이미 끝난 생성이에요'}</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={stopping} onClick={()=>setStopKey('')}>계속 생성</Button><Button disabled={!stopTarget?.model.canCancel()||stopping} onClick={()=>void stop()}>{stopping?'멈추는 중…':'멈추기'}</Button></DialogFooter></DialogContent></Dialog>
  </Card>
}

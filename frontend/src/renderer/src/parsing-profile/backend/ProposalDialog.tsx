import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../../components/ui/dialog'
import { proposalFor, forgetProposal, MAX_PROPOSAL_FILES } from './proposalModel.ts'
import { ProposalSamplePicker } from './ProposalSamplePicker.tsx'
import { ErrorNotice } from '../../components/ErrorNotice'
import './proposal.css'
import {AiErrorDetails} from '../../ai-errors/AiErrorDetails'
import { PROPOSAL_FILE_BYTES, PROPOSAL_ALARM_FILE_BYTES, PROPOSAL_TOTAL_BYTES } from './proposalAutoSelect.ts'

const mib=(bytes:number)=>`${(bytes/1024/1024).toLocaleString('ko-KR',{maximumFractionDigits:1})} MiB`
// 시간 대신 서버가 완료한 처리 단계만 퍼센트에 반영한다.
export function Elapsed({since}:{since:number}){const [now,setNow]=useState(Date.now());useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),1000);return()=>clearInterval(timer)},[]);const s=Math.max(0,Math.floor((now-since)/1000));return <>{Math.floor(s/60)}:{String(s%60).padStart(2,'0')}</>}

// -528: onBackground closes this dialog and the new-analysis window (stored as a draft) so the run goes on behind other work
export function ProposalDialog({api,logs,onClose,onCreated,onBackground,name='',version=1,instructions=''}:{api:BackendApi;logs:LogSelection;onClose:()=>void;onCreated:(id:string)=>Promise<void>;onBackground?:()=>void;name?:string;version?:number;instructions?:string}) {
  const [model]=useState(()=>proposalFor(api,logs,name,version,instructions)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [opening,setOpening]=useState(false),[openError,setOpenError]=useState(''),created=state.created
  const busy=state.working||state.selecting||opening
  const loading=state.configuring||Object.values(state.catalogs).some(catalog=>catalog.loading)
  const mounted=useRef(true)
  useEffect(()=>{mounted.current=true;model.initialize();const detach=model.attach();return()=>{mounted.current=false;detach()}},[model])
  async function open(id:string){setOpening(true);setOpenError('');try{await onCreated(id);forgetProposal(logs)}catch(error){setOpenError(error instanceof Error?error.message:'저장된 후보 열기 실패')}finally{setOpening(false)}}
  const locked=state.selecting||opening
  return <Dialog open onOpenChange={value=>{if(!value&&!locked)onClose()}}><DialogContent className="backend-profile-dialog proposal-dialog" aria-describedby={undefined} showCloseButton={!locked} onEscapeKeyDown={event=>{if(locked)event.preventDefault()}} onPointerDownOutside={event=>{if(locked)event.preventDefault()}}>
    <DialogHeader><DialogTitle>AI 프로파일 생성</DialogTitle></DialogHeader>
    <div className="proposal-body"><div className="proposal-identity"><label>프로파일 이름<input aria-label="AI 프로파일 이름" maxLength={200} value={state.name} disabled={busy||Boolean(created)} onChange={event=>model.edit({name:event.target.value})}/></label><label>버전<input aria-label="AI 프로파일 버전" type="number" min={1} step={1} value={Number.isFinite(state.version)?state.version:''} disabled={busy||Boolean(created)} onChange={event=>model.edit({version:event.target.valueAsNumber})}/></label></div>
    <div className="backend-profile-toolbar"><h3 className="title-3">분석할 표본</h3><span className="caption">{logs.date} · {state.selected.length}/{MAX_PROPOSAL_FILES}개 · {mib(model.selectedBytes())} / {mib(PROPOSAL_TOTAL_BYTES)}</span></div>
    <p className="caption">파일당 한도: Sequence·Submodule {mib(PROPOSAL_FILE_BYTES)} · Alarm {mib(PROPOSAL_ALARM_FILE_BYTES)}</p>
    {state.selectionNote&&<p role="status" className="proposal-transfer-summary">{state.selectionNote}</p>}
    {state.configuring&&<p role="status">등록된 모듈·알람 경로를 확인 중…</p>}
    {state.diagnostic?<AiErrorDetails info={state.diagnostic}/>:state.error&&<ErrorNotice className="proposal-catalog-error" text={state.error}/>}
    {openError&&<ErrorNotice className="proposal-catalog-error" text={openError}/>}
    <ProposalSamplePicker model={model} state={state} disabled={busy||Boolean(created)}/>
    {state.working&&state.startedAt&&<p role="status" className="proposal-progress">AI 후보 생성 중 · {state.progressPercent}% · {state.progressStage} · <Elapsed since={state.startedAt}/> 경과</p>}
    {created&&<p role="status">후보 초안 저장됨</p>}
    <p id="proposal-reason" role="status" className="caption">{state.working||created?'':model.reason()}</p></div>
    <DialogFooter>{state.working&&onBackground?<Button variant="outline" disabled={locked} onClick={()=>{onClose();onBackground()}}>다른 작업 하기</Button>:<Button variant="outline" disabled={locked} onClick={onClose}>{state.working?'닫기 · 계속 생성':'나중에'}</Button>}{created?<Button disabled={busy} onClick={()=>void open(created)}>{state.working?`시험 파싱 중 · ${state.progressPercent}%`:'저장된 후보 검토'}</Button>:<Button disabled={busy||Boolean(model.reason())} aria-describedby="proposal-reason" onClick={async()=>{const id=await model.propose();if(id&&mounted.current)await open(id)}}>{state.working?`${state.progressStage} · ${state.progressPercent}%`:'AI 후보 생성'}</Button>}</DialogFooter>
  </DialogContent></Dialog>
}

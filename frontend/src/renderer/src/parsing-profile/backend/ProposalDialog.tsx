import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../../components/ui/dialog'
import { proposalFor, forgetProposal, MAX_PROPOSAL_FILES } from './proposalModel.ts'
import { ProposalSamplePicker } from './ProposalSamplePicker.tsx'
import './proposal.css'

const mib=(bytes:number)=>`${(bytes/1024/1024).toLocaleString('ko-KR',{maximumFractionDigits:1})} MiB`
// AI 요청은 진행률을 주지 않아 경과 시간만 보인다
export function Elapsed({since}:{since:number}){const [now,setNow]=useState(Date.now());useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),1000);return()=>clearInterval(timer)},[]);const s=Math.max(0,Math.floor((now-since)/1000));return <>{Math.floor(s/60)}:{String(s%60).padStart(2,'0')}</>}

export function ProposalDialog({api,logs,onClose,onCreated,name='',version=1,instructions=''}:{api:BackendApi;logs:LogSelection;onClose:()=>void;onCreated:(id:string)=>Promise<void>;name?:string;version?:number;instructions?:string}) {
  const [model]=useState(()=>proposalFor(api,logs,name,version,instructions)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [opening,setOpening]=useState(false),[openError,setOpenError]=useState(''),created=state.created
  const busy=state.working||state.selecting||opening
  const loading=state.configuring||Object.values(state.catalogs).some(catalog=>catalog.loading)
  const mounted=useRef(true)
  useEffect(()=>{mounted.current=true;model.initialize();return()=>{mounted.current=false}},[model])
  async function open(id:string){setOpening(true);setOpenError('');try{await onCreated(id);forgetProposal(logs)}catch(error){setOpenError(error instanceof Error?error.message:'저장된 후보를 열지 못했어요.')}finally{setOpening(false)}}
  const locked=state.selecting||opening
  return <Dialog open onOpenChange={value=>{if(!value&&!locked)onClose()}}><DialogContent className="backend-profile-dialog proposal-dialog" showCloseButton={!locked} onEscapeKeyDown={event=>{if(locked)event.preventDefault()}} onPointerDownOutside={event=>{if(locked)event.preventDefault()}}>
    <DialogHeader><DialogTitle>AI 프로파일 생성</DialogTitle><DialogDescription>표본 파일의 로그 종류를 지정해 파싱 규칙 후보를 생성합니다.</DialogDescription></DialogHeader>
    <div className="proposal-body"><div className="proposal-identity"><label>프로파일 이름<input aria-label="AI 프로파일 이름" maxLength={200} value={state.name} disabled={busy||Boolean(created)} onChange={event=>model.edit({name:event.target.value})}/></label><label>버전<input aria-label="AI 프로파일 버전" type="number" min={1} step={1} value={Number.isFinite(state.version)?state.version:''} disabled={busy||Boolean(created)} onChange={event=>model.edit({version:event.target.valueAsNumber})}/></label></div>
    <div className="backend-profile-toolbar"><h3 className="title-3">분석할 표본</h3><span className="caption">{logs.date} · {state.selected.length}/{MAX_PROPOSAL_FILES}개 · {mib(model.selectedBytes())} / 16 MiB</span><Button variant="outline" disabled={busy||loading||Boolean(created)} onClick={()=>void model.loadAll()}>표본 파일 새로 조회</Button></div>
    <div className="backend-profile-toolbar"><Button variant="outline" disabled={busy||loading||state.alarmConfigured===null||Boolean(created)} onClick={()=>void model.autoSelect()}>{state.selecting?'표본 선택 중…':'표본 자동 선택'}</Button></div>
    {state.selectionNote&&<p role="status" className="proposal-transfer-summary">{state.selectionNote}</p>}
    {state.configuring&&<p role="status">등록된 모듈·알람 경로를 확인하고 있어요…</p>}
    {(state.error||openError)&&<p role="alert" className="proposal-catalog-error">{state.error||openError}</p>}
    <ProposalSamplePicker model={model} state={state} disabled={busy||Boolean(created)}/>
    {state.alarmConfigured===false&&<p className="caption">등록된 별도 알람 경로가 없어요. 같은 모듈 폴더에 알람 파일이 있으면 위 목록에서 Alarm으로 지정할 수 있어요. 다른 경로에 있다면 모듈·경로 관리에서 알람 경로를 등록한 뒤 표본 파일을 새로 조회해 주세요.</p>}
    {state.working&&state.startedAt&&<p role="status" className="proposal-progress">AI 후보 생성 중 · <Elapsed since={state.startedAt}/> 경과 · 창을 닫아도 계속 생성</p>}
    {created&&<p role="status">후보 초안 저장됨 · 검토 가능</p>}
    <p id="proposal-reason" role="status" className="caption">{state.working?'':created?'생성된 후보는 아직 승인되지 않았어요.':model.reason()}</p></div>
    <DialogFooter><Button variant="outline" disabled={locked} onClick={onClose}>{state.working?'닫기 · 계속 생성':'나중에'}</Button>{created?<Button disabled={busy} onClick={()=>void open(created)}>저장된 후보 검토</Button>:<Button disabled={busy||Boolean(model.reason())} aria-describedby="proposal-reason" onClick={async()=>{const id=await model.propose();if(id&&mounted.current)await open(id)}}>{state.working?'AI 후보 생성 중':'AI 후보 생성'}</Button>}</DialogFooter>
  </DialogContent></Dialog>
}

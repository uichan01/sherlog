import { useEffect, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../../components/ui/dialog'
import { ProposalModel, MAX_PROPOSAL_FILES } from './proposalModel.ts'
import { ProposalSamplePicker } from './ProposalSamplePicker.tsx'
import './proposal.css'

export function ProposalDialog({api,logs,onClose,onCreated,name='',version=1,instructions=''}:{api:BackendApi;logs:LogSelection;onClose:()=>void;onCreated:(id:string)=>Promise<void>;name?:string;version?:number;instructions?:string}) {
  const [model]=useState(()=>new ProposalModel(api,logs,name,version,instructions)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [opening,setOpening]=useState(false),[openError,setOpenError]=useState(''),[created,setCreated]=useState('')
  const busy=state.working||state.selecting||opening
  const loading=state.configuring||Object.values(state.catalogs).some(catalog=>catalog.loading)
  useEffect(()=>{model.initialize();return model.dispose},[model])
  async function open(id:string){setOpening(true);setOpenError('');try{await onCreated(id)}catch(error){setOpenError(error instanceof Error?error.message:'저장된 후보를 열지 못했어요.')}finally{setOpening(false)}}
  return <Dialog open onOpenChange={value=>{if(!value&&!busy)onClose()}}><DialogContent className="backend-profile-dialog proposal-dialog" showCloseButton={!busy} onEscapeKeyDown={event=>{if(busy)event.preventDefault()}} onPointerDownOutside={event=>{if(busy)event.preventDefault()}}>
    <DialogHeader><DialogTitle>AI 프로파일 생성</DialogTitle><DialogDescription>표본 파일의 로그 종류를 지정해 파싱 규칙 후보를 생성합니다.</DialogDescription></DialogHeader>
    <div className="proposal-body"><div className="proposal-identity"><label>프로파일 이름<input aria-label="AI 프로파일 이름" maxLength={200} value={state.name} disabled={busy||Boolean(created)} onChange={event=>model.edit({name:event.target.value})}/></label><label>버전<input aria-label="AI 프로파일 버전" type="number" min={1} step={1} value={Number.isFinite(state.version)?state.version:''} disabled={busy||Boolean(created)} onChange={event=>model.edit({version:event.target.valueAsNumber})}/></label></div>
    <div className="backend-profile-toolbar"><h3 className="title-3">분석할 표본</h3><span className="caption">{logs.date} / {state.selected.length}/{MAX_PROPOSAL_FILES}개 선택</span><Button variant="outline" disabled={busy||loading||Boolean(created)} onClick={()=>void model.loadAll()}>표본 파일 새로 조회</Button></div>
    <div className="backend-profile-toolbar"><Button variant="outline" disabled={busy||loading||state.alarmConfigured===null||Boolean(created)} onClick={()=>void model.autoSelect()}>{state.selecting?'표본 선택 중…':'표본 자동 선택'}</Button><span className="caption">다음 페이지 파일도 확인해 채웁니다. 기존 선택은 유지합니다.</span></div>
    {state.selectionNote&&<p role="status" className="proposal-transfer-summary">{state.selectionNote}</p>}
    {state.configuring&&<p role="status">등록된 모듈·알람 경로를 확인하고 있어요…</p>}
    {(state.error||openError)&&<p role="alert" className="proposal-catalog-error">{state.error||openError}</p>}
    <ProposalSamplePicker model={model} state={state} disabled={busy||Boolean(created)}/>
    {state.alarmConfigured===false&&<p className="caption">등록된 별도 알람 경로가 없어요. 같은 모듈 폴더에 알람 파일이 있으면 위 목록에서 Alarm으로 지정할 수 있어요. 다른 경로에 있다면 모듈·경로 관리에서 알람 경로를 등록한 뒤 표본 파일을 새로 조회해 주세요.</p>}
    <label>추가로 알려줄 내용<textarea aria-label="AI 제안 추가 요청" maxLength={2000} value={state.instructions} disabled={busy||Boolean(created)} onChange={event=>model.edit({instructions:event.target.value})} placeholder="예: 응답 뒤 괄호 설명이 없는 줄도 확인해 주세요"/></label>
    <label className="sl-check"><input type="checkbox" disabled={busy||Boolean(created)} checked={state.consent} onChange={event=>model.edit({consent:event.target.checked})}/>선택한 로그 표본을 AI 규칙 생성에 전달하는 데 동의합니다.</label>
    <p className="caption">표본에 식별 정보가 포함될 수 있습니다. 전송 가능 여부를 확인하세요.</p>
    {created&&<p role="status">후보를 초안으로 저장했어요. 검토 화면을 다시 열 수 있어요.</p>}
    <p id="proposal-reason" role="status" className="caption">{state.working?'최대 2분 정도 걸릴 수 있어요. 응답을 확인할 때까지 창을 유지해 주세요.':created?'생성된 후보는 아직 승인되지 않았어요.':model.reason()}</p></div>
    <DialogFooter><Button variant="outline" disabled={busy} onClick={onClose}>나중에</Button>{created?<Button disabled={busy} onClick={()=>void open(created)}>저장된 후보 검토</Button>:<Button disabled={busy||Boolean(model.reason())} aria-describedby="proposal-reason" onClick={async()=>{const id=await model.propose();if(id){setCreated(id);await open(id)}}}>{state.working?'AI가 규칙을 제안하고 있어요…':'AI 후보 생성'}</Button>}</DialogFooter>
  </DialogContent></Dialog>
}

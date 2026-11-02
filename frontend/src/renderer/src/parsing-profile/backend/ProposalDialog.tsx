import { SherlogSelect } from '../../components/ui/select'
import { useEffect, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../../components/ui/dialog'
import { ProposalModel, proposalKinds, sampleKey } from './proposalModel.ts'
import './proposal.css'

export function ProposalDialog({api,logs,onClose,onCreated,name='',version=1,instructions=''}:{api:BackendApi;logs:LogSelection;onClose:()=>void;onCreated:(id:string)=>Promise<void>;name?:string;version?:number;instructions?:string}) {
  const [model]=useState(()=>new ProposalModel(api,logs,name,version,instructions)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [opening,setOpening]=useState(false),[openError,setOpenError]=useState(''),[created,setCreated]=useState('')
  const busy=state.working||opening
  useEffect(()=>{model.initialize();return model.dispose},[model])
  async function open(id:string){setOpening(true);setOpenError('');try{await onCreated(id)}catch(error){setOpenError(error instanceof Error?error.message:'저장된 후보를 열지 못했어요.')}finally{setOpening(false)}}
  return <Dialog open onOpenChange={value=>{if(!value&&!busy)onClose()}}><DialogContent className="backend-profile-dialog proposal-dialog" showCloseButton={!busy} onEscapeKeyDown={event=>{if(busy)event.preventDefault()}} onPointerDownOutside={event=>{if(busy)event.preventDefault()}}>
    <DialogHeader><DialogTitle>AI로 새 프로파일 만들기</DialogTitle><DialogDescription>파일 종류를 지정하면 AI가 읽는 규칙을 제안해요. 생성된 후보는 검토·표본 검증·승인 후 사용할 수 있어요.</DialogDescription></DialogHeader>
    <div className="proposal-identity"><label>프로파일 이름<input aria-label="AI 프로파일 이름" maxLength={200} value={state.name} disabled={busy||Boolean(created)} onChange={event=>model.edit({name:event.target.value})}/></label><label>버전<input aria-label="AI 프로파일 버전" type="number" min={1} step={1} value={Number.isFinite(state.version)?state.version:''} disabled={busy||Boolean(created)} onChange={event=>model.edit({version:event.target.valueAsNumber})}/></label></div>
    <div className="backend-profile-toolbar"><h3 className="title-3">분석할 표본</h3><span className="caption">{logs.moduleId} · {logs.date} · {state.selected.length}/20개 선택</span><Button variant="outline" disabled={busy||state.loading||Boolean(created)} onClick={()=>void model.load()}>표본 파일 새로 조회</Button></div>
    <p className="caption">파일 이름만으로 종류를 확정하지 않아요. Sequence·Submodule·Alarm을 각각 1개 이상 지정해 주세요. Alarm 표본이 없다면 수동 등록을 이용하거나 세 종류를 갖춘 날짜를 선택해 주세요.</p>
    <div className="backend-profile-scroll"><table className="sl-table" aria-label="AI 제안 표본 파일"><thead><tr><th>파일</th><th>루트</th><th>표본 종류</th></tr></thead><tbody>{state.page?.items.map(file=><tr key={sampleKey(file)}><td title={file.source_file}>{file.source_file}</td><td>{file.source_root}</td><td><SherlogSelect aria-label={`${file.source_file} 표본 종류`} disabled={busy||state.loading||Boolean(created)} value={state.selected.find(item=>sampleKey(item)===sampleKey(file))?.log_type||''} onChange={event=>model.choose(file,event.target.value)}><option value="">선택 안 함</option>{proposalKinds.map(kind=><option key={kind} value={kind}>{kind}</option>)}</SherlogSelect></td></tr>)}</tbody></table>{state.loading?<p role="status">파일을 조회하고 있어요…</p>:state.page&&!state.page.items.length?<p role="status">선택 날짜에 표본으로 지정할 파일이 없어요.</p>:null}</div>
    <div className="backend-profile-toolbar"><Button variant="outline" disabled={busy||state.loading||!state.page?.page.previous_cursor||Boolean(created)} onClick={()=>void model.load(state.page!.page.previous_cursor!)}>이전 표본 페이지</Button><Button variant="outline" disabled={busy||state.loading||!state.page?.page.next_cursor||Boolean(created)} onClick={()=>void model.load(state.page!.page.next_cursor!)}>다음 표본 페이지</Button></div>
    <label>추가로 알려줄 내용<textarea aria-label="AI 제안 추가 요청" maxLength={2000} value={state.instructions} disabled={busy||Boolean(created)} onChange={event=>model.edit({instructions:event.target.value})} placeholder="예: 응답 뒤 괄호 설명이 없는 줄도 확인해 주세요"/></label>
    <label className="sl-check"><input type="checkbox" disabled={busy||Boolean(created)} checked={state.consent} onChange={event=>model.edit({consent:event.target.checked})}/>선택한 로그 표본을 AI 생성기에 전달해 규칙을 제안받는 데 동의해요</label>
    <p className="caption">서버가 연결한 생성기를 사용해요. 표본의 모든 식별 정보가 자동으로 가려지는 것은 아니므로 전송 가능한 로그인지 확인해 주세요.</p>
    {(state.error||openError)&&<p role="alert">{state.error||openError}</p>}{created&&<p role="status">후보를 초안으로 저장했어요. 검토 화면을 다시 열 수 있어요.</p>}
    <DialogFooter><Button variant="outline" disabled={busy} onClick={onClose}>나중에</Button>{created?<Button disabled={busy} onClick={()=>void open(created)}>저장된 후보 검토</Button>:<Button disabled={busy||Boolean(model.reason())} aria-describedby="proposal-reason" onClick={async()=>{const id=await model.propose();if(id){setCreated(id);await open(id)}}}>{state.working?'AI가 규칙을 제안하고 있어요…':'AI 후보 생성'}</Button>}</DialogFooter>
    <p id="proposal-reason" role="status" className="caption">{state.working?'최대 2분 정도 걸릴 수 있어요. 응답을 확인할 때까지 창을 유지해 주세요.':created?'생성된 후보는 아직 승인되지 않았어요.':model.reason()}</p>
  </DialogContent></Dialog>
}

import { useSyncExternalStore } from 'react'
import { AiConnectionSettings } from '../../analysis-settings/AiConnectionSettings'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import type { ProfileAiSetupModel } from './aiSetupModel.ts'

export function AiProfileSetupDialog({model,onClose,onContinue,restoreFocus,continueLabel="AI 프로파일 생성 계속",description="접속 주소와 모델을 저장하면 선택한 내용을 유지한 채 AI 요청을 계속할 수 있습니다."}:{model:ProfileAiSetupModel;onClose:()=>void;onContinue:()=>void;restoreFocus:()=>void;continueLabel?:string;description?:string|null}){
  const state=useSyncExternalStore(model.subscribe,model.snapshot),busy=model.busy()
  return <Dialog open onOpenChange={open=>{if(!open&&!busy)onClose()}}><DialogContent className="profile-ai-setup-dialog" showCloseButton={!busy} onEscapeKeyDown={event=>{if(busy)event.preventDefault()}} onPointerDownOutside={event=>event.preventDefault()} onCloseAutoFocus={event=>{event.preventDefault();restoreFocus()}} {...(description?{}:{'aria-describedby':undefined})}>
    <DialogHeader><DialogTitle>AI 접속 설정</DialogTitle>{description&&<DialogDescription>{description}</DialogDescription>}</DialogHeader>
    <div className="profile-ai-setup-body">
      <AiConnectionSettings api={model.connectionApi} blocked={state.checking} onDirtyChange={model.setConnectionDirty}/>
      {state.checking&&<p role="status">AI 설정 확인 중…</p>}
      {state.error&&<p role="alert">{state.error}</p>}
      {state.connectionDirty&&<p role="status">입력한 접속 설정을 먼저 저장해 주세요.</p>}
      {!state.backendReady&&<p role="status">분석 엔진 연결이 준비되면 계속할 수 있습니다. 연결 후 설정 상태를 다시 확인해 주세요.</p>}
    </div>
    <DialogFooter><Button variant="outline" disabled={busy} onClick={onClose}>닫기</Button>{(state.error||!state.backendReady)&&<Button variant="outline" disabled={busy||state.connectionDirty} onClick={()=>void model.check()}>설정 상태 다시 확인</Button>}<Button disabled={busy||!model.canContinue()} onClick={onContinue}>{continueLabel}</Button></DialogFooter>
  </DialogContent></Dialog>
}

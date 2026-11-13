import { useSyncExternalStore } from 'react'
import { AiConnectionSettings } from '../../analysis-settings/AiConnectionSettings'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import type { ProfileAiSetupModel } from './aiSetupModel.ts'
import { ErrorNotice } from '../../components/ErrorNotice'

export function AiProfileSetupDialog({model,onClose,onContinue,restoreFocus,continueLabel="AI 프로파일 생성 계속",description}:{model:ProfileAiSetupModel;onClose:()=>void;onContinue:()=>void;restoreFocus:()=>void;continueLabel?:string;description?:string|null}){
  const state=useSyncExternalStore(model.subscribe,model.snapshot),busy=model.busy()
  return <Dialog open onOpenChange={open=>{if(!open&&!busy)onClose()}}><DialogContent className="profile-ai-setup-dialog" {...(description?{}:{"aria-describedby":undefined})} showCloseButton={!busy} onEscapeKeyDown={event=>{if(busy)event.preventDefault()}} onPointerDownOutside={event=>event.preventDefault()} onCloseAutoFocus={event=>{event.preventDefault();restoreFocus()}}>
    <DialogHeader><DialogTitle>AI 접속 설정</DialogTitle>{description&&<DialogDescription>{description}</DialogDescription>}</DialogHeader>
    <div className="profile-ai-setup-body">
      <AiConnectionSettings api={model.connectionApi} blocked={state.checking} onDirtyChange={model.setConnectionDirty}/>
      {state.checking&&<p role="status">AI 설정 확인 중…</p>}
      {state.error&&<ErrorNotice text={state.error}/>}
      {state.connectionDirty&&<p role="status">접속 설정 저장 필요</p>}
    </div>
    <DialogFooter><Button variant="outline" disabled={busy} onClick={onClose}>닫기</Button>{(state.error||!state.backendReady)&&<Button variant="outline" disabled={busy||state.connectionDirty} onClick={()=>void model.check()}>설정 상태 다시 확인</Button>}<Button disabled={busy||!model.canContinue()} onClick={onContinue}>{continueLabel}</Button></DialogFooter>
  </DialogContent></Dialog>
}

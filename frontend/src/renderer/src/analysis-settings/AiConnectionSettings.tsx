import { useEffect, useRef, useState } from 'react'
import { KeyRoundIcon, RefreshCwIcon } from 'lucide-react'
import type { AiConnectionApi, AiConnectionSummary, AiConnectionCode, AiConnectionWrite } from '../../../shared/ai-connection.ts'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { SherlogSelect } from '../components/ui/select'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../components/ui/dialog'
import './ai-connection.css'

const messages:Record<AiConnectionCode,string>={
  CALLER_NOT_ALLOWED:'이 창에서는 AI 접속 설정을 변경할 수 없어요.',
  VALIDATION_ERROR:'주소와 모델을 확인해 주세요. 주소에 계정·쿼리·공백을 넣을 수 없고 키에는 공백 없는 영문·숫자·기호만 사용할 수 있어요.',
  INSECURE_KEY:'원격 HTTP 주소에는 API 키를 보낼 수 없어요. 키 없이 사용하거나 HTTPS 주소로 바꿔 주세요.',
  ENCRYPTION_UNAVAILABLE:'이 PC에서 암호화 저장을 사용할 수 없어요. 접속값을 저장하지 않았어요.',
  STORED_UNREADABLE:'저장된 접속값을 읽을 수 없어요. 키 없이 사용하거나 새 키를 입력해 다시 저장해 주세요.',
  SAVE_FAILED:'AI 접속 설정을 저장하지 못했어요. 다시 확인해 주세요.',
  DELETE_FAILED:'AI 접속 설정을 삭제하지 못했어요. 기존 설정은 다시 조회해 확인해 주세요.',
  AI_CONFIGURATION_BUSY:'분석 엔진이 재시작 중이에요. 잠시 후 다시 시도해 주세요.',
  ACTIVE_REQUESTS:'다른 요청을 처리 중이에요. 완료된 뒤 다시 저장해 주세요.',
  ACTIVE_JOBS:'접수·분석 중인 작업이 있어요. 작업이 끝난 뒤 접속 설정을 변경해 주세요.',
  BACKEND_CHECK_FAILED:'진행 중인 작업을 확인하지 못해 엔진을 재시작하지 않았어요. 연결 상태를 확인해 주세요.'
}
export function AiConnectionSettings({api,blocked=false,onDefaults}:{api?:AiConnectionApi;blocked?:boolean;onDefaults?:()=>void}){
  const [summary,setSummary]=useState<AiConnectionSummary|null>(null),[baseUrl,setBaseUrl]=useState(''),[model,setModel]=useState('')
  const [keyAction,setKeyAction]=useState<AiConnectionWrite['keyAction']>('remove'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
  const [confirm,setConfirm]=useState<'save'|'remove'|null>(null),[retry,setRetry]=useState(0)
  const key=useRef<HTMLInputElement>(null),confirmFocus=useRef<HTMLElement|null>(null)
  function apply(value:AiConnectionSummary){setSummary(value);setBaseUrl(value.baseUrl);setModel(value.model);setKeyAction(value.hasKey?'keep':'remove')}
  useEffect(()=>{
    if(!api)return
    let active=true;setBusy(true);setError('')
    void api.read().then(result=>{if(active){if(result.ok)apply(result.settings);else setError(messages[result.code])}},()=>{if(active)setError('접속 설정을 불러오지 못했어요. 다시 조회해 주세요.')}).finally(()=>{if(active)setBusy(false)})
    return ()=>{active=false;if(key.current)key.current.value=''}
  },[api,retry])
  async function update(){
    if(!api||!confirm||busy)return
    const action=confirm;setConfirm(null);setBusy(true);setError('');setNotice('')
    try{
      // Password input is uncontrolled: never put a key in React state, storage or diagnostics.
      const request=action==='save'?api.save({baseUrl,model,keyAction,...(keyAction==='replace'?{apiKey:key.current?.value??''}:{})}):api.remove()
      if(key.current)key.current.value=''
      const result=await request
      if(!result.ok){setError(messages[result.code]+(keyAction==='replace'?' 키 입력은 비웠어요. 다시 입력해 주세요.':''));return}
      apply(result.settings)
      setNotice(result.backend?.state==='ready'?(action==='save'?'AI 접속 설정을 저장하고 엔진을 재시작했어요.':'AI 접속 설정을 삭제하고 엔진을 재시작했어요.'):'접속 설정 변경은 저장됐지만 엔진 재시작에 실패했어요. 상단 연결 안내에서 다시 연결해 주세요.')
    }catch{setError('요청을 완료하지 못했어요. 저장 상태를 다시 조회해 주세요.')}
    finally{if(key.current)key.current.value='';setBusy(false);requestAnimationFrame(()=>confirmFocus.current?.focus())}
  }
  function prepare(){
    setError('')
    if(!baseUrl||!model||(keyAction==='replace'&&!key.current?.value)){setError('접속 주소와 모델 이름을 입력해 주세요. 새 키로 교체할 때는 API 키도 입력해 주세요.');return}
    confirmFocus.current=document.activeElement instanceof HTMLElement?document.activeElement:null;setConfirm('save')
  }
  return <Card className="settings-panel ai-connection-panel" role="region" aria-label="AI 접속 설정"><div className="settings-panel-heading"><h2 className="title-2">AI 접속 설정</h2><div className="ai-connection-heading-actions"><Badge variant="outline">{summary?.saved?'접속값 저장됨':'접속값 없음'}</Badge>{api&&<Button type="button" variant="ghost" size="sm" disabled={busy} onClick={()=>{if(key.current)key.current.value='';setRetry(value=>value+1)}}><RefreshCwIcon aria-hidden="true"/>저장 상태 다시 조회</Button>}</div></div>
    {!api?<p className="caption">AI 접속값은 Electron 앱에서만 입력·저장할 수 있어요.</p>:<>
      <p className="caption">사용할 서버의 주소와 모델을 입력해 주세요. 저장은 실제 AI 연결 성공을 뜻하지 않으며, AI는 사용자가 요청할 때만 호출해요.</p>
      {summary?.saved&&!summary.readable&&<Alert variant="destructive"><AlertTitle>저장된 접속값을 읽을 수 없어요</AlertTitle><AlertDescription>새 접속값으로 덮어쓰거나 저장된 접속값을 삭제해 주세요.</AlertDescription></Alert>}
      {summary&&!summary.encryptionAvailable&&<Alert variant="destructive"><AlertTitle>암호화 저장을 사용할 수 없어요</AlertTitle><AlertDescription>평문으로 저장하지 않아요. 이 PC의 암호화 지원 상태를 확인해 주세요.</AlertDescription></Alert>}
      <form noValidate onSubmit={event=>{event.preventDefault();prepare()}}><fieldset disabled={busy||blocked||!summary}>
        <div className="ai-connection-fields"><label className="settings-field"><span>접속 주소 (필수)</span><input type="url" autoComplete="off" aria-label="AI 접속 주소" aria-describedby="ai-base-url-help" value={baseUrl} maxLength={2048} placeholder="http://서버주소:포트/v1" onChange={event=>setBaseUrl(event.target.value)}/><span id="ai-base-url-help" className="caption">기본 API 주소를 입력하세요. /chat/completions는 프로그램이 자동으로 붙여요.</span></label>
        <label className="settings-field"><span>모델 이름 (필수)</span><input autoComplete="off" aria-label="AI 모델 이름" value={model} maxLength={200} placeholder="서버에서 제공한 모델 이름" onChange={event=>setModel(event.target.value)}/><span className="caption">현재 제공자는 GPT-4o 계열만 지원해요. 사내 모델은 호환 토크나이저 확인이 필요해요.</span></label>
        <label className="settings-field"><span>인증 방식</span><SherlogSelect aria-label="AI 인증 방식" value={keyAction} onChange={event=>{setKeyAction(event.target.value as AiConnectionWrite['keyAction']);if(key.current)key.current.value=''}}>{summary?.hasKey&&<option value="keep">저장된 키 유지</option>}<option value="remove">키 없이 사용</option><option value="replace">새 키 입력</option></SherlogSelect><span className="caption"><KeyRoundIcon aria-hidden="true"/> {summary?.hasKey?'API 키 저장됨 (값은 표시하지 않음)':'저장된 API 키 없음'}</span></label>
        {keyAction==='replace'&&<label className="settings-field"><span>새 API 키 (필수)</span><input ref={key} type="password" autoComplete="off" spellCheck={false} maxLength={1024} aria-label="새 AI API 키"/><span className="caption">원격 HTTP에서는 키를 사용할 수 없어요. 키 없는 사내 HTTP 주소는 사용할 수 있어요.</span></label>}</div>
        <div className="ai-connection-actions"><Button type="button" variant="outline" disabled={!summary?.saved} onClick={event=>{confirmFocus.current=event.currentTarget;setConfirm('remove')}}>접속 설정 삭제</Button><Button type="submit" disabled={!summary?.encryptionAvailable}>저장하고 엔진 재시작</Button></div>
      </fieldset></form>
      <div className="ai-connection-status">{busy&&<p role="status">접속 설정을 처리하고 있어요…</p>}{notice&&<p role="status">{notice}</p>}{blocked&&<p className="caption">편집 중인 다른 설정을 먼저 저장하거나 되돌려 주세요.</p>}{error&&<Alert variant="destructive"><AlertTitle>AI 접속 설정을 확인해 주세요</AlertTitle><AlertDescription>{error}</AlertDescription></Alert>}</div>
      <div className="ai-connection-help"><p className="caption">AI 사용 허용은 분석 기본값에서 별도로 저장해 주세요. 연결 실패·지원하지 않는 모델이면 AI 요청은 사용할 수 없지만 비AI 분석은 계속 사용할 수 있어요.</p>{onDefaults&&<Button variant="outline" size="sm" onClick={onDefaults}>AI 사용 허용 설정 열기</Button>}</div>
      <Dialog open={confirm!==null} onOpenChange={open=>{if(!open)setConfirm(null)}}><DialogContent className="ai-connection-confirm" onCloseAutoFocus={event=>{event.preventDefault();confirmFocus.current?.focus()}}><DialogHeader><DialogTitle>{confirm==='remove'?'AI 접속 설정을 삭제할까요?':'AI 접속 설정을 저장할까요?'}</DialogTitle><DialogDescription>분석 엔진이 재시작돼요. 진행 중인 분석이나 AI 요청이 있다면 먼저 마쳐 주세요. 원본 로그와 저장된 분석 결과는 유지돼요.</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={()=>setConfirm(null)}>취소</Button><Button variant={confirm==='remove'?'destructive':'default'} onClick={()=>void update()}>{confirm==='remove'?'삭제하고 재시작':'저장하고 재시작'}</Button></DialogFooter></DialogContent></Dialog>
    </>}
  </Card>
}

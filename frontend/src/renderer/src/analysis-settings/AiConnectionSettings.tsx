import { useEffect, useRef, useState } from 'react'
import { KeyRoundIcon } from 'lucide-react'
import type { AiConnectionApi, AiConnectionSummary, AiConnectionCode, AiConnectionWrite, AiConnectionTestCode, AiConnectionTestResult } from '../../../shared/ai-connection.ts'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { SherlogSelect } from '../components/ui/select'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../components/ui/dialog'
import './ai-connection.css'

const messages:Record<AiConnectionCode,string>={
  CALLER_NOT_ALLOWED:'이 창에서는 AI 접속 설정 변경 불가',
  VALIDATION_ERROR:'주소·모델 확인 필요 · 주소에 계정·쿼리·공백 불가 · 키는 공백 없는 영문·숫자·기호만',
  INSECURE_KEY:'원격 HTTP 주소에는 API 키를 보내지 않음 · 키 없이 쓰거나 HTTPS 주소로',
  ENCRYPTION_UNAVAILABLE:'이 PC에서 암호화 저장 불가 · 접속값 저장 안 함',
  STORED_UNREADABLE:'저장된 접속값을 읽을 수 없음 · 키 없이 쓰거나 새 키로 다시 저장',
  SAVE_FAILED:'AI 접속 설정 저장 실패',
  DELETE_FAILED:'AI 접속 설정 삭제 실패',
  AI_CONFIGURATION_BUSY:'분석 엔진 재시작 중 · 잠시 뒤 다시 시도',
  AI_TEST_BUSY:'AI 연결 확인 중 · 끝난 뒤 다시 시도',
  ACTIVE_REQUESTS:'다른 요청 처리 중 · 끝난 뒤 다시 저장',
  ACTIVE_JOBS:'접수·분석 중인 작업 있음 · 끝난 뒤 변경',
  BACKEND_CHECK_FAILED:'진행 중인 작업을 확인하지 못해 엔진을 재시작하지 않음 · 연결 상태 확인'
}
const testMessages:Record<AiConnectionTestCode,string>={...messages,
  AI_AUTH_FAILED:'인증 실패 · API 키를 확인하세요.',
  AI_ACCESS_DENIED:'접근 거부 · 모델 사용 권한이나 허용 IP를 확인하세요.',
  AI_NOT_FOUND:'접속 경로 또는 모델을 찾지 못했습니다. 주소와 정확한 모델 ID를 확인하세요.',
  AI_RATE_LIMITED:'요청 한도 초과 · 잠시 후 다시 확인하세요.',
  AI_SERVER_ERROR:'AI 서버 오류 · 잠시 후 다시 확인하세요.',
  AI_REQUEST_REJECTED:'AI 서버가 요청을 거부했습니다. 모델 ID와 Chat Completions 지원 여부를 확인하세요.',
  AI_TIMEOUT:'30초 안에 응답을 받지 못했습니다. 서버 준비 상태와 접속 경로를 확인하세요.',
  AI_CONNECTION_FAILED:'서버에 연결하지 못했습니다. 주소·네트워크·인증서를 확인하세요.',
  AI_RESPONSE_INVALID:'응답은 받았지만 Chat Completions 답변 형식을 확인하지 못했습니다.',
  AI_REDIRECT_BLOCKED:'다른 주소로 이동하는 응답입니다. 최종 API 주소를 입력하세요.',
  AI_OUTPUT_LIMIT:'서버에 연결됐지만 짧은 확인 요청의 출력 한도 안에 답변을 끝내지 못했습니다.'
}
export function AiConnectionSettings({api,blocked=false,onDirtyChange}:{api?:AiConnectionApi;blocked?:boolean;onDirtyChange?:(dirty:boolean)=>void}){
  const [summary,setSummary]=useState<AiConnectionSummary|null>(null),[baseUrl,setBaseUrl]=useState(''),[model,setModel]=useState('')
  const [keyAction,setKeyAction]=useState<AiConnectionWrite['keyAction']>('remove'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
  const [confirm,setConfirm]=useState<'save'|'remove'|null>(null),[retry,setRetry]=useState(0)
  const [checking,setChecking]=useState(false),[testResult,setTestResult]=useState<AiConnectionTestResult|null>(null)
  const checkPending=useRef(false),checkEpoch=useRef(0)
  const key=useRef<HTMLInputElement>(null),confirmFocus=useRef<HTMLElement|null>(null)
  const dirty=Boolean(summary&&(baseUrl!==summary.baseUrl||model!==summary.model||keyAction!==(summary.hasKey?'keep':'remove')))
  useEffect(()=>{onDirtyChange?.(dirty)},[dirty,onDirtyChange])
  useEffect(()=>()=>onDirtyChange?.(false),[onDirtyChange])
  function apply(value:AiConnectionSummary){setSummary(value);setBaseUrl(value.baseUrl);setModel(value.model);setKeyAction(value.hasKey?'keep':'remove');setTestResult(null)}
  useEffect(()=>{
    if(!api)return
    let active=true;setBusy(true);setError('');setChecking(false);checkPending.current=false
    void api.read().then(result=>{if(active){if(result.ok)apply(result.settings);else setError(messages[result.code])}},()=>{if(active)setError('접속 설정을 불러오지 못함')}).finally(()=>{if(active)setBusy(false)})
    return ()=>{active=false;checkEpoch.current++;if(key.current)key.current.value=''}
  },[api,retry])
  async function checkConnection(){
    if(!api||busy||blocked||checkPending.current)return
    if(!baseUrl||!model||(keyAction==='replace'&&!key.current?.value)){setError('접속 주소와 모델 이름 필요 · 새 키로 바꿀 때는 API 키도');return}
    const epoch=checkEpoch.current
    checkPending.current=true;setChecking(true);setTestResult(null);setError('');setNotice('')
    try{
      const result=await api.test({baseUrl,model,keyAction,...(keyAction==='replace'?{apiKey:key.current?.value??''}:{})})
      if(epoch===checkEpoch.current)setTestResult(result)
    }catch{if(epoch===checkEpoch.current)setError('연결 확인 요청을 마치지 못했습니다. 앱을 다시 열고 확인하세요.')}
    finally{if(epoch===checkEpoch.current){checkPending.current=false;setChecking(false)}}
  }
  async function update(){
    if(!api||!confirm||busy||checkPending.current)return
    const action=confirm;setConfirm(null);setBusy(true);setError('');setNotice('');setTestResult(null)
    try{
      // Password input is uncontrolled: never put a key in React state, storage or diagnostics.
      const request=action==='save'?api.save({baseUrl,model,keyAction,...(keyAction==='replace'?{apiKey:key.current?.value??''}:{})}):api.remove()
      if(key.current)key.current.value=''
      const result=await request
      if(!result.ok){setError(messages[result.code]+(keyAction==='replace'?' · 키 입력은 비움, 다시 입력':''));return}
      apply(result.settings)
      setNotice(result.backend?.state==='ready'?(action==='save'?'AI 접속 설정 저장 · 엔진 재시작됨':'AI 접속 설정 삭제 · 엔진 재시작됨'):'접속 설정은 저장됨 · 엔진 재시작 실패 · 상단 연결 안내에서 다시 연결')
    }catch{setError('요청을 끝내지 못함 · 다시 시도')}
    finally{if(key.current)key.current.value='';setBusy(false);requestAnimationFrame(()=>confirmFocus.current?.focus())}
  }
  function prepare(){
    setError('')
    if(!baseUrl||!model||(keyAction==='replace'&&!key.current?.value)){setError('접속 주소와 모델 이름 필요 · 새 키로 바꿀 때는 API 키도');return}
    confirmFocus.current=document.activeElement instanceof HTMLElement?document.activeElement:null;setConfirm('save')
  }
  return <Card className="settings-panel ai-connection-panel" role="region" aria-label="AI 접속 설정"><div className="settings-panel-heading"><h2 className="title-2">AI 접속 설정</h2><div className="ai-connection-heading-actions"><Badge variant="outline">{summary?.saved?'설정됨':'미설정'}</Badge></div></div>
    {!api?<p className="caption">AI 접속 정보는 설치형 애플리케이션에서만 설정할 수 있습니다.</p>:<>
      <p className="caption">‘연결 확인’은 로그 없이 짧은 AI 요청을 보냅니다. 확인한 접속 정보를 사용하려면 저장해 주세요.</p>
      {summary?.saved&&!summary.readable&&<Alert variant="destructive"><AlertTitle>저장된 접속값을 읽을 수 없음</AlertTitle><AlertDescription>새 접속값으로 덮어쓰거나 저장된 접속값 삭제</AlertDescription></Alert>}
      {summary&&!summary.encryptionAvailable&&<Alert variant="destructive"><AlertTitle>암호화 저장 불가</AlertTitle><AlertDescription>평문으로는 저장하지 않음 · 이 PC의 암호화 지원 상태 확인 필요</AlertDescription></Alert>}
      <form noValidate onSubmit={event=>{event.preventDefault();prepare()}}><fieldset disabled={busy||checking||blocked||!summary}>
        <div className="ai-connection-fields"><label className="settings-field"><span>접속 주소 (필수)</span><input type="url" autoComplete="off" aria-label="AI 접속 주소" aria-describedby="ai-base-url-help" value={baseUrl} maxLength={2048} placeholder="http://서버주소:포트/v1" onChange={event=>{setBaseUrl(event.target.value);setTestResult(null)}}/><span id="ai-base-url-help" className="caption">OpenAI 호환 API의 기본 주소를 입력하세요.</span></label>
        <label className="settings-field"><span>모델 이름 (필수)</span><input autoComplete="off" aria-label="AI 모델 이름" value={model} maxLength={200} placeholder="서버에서 제공한 정확한 모델 ID" onChange={event=>{setModel(event.target.value);setTestResult(null)}}/><span className="caption">서버에 등록된 정확한 모델 ID를 입력하세요.</span></label>
        <label className="settings-field"><span>인증 방식</span><SherlogSelect aria-label="AI 인증 방식" value={keyAction} onChange={event=>{setKeyAction(event.target.value as AiConnectionWrite['keyAction']);setTestResult(null);if(key.current)key.current.value=''}}>{summary?.hasKey&&<option value="keep">저장된 키 유지</option>}<option value="remove">키 없이 사용</option><option value="replace">새 키 입력</option></SherlogSelect><span className="caption"><KeyRoundIcon aria-hidden="true"/> {summary?.hasKey?'API 키 등록됨 (보안상 값은 표시하지 않음)':'API 키 미등록'}</span></label>
        {keyAction==='replace'&&<label className="settings-field"><span>새 API 키 (필수)</span><input ref={key} type="password" autoComplete="off" spellCheck={false} maxLength={1024} aria-label="새 AI API 키" onChange={()=>setTestResult(null)}/><span className="caption">API 키는 HTTPS 접속에서만 전송됩니다. 키가 필요하지 않은 내부 HTTP 서버는 별도 인증 없이 사용할 수 있습니다.</span></label>}</div>
        <div className="ai-connection-actions"><Button type="button" variant="outline" disabled={!summary?.saved} onClick={event=>{confirmFocus.current=event.currentTarget;setConfirm('remove')}}>삭제</Button><div className="ai-connection-save-actions"><Button type="button" variant="outline" onClick={()=>void checkConnection()}>{checking?'연결 확인 중…':'연결 확인'}</Button><Button type="submit" disabled={!summary?.encryptionAvailable}>저장</Button></div></div>
      </fieldset></form>
      {checking&&<p role="status" className="ai-connection-test-result">AI 서버 응답 확인 중 · 최대 30초</p>}
      {testResult&&<p role={testResult.ok?'status':'alert'} className={`ai-connection-test-result${testResult.ok?'':' is-error'}`}>{testResult.ok?`연결 성공 · 모델 응답 확인 (${(testResult.elapsedMs/1000).toFixed(1)}초)${dirty?' · 현재 입력값 기준, 저장 필요':''}`:`연결 확인 실패 · ${testMessages[testResult.code]}${testResult.httpStatus?` (HTTP ${testResult.httpStatus})`:''}`}</p>}
      <div className="ai-connection-status">{busy&&<p role="status">접속 설정 처리 중…</p>}{notice&&<p role="status">{notice}</p>}{blocked&&<p className="caption">다른 설정의 변경 사항을 먼저 저장하거나 되돌리세요.</p>}{error&&<Alert variant="destructive"><AlertTitle>AI 접속 설정 확인 필요</AlertTitle><AlertDescription>{error}{!summary&&<Button type="button" variant="outline" size="sm" className="ai-connection-retry" disabled={busy} onClick={()=>setRetry(value=>value+1)}>다시 읽기</Button>}</AlertDescription></Alert>}</div>
      <p className="caption ai-connection-help">연결에 실패하거나 지원되지 않는 모델을 사용하면 AI 요청만 제한되며, 일반 분석은 정상적으로 실행됩니다.</p>
      <Dialog open={confirm!==null} onOpenChange={open=>{if(!open)setConfirm(null)}}><DialogContent className="ai-connection-confirm" onCloseAutoFocus={event=>{event.preventDefault();confirmFocus.current?.focus()}}><DialogHeader><DialogTitle>{confirm==='remove'?'AI 접속 설정 삭제':'AI 접속 설정 저장'}</DialogTitle><DialogDescription>분석 엔진이 재시작됨 · 진행 중인 분석·AI 요청은 먼저 끝내기 · 원본 로그와 저장된 분석 결과는 그대로</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={()=>setConfirm(null)}>취소</Button><Button variant={confirm==='remove'?'destructive':'default'} onClick={()=>void update()}>{confirm==='remove'?'삭제하고 재시작':'저장하고 재시작'}</Button></DialogFooter></DialogContent></Dialog>
    </>}
  </Card>
}

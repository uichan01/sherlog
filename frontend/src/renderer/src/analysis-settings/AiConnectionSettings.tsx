import { useEffect, useRef, useState } from 'react'
import { KeyRoundIcon } from 'lucide-react'
import type { AiConnectionApi, AiConnectionSummary, AiConnectionCode, AiConnectionWrite, AiConnectionTestCode, AiConnectionTestResult } from '../../../shared/ai-connection.ts'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { SherlogSelect } from '../components/ui/select'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../components/ui/dialog'
import './ai-connection.css'
import {aiDiagnostic} from '../ai-errors/diagnostics.ts'
import {AiErrorDetails} from '../ai-errors/AiErrorDetails'

const messages:Record<AiConnectionCode,string>={
  CALLER_NOT_ALLOWED:'이 창에서는 AI 접속 설정 변경 불가',
  VALIDATION_ERROR:'AI 접속 주소·모델·키 형식이 올바르지 않습니다. 전체 API 요청 URL과 서버의 모델 ID를 확인하세요.',
  INSECURE_KEY:'원격 HTTP에는 키 전송 불가',
  ENCRYPTION_UNAVAILABLE:'Windows 암호화 저장 기능을 사용할 수 없습니다. 로그인 계정과 앱 실행 환경을 확인하세요.',
  STORED_UNREADABLE:'저장된 AI 접속값을 읽지 못했습니다. 현재 Windows 계정에서 AI 접속값을 다시 입력해 저장하세요.',
  SAVE_FAILED:'AI 접속 설정을 저장하지 못했습니다. 앱 데이터 폴더 권한과 디스크 공간을 확인하세요.',
  DELETE_FAILED:'AI 접속 설정을 삭제하지 못했습니다. 앱 데이터 폴더 권한을 확인하고 다시 시도하세요.',
  AI_CONFIGURATION_BUSY:'엔진 재시작 중',
  AI_TEST_BUSY:'연결 확인 중 · 완료 후 재시도',
  ACTIVE_REQUESTS:'다른 요청 처리 중',
  ACTIVE_JOBS:'진행 중인 작업 있음',
  BACKEND_CHECK_FAILED:'분석 엔진의 작업 상태를 확인하지 못했습니다. 엔진 연결을 복구한 뒤 설정을 다시 저장하세요.'
}
const testMessages:Record<AiConnectionTestCode,string>={...messages,
  AI_AUTH_FAILED:'인증 실패 · API 키 확인',
  AI_ACCESS_DENIED:'접근 거부 · 권한 확인',
  AI_NOT_FOUND:'주소·모델 ID 확인',
  AI_RATE_LIMITED:'요청 한도 초과 · 잠시 후 재시도',
  AI_SERVER_ERROR:'AI 서버 오류 · 잠시 후 재시도',
  AI_REQUEST_REJECTED:'요청 거부 · 모델 ID 확인',
  AI_TIMEOUT:'30초 내 응답 없음',
  AI_CONNECTION_FAILED:'서버 연결 실패 · 주소 확인',
  AI_RESPONSE_INVALID:'응답 형식 확인 불가',
  AI_REDIRECT_BLOCKED:'다른 주소로 이동됨',
  AI_OUTPUT_LIMIT:'출력 한도 내 응답 없음'
}
export function AiConnectionSettings({api,blocked=false,onDirtyChange}:{api?:AiConnectionApi;blocked?:boolean;onDirtyChange?:(dirty:boolean)=>void}){
  const [summary,setSummary]=useState<AiConnectionSummary|null>(null),[baseUrl,setBaseUrl]=useState(''),[model,setModel]=useState('')
  const [keyAction,setKeyAction]=useState<AiConnectionWrite['keyAction']>('remove'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
  const [confirm,setConfirm]=useState<'save'|'remove'|null>(null),[retry,setRetry]=useState(0)
  const [checking,setChecking]=useState(false),[testResult,setTestResult]=useState<AiConnectionTestResult|null>(null)
  const checkPending=useRef(false),checkEpoch=useRef(0)
  const testDiagnostic=testResult&&!testResult.ok?aiDiagnostic(testResult.code,'connection'):null
  if(testDiagnostic&&testResult&&!testResult.ok){testDiagnostic.stage='AI 연결 확인';if(testResult.httpStatus)testDiagnostic.httpStatus=String(testResult.httpStatus)}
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
    if(!baseUrl||!model||(keyAction==='replace'&&!key.current?.value)){setError('주소·모델 이름 필요');return}
    const epoch=checkEpoch.current
    checkPending.current=true;setChecking(true);setTestResult(null);setError('');setNotice('')
    try{
      const result=await api.test({baseUrl,model,keyAction,...(keyAction==='replace'?{apiKey:key.current?.value??''}:{})})
      if(epoch===checkEpoch.current)setTestResult(result)
    }catch{if(epoch===checkEpoch.current)setError('연결 확인 실패')}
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
      if(!result.ok){setError(messages[result.code]+(keyAction==='replace'?' · 키 다시 입력':''));return}
      apply(result.settings)
      setNotice(result.backend?.state==='ready'?(action==='save'?'저장됨 · 엔진 재시작됨':'삭제됨 · 엔진 재시작됨'):'저장됨 · 엔진 재시작 실패')
    }catch{setError('요청을 끝내지 못함 · 다시 시도')}
    finally{if(key.current)key.current.value='';setBusy(false);requestAnimationFrame(()=>confirmFocus.current?.focus())}
  }
  function prepare(){
    setError('')
    if(!baseUrl||!model||(keyAction==='replace'&&!key.current?.value)){setError('주소·모델 이름 필요');return}
    confirmFocus.current=document.activeElement instanceof HTMLElement?document.activeElement:null;setConfirm('save')
  }
  return <Card className="settings-panel ai-connection-panel" role="region" aria-label="AI 접속 설정"><div className="settings-panel-heading"><h2 className="title-2">AI 접속 설정</h2><div className="ai-connection-heading-actions"><Badge variant="outline">{summary?.saved?'설정됨':'미설정'}</Badge></div></div>
    {!api?<p className="caption">설치형 앱에서만 설정 가능</p>:<>
      {summary?.saved&&!summary.readable&&<Alert variant="destructive"><AlertTitle>저장된 접속값을 읽을 수 없음</AlertTitle></Alert>}
      {summary&&!summary.encryptionAvailable&&<Alert variant="destructive"><AlertTitle>암호화 저장 불가</AlertTitle></Alert>}
      <form noValidate onSubmit={event=>{event.preventDefault();prepare()}}><fieldset disabled={busy||checking||blocked||!summary}>
        <div className="ai-connection-fields"><label className="settings-field"><span>접속 주소 (필수)</span><input type="url" autoComplete="off" aria-label="AI 접속 주소" value={baseUrl} maxLength={2048} placeholder="https://서버주소/v1/chat/completions" onChange={event=>{setBaseUrl(event.target.value);setTestResult(null)}}/></label>
        <label className="settings-field"><span>모델 이름 (필수)</span><input autoComplete="off" aria-label="AI 모델 이름" value={model} maxLength={200} placeholder="모델 ID" onChange={event=>{setModel(event.target.value);setTestResult(null)}}/></label>
        <label className="settings-field"><span>인증 방식</span><SherlogSelect aria-label="AI 인증 방식" value={keyAction} onChange={event=>{setKeyAction(event.target.value as AiConnectionWrite['keyAction']);setTestResult(null);if(key.current)key.current.value=''}}>{summary?.hasKey&&<option value="keep">저장된 키 유지</option>}<option value="remove">키 없이 사용</option><option value="replace">새 키 입력</option></SherlogSelect><span className="caption"><KeyRoundIcon aria-hidden="true"/> {summary?.hasKey?'API 키 등록됨':'API 키 미등록'}</span></label>
        {keyAction==='replace'&&<label className="settings-field"><span>새 API 키 (필수)</span><input ref={key} type="password" autoComplete="off" spellCheck={false} maxLength={1024} aria-label="새 AI API 키" onChange={()=>setTestResult(null)}/></label>}</div>
        <div className="ai-connection-actions"><Button type="button" variant="outline" disabled={!summary?.saved} onClick={event=>{confirmFocus.current=event.currentTarget;setConfirm('remove')}}>삭제</Button><div className="ai-connection-save-actions"><Button type="button" variant="outline" onClick={()=>void checkConnection()}>{checking?'연결 확인 중…':'연결 확인'}</Button><Button type="submit" disabled={!summary?.encryptionAvailable}>저장</Button></div></div>
      </fieldset></form>
      {checking&&<p role="status" className="ai-connection-test-result">확인 중 (최대 30초)</p>}
      {testResult&&(testDiagnostic?<div className="ai-connection-test-result is-error"><AiErrorDetails info={testDiagnostic}/></div>:<p role={testResult.ok?'status':'alert'} className={`ai-connection-test-result${testResult.ok?'':' is-error'}`}>{testResult.ok?`연결 성공 · 모델 응답 확인 (${(testResult.elapsedMs/1000).toFixed(1)}초)${dirty?' · 저장 필요':''}`:`연결 확인 실패 · ${testMessages[testResult.code]}`}</p>)}
      <div className="ai-connection-status">{busy&&<p role="status">접속 설정 처리 중…</p>}{notice&&<p role="status">{notice}</p>}{blocked&&<p className="caption">다른 변경 사항 먼저 처리</p>}{error&&<Alert variant="destructive"><AlertTitle>AI 접속 설정 확인 필요</AlertTitle><AlertDescription>{error}{!summary&&<Button type="button" variant="outline" size="sm" className="ai-connection-retry" disabled={busy} onClick={()=>setRetry(value=>value+1)}>다시 읽기</Button>}</AlertDescription></Alert>}</div>
      <Dialog open={confirm!==null} onOpenChange={open=>{if(!open)setConfirm(null)}}><DialogContent className="ai-connection-confirm" aria-describedby={undefined} onCloseAutoFocus={event=>{event.preventDefault();confirmFocus.current?.focus()}}><DialogHeader><DialogTitle>{confirm==='remove'?'AI 접속 설정 삭제':'AI 접속 설정 저장'}</DialogTitle></DialogHeader><DialogFooter><Button variant="outline" onClick={()=>setConfirm(null)}>취소</Button><Button variant={confirm==='remove'?'destructive':'default'} onClick={()=>void update()}>{confirm==='remove'?'삭제하고 재시작':'저장하고 재시작'}</Button></DialogFooter></DialogContent></Dialog>
    </>}
  </Card>
}

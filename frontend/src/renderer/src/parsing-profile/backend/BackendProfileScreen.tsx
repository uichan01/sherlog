import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiParsingProfile } from '../../../../shared/api-types.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import { AnalysisSteps } from '../../components/AnalysisSteps'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Alert, AlertDescription, AlertTitle } from '../../components/ui/alert'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { BackendProfileModel, type BackendReadingSelection, type StatusFilter } from './model.ts'
import { ValidationReport } from './ValidationReport'
import './style.css'

interface Editor { editing:boolean; name:string; version:number; rules:string; original:ApiParsingProfile|null }
export function BackendProfileScreen({logs,api,onBack,onSubmit}:{logs:LogSelection;api:BackendApi;onBack:()=>void;onSubmit?:(value:BackendReadingSelection)=>void}) {
  const [model]=useState(()=>new BackendProfileModel(api,logs)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [editor,setEditor]=useState<Editor|null>(null),[editorError,setEditorError]=useState(''),[confirmed,setConfirmed]=useState(false),[approveOpen,setApproveOpen]=useState(false)
  const focusReturn=useRef<HTMLButtonElement|null>(null),busy=model.busy(),record=state.record,validation=state.live||record?.validation
  useEffect(()=>{void model.load();return model.dispose},[model])
  useEffect(()=>setConfirmed(false),[state.record,state.live,state.fresh,state.allowAlarm,state.warningsAccepted])
  function edit(mode:'new'|'edit'|'copy',button:HTMLButtonElement){if(busy)return;focusReturn.current=button;setEditorError('');setEditor({editing:mode==='edit',name:mode==='new'?'':record?.profile.name||'',version:mode==='copy'?(record?.profile.version||0)+1:mode==='edit'?record!.profile.version:1,rules:JSON.stringify(mode==='new'?[]:record?.profile.log_types||[],null,2),original:mode==='new'?null:structuredClone(record!.profile)})}
  async function save(){if(!editor)return;setEditorError('');try{
    const rules:unknown=JSON.parse(editor.rules);if(!Array.isArray(rules)||!rules.length)throw Error('로그 종류별 규칙 JSON 배열을 1개 이상 입력해 주세요.')
    if(!editor.name.trim()||!Number.isSafeInteger(editor.version)||editor.version<1)throw Error('프로파일 이름과 1 이상의 정수 버전을 입력해 주세요.')
    const profile={...(editor.original||{}),name:editor.name.trim(),version:editor.version,status:'draft',source:editor.editing?editor.original!.source:'manual',log_types:rules} as ApiParsingProfile
    if(await model.save(profile,editor.editing))setEditor(null)
  }catch(error){setEditorError(error instanceof SyntaxError?'규칙 JSON 문법을 확인해 주세요.':error instanceof Error?error.message:'규칙을 확인해 주세요.')}}
  return <main className="selection-main backend-profile-main">
    <h1 className="title-1" tabIndex={-1}>새 분석 · 읽는 방법</h1><AnalysisSteps current={2} logLabel={`${logs.date} · ${logs.moduleId}`} profileLabel={record?`${record.profile.name} v${record.profile.version}`:undefined}/>
    <Alert role="note"><AlertTitle>실제 프로파일과 표본 검증이에요</AlertTitle><AlertDescription>서버 규칙을 조회·수동 편집하고 종류별 파일의 앞 200행 이내 표본을 검사해요. 전체 파싱·AI 생성·분석 실행은 호출하지 않아요. 현재 선택: {logs.moduleId} · {logs.date}</AlertDescription></Alert>
    <Card className="selection-panel backend-profile-panel"><div className="backend-profile-toolbar"><h2 className="title-3">파싱 프로파일</h2><label>승인 상태<select aria-label="프로파일 승인 상태" value={state.filter} disabled={busy||state.listing} onChange={event=>void model.filter(event.target.value as StatusFilter)}><option value="">전체</option><option value="draft">초안</option><option value="validated">검증됨</option><option value="approved">승인됨</option></select></label><Button variant="outline" disabled={busy||state.listing} onClick={()=>void model.load()}>프로파일 목록 다시 조회</Button><Button variant="outline" disabled={busy} onClick={event=>edit('new',event.currentTarget)}>수동 프로파일 등록</Button><Button variant="outline" disabled>AI 자동 생성 · 미연결</Button></div>
      {state.listing&&<p role="status">실제 프로파일 목록을 조회하고 있어요…</p>}{state.listError&&<p role="alert">{state.listError}</p>}
      {state.page&&!state.page.items.length&&<p role="status">이 상태의 프로파일이 없어요. 수동 프로파일을 등록하거나 상태 필터를 바꿔 주세요.</p>}
      <div className="backend-profile-scroll"><table className="sl-table" aria-label="실제 프로파일 목록"><thead><tr><th>프로파일</th><th>버전</th><th>상태</th><th>출처</th><th>로그 종류</th><th>선택</th></tr></thead><tbody>{state.page?.items.map(row=><tr key={row.profile_version} aria-selected={state.selectedId===row.profile_version}><th scope="row">{row.name}</th><td>{row.version}</td><td>{row.status}</td><td>{row.source}</td><td>{row.log_types.join(' · ')}</td><td><Button variant="outline" size="sm" disabled={busy} aria-label={`${row.name} v${row.version} 선택`} onClick={()=>void model.select(row.profile_version)}>선택</Button></td></tr>)}</tbody></table></div>
      <div className="backend-profile-toolbar"><Button variant="outline" disabled={busy||state.listing||!state.page?.page.previous_cursor} onClick={()=>void model.load(state.page!.page.previous_cursor!)}>이전 프로파일 페이지</Button><Button variant="outline" disabled={busy||state.listing||!state.page?.page.next_cursor} onClick={()=>void model.load(state.page!.page.next_cursor!)}>다음 프로파일 페이지</Button></div>
    </Card>
    {state.error&&<Alert variant="destructive" role="alert"><AlertTitle>프로파일 요청 실패</AlertTitle><AlertDescription>{state.error}</AlertDescription></Alert>}
    {state.loading&&<p role="status">프로파일 상세를 조회하고 있어요…</p>}
    {state.selectedId&&<Button variant="outline" disabled={busy} onClick={()=>void model.select(state.selectedId)}>선택 프로파일 새로 조회</Button>}
    {record&&<Card className="selection-panel backend-profile-panel"><div className="backend-profile-toolbar"><h2 className="title-3">{record.profile.name} v{record.profile.version} · {record.profile.status}</h2><span className="caption">ID: {record.profile_version}</span><Button variant="outline" disabled={busy||state.conflict||record.profile.status==='approved'} onClick={event=>edit('edit',event.currentTarget)}>초안 규칙 편집</Button><Button variant="outline" disabled={busy} onClick={event=>edit('copy',event.currentTarget)}>새 버전으로 복사</Button></div>
      <details><summary>현재 저장된 파싱 규칙 보기</summary><pre>{JSON.stringify(record.profile,null,2)}</pre></details>
      <p className="caption">검증은 서버 설정에 저장된 PM/알람 루트를 사용해요. 경로 변경은 분석 설정과 로그 선택에서 다시 진행해 주세요.</p>
      <label className="sl-check"><input type="checkbox" checked={state.allowAlarm} disabled={busy} onChange={event=>model.allowAlarm(event.target.checked)}/>Alarm을 읽지 못한 경우 제외하고 검증하는 것에 동의해요</label>
      <div className="backend-profile-toolbar"><Button disabled={busy||state.conflict} onClick={()=>void model.validate()}>{state.working?'요청 처리 중…':'현재 파일 표본 검증'}</Button><Button variant="outline" disabled={Boolean(model.approvalReason())} onClick={()=>setApproveOpen(true)}>프로파일 승인</Button><span role="status" className="caption">{model.approvalReason()||'검증 결과를 확인한 뒤 승인할 수 있어요.'}</span></div>
      {validation&&<ValidationReport value={validation} fresh={state.fresh}/>}
      {state.live?.warnings.length? <label className="sl-check"><input type="checkbox" checked={state.warningsAccepted} disabled={busy||!state.fresh} onChange={event=>model.acceptWarnings(event.target.checked)}/>반환된 검증 경고를 확인했어요</label>:null}
    </Card>}
    <p role="status">{state.notice}</p>
    <footer className="selection-footer"><Button variant="outline" disabled={busy} onClick={onBack}>이전 · 로그 선택</Button><p className="caption">승인과 현재 표본 검증 후 읽는 방법 선택을 확인해요. 선택 확인 후 실제 작업 접수 준비로 이동할 수 있어요. 정상 기준 비교·통합 실행은 미연결이에요.</p><Button disabled={!model.selection()} onClick={()=>setConfirmed(true)}>읽는 방법 선택 확인</Button></footer>
    {confirmed&&model.selection()&&<Card className="selection-panel" role="region" aria-label="실제 읽는 방법 선택"><h2 className="title-3">실제 승인 프로파일 선택을 확인했어요</h2><p>{logs.moduleId} · {logs.date} · {record?.profile_version}</p><p>표본 검증과 승인 결과를 확인했어요. 전체 파싱·정상 기준·분석 작업은 시작하지 않았어요.</p><Button variant="outline" disabled={!onSubmit||!model.selection()} onClick={()=>{const selected=model.selection();if(selected)onSubmit?.(selected)}}>실제 작업 접수 준비</Button></Card>}
    <Dialog open={Boolean(editor)} onOpenChange={open=>{if(!open&&!state.working)setEditor(null)}}><DialogContent className="backend-profile-dialog" showCloseButton={!state.working} onCloseAutoFocus={event=>{event.preventDefault();focusReturn.current?.focus()}}><DialogHeader><DialogTitle>{editor?.editing?'실제 초안 규칙 편집':'수동 프로파일 등록'}</DialogTitle><DialogDescription>담당자가 작성한 DATA 규칙을 종류별 JSON 배열로 입력해요. 서버가 형식과 정규식을 검사해요. 저장은 초안이며 자동 승인·AI 생성은 하지 않아요. 초안 변경 시 기존 검증은 무효가 돼요.</DialogDescription></DialogHeader>
      {editor&&<><label>프로파일 이름<input aria-label="수동 프로파일 이름" value={editor.name} disabled={state.working||editor.editing} onChange={event=>setEditor({...editor,name:event.target.value})}/></label><label>버전<input aria-label="수동 프로파일 버전" type="number" min={1} step={1} value={Number.isFinite(editor.version)?editor.version:''} disabled={state.working||editor.editing} onChange={event=>setEditor({...editor,version:event.target.valueAsNumber})}/></label><label>로그 종류별 규칙 JSON<textarea aria-label="로그 종류별 규칙 JSON" spellCheck={false} value={editor.rules} disabled={state.working} onChange={event=>setEditor({...editor,rules:event.target.value})}/></label><p className="caption">각 항목은 log_type, file_patterns, header(regex/ts_format), rules(id/regex/template/event_type)를 포함해요. 선택 필드도 조회값 그대로 보존해요. 정규식은 브라우저에서 실행하지 않아요.</p></>}
      {(editorError||state.error)&&<p role="alert">{editorError||state.error}</p>}<DialogFooter><Button variant="outline" disabled={state.working} onClick={()=>setEditor(null)}>편집 취소</Button><Button disabled={state.working||state.conflict} onClick={()=>void save()}>{state.working?'저장 중…':'서버에 초안 저장'}</Button></DialogFooter>
    </DialogContent></Dialog>
    <Dialog open={approveOpen} onOpenChange={open=>{if(!state.working)setApproveOpen(open)}}><DialogContent className="backend-profile-dialog"><DialogHeader><DialogTitle>검증한 프로파일 승인</DialogTitle><DialogDescription>현재 모듈·날짜의 표본과 경고를 확인한 규칙을 승인해 저장해요. 승인된 규칙은 수정할 수 없고 새 버전으로만 변경할 수 있어요.</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={state.working} onClick={()=>setApproveOpen(false)}>승인 취소</Button><Button disabled={Boolean(model.approvalReason())} onClick={async()=>{await model.approve();setApproveOpen(false)}}>검증 결과 승인</Button></DialogFooter></DialogContent></Dialog>
  </main>
}

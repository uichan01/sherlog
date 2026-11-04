import { SherlogSelect } from '../../components/ui/select'
import { AnalysisFooter } from '../../components/AnalysisWizard'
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
import { ValidationSummary } from './ValidationSummary'
import { ProposalDialog } from './ProposalDialog'
import { BackendProfileReview } from './BackendProfileReview'
import { Badge } from '../../components/ui/badge'
import { SelectableTableRow } from '../../components/ui/selectable-table-row'
import '../style.css'
import '../layout.css'
import './style.css'

interface Editor { editing:boolean; name:string; version:number; rules:string; original:ApiParsingProfile|null }
export function BackendProfileScreen({logs,api,onBack,onSubmit}:{logs:LogSelection;api:BackendApi;onBack:()=>void;onSubmit?:(value:BackendReadingSelection)=>void}) {
  const [model]=useState(()=>new BackendProfileModel(api,logs)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [editor,setEditor]=useState<Editor|null>(null),[editorError,setEditorError]=useState(''),[approveOpen,setApproveOpen]=useState(false)
  const [chooserOpen,setChooserOpen]=useState(false)
  const [proposal,setProposal]=useState<{name:string;version:number;instructions:string}|null>(null),[reviewOpen,setReviewOpen]=useState(false)
  const chooserButton=useRef<HTMLButtonElement|null>(null)
  const focusReturn=useRef<HTMLButtonElement|null>(null),busy=model.busy(),record=state.record,validation=state.live||record?.validation
  useEffect(()=>{void model.load();return model.dispose},[model])
  const nextReason = busy ? '요청을 처리하고 있어요.' : !record ? '사용할 프로파일을 선택하거나 등록해 주세요.' : !state.fresh ? '현재 날짜·모듈로 표본을 검증해 주세요.' : record.profile.status !== 'approved' ? '표본 검증과 경고를 확인한 뒤 프로파일을 승인해 주세요.' : !model.selection() ? '필수 로그 검증과 경고 확인·Alarm 수락 조건을 확인해 주세요.' : '승인한 프로파일과 표본 검증을 확인했어요. 다음은 선택적인 비교 기준이에요.'
  function edit(mode:'new'|'edit'|'copy',button:HTMLButtonElement){if(busy)return;focusReturn.current=button;setChooserOpen(false);setEditorError('');setEditor({editing:mode==='edit',name:mode==='new'?'':record?.profile.name||'',version:mode==='copy'?(record?.profile.version||0)+1:mode==='edit'?record!.profile.version:1,rules:JSON.stringify(mode==='new'?[]:record?.profile.log_types||[],null,2),original:mode==='new'?null:structuredClone(record!.profile)})}
  async function save(){if(!editor)return;setEditorError('');try{
    const rules:unknown=JSON.parse(editor.rules);if(!Array.isArray(rules)||!rules.length)throw Error('로그 종류별 규칙 JSON 배열을 1개 이상 입력해 주세요.')
    if(!editor.name.trim()||!Number.isSafeInteger(editor.version)||editor.version<1)throw Error('프로파일 이름과 1 이상의 정수 버전을 입력해 주세요.')
    const profile={...(editor.original||{}),name:editor.name.trim(),version:editor.version,status:'draft',source:editor.editing?editor.original!.source:'manual',log_types:rules} as ApiParsingProfile
    if(await model.save(profile,editor.editing)){setEditor(null);setChooserOpen(false)}
  }catch(error){setEditorError(error instanceof SyntaxError?'규칙 JSON 문법을 확인해 주세요.':error instanceof Error?error.message:'규칙을 확인해 주세요.')}}
  const startProposal=()=>{setChooserOpen(false);setProposal({name:'',version:1,instructions:''})}
  const proposalDialog=proposal&&<ProposalDialog api={api} logs={logs} {...proposal} onClose={()=>setProposal(null)} onCreated={async id=>{await model.select(id);if(model.snapshot().record?.profile_version!==id)throw Error('저장된 후보를 열지 못했어요. 프로파일 목록에서 다시 선택해 주세요.');await model.load();setChooserOpen(false);setProposal(null);setReviewOpen(true)}}/>
  if(reviewOpen)return <main className="selection-main profile-main backend-profile-main reading-main"><h1 className="title-1" tabIndex={-1}>프로파일 검토</h1><AnalysisSteps current={2} logLabel={`${logs.date} · ${logs.moduleId}`} profileLabel={record?`${record.profile.name} v${record.profile.version}`:undefined}/><BackendProfileReview model={model} onBack={()=>setReviewOpen(false)} onRepropose={instructions=>{if(record)setProposal({name:record.profile.name,version:record.profile.version+1,instructions})}}/>{proposalDialog}</main>
  return <main className="selection-main profile-main backend-profile-main reading-main">
    <h1 className="title-1" tabIndex={-1}>새 분석 · 읽는 방법</h1><AnalysisSteps current={2} logLabel={`${logs.date} · ${logs.moduleId}`} profileLabel={record?`${record.profile.name} v${record.profile.version}`:undefined}/>
    <Alert role="note" className="selection-preview backend-profile-disclosure"><AlertTitle>실제 저장 프로파일을 확인해요</AlertTitle><AlertDescription>선택한 로그와 서버에 저장된 프로파일로 표본을 검증해요. 승인·AI 제안·경고 확인은 실제 API 상태를 그대로 사용해요.</AlertDescription></Alert>
    <Card className="selection-panel backend-profile-panel profile-panel profile-reading-card">
      <div className="profile-reading-heading reading-panel-heading"><h2 className="title-3">파싱 프로파일</h2><span className="caption profile-path mono-2" title={logs.resolvedPath}>{logs.resolvedPath} · 로그 파일 {logs.summary.file_count}개</span></div>
      <div className="profile-reading-content reading-panel-body">
        <div className="profile-current-selection profile-selection-row"><div className="profile-selection-copy"><span className="profile-selection-eyebrow">선택한 프로파일</span>{record ? <strong className="profile-selected-name">{record.profile.name} <span>v{record.profile.version}</span></strong> : <strong>{state.loading || state.listing ? '불러오는 중…' : '선택 전'}</strong>}<span className="profile-selection-meta">{record?.profile.log_types.map(item=>item.log_type).join(' · ')||'Sequence · Submodule · Alarm'}</span></div>
          <Badge variant="outline" className={`profile-status is-${record?.profile.status||'empty'}`}>{record ? ({draft:'초안',validated:'검증됨',approved:'승인됨'}[record.profile.status] || record.profile.status) : '선택 필요'}</Badge>
          <Button ref={chooserButton} variant="outline" disabled={busy} onClick={()=>setChooserOpen(true)}>프로파일 선택</Button>
        </div>
        {!record && !state.loading && !state.listing && <div className="profile-empty-state"><p>{state.page?.items.length ? '프로파일을 선택해 주세요.' : '등록된 프로파일이 없어요.'}</p><Button aria-label="AI로 새 프로파일 만들기" disabled={busy} onClick={startProposal}>AI 프로파일 생성</Button><Button aria-label="수동 프로파일 등록" variant="outline" disabled={busy} onClick={event=>edit('new',event.currentTarget)}>수동 등록</Button></div>}
        {state.listError && !chooserOpen && <p role="alert">{state.listError} 프로파일 선택에서 다시 조회해 주세요.</p>}
        {state.error && <Alert variant="destructive" role="alert"><AlertTitle>프로파일 요청 실패</AlertTitle><AlertDescription>{state.error}</AlertDescription></Alert>}
        {record?.profile.source==='llm'&&<Button variant="outline" disabled={busy} onClick={()=>setReviewOpen(true)}>AI 후보 검토</Button>}
        <ValidationSummary value={validation||null} fresh={state.fresh}/>
        {record && <>
          <div className="profile-alarm-option"><label className="sl-check"><input type="checkbox" checked={state.allowAlarm} disabled={busy} onChange={event=>model.allowAlarm(event.target.checked)}/>Alarm을 읽지 못한 경우 제외하고 검증하는 것에 동의해요</label>{validation?.roots.alarm && <p className="caption profile-alarm-path">알람 경로: {validation.roots.alarm.path_template.replaceAll('{날짜}',logs.date)}</p>}</div>
          {state.live?.warnings.length ? <label className="sl-check"><input type="checkbox" checked={state.warningsAccepted} disabled={busy||!state.fresh} onChange={event=>model.acceptWarnings(event.target.checked)}/>반환된 검증 경고를 확인했어요</label> : null}
          <div className="backend-profile-toolbar profile-reading-actions"><Button variant={state.fresh?'outline':'default'} disabled={busy||state.conflict} onClick={()=>void model.validate()}>{state.working?'확인 중…':'현재 파일 표본 검증'}</Button>{record.profile.status!=='approved' && <><Button variant={model.approvalReason()?'outline':'default'} disabled={Boolean(model.approvalReason())} onClick={()=>setApproveOpen(true)}>프로파일 승인</Button><span className="caption">{model.approvalReason()||'검사 결과를 확인했으면 승인해 주세요.'}</span></>}</div>
          <details className="profile-management-details"><summary>프로파일 관리 · 규칙 보기</summary><div className="backend-profile-toolbar"><Button variant="outline" disabled={busy||state.conflict||record.profile.status==='approved'} onClick={event=>edit('edit',event.currentTarget)}>초안 규칙 편집</Button><Button variant="outline" disabled={busy} onClick={event=>edit('copy',event.currentTarget)}>새 버전으로 복사</Button><Button variant="outline" disabled={busy} onClick={()=>void model.select(state.selectedId)}>선택 프로파일 새로 조회</Button></div><p role="status" className="caption">{state.notice}</p><p className="caption">프로파일 ID: {record.profile_version}</p><details><summary>현재 저장된 파싱 규칙 보기</summary><pre>{JSON.stringify(record.profile,null,2)}</pre></details></details>
        </>}
      </div>
    </Card>
    <Dialog open={chooserOpen} onOpenChange={open=>{if(!state.working)setChooserOpen(open)}}><DialogContent className="backend-profile-dialog profile-picker-dialog" onCloseAutoFocus={event=>{event.preventDefault();chooserButton.current?.focus()}}><DialogHeader><DialogTitle>프로파일 선택</DialogTitle><DialogDescription>사용할 프로파일을 선택하세요.</DialogDescription></DialogHeader>
      <div className="backend-profile-toolbar"><label>승인 상태<SherlogSelect aria-label="프로파일 승인 상태" value={state.filter} disabled={busy||state.listing} onChange={event=>void model.filter(event.target.value as StatusFilter)}><option value="">전체</option><option value="draft">초안</option><option value="validated">검증됨</option><option value="approved">승인됨</option></SherlogSelect></label><Button aria-label="프로파일 목록 다시 조회" variant="outline" disabled={busy||state.listing} onClick={()=>void model.load()}>새로고침</Button></div>
      {state.listing&&<p role="status">프로파일을 불러오고 있어요…</p>}{(state.listError||state.error)&&<p role="alert">{state.listError||state.error}</p>}
      {state.page&&!state.page.items.length&&<div className="profile-picker-empty"><p role="status">조건에 맞는 프로파일이 없습니다.</p><div><Button aria-label="AI로 새 프로파일 만들기" disabled={busy} onClick={startProposal}>AI 프로파일 생성</Button><Button aria-label="수동 프로파일 등록" variant="outline" disabled={busy} onClick={event=>edit('new',event.currentTarget)}>수동 등록</Button></div></div>}
      <div className="backend-profile-scroll profile-table-scroll"><table className="sl-table profile-results" aria-label="실제 프로파일 목록"><thead><tr><th>프로파일</th><th>버전</th><th>상태</th><th>로그 종류</th><th>선택</th></tr></thead><tbody>{state.page?.items.map(row=>{const select=async()=>{await model.select(row.profile_version);if(model.snapshot().record?.profile_version===row.profile_version)setChooserOpen(false)};return <SelectableTableRow key={row.profile_version} aria-selected={state.selectedId===row.profile_version} disabled={busy} onSelect={()=>void select()}><th scope="row">{row.name}</th><td>{row.version}</td><td>{{draft:'초안',validated:'검증됨',approved:'승인됨'}[row.status]||row.status}</td><td>{row.log_types.join(' · ')}</td><td><Button variant="outline" size="sm" disabled={busy} aria-label={`${row.name} v${row.version} 선택`} onClick={()=>void select()}>선택</Button></td></SelectableTableRow>})}</tbody></table></div>
      {state.page?.items.length?<details className="profile-picker-create"><summary>새 프로파일 추가</summary><div><Button aria-label="AI로 새 프로파일 만들기" disabled={busy} onClick={startProposal}>AI 프로파일 생성</Button><Button aria-label="수동 프로파일 등록" variant="outline" disabled={busy} onClick={event=>edit('new',event.currentTarget)}>수동 등록</Button></div></details>:null}
      <DialogFooter><Button aria-label="이전 프로파일 페이지" variant="outline" disabled={busy||state.listing||!state.page?.page.previous_cursor} onClick={()=>void model.load(state.page!.page.previous_cursor!)}>이전</Button><Button aria-label="다음 프로파일 페이지" variant="outline" disabled={busy||state.listing||!state.page?.page.next_cursor} onClick={()=>void model.load(state.page!.page.next_cursor!)}>다음</Button><Button variant="outline" disabled={busy} onClick={()=>setChooserOpen(false)}>닫기</Button></DialogFooter>
    </DialogContent></Dialog>
    <AnalysisFooter className="selection-footer profile-footer wizard-navigation-footer"><span className="profile-footer-rule" aria-hidden="true"><span /></span><Button variant="secondary" size="lg" aria-label="이전 · 로그 선택" disabled={busy} onClick={onBack}>이전</Button>{(!onSubmit||!model.selection())&&<p id="actual-profile-next-reason" className="caption" role="status">{nextReason}</p>}<Button size="lg" aria-label="다음 · 비교 기준" aria-describedby={!onSubmit||!model.selection()?'actual-profile-next-reason':undefined} disabled={!onSubmit||!model.selection()} onClick={()=>{const selected=model.selection();if(selected)onSubmit?.(selected)}}>다음</Button></AnalysisFooter>
    <Dialog open={Boolean(editor)} onOpenChange={open=>{if(!open&&!state.working)setEditor(null)}}><DialogContent className="backend-profile-dialog" showCloseButton={!state.working} onCloseAutoFocus={event=>{event.preventDefault();if(focusReturn.current?.getClientRects().length)focusReturn.current.focus();else chooserButton.current?.focus()}}><DialogHeader><DialogTitle>{editor?.editing?'실제 초안 규칙 편집':'수동 프로파일 등록'}</DialogTitle><DialogDescription>담당자가 작성한 DATA 규칙을 종류별 JSON 배열로 입력해요. 서버가 형식과 정규식을 검사해요. 저장은 초안이며 자동 승인·AI 생성은 하지 않아요. 초안 변경 시 기존 검증은 무효가 돼요.</DialogDescription></DialogHeader>
      {editor&&<><label>프로파일 이름<input aria-label="수동 프로파일 이름" value={editor.name} disabled={state.working||editor.editing} onChange={event=>setEditor({...editor,name:event.target.value})}/></label><label>버전<input aria-label="수동 프로파일 버전" type="number" min={1} step={1} value={Number.isFinite(editor.version)?editor.version:''} disabled={state.working||editor.editing} onChange={event=>setEditor({...editor,version:event.target.valueAsNumber})}/></label><label>로그 종류별 규칙 JSON<textarea aria-label="로그 종류별 규칙 JSON" spellCheck={false} value={editor.rules} disabled={state.working} onChange={event=>setEditor({...editor,rules:event.target.value})}/></label><p className="caption">각 항목은 log_type, file_patterns, header(regex/ts_format), rules(id/regex/template/event_type)를 포함해요. 선택 필드도 조회값 그대로 보존해요. 정규식은 브라우저에서 실행하지 않아요.</p></>}
      {(editorError||state.error)&&<p role="alert">{editorError||state.error}</p>}<DialogFooter><Button variant="outline" disabled={state.working} onClick={()=>setEditor(null)}>편집 취소</Button><Button disabled={state.working||state.conflict} onClick={()=>void save()}>{state.working?'저장 중…':'서버에 초안 저장'}</Button></DialogFooter>
    </DialogContent></Dialog>
    {proposalDialog}
    <Dialog open={approveOpen} onOpenChange={open=>{if(!state.working)setApproveOpen(open)}}><DialogContent className="backend-profile-dialog"><DialogHeader><DialogTitle>검증한 프로파일 승인</DialogTitle><DialogDescription>현재 모듈·날짜의 표본과 경고를 확인한 규칙을 승인해 저장해요. 승인된 규칙은 수정할 수 없고 새 버전으로만 변경할 수 있어요.</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={state.working} onClick={()=>setApproveOpen(false)}>승인 취소</Button><Button disabled={Boolean(model.approvalReason())} onClick={async()=>{await model.approve();setApproveOpen(false)}}>검증 결과 승인</Button></DialogFooter></DialogContent></Dialog>
  </main>
}

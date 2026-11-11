import { SherlogSelect } from '../../components/ui/select'
import { FileTextIcon, ArrowLeftRightIcon, CircleAlertIcon, ArrowRightIcon, CheckIcon, Trash2Icon, SparklesIcon } from 'lucide-react'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiParsingProfile, ApiProfileSummary } from '../../../../shared/api-types.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import { AnalysisSteps } from '../../components/AnalysisSteps'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Alert, AlertDescription, AlertTitle } from '../../components/ui/alert'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { BackendProfileModel, type BackendReadingSelection, type StatusFilter } from './model.ts'
import { ValidationSummary, profileWarningLabel } from './ValidationSummary'
import { Elapsed, ProposalDialog } from './ProposalDialog'
import { forgetProposal, keptProposal } from './proposalModel.ts'
import { BackendProfileReview } from './BackendProfileReview'
import { AiProfileSetupDialog } from './AiProfileSetupDialog'
import { ProfileAiSetupModel } from './aiSetupModel.ts'
import { Badge } from '../../components/ui/badge'
import { SelectableTableRow } from '../../components/ui/selectable-table-row'
import '../style.css'
import '../layout.css'
import './style.css'

interface Editor { editing:boolean; name:string; version:number; rules:string; original:ApiParsingProfile|null }
const noSubscription=()=>()=>{},noSnapshot=()=>null
export function BackendProfileScreen({logs,api,onBack,onSubmit,onBackground}:{logs:LogSelection;api:BackendApi;onBack:()=>void;onSubmit?:(value:BackendReadingSelection)=>void;onBackground?:()=>void}) {
  const [model]=useState(()=>new BackendProfileModel(api,logs)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [aiSetup]=useState(()=>new ProfileAiSetupModel(api,window.sherlog?.aiConnection));useSyncExternalStore(aiSetup.subscribe,aiSetup.snapshot)
  const [aiSetupOpen,setAiSetupOpen]=useState(false),aiCreateButton=useRef<HTMLButtonElement|null>(null)
  const pendingProposal=useRef({name:'',version:1,instructions:''})
  const aiSetupFocus=useRef<HTMLButtonElement|null>(null),aiSetupContinuing=useRef(false)
  useEffect(()=>{aiSetup.activate();return aiSetup.dispose},[aiSetup])
  const [editor,setEditor]=useState<Editor|null>(null),[editorError,setEditorError]=useState(''),[approveOpen,setApproveOpen]=useState(false)
  const [chooserOpen,setChooserOpen]=useState(false),[removal,setRemoval]=useState<{row:ApiProfileSummary;error:string}|null>(null)
  const [importError,setImportError]=useState(''),importInput=useRef<HTMLInputElement|null>(null)
  const [confirmation,setConfirmation]=useState<'alarm'|'warnings'|null>(null)
  const [proposal,setProposal]=useState<{name:string;version:number;instructions:string}|null>(null),[reviewOpen,setReviewOpen]=useState(false)
  const chooserButton=useRef<HTMLButtonElement|null>(null),refreshButton=useRef<HTMLButtonElement|null>(null),removeButton=useRef<HTMLButtonElement|null>(null)
  const focusReturn=useRef<HTMLButtonElement|null>(null),busy=model.busy()||aiSetup.busy(),record=state.record,validation=state.live||record?.validation
  const alarmReport=state.live?.report.log_types.find(item=>item.log_type==='alarm')
  const alarmUnavailable=!alarmReport||alarmReport.verdict==='none'||Object.keys(alarmReport.failed_files||{}).length>0
  const unknownFiles=state.live?.report.unknown_files||[]
  const alarmChoiceNeeded=!state.allowAlarm&&alarmUnavailable
  const warningsNeeded=Boolean(state.live?.warnings.length)&&!state.warningsAccepted
  const missingRequired=['sequence','submodule'].filter(kind=>{const row=state.live?.report.log_types.find(item=>item.log_type===kind);return !row||row.verdict==='none'})
  const unreadableRequired=missingRequired.filter(kind=>Object.keys(state.live?.report.log_types.find(item=>item.log_type===kind)?.failed_files||{}).length)
  // -395: the confirm/approve dialogs often close after their button is gone or disabled (approved, re-checking); land on the next usable control, else the wizard title as the wizard does (the h1 is hidden there)
  const dialogReturn=useRef<HTMLElement|null>(null),nextButton=useRef<HTMLButtonElement|null>(null),title=useRef<HTMLHeadingElement|null>(null)
  const restoreFocus=(event:Event)=>{event.preventDefault();const usable=(node:HTMLElement|null)=>node?.isConnected&&!(node as HTMLButtonElement).disabled?node:null;(usable(dialogReturn.current)||usable(nextButton.current)||document.getElementById('wizard-title')||title.current)?.focus()}
  // -531: dispose drops replies in flight, so also forget the -502 adoption below; otherwise React StrictMode's
  // mount → cleanup → mount (dev) drops the adopting select and never resends it, leaving ② on '불러오는 중'
  useEffect(()=>{void model.load();return()=>{model.dispose();adopted.current=null}},[model])
  // -313: a proposal keeps running after its dialog closes; its progress or result shows here
  const kept=keptProposal(logs),keptState=useSyncExternalStore(kept?.subscribe??noSubscription,kept?.snapshot??noSnapshot)
  // -502: pressing AI 생성 means going on with that profile, so the running one stands as the selection and '다음' waits.
  // Picking another profile (선택·수동 등록) releases it: the run goes on and its card stays, the picked profile decides '다음'
  const [released,setReleased]=useState<number|null>(null),adopted=useRef<number|null>(null)
  const pendingAi=Boolean(keptState?.working&&keptState.startedAt!==null&&keptState.startedAt!==released)
  const release=()=>{if(keptState?.working)setReleased(keptState.startedAt)}
  // when the run it waited for saves a profile, select it once; a failed run leaves the earlier selection as it was
  useEffect(()=>{const run=keptState?.startedAt??null;if(!keptState||keptState.working||!keptState.created||run===null||run===released||adopted.current===run||state.working||state.loading)return;adopted.current=run;if(state.record?.profile_version!==keptState.created)void model.select(keptState.created)},[keptState,released,state.working,state.loading,state.record,model])
  const nextReason = pendingAi ? 'AI 프로파일 생성 중' : busy ? '요청 처리 중' : !record ? '프로파일 선택 필요' : !state.fresh ? '표본 검증 필요' : record.profile.status !== 'approved' ? '프로파일 승인 필요' : !model.selection() ? alarmUnavailable&&!state.allowAlarm ? '알람 로그 읽기 실패' : '필수 로그 검증 필요' : '승인·검증 완료'
  const editorAlert=useRef<HTMLDivElement|null>(null)
  useEffect(()=>{if(editor&&(editorError||state.manualError))editorAlert.current?.focus()},[editorError,state.manualError])
  function edit(mode:'new'|'edit'|'copy',button:HTMLButtonElement){if(busy)return;focusReturn.current=button;setChooserOpen(false);setEditorError('');model.clearManualError();setEditor({editing:mode==='edit',name:mode==='new'?'':record?.profile.name||'',version:mode==='copy'?(record?.profile.version||0)+1:mode==='edit'?record!.profile.version:1,rules:JSON.stringify(mode==='new'?[]:record?.profile.log_types||[],null,2),original:mode==='new'?null:structuredClone(record!.profile)})}
  // -555: profile.json (and optionally report.json) from the Windows 7 tool; the API decides whether it is a valid AI draft
  async function importFiles(files:FileList|null){
    setImportError('');if(!files?.length)return  // a check started while the picker was open is reported by importTool, not dropped
    try {if([...files].some(file=>file.size>2*1024*1024))throw Error('파일이 너무 큼 (2MiB 이하)')
      const values=await Promise.all([...files].map(async file=>JSON.parse(await file.text()) as unknown))
      const objects=values.filter((value):value is Record<string,unknown>=>typeof value==='object'&&value!==null&&!Array.isArray(value))
      const profile=objects.find(value=>Array.isArray(value.log_types)),report=objects.find(value=>value!==profile&&typeof value.tool==='string')??null
      if(!profile)throw Error('profile.json 선택 필요')
      const refused=await model.importTool(profile as ApiParsingProfile,report)
      if(refused)setImportError(refused);else{release();setChooserOpen(false)}
    }catch(error){setImportError(error instanceof SyntaxError?'JSON 문법 오류':error instanceof Error?error.message:'도구 결과 확인 필요')}
    finally{if(importInput.current)importInput.current.value=''}
  }
  async function save(){if(!editor)return;setEditorError('');model.clearManualError();try{
    const rules:unknown=JSON.parse(editor.rules);if(!Array.isArray(rules)||!rules.length)throw Error('규칙 JSON 입력 필요')
    if(!editor.name.trim())throw Error('프로파일 이름 입력 필요')
    if(!Number.isSafeInteger(editor.version)||editor.version<1)throw Error('버전은 1 이상 정수')
    const profile={...(editor.original||{}),name:editor.name.trim(),version:editor.version,status:'draft',source:editor.editing?editor.original!.source:'manual',log_types:rules} as ApiParsingProfile
    const refused=editor.editing?'':await model.create(profile)
    if(refused){if(!model.snapshot().manualError)setEditorError('저장 실패')}
    else if(!editor.editing||await model.save(profile)){if(!editor.editing)release();setEditor(null);setChooserOpen(false)}
  }catch(error){setEditorError(error instanceof SyntaxError?'JSON 문법 오류':error instanceof Error?error.message:'규칙 확인 필요')}}

  async function reviewKept(id:string){await model.select(id);if(model.snapshot().record?.profile_version!==id)return;forgetProposal(logs);await model.load();setReviewOpen(true)}
  const reopenKept=()=>keptState&&setProposal({name:keptState.name,version:keptState.version,instructions:keptState.instructions})

  async function startProposal(initial={name:'',version:1,instructions:''}){if(busy||aiSetup.busy())return;aiSetupFocus.current=document.activeElement instanceof HTMLButtonElement?document.activeElement:null;aiSetupContinuing.current=false;pendingProposal.current=initial;setChooserOpen(false);if(await aiSetup.check())setProposal(initial);else setAiSetupOpen(true)}
  const aiSetupDialog=aiSetupOpen&&<AiProfileSetupDialog model={aiSetup} restoreFocus={()=>{if(!aiSetupContinuing.current)(aiSetupFocus.current?.isConnected?aiSetupFocus.current:aiCreateButton.current)?.focus()}} onClose={()=>setAiSetupOpen(false)} onContinue={async()=>{if(await aiSetup.check()){aiSetupContinuing.current=true;setAiSetupOpen(false);setProposal(pendingProposal.current)}}}/>
  const proposalDialog=proposal&&<ProposalDialog api={api} logs={logs} {...proposal} onBackground={onBackground} onClose={()=>setProposal(null)} onCreated={async id=>{await model.select(id);if(model.snapshot().record?.profile_version!==id)throw Error('후보 열기 실패');await model.load();setChooserOpen(false);setProposal(null);setReviewOpen(true)}}/>
  if(reviewOpen)return <main className="selection-main profile-main backend-profile-main reading-main"><h1 className="title-1" tabIndex={-1}>프로파일 검토</h1><AnalysisSteps current={2} logLabel={`${logs.date} · ${logs.moduleId}`} profileLabel={record?`${record.profile.name} v${record.profile.version}`:undefined}/><BackendProfileReview model={model} onBack={()=>setReviewOpen(false)} onRepropose={()=>{if(record)void startProposal({name:record.profile.name,version:record.profile.version+1,instructions:''})}}/>{proposalDialog}{aiSetupDialog}</main>
  return <main className="selection-main profile-main backend-profile-main reading-main">
    <h1 ref={title} className="title-1" tabIndex={-1}>새 분석 · 파싱 기준</h1><AnalysisSteps current={2} logLabel={`${logs.date} · ${logs.moduleId}`} profileLabel={pendingAi&&keptState?`${keptState.name} v${keptState.version} · 생성 중`:record?`${record.profile.name} v${record.profile.version}`:undefined}/>
    <Card className="selection-panel backend-profile-panel profile-panel profile-reading-card">
      <div className="profile-reading-heading reading-panel-heading"><h2 className="title-3">파싱 프로파일</h2><span className="caption profile-path mono-2" title={logs.resolvedPath}>{logs.resolvedPath} · 로그 파일 {logs.summary.file_count}개</span></div>
      <div className="profile-reading-content reading-panel-body">
        <div className="profile-current-selection profile-selection-row">
          <div className="profile-selection-copy"><span className="profile-selection-icon" aria-hidden="true"><FileTextIcon /></span><div className="profile-selection-identity"><span className="profile-selection-eyebrow">선택한 프로파일</span><div className="profile-selection-title">{pendingAi&&keptState ? <><strong className="profile-selected-name">{keptState.name}</strong><span className="profile-selected-version">버전 {keptState.version}</span></> : record ? <><strong className="profile-selected-name">{record.profile.name}</strong><span className="profile-selected-version">버전 {record.profile.version}</span></> : <strong className="profile-selected-name">{state.loading || state.listing ? '불러오는 중…' : '프로파일 선택 필요'}</strong>}<Badge variant="outline" className={`profile-status is-${pendingAi?'working':record?.profile.status||'empty'}`}>{pendingAi ? '생성 중' : record ? ({draft:'초안',validated:'검증됨',approved:'승인됨'}[record.profile.status] || record.profile.status) : '선택 필요'}</Badge></div></div></div>
          <div className="profile-selection-actions"><Button ref={aiCreateButton} size="sm" aria-label="AI로 새 프로파일 만들기" disabled={busy} onClick={()=>void startProposal()}>AI 프로파일 생성</Button><Button size="sm" aria-label="수동 프로파일 등록" variant="outline" disabled={busy} onClick={event=>edit('new',event.currentTarget)}>수동 등록</Button><Button size="sm" aria-label="Windows 7 도구 결과 가져오기" variant="outline" disabled={busy} onClick={()=>importInput.current?.click()}>도구 결과 가져오기</Button>{record?.profile.source==='llm'&&<Button variant="outline" size="sm" disabled={busy} onClick={()=>setReviewOpen(true)}>프로파일 검토</Button>}<Button ref={chooserButton} aria-label="프로파일 선택" variant="outline" size="sm" disabled={busy} onClick={()=>setChooserOpen(true)}><ArrowLeftRightIcon aria-hidden="true" />{record?'프로파일 변경':'프로파일 선택'}</Button></div>
        </div>
        {!record && !state.loading && !state.listing && <div className="profile-empty-state"><p>{state.page?.items.length ? '프로파일 선택 필요' : '등록된 프로파일이 없음'}</p></div>}

        {!proposal&&keptState?.working&&keptState.startedAt&&<section role="status" className="profile-proposal-status is-working" aria-label="AI 프로파일 생성 진행">
          <span className="profile-proposal-status-icon" aria-hidden="true"><SparklesIcon/></span>
          <div className="profile-proposal-status-copy"><strong>AI 프로파일 생성 중</strong><span>{keptState.progressStage} · {keptState.progressPercent}% · <Elapsed since={keptState.startedAt}/> 경과</span><span className="profile-proposal-progress" aria-hidden="true"><span style={{width:`${keptState.progressPercent}%`}}/></span></div>
          <Button size="sm" variant="outline" onClick={reopenKept}>진행 보기<ArrowRightIcon aria-hidden="true"/></Button>
        </section>}
        {!proposal&&keptState?.created&&<section role={keptState.failed?'alert':'status'} className={`profile-proposal-status ${keptState.failed?'is-warning':'is-ready'}`}>
          <span className="profile-proposal-status-icon" aria-hidden="true"><SparklesIcon/></span>
          <div className="profile-proposal-status-copy"><strong>{keptState.failed?'검증 확인 필요':'AI 프로파일 준비됨'}</strong><span>{keptState.name} v{keptState.version}</span></div>
          <Button size="sm" disabled={busy} onClick={()=>void reviewKept(keptState.created)}>검토<ArrowRightIcon aria-hidden="true"/></Button>
        </section>}
        {!proposal&&keptState&&!keptState.working&&!keptState.created&&keptState.failed&&<section role="alert" className="profile-proposal-status is-failed">
          <span className="profile-proposal-status-icon" aria-hidden="true"><CircleAlertIcon/></span>
          <div className="profile-proposal-status-copy"><strong>AI 프로파일 생성 실패</strong><span>{keptState.failed}</span></div>
          <Button size="sm" variant="outline" onClick={reopenKept}>오류 확인<ArrowRightIcon aria-hidden="true"/></Button>
        </section>}
        <input ref={importInput} type="file" accept=".json,application/json" multiple hidden aria-label="도구 결과 파일" tabIndex={-1} onChange={event=>void importFiles(event.currentTarget.files)}/>
        {importError && !chooserOpen && <p role="alert">{importError}</p>}
        {state.listError && !chooserOpen && <p role="alert">{state.listError} 다시 조회 필요</p>}
        {state.error && <Alert variant="destructive" role="alert"><AlertTitle>프로파일 요청 실패</AlertTitle><AlertDescription>{state.error}{record&&!busy&&!state.conflict&&<Button variant="outline" size="sm" onClick={()=>void model.validate(record.profile.source==='llm')}>표본 검사 다시 시도</Button>}</AlertDescription></Alert>}
        {!pendingAi&&<ValidationSummary value={validation||null} fresh={state.fresh}/>}
        {record && !pendingAi && <>
          {state.fresh&&state.live&&<>
            {(missingRequired.length>0||alarmChoiceNeeded||warningsNeeded)&&<section className={`profile-reading-notices${missingRequired.length?' is-blocked':''}`} aria-label="파싱 기준 확인 필요">
              <span className="profile-notice-icon"><CircleAlertIcon aria-hidden="true"/></span>
              <div className="profile-notice-copy"><strong>{missingRequired.length?'필수 로그를 읽지 못했어요':alarmChoiceNeeded?'알람 로그를 읽지 못했어요':'검사 결과를 확인해 주세요'}</strong><p id="profile-reading-action">{unreadableRequired.length?`${unreadableRequired.map(kind=>kind==='sequence'?'Sequence':'Submodule').join(', ')} 파일 열기 실패`:missingRequired.length?`${missingRequired.map(kind=>kind==='sequence'?'Sequence':'Submodule').join(', ')}에 맞는 프로파일 선택 필요`:alarmChoiceNeeded?'알람 경로 확인 또는 제외':`검증 안내 ${state.live.warnings.length}건`}</p></div>
              <div className="profile-notice-actions">{missingRequired.length>0?<>
                {warningsNeeded&&<Button variant="outline" size="sm" disabled={busy} onClick={event=>{dialogReturn.current=event.currentTarget;setConfirmation('warnings')}}>검사 내용 보기</Button>}
                <Button variant="default" size="sm" disabled={busy} aria-describedby="profile-reading-action" onClick={()=>setChooserOpen(true)}>프로파일 변경<ArrowRightIcon aria-hidden="true"/></Button>
              </>:<Button variant="default" size="sm" disabled={busy} aria-describedby="profile-reading-action" onClick={event=>{dialogReturn.current=event.currentTarget;setConfirmation(alarmChoiceNeeded?'alarm':'warnings')}}>{alarmChoiceNeeded?'알람 제외 여부 확인':'검증 내용 확인'}<ArrowRightIcon aria-hidden="true"/></Button>}</div>
            </section>}
            {state.live.allow_alarm_unavailable&&<span className="caption">알람을 제외하고 검사함</span>}
          </>}
          {record.profile.status!=='approved' && <div className="backend-profile-toolbar profile-reading-actions"><Button variant={model.approvalReason()?'outline':'default'} disabled={Boolean(model.approvalReason())} onClick={event=>{dialogReturn.current=event.currentTarget;setApproveOpen(true)}}>승인</Button>{model.approvalReason()&&<span className="caption">{model.approvalReason()}</span>}</div>}
        </>}
      </div>
    </Card>
    <Dialog open={chooserOpen} onOpenChange={open=>{if(!state.working)setChooserOpen(open)}}><DialogContent className="backend-profile-dialog profile-picker-dialog" aria-describedby={undefined} onCloseAutoFocus={event=>{event.preventDefault();chooserButton.current?.focus()}}><DialogHeader><DialogTitle>프로파일 선택</DialogTitle></DialogHeader>
      <div className="profile-picker-controls"><div className="backend-profile-toolbar"><label>상태<SherlogSelect aria-label="프로파일 승인 상태" value={state.filter} disabled={busy||state.listing} onChange={event=>void model.filter(event.target.value as StatusFilter)}><option value="">전체</option><option value="draft">초안</option><option value="validated">검증됨</option><option value="approved">승인됨</option></SherlogSelect></label><Button ref={refreshButton} aria-label="프로파일 목록 다시 조회" variant="outline" disabled={busy||state.listing} onClick={()=>void model.load()}>새로고침</Button></div>
      <div className="profile-picker-create" role="group" aria-label="새 프로파일 등록"><Button aria-label="AI로 새 프로파일 만들기" disabled={busy} onClick={()=>void startProposal()}>AI 생성</Button><Button aria-label="수동 프로파일 등록" variant="outline" disabled={busy} onClick={event=>edit('new',event.currentTarget)}>직접 등록</Button><Button aria-label="Windows 7 도구 결과 가져오기" variant="outline" disabled={busy} onClick={()=>importInput.current?.click()}>도구 결과</Button></div>{importError&&<p role="alert" className="caption">{importError}</p>}</div>
      {state.listing&&<p role="status">프로파일을 불러오고 있음…</p>}{(state.listError||state.error)&&<p role="alert">{state.listError||state.error}</p>}
      {state.page&&!state.page.items.length&&<div className="profile-picker-empty"><p role="status">조건에 맞는 프로파일이 없음</p></div>}
      <div className="backend-profile-scroll profile-table-scroll"><table className="sl-table profile-results" aria-label="실제 프로파일 목록"><thead><tr><th>프로파일</th><th>버전</th><th>상태</th><th>로그 종류</th><th>선택</th><th>삭제</th></tr></thead><tbody>{state.page?.items.map(row=>{const select=async()=>{release();await model.select(row.profile_version);if(model.snapshot().record?.profile_version===row.profile_version)setChooserOpen(false)};return <SelectableTableRow key={row.profile_version} aria-selected={state.selectedId===row.profile_version} disabled={busy} onSelect={()=>void select()}><th scope="row">{row.name}{row.builtin&&<Badge variant="outline" className="profile-builtin">{row.builtin==='latest'?'최신 기본':'이전 기본'}</Badge>}</th><td>{row.version}</td><td>{{draft:'초안',validated:'검증됨',approved:'승인됨'}[row.status]||row.status}</td><td>{row.log_types.join(' · ')}</td><td><Button className="profile-row-icon" variant="outline" size="icon" disabled={busy} title="선택" aria-label={`${row.name} v${row.version} 선택`} onClick={()=>void select()}><CheckIcon aria-hidden="true"/></Button></td><td><Button className="profile-row-icon" variant="outline" size="icon" disabled={busy} title="삭제" aria-label={`${row.name} v${row.version} 삭제`} onClick={event=>{removeButton.current=event.currentTarget;setRemoval({row,error:''})}}><Trash2Icon aria-hidden="true"/></Button></td></SelectableTableRow>})}</tbody></table></div>
      <DialogFooter className="profile-picker-footer"><Button aria-label="이전 프로파일 페이지" variant="outline" disabled={busy||state.listing||!state.page?.page.previous_cursor} onClick={()=>void model.load(state.page!.page.previous_cursor!)}>이전</Button><Button aria-label="다음 프로파일 페이지" variant="outline" disabled={busy||state.listing||!state.page?.page.next_cursor} onClick={()=>void model.load(state.page!.page.next_cursor!)}>다음</Button><Button variant="outline" disabled={busy} onClick={()=>setChooserOpen(false)}>완료</Button></DialogFooter>
    </DialogContent></Dialog>
    <AnalysisFooter className="selection-footer profile-footer wizard-navigation-footer"><span className="profile-footer-rule" aria-hidden="true"><span /></span><Button variant="secondary" size="lg" aria-label="이전 · 로그 선택" disabled={busy} onClick={onBack}>이전</Button>{(!onSubmit||!model.selection()||pendingAi)&&<p id="actual-profile-next-reason" className="caption" role="status">{nextReason}</p>}<Button ref={nextButton} size="lg" aria-label="다음 · 비교 기준" aria-describedby={!onSubmit||!model.selection()||pendingAi?'actual-profile-next-reason':undefined} disabled={!onSubmit||!model.selection()||pendingAi} onClick={()=>{const selected=model.selection();if(selected&&!pendingAi)onSubmit?.(selected)}}>다음</Button></AnalysisFooter>
    <Dialog open={Boolean(editor)} onOpenChange={open=>{if(!open&&!state.working)setEditor(null)}}><DialogContent className="backend-profile-dialog manual-profile-dialog" aria-describedby={undefined} showCloseButton={!state.working} onCloseAutoFocus={event=>{event.preventDefault();if(focusReturn.current?.getClientRects().length)focusReturn.current.focus();else chooserButton.current?.focus()}}><DialogHeader><DialogTitle>{editor?.editing?'실제 초안 규칙 편집':'수동 프로파일 등록'}</DialogTitle></DialogHeader>
      {editor&&<><label>프로파일 이름<input aria-label="수동 프로파일 이름" aria-invalid={editorError.includes("이름")||undefined} aria-describedby={editorError.includes("이름")?"manual-profile-error":undefined} value={editor.name} disabled={state.working||editor.editing} onChange={event=>setEditor({...editor,name:event.target.value})}/></label><label>버전<input aria-label="수동 프로파일 버전" aria-invalid={editorError.includes("버전")||undefined} aria-describedby={editorError.includes("버전")?"manual-profile-error":undefined} type="number" min={1} step={1} value={Number.isFinite(editor.version)?editor.version:''} disabled={state.working||editor.editing} onChange={event=>setEditor({...editor,version:event.target.valueAsNumber})}/></label><label>로그 종류별 규칙 JSON<textarea aria-label="로그 종류별 규칙 JSON" aria-invalid={Boolean(state.manualError||editorError.includes("JSON"))||undefined} aria-describedby={state.manualError||editorError.includes("JSON")?"manual-profile-error":undefined} spellCheck={false} value={editor.rules} disabled={state.working} onChange={event=>setEditor({...editor,rules:event.target.value})}/></label></>}
      {(editorError||state.manualError)&&<div id="manual-profile-error" className="manual-profile-error" role="alert" tabIndex={-1} ref={editorAlert}>
        <strong>{editorError||state.manualError?.summary}</strong>
        {!editorError&&state.manualError?.hints.length? <ul>{state.manualError.hints.map(hint=><li key={hint}>{hint}</li>)}</ul>:null}
        {!editorError&&state.manualError&&<details><summary>오류 상세</summary><pre>{state.manualError.details.join('\n')}</pre></details>}
      </div>}<DialogFooter><Button variant="outline" disabled={state.working} onClick={()=>setEditor(null)}>편집 취소</Button><Button disabled={state.working||state.conflict} onClick={()=>void save()}>{state.working?'저장 중…':'서버에 초안 저장'}</Button></DialogFooter>
    </DialogContent></Dialog>
    {proposalDialog}{aiSetupDialog}
    <Dialog open={Boolean(removal)} onOpenChange={open=>{if(!open&&!state.working)setRemoval(null)}}><DialogContent className="backend-profile-dialog profile-delete-dialog" showCloseButton={!state.working} onCloseAutoFocus={event=>{event.preventDefault();/* -394: back to the row's 삭제, or to the list when the row is gone */(removeButton.current?.isConnected?removeButton.current:refreshButton.current?.isConnected?refreshButton.current:chooserButton.current)?.focus()}}><DialogHeader><DialogTitle>프로파일 삭제</DialogTitle><DialogDescription>{removal&&`${removal.row.name} v${removal.row.version}`}을 삭제합니다. 복구할 수 없습니다.</DialogDescription></DialogHeader>
      {removal?.error&&<Alert variant="destructive" role="alert"><AlertTitle>삭제하지 않음</AlertTitle><AlertDescription>{removal.error}</AlertDescription></Alert>}
      <DialogFooter><Button variant="outline" disabled={state.working} onClick={()=>setRemoval(null)}>{removal?.error?'닫기':'취소'}</Button>{!removal?.error&&<Button variant="destructive" disabled={state.working} onClick={async()=>{if(!removal)return;const error=await model.remove(removal.row);setRemoval(error?{...removal,error}:null)}}>{state.working?'삭제 중…':'삭제'}</Button>}</DialogFooter>
    </DialogContent></Dialog>
    <Dialog open={Boolean(confirmation)} onOpenChange={open=>{if(!open&&!busy)setConfirmation(null)}}>
      <DialogContent className="profile-reading-confirmation" onCloseAutoFocus={restoreFocus}>
        <DialogHeader><DialogTitle>{confirmation==='alarm'?'알람 로그 제외':'검증 내용 확인'}</DialogTitle>{confirmation==='alarm'&&<DialogDescription>알람 기반 분석을 제외합니다.</DialogDescription>}</DialogHeader>
        {confirmation==='warnings'&&<ul className="profile-warning-items">{state.live?.warnings.map(code=><li key={code}>{code==='UNKNOWN_FILES'?<>
          <strong>{unknownFiles.length?`분류하지 못한 파일이 ${unknownFiles.length}개 있음`:'분류하지 못한 파일이 있음'}</strong>
          {unknownFiles.length?<details className="profile-unknown-files"><summary>파일 목록 보기 ({unknownFiles.length}개)</summary><ul aria-label="미분류 파일 목록">{unknownFiles.map((file,index)=><li key={`${index}:${file}`}>{file}</li>)}</ul></details>:null}
        </>:profileWarningLabel(code)}</li>)}</ul>}
        <DialogFooter><Button variant="outline" disabled={busy} onClick={()=>setConfirmation(null)}>취소</Button><Button disabled={busy||!state.fresh} onClick={async()=>{if(confirmation==='alarm'){model.allowAlarm(true);setConfirmation(null);await model.validate(record?.profile.source==='llm')}else{model.acceptWarnings(true);setConfirmation(null)}}}>{confirmation==='alarm'?'동의하고 다시 검사':'안내 확인'}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
    <Dialog open={approveOpen} onOpenChange={open=>{if(!state.working)setApproveOpen(open)}}><DialogContent className="backend-profile-dialog profile-approval-dialog" aria-describedby={undefined} onCloseAutoFocus={restoreFocus}><DialogHeader><DialogTitle>프로파일 승인</DialogTitle></DialogHeader><DialogFooter><Button variant="outline" disabled={state.working} onClick={()=>setApproveOpen(false)}>취소</Button><Button disabled={Boolean(model.approvalReason())} onClick={async()=>{await model.approve();setApproveOpen(false)}}>승인</Button></DialogFooter></DialogContent></Dialog>
  </main>
}

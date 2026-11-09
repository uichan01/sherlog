import { AiConnectionSettings } from './AiConnectionSettings'
import { SherlogSelect } from '../components/ui/select'
import { displayModuleName } from './moduleDiscovery.ts'
import { ModuleRegistrationDialog } from './ModuleRegistrationDialog'
import { ProfileManagement } from './ProfileManagement'
import { PathTemplatePicker } from './PathTemplatePicker'
import { aiConnectionRevision, subscribeAiConnection } from './aiConnectionChanges.ts'
import { useRef, useState, useSyncExternalStore } from 'react'
import { FolderOpenIcon, InfoIcon, PlusIcon, RefreshCwIcon, PencilIcon, Trash2Icon, XIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertDescription, AlertTitle } from '../components/ui/alert'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { isDesktop, selectFolder, selectAlarmFile } from '../platform'
import { pathProblem, alarmFileProblem, alarmFileRule, settingsProblems, type SettingsModel } from './model.ts'
import type { SettingsModule } from './types.ts'
import type { ResultLinks, SettingsDestination } from '../components/navigation'
import { SideNavigation } from '../components/SideNavigation'
import './style.css'

type SettingsNavigationDestination = Exclude<SettingsDestination, 'analysis'>
type SettingsTab = 'paths' | 'profiles' | 'defaults' | 'ai'

export function SettingsScreen({ model, onHome, resultLinks = {}, pathsOnly = false }: { model: SettingsModel; onHome: () => void; resultLinks?: ResultLinks; pathsOnly?: boolean }) {
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const connectionRevision=useSyncExternalStore(subscribeAiConnection,aiConnectionRevision)
  const [tab, setTab] = useState<SettingsTab>('paths'), [remove, setRemove] = useState('')
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const back = useRef<HTMLButtonElement>(null)
  const leaveFocus = useRef<HTMLElement|null>(null), left = useRef(false)
  const deleteButton = useRef<HTMLButtonElement | null>(null), addButton = useRef<HTMLButtonElement | null>(null)
  const real = model.source === 'backend'
  const [reloadRequested,setReloadRequested]=useState(false), reloadButton=useRef<HTMLButtonElement|null>(null)
  const issues = model.problems(), busy = model.busy(), dirty = model.dirty()
  const tabItems: { id: SettingsTab; label: string }[] = [{ id:'paths', label:'모듈 · 로그 경로' }, { id:'defaults', label:'분석 기본값' }, { id:'ai', label:'AI 접속' }]
  const fields = [
    ['missingEndMinutes','끝 기록 없음 판정 공백 (분)',0.1,undefined],['deviationPercent','정상 기준 허용 편차 (%)',0,100],
    ['maxEvidenceLines','AI에 보낼 최대 근거 줄 수',1,1000],['retentionCount','보관할 분석 결과 수',1,undefined],
  ] as const
  const [editor,setEditor] = useState<SettingsModule|null>(null)
  const [adding, setAdding] = useState(false)
  const editorButton = useRef<HTMLButtonElement|null>(null)
  const editIssues = editor ? [...(real?settingsProblems({...state.draft,modules:state.draft.modules.map(row=>row.id===editor.id?editor:row)},true):[]),!editor.name.trim()||editor.name.trim()!==editor.name||editor.name.toLowerCase()==='alarm'?'이름: 앞뒤 공백·예약어 불가':'',state.draft.modules.some(row=>row.id!==editor.id&&(real?row.equipmentId===editor.equipmentId&&[row.name,...(row.aliases??[])].includes(editor.name):row.name.toLowerCase()===editor.name.toLowerCase()))?'같은 모듈 이름 있음':'',pathProblem(editor.pathTemplate)].filter(Boolean) : []
  function finishNavigation(target:SettingsNavigationDestination) { if(target==='home')onHome();else ({results:resultLinks.onResults,anomaly:resultLinks.onAnomaly,comparison:resultLinks.onComparison,patch:resultLinks.onPatch,heatmap:resultLinks.onHeatmap})[target]?.() }
  function navigate(target:SettingsNavigationDestination) { leaveFocus.current=document.activeElement instanceof HTMLElement?document.activeElement:null;left.current=false;if(model.requestLeave(target))finishNavigation(target) }
  // -351: the save runs after the confirm closes (the row's button is disabled meanwhile), so focus again once it ends; the last row leaves only 모듈 추가
  function focusAfterDelete(){(deleteButton.current?.isConnected&&!deleteButton.current.disabled?deleteButton.current:tabs.current[0]??addButton.current)?.focus()}
  function openEditor(row:SettingsModule,button:HTMLButtonElement){editorButton.current=button;setEditor({...row})}
  async function saveEditor() {
    if(!editor)return
    const values={name:editor.name,pathTemplate:editor.pathTemplate,...(real?{equipmentId:editor.equipmentId,aliases:editor.aliases,sourceType:editor.sourceType,maskingScope:editor.maskingScope}:{})}
    let ok:boolean
    if(editor.id)ok=await model.updateModule(editor.id,values)
    else{const id=model.addModule(values);ok=Boolean(id)&&await model.save('모듈 추가 · 저장됨');if(!ok&&id)setEditor({...editor,id})}  // a retry then updates the added row instead of adding it again
    if(ok)setEditor(null)
  }
  function chooseTab(index: number) { setTab(tabItems[index].id); tabs.current[index]?.focus() }
  // -391: the save bar and the reload button leave the page once used, so keyboard focus goes back to the open tab
  function focusTab() { tabs.current[Math.max(0,tabItems.findIndex(item=>item.id===tab))]?.focus() }
  return <div className={pathsOnly ? 'settings-inline' : 'app-with-navigation'}>{!pathsOnly && <SideNavigation current="settings" onHome={()=>navigate('home')} actual={resultLinks.actual} onResults={resultLinks.onResults?()=>navigate('results'):undefined} onAnomaly={resultLinks.onAnomaly?()=>navigate('anomaly'):undefined} onComparison={resultLinks.onComparison?()=>navigate('comparison'):undefined} onPatch={resultLinks.onPatch?()=>navigate('patch'):undefined} onHeatmap={resultLinks.onHeatmap?()=>navigate('heatmap'):undefined} busy={state.loading||state.saving||Boolean(state.picking)} homeRef={back} />}<main className="selection-main profile-main settings-main">
    {!pathsOnly && <div className="settings-heading"><div><h1 className="title-1" tabIndex={-1}>분석 설정</h1></div></div>}
    {!pathsOnly && <div role="tablist" aria-label="분석 설정 탭" className="sl-tabs settings-tabs" onKeyDown={event => { if (['ArrowRight','ArrowLeft','Home','End'].includes(event.key)) { event.preventDefault(); const current=Math.max(0,tabItems.findIndex(item=>item.id===tab));chooseTab(event.key === 'Home' ? 0 : event.key === 'End' ? tabItems.length-1 : (current + (event.key === 'ArrowRight' ? 1 : tabItems.length-1)) % tabItems.length) } }}>
      {tabItems.map((item,index) => <button key={item.id} ref={node => { tabs.current[index]=node }} type="button" role="tab" className="sl-tab" id={`settings-tab-${item.id}`} aria-controls={`settings-panel-${item.id}`} aria-selected={tab===item.id} tabIndex={tab===item.id?0:-1} onClick={() => setTab(item.id)}>{item.label}</button>)}
    </div>}
    <section role={pathsOnly ? undefined : "tabpanel"} id={pathsOnly ? undefined : `settings-panel-${tab}`} aria-labelledby={pathsOnly ? undefined : `settings-tab-${tab}`} tabIndex={0}>
      {tab === 'paths' ? <div className="settings-tab-content">
        <Card className="settings-panel settings-module-panel"><div><h2 className="title-2">모듈별 로그 경로</h2><p className="caption">모듈별 로그 수집 경로를 관리합니다. 원격 장비의 로그는 공유 경로로 지정하며, 변경 사항은 즉시 반영됩니다.</p></div>
          <div className="settings-table-wrap"><table className="sl-table settings-table"><thead><tr><th scope="col">모듈</th><th scope="col">로그 경로</th><th scope="col">연결</th><th scope="col"><span className="sr-only">관리</span></th></tr></thead><tbody>{state.draft.modules.map((row,index)=>{
            const check=state.checks[row.id],checking=state.checking[row.id]
            const status=checking?'확인 중':!check?'미확인':check.status==='unknown'?'자료 미제공':check.status==='denied'?'권한 없음':check.status==='missing'?'경로 없음':check.status==='error'?'확인 실패':row.pathTemplate.startsWith('\\')?'연결됨':'이 PC'
            return <tr key={row.id}><td>{row.equipmentId&&<span className="caption">{row.equipmentId} · </span>}{displayModuleName(row)||'새 모듈'}{displayModuleName(row)!==row.name&&<span className="caption">로그 속 PM: {row.name}</span>}{Boolean(row.aliases?.length)&&<span className="caption">별칭: {row.aliases!.join(' · ')}</span>}</td><td className="mono-2">{row.pathTemplate||'경로 미입력'}</td><td><Badge variant="outline" className={`settings-connection is-${check?.status||'unknown'}`}>{status}</Badge></td><td><div className="settings-row-actions"><Button variant="ghost" size="icon-sm" disabled={busy||checking||Boolean(pathProblem(row.pathTemplate))} aria-label={`모듈 ${index+1} 연결 확인${real?'':' · 목업'}`} title={real?'저장된 경로 확인':'연결 확인 · 목업'} onClick={()=>void model.check(row.id)}><RefreshCwIcon aria-hidden="true" /></Button><Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`모듈 ${index+1} 수정`} title="수정" onClick={event=>openEditor(row,event.currentTarget)}><PencilIcon aria-hidden="true" /></Button><Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`모듈 ${index+1} 삭제`} title="삭제" onClick={event=>{deleteButton.current=event.currentTarget;setRemove(row.id)}}><Trash2Icon aria-hidden="true" /></Button></div>{state.checkErrors[row.id]&&<p role="alert" className="caption settings-field-error">{state.checkErrors[row.id]}</p>}</td></tr>
          })}</tbody></table></div><div className="settings-module-footer"><Button ref={addButton} variant="outline" disabled={busy||state.draft.modules.length>=50||(real&&state.conflict)} onClick={event=>{if(real){editorButton.current=event.currentTarget;setAdding(true)}else openEditor({id:'',name:'',pathTemplate:''},event.currentTarget)}}><PlusIcon aria-hidden="true" />모듈 추가</Button><p className="caption">{real&&state.conflict?'설정 충돌이 감지되었습니다. 최신 설정을 불러온 후 모듈을 추가하세요.':<>경로의 {'{날짜}'} 항목은 분석 대상 날짜(YYYYMMDD)로 자동 치환됩니다.</>}</p></div>
        </Card>
        {real ? <ModuleAlarms model={model}/> : !pathsOnly && <Card className="settings-panel settings-alarm-panel"><h2 className="title-2">알람 로그</h2><p className="caption">알람 로그: 날짜별 파일 · 다른 폴더</p><label className="label-2" htmlFor="settings-alarm-file">알람 로그 파일</label><div className="settings-alarm-input"><input id="settings-alarm-file" className="mono-2" value={state.draft.alarmFileTemplate} disabled={busy} aria-invalid={Boolean(real?pathProblem(state.draft.alarmFileTemplate,true):alarmFileProblem(state.draft.alarmFileTemplate))} onChange={event=>model.edit('alarmFileTemplate',event.target.value)} placeholder="D:\SCAMS\Alarm\{날짜}.log" /><Button variant="outline" disabled={busy} onClick={()=>void model.pickAlarm(selectAlarmFile,!isDesktop)}>{state.picking==='alarm-file'?'선택 중…':isDesktop?'찾아보기':'찾아보기 · 목업'}</Button></div><p className="caption">모든 모듈의 알람이 한 파일 · 모듈 이름(PM6 → Module1)은 파싱 프로파일의 대응표로 맞춤</p><p className="caption">목업 · 대응표·실제 파일 읽기 미연결 · .log/.txt와 날짜 자리 하나</p></Card>}
      </div>
      : tab === 'profiles'&&real&&window.sherlog?.backend ? <ProfileManagement api={window.sherlog.backend} settings={model}/> : tab === 'defaults' ? <Card className="settings-panel"><h2 className="title-2">분석 기본값</h2><p className="caption">새 분석에 적용할 기본 설정입니다. 변경 사항은 하단의 저장 버튼을 통해 반영됩니다.</p><div className="settings-defaults"><label className="settings-field"><span>처음 고를 모듈</span><SherlogSelect value={state.draft.defaultModule} disabled={busy} onChange={event => model.edit('defaultModule',event.target.value)}><option value="">자동 선택</option>{state.draft.modules.filter(row=>!real||state.saved.data.modules.some(saved=>saved.id===row.id)).map((row,index) => <option key={row.id} value={row.id}>{row.equipmentId?row.equipmentId+' · ':''}{row.name || `새 모듈 ${index+1}`}</option>)}</SherlogSelect></label>{fields.map(([key,label,min,max]) => <label className="settings-field" key={key}><span>{label}</span><input type="number" aria-label={label} aria-invalid={issues.some(issue=>issue.startsWith(label.replace(/ \(.+\)$/,'')+':'))} value={Number.isFinite(state.draft[key])?state.draft[key]:''} min={min} max={max} step={key==='missingEndMinutes'||key==='deviationPercent'?'any':1} disabled={busy} onChange={event => model.edit(key,event.target.valueAsNumber)} /></label>)}<div className="settings-field"><span>결과 폴더</span><span className="settings-readonly-value">{real?state.draft.resultDirectory||'불러오는 중':'애플리케이션 실행 시 자동 설정'}</span><span className="caption">애플리케이션 실행 시 자동 설정되며 이 화면에서는 변경할 수 없습니다.</span></div></div></Card>
      : tab === 'ai' ? <div className="settings-tab-content"><AiConnectionSettings key={connectionRevision} api={real?window.sherlog?.aiConnection:undefined} blocked={dirty||busy}/></div>
      : null}
    </section>
    {!real&&<Alert role="note" className="settings-mock-note"><InfoIcon aria-hidden="true" /><AlertTitle>세션 목업 설정</AlertTitle><AlertDescription>실제 설정 API·디스크 저장 없음 · 연결·날짜는 목업 · 저장값은 새 분석 요청 스냅샷에만 포함</AlertDescription></Alert>}
    {issues.length>0 && dirty && <Alert variant="destructive"><AlertTitle>설정 확인 필요</AlertTitle><AlertDescription><ul>{issues.map((issue,index) => <li key={index}>{issue}</li>)}</ul></AlertDescription></Alert>}
    {state.error && <Alert variant="destructive"><AlertTitle>설정 요청 실패</AlertTitle><AlertDescription>{state.error}</AlertDescription></Alert>}
    {real&&state.conflict&&<div className="settings-conflict-actions"><Button ref={reloadButton} variant="outline" disabled={state.loading||state.saving||Boolean(state.picking)} onClick={()=>setReloadRequested(true)}>최신 설정 불러오기</Button></div>}
    <p role="status" className="caption settings-notice">{state.notice}</p>
    {dirty && <footer className="settings-savebar"><div><strong>저장하지 않은 변경 있음</strong></div><Button variant="outline" disabled={busy||Boolean(editor)} onClick={() => {model.discard();focusTab()}}>되돌리기</Button><Button disabled={busy||state.conflict||Boolean(editor)||issues.length>0} onClick={() => void model.save().then(ok=>{if(ok)focusTab()})}>{state.saving?'저장 중…':real?'설정 저장':'목업 설정 저장'}</Button></footer>}
    {adding && <ModuleRegistrationDialog settings={model} onClose={() => setAdding(false)} returnFocus={editorButton.current} />}
    <Dialog open={Boolean(editor)} onOpenChange={open=>{if(!open&&!busy)setEditor(null)}}><DialogContent className="settings-dialog" showCloseButton={!busy} onCloseAutoFocus={event=>{event.preventDefault();editorButton.current?.focus()}}><DialogHeader><DialogTitle>{editor?.id?'모듈 경로 수정':'모듈 추가'}</DialogTitle><DialogDescription>{real?'PM 이름은 로그 표기 그대로 · 저장하면 바로 반영':'저장하면 이번 세션에 바로 반영'}</DialogDescription></DialogHeader>{state.error&&<p role="alert" className="caption settings-field-error">{state.error}</p>}{state.notice&&<p role="status" className="caption">{state.notice}</p>}{editor&&<>{real&&<><label className="settings-field"><span>설비 식별번호</span><input value={editor.equipmentId||''} readOnly disabled/><span className="caption">설비 변경은 삭제 후 다시 등록</span></label><label className="settings-field"><span>별칭</span><input value={(editor.aliases??[]).join(',')} disabled={busy} onChange={event=>setEditor({...editor,aliases:event.target.value?event.target.value.split(','):[]})}/><span className="caption">여러 별칭은 쉼표로 구분 · 선택</span></label></>}<label className="settings-field"><span>모듈 이름</span><input value={editor.name} disabled={busy} onChange={event=>setEditor({...editor,name:event.target.value})} /></label><label className="settings-field"><span>로그 경로 틀</span><input className="mono-2" value={editor.pathTemplate} disabled={busy} onChange={event=>setEditor({...editor,pathTemplate:event.target.value})} /></label>{real?<PathTemplatePicker pm={editor.name} infer={model.inferPathTemplate} disabled={busy} onApply={value=>setEditor(current=>current?{...current,pathTemplate:value}:null)}/>:<Button variant="outline" disabled={busy} onClick={()=>void model.pick(editor.id||'new-module',selectFolder,!isDesktop,value=>setEditor(current=>current?{...current,pathTemplate:value}:null))}>{state.picking?'선택 중…':isDesktop?'날짜 폴더로 경로 지정':'목업 날짜 폴더로 경로 지정'}</Button>}{editIssues.length>0&&<p className="caption settings-field-error" role="status">{editIssues[0]}</p>}</>}<DialogFooter><Button variant="outline" disabled={busy} onClick={()=>setEditor(null)}>취소</Button><Button disabled={busy||!editor||editIssues.length>0} onClick={()=>void saveEditor()}>{state.saving?'저장 중…':'저장'}</Button></DialogFooter></DialogContent></Dialog>
    <Dialog open={reloadRequested} onOpenChange={setReloadRequested}><DialogContent className="settings-dialog" onCloseAutoFocus={event=>{event.preventDefault();reloadButton.current?.focus()}}><DialogHeader><DialogTitle>최신 설정 다시 불러오기</DialogTitle><DialogDescription>편집 중인 변경을 버리고 서버의 최신 설정으로 바꿈</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={()=>setReloadRequested(false)}>계속 편집</Button><Button onClick={()=>{setReloadRequested(false);void model.load().then(focusTab)}}>변경 버리고 불러오기</Button></DialogFooter></DialogContent></Dialog>
    <Dialog open={Boolean(remove)} onOpenChange={open => { if(!open)setRemove('') }}><DialogContent className="settings-dialog" onCloseAutoFocus={event => {event.preventDefault();focusAfterDelete()}}><DialogHeader><DialogTitle>모듈 삭제</DialogTitle><DialogDescription>모듈 설정에서 지우고 바로 저장 · 실제 폴더·로그·분석 이력은 그대로</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={() => setRemove('')}>취소</Button><Button variant="destructive" onClick={() => { void model.removeModule(remove).then(focusAfterDelete);setRemove('') }}>삭제</Button></DialogFooter></DialogContent></Dialog>
    <Dialog open={state.leaveRequested} onOpenChange={open => { if(!open)model.cancelLeave() }}><DialogContent className="settings-dialog" onCloseAutoFocus={event => {event.preventDefault();if(!left.current)(leaveFocus.current||back.current)?.focus();leaveFocus.current=null;left.current=false}}><DialogHeader><DialogTitle>저장하지 않은 변경</DialogTitle><DialogDescription>나가면 저장하지 않은 변경은 {real?'마지막 서버 저장값':'마지막 세션 저장값'}으로 되돌림</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={() => model.cancelLeave()}>계속 편집</Button><Button variant="destructive" onClick={() => {const target=state.leaveTarget;left.current=true;model.discard();if(target!=='analysis')finishNavigation(target)}}>변경 버리고 계속</Button></DialogFooter></DialogContent></Dialog>
  </main></div>
}

function ModuleAlarms({model}:{model:SettingsModel}){
  const state=useSyncExternalStore(model.subscribe,model.snapshot),busy=model.busy()
  // -391: the fieldset is disabled while picking and saving, so focus falls to the page; put it back on the row's folder button
  const pickers=useRef<Record<string,HTMLButtonElement|null>>({}),refocus=(id:string)=>()=>pickers.current[id]?.focus()
  const now=new Date(),today=`${now.getFullYear()}${String(now.getMonth()+1).padStart(2,'0')}${String(now.getDate()).padStart(2,'0')}`
  return <Card className="settings-panel settings-alarm-panel">
    <h2 className="title-2">알람 로그</h2>
    <p className="caption">모듈별 알람 로그 폴더를 지정합니다. 날짜 기반 파일명(YYYYMMDD.log)을 사용하며, 변경 사항은 즉시 반영됩니다.</p>
    {!state.draft.modules.length&&<p>알람 로그 경로를 설정하려면 모듈을 먼저 등록하세요.</p>}
    {state.draft.modules.map(row=>{const root=row.alarmRoot,legacy=row.equipmentId?state.draft.alarmRoots?.[row.equipmentId]:undefined,name=`${row.equipmentId??''} · ${row.name}`,rule=root?.path_template?alarmFileRule(root.path_template):'';return <fieldset key={row.id} disabled={busy}><legend>{name}</legend><div className="settings-alarm-input"><input readOnly className="mono-2" aria-label={`${name} 알람 경로`} title={root?.path_template||undefined} value={root?.path_template||''} placeholder={legacy?.path_template?`설비 공통: ${legacy.path_template}`:'미지정'}/><Button ref={node=>{pickers.current[row.id]=node}} variant="outline" size="icon-sm" aria-label={`${name} 알람 폴더 선택`} title={`${name} 알람 폴더 선택`} onClick={()=>void model.pickModuleAlarm(row.id,selectFolder).then(refocus(row.id))}><FolderOpenIcon aria-hidden="true"/></Button>{root&&<Button variant="ghost" size="icon-sm" aria-label={`${name} 알람 경로 지우기`} title={`${name} 알람 경로 지우기`} onClick={()=>void model.clearModuleAlarm(row.id).then(refocus(row.id))}><XIcon aria-hidden="true"/></Button>}</div>{rule&&<p className="caption settings-alarm-rule">파일명 규칙: <code>{rule}</code> (예: {rule.replace('{날짜}',today)})</p>}</fieldset>})}
  </Card>
}

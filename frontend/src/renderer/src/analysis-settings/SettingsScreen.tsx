import { AiConnectionSettings } from './AiConnectionSettings'
import { SherlogSelect } from '../components/ui/select'
import { displayModuleName } from './moduleDiscovery.ts'
import { ModuleRegistrationDialog } from './ModuleRegistrationDialog'
import { ProfileManagement } from './ProfileManagement'
import { aiConnectionRevision, subscribeAiConnection } from './aiConnectionChanges.ts'
import { useRef, useState, useSyncExternalStore } from 'react'
import { BellPlusIcon, BellRingIcon, FolderOpenIcon, SearchIcon, InfoIcon, PlusIcon, RefreshCwIcon, PencilIcon, Trash2Icon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertDescription, AlertTitle } from '../components/ui/alert'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { isDesktop, selectFolder, selectAlarmFile } from '../platform'
import { pathProblem, alarmFileProblem, settingsProblems, type SettingsModel } from './model.ts'
import type { SettingsModule } from './types.ts'
import type { ResultLinks, SettingsDestination } from '../components/navigation'
import { SideNavigation } from '../components/SideNavigation'
import { ErrorNotice } from '../components/ErrorNotice'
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
  const [pathSearch,setPathSearch]=useState(''),[equipmentFilter,setEquipmentFilter]=useState(''),[alarmFilter,setAlarmFilter]=useState(''),[pathPage,setPathPage]=useState(0)
  const equipmentIds=[...new Set(state.draft.modules.map(row=>row.equipmentId).filter((id):id is string=>Boolean(id)))]
  const effectiveEquipment=equipmentIds.includes(equipmentFilter)?equipmentFilter:''
  const hasAlarm=(row:SettingsModule)=>Boolean(row.alarmRoot?.path_template||(row.equipmentId&&state.draft.alarmRoots?.[row.equipmentId]?.path_template))
  const filteredModules=state.draft.modules.filter(row=>{
    const query=pathSearch.trim().toLocaleLowerCase()
    return (!effectiveEquipment||row.equipmentId===effectiveEquipment)&&(!alarmFilter||(alarmFilter==='registered')===hasAlarm(row))&&(!query||[row.equipmentId,row.name,displayModuleName(row),row.pathTemplate,row.alarmRoot?.path_template,row.equipmentId&&state.draft.alarmRoots?.[row.equipmentId]?.path_template,...(row.aliases??[])].filter(Boolean).join(' ').toLocaleLowerCase().includes(query))
  })
  const pathPageCount=Math.max(1,Math.ceil(filteredModules.length/10)),currentPathPage=Math.min(pathPage,pathPageCount-1)
  const visibleModules=filteredModules.slice(currentPathPage*10,currentPathPage*10+10)
  const editorButton = useRef<HTMLButtonElement|null>(null)
  const editIssues = editor ? [...(real?settingsProblems({...state.draft,modules:state.draft.modules.map(row=>row.id===editor.id?editor:row)},true):[]),!editor.name.trim()||editor.name.trim()!==editor.name||editor.name.toLowerCase()==='alarm'?'이름 형식 오류':'',state.draft.modules.some(row=>row.id!==editor.id&&(real?row.equipmentId===editor.equipmentId&&[row.name,...(row.aliases??[])].includes(editor.name):row.name.toLowerCase()===editor.name.toLowerCase()))?'같은 모듈 이름 있음':'',pathProblem(editor.pathTemplate)].filter(Boolean) : []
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
        <Card className="settings-panel settings-module-panel"><div className="settings-panel-heading"><h2 className="title-2">모듈 관리</h2><span className="caption">전체 {state.draft.modules.length}개</span></div>
          {state.draft.modules.length>0&&<div className="settings-path-toolbar">
            <label className="settings-path-search"><SearchIcon aria-hidden="true"/><span className="sr-only">모듈 및 경로 검색</span><input type="search" value={pathSearch} placeholder="설비, 모듈 또는 경로 검색" onChange={event=>{setPathSearch(event.target.value);setPathPage(0)}}/></label>
            <label className="settings-path-filter"><span className="sr-only">설비 필터</span><SherlogSelect value={effectiveEquipment} onChange={event=>{setEquipmentFilter(event.target.value);setPathPage(0)}}><option value="">전체 설비</option>{equipmentIds.map(id=><option key={id} value={id}>{id}</option>)}</SherlogSelect></label>
            {real&&<label className="settings-path-filter"><span className="sr-only">알람 경로 필터</span><SherlogSelect value={alarmFilter} onChange={event=>{setAlarmFilter(event.target.value);setPathPage(0)}}><option value="">전체 알람 상태</option><option value="registered">알람 경로 등록됨</option><option value="missing">알람 경로 미등록</option></SherlogSelect></label>}
          </div>}
          <div className="settings-table-wrap"><table className="sl-table settings-table"><thead><tr><th scope="col">모듈</th><th scope="col">연결</th><th scope="col"><span className="sr-only">관리</span></th></tr></thead><tbody>{visibleModules.map(row=>{
            const index=state.draft.modules.findIndex(item=>item.id===row.id),check=state.checks[row.id],checking=state.checking[row.id]
            const status=checking?'확인 중':!check?'미확인':check.status==='unknown'?'자료 미제공':check.status==='denied'?'권한 없음':check.status==='missing'?'경로 없음':check.status==='error'?'확인 실패':row.pathTemplate.startsWith('\\')?'연결됨':'이 PC'
            return <tr key={row.id}><td><span className="settings-module-name" title={row.equipmentId?`${row.equipmentId}:${row.name}`:row.name}>{row.equipmentId&&<span className="settings-equipment-name">{row.equipmentId}:</span>}<span>{row.name||'새 모듈'}</span></span></td><td><Badge variant="outline" className={`settings-connection is-${check?.status||'unknown'}`}>{status}</Badge></td><td><div className="settings-row-actions"><Button variant="ghost" size="icon-sm" disabled={busy||checking||Boolean(pathProblem(row.pathTemplate))} aria-label={`모듈 ${index+1} 연결 확인${real?'':' · 목업'}`} title={real?'저장된 경로 확인':undefined} onClick={()=>void model.check(row.id)}><RefreshCwIcon aria-hidden="true" /></Button><Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`모듈 ${index+1} 수정`} title="수정" onClick={event=>openEditor(row,event.currentTarget)}><PencilIcon aria-hidden="true" /></Button><Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`모듈 ${index+1} 삭제`} title="삭제" onClick={event=>{deleteButton.current=event.currentTarget;setRemove(row.id)}}><Trash2Icon aria-hidden="true" /></Button>{real&&<ModuleAlarmCell model={model} row={row}/>}</div>{state.checkErrors[row.id]&&<ErrorNotice className="caption settings-field-error" text={state.checkErrors[row.id]}/>}</td></tr>
          })}</tbody></table>{visibleModules.length===0&&<p className="settings-path-empty">{state.draft.modules.length?'검색 조건에 맞는 모듈이 없어요.':'등록된 모듈이 없어요.'}</p>}</div><div className="settings-module-footer"><Button ref={addButton} variant="outline" disabled={busy||state.draft.modules.length>=50||(real&&state.conflict)} onClick={event=>{if(real){editorButton.current=event.currentTarget;setAdding(true)}else openEditor({id:'',name:'',pathTemplate:''},event.currentTarget)}}><PlusIcon aria-hidden="true" />모듈 추가</Button>{real&&state.conflict&&<p className="caption">설정 충돌 · 최신 설정 불러오기</p>}{filteredModules.length>10&&<nav className="settings-path-pagination" aria-label="모듈 경로 페이지"><Button variant="outline" disabled={currentPathPage===0} onClick={()=>setPathPage(currentPathPage-1)}>이전</Button><span role="status">{currentPathPage+1} / {pathPageCount}</span><Button variant="outline" disabled={currentPathPage>=pathPageCount-1} onClick={()=>setPathPage(currentPathPage+1)}>다음</Button></nav>}</div>
        </Card>
        {!real && !pathsOnly && <Card className="settings-panel settings-alarm-panel"><h2 className="title-2">알람 로그</h2><label className="label-2" htmlFor="settings-alarm-file">알람 로그 파일</label><div className="settings-alarm-input"><input id="settings-alarm-file" className="mono-2" value={state.draft.alarmFileTemplate} disabled={busy} aria-invalid={Boolean(real?pathProblem(state.draft.alarmFileTemplate,true):alarmFileProblem(state.draft.alarmFileTemplate))} onChange={event=>model.edit('alarmFileTemplate',event.target.value)} placeholder="D:\SCAMS\Alarm\{날짜}.log" /><Button variant="outline" disabled={busy} onClick={()=>void model.pickAlarm(selectAlarmFile,!isDesktop)}>{state.picking==='alarm-file'?'선택 중…':isDesktop?'찾아보기':'찾아보기 · 목업'}</Button></div></Card>}
      </div>
      : tab === 'profiles'&&real&&window.sherlog?.backend ? <ProfileManagement api={window.sherlog.backend} settings={model}/> : tab === 'defaults' ? <Card className="settings-panel"><div className="settings-panel-heading"><h2 className="title-2">분석 기본값</h2><Button variant="outline" disabled={busy} onClick={()=>model.restoreAnalysisDefaults()}><RefreshCwIcon aria-hidden="true"/>기본값 복구</Button></div><div className="settings-defaults"><label className="settings-field"><span>처음 고를 모듈</span><SherlogSelect value={state.draft.defaultModule} disabled={busy} onChange={event => model.edit('defaultModule',event.target.value)}><option value="">자동 선택</option>{state.draft.modules.filter(row=>!real||state.saved.data.modules.some(saved=>saved.id===row.id)).map((row,index) => <option key={row.id} value={row.id}>{row.equipmentId?row.equipmentId+' · ':''}{row.name || `새 모듈 ${index+1}`}</option>)}</SherlogSelect></label>{fields.map(([key,label,min,max]) => <label className="settings-field" key={key}><span>{label}</span><input type="number" aria-label={label} aria-invalid={issues.some(issue=>issue.startsWith(label.replace(/ \(.+\)$/,'')+':'))} value={Number.isFinite(state.draft[key])?state.draft[key]:''} min={min} max={max} step={key==='missingEndMinutes'||key==='deviationPercent'?'any':1} disabled={busy} onChange={event => model.edit(key,event.target.valueAsNumber)} /></label>)}<div className="settings-field"><span>결과 폴더</span><span className="settings-readonly-value">{real?state.draft.resultDirectory||'불러오는 중':'자동 설정'}</span></div></div></Card>
      : tab === 'ai' ? <div className="settings-tab-content"><AiConnectionSettings key={connectionRevision} api={real?window.sherlog?.aiConnection:undefined} blocked={dirty||busy}/></div>
      : null}
    </section>
    {!real&&<Alert role="note" className="settings-mock-note"><InfoIcon aria-hidden="true" /><AlertTitle>세션 목업 설정</AlertTitle></Alert>}
    {issues.length>0 && dirty && <Alert variant="destructive"><AlertTitle>설정 확인 필요</AlertTitle><AlertDescription><ul>{issues.map((issue,index) => <li key={index}>{issue}</li>)}</ul></AlertDescription></Alert>}
    {state.error && <Alert variant="destructive"><AlertTitle>설정 요청 실패</AlertTitle><AlertDescription>{state.error}</AlertDescription></Alert>}
    {real&&state.conflict&&<div className="settings-conflict-actions"><Button ref={reloadButton} variant="outline" disabled={state.loading||state.saving||Boolean(state.picking)} onClick={()=>setReloadRequested(true)}>최신 설정 불러오기</Button></div>}
    {state.notice&&<p role="status" className="caption settings-notice">{state.notice}</p>}
    {dirty && <footer className="settings-savebar"><div><strong>저장하지 않은 변경 있음</strong></div><Button variant="outline" disabled={busy||Boolean(editor)} onClick={() => {model.discard();focusTab()}}>되돌리기</Button><Button disabled={busy||state.conflict||Boolean(editor)||issues.length>0} onClick={() => void model.save().then(ok=>{if(ok)focusTab()})}>{state.saving?'저장 중…':real?'설정 저장':'목업 설정 저장'}</Button></footer>}
    {adding && <ModuleRegistrationDialog settings={model} onClose={() => setAdding(false)} returnFocus={editorButton.current} />}
    <Dialog open={Boolean(editor)} onOpenChange={open=>{if(!open&&!busy)setEditor(null)}}><DialogContent className="settings-dialog" aria-describedby={undefined} showCloseButton={!busy} onCloseAutoFocus={event=>{event.preventDefault();editorButton.current?.focus()}}><DialogHeader><DialogTitle>{editor?.id?'모듈 경로 수정':'모듈 추가'}</DialogTitle></DialogHeader>{state.error&&<ErrorNotice className="caption settings-field-error" text={state.error}/>}{state.notice&&<p role="status" className="caption">{state.notice}</p>}{editor&&<>{real&&<p className="settings-editor-equipment">설비 {editor.equipmentId}</p>}<label className="settings-field"><span>모듈 이름</span><input value={editor.name} disabled={busy} onChange={event=>setEditor({...editor,name:event.target.value})} /></label><div className="settings-editor-path"><span className="label-2">로그 폴더</span><p>{editor.pathTemplate||'선택한 폴더가 없어요.'}</p><Button variant="outline" disabled={busy} onClick={()=>void model.pick(editor.id||'new-module',selectFolder,!real&&!isDesktop,value=>setEditor(current=>current?{...current,pathTemplate:value}:null))}><FolderOpenIcon aria-hidden="true"/>{state.picking?'선택 중…':'로그 폴더 변경'}</Button></div>{editIssues.length>0&&<p className="caption settings-field-error" role="status">{editIssues[0]}</p>}</>}<DialogFooter><Button variant="outline" disabled={busy} onClick={()=>setEditor(null)}>취소</Button><Button disabled={busy||!editor||editIssues.length>0} onClick={()=>void saveEditor()}>{state.saving?'저장 중…':'저장'}</Button></DialogFooter></DialogContent></Dialog>
    <Dialog open={reloadRequested} onOpenChange={setReloadRequested}><DialogContent className="settings-dialog" aria-describedby={undefined} onCloseAutoFocus={event=>{event.preventDefault();reloadButton.current?.focus()}}><DialogHeader><DialogTitle>최신 설정 다시 불러오기</DialogTitle></DialogHeader><DialogFooter><Button variant="outline" onClick={()=>setReloadRequested(false)}>계속 편집</Button><Button onClick={()=>{setReloadRequested(false);void model.load().then(focusTab)}}>변경 버리고 불러오기</Button></DialogFooter></DialogContent></Dialog>
    <Dialog open={Boolean(remove)} onOpenChange={open => { if(!open)setRemove('') }}><DialogContent className="settings-dialog" onCloseAutoFocus={event => {event.preventDefault();focusAfterDelete()}}><DialogHeader><DialogTitle>모듈 삭제</DialogTitle><DialogDescription>모듈 설정 삭제 · 로그는 유지</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={() => setRemove('')}>취소</Button><Button variant="destructive" onClick={() => { void model.removeModule(remove).then(focusAfterDelete);setRemove('') }}>삭제</Button></DialogFooter></DialogContent></Dialog>
    <Dialog open={state.leaveRequested} onOpenChange={open => { if(!open)model.cancelLeave() }}><DialogContent className="settings-dialog" onCloseAutoFocus={event => {event.preventDefault();if(!left.current)(leaveFocus.current||back.current)?.focus();leaveFocus.current=null;left.current=false}}><DialogHeader><DialogTitle>저장하지 않은 변경</DialogTitle><DialogDescription>나가면 저장하지 않은 변경은 {real?'마지막 서버 저장값':'마지막 세션 저장값'}으로 되돌림</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={() => model.cancelLeave()}>계속 편집</Button><Button variant="destructive" onClick={() => {const target=state.leaveTarget;left.current=true;model.discard();if(target!=='analysis')finishNavigation(target)}}>변경 버리고 계속</Button></DialogFooter></DialogContent></Dialog>
  </main></div>
}

function ModuleAlarmCell({model,row}:{model:SettingsModel;row:SettingsModule}){
  const state=useSyncExternalStore(model.subscribe,model.snapshot),busy=model.busy()
  const [open,setOpen]=useState(false),trigger=useRef<HTMLButtonElement|null>(null)
  const root=row.alarmRoot,legacy=row.equipmentId?state.draft.alarmRoots?.[row.equipmentId]:undefined
  const path=root?.path_template||legacy?.path_template||'',name=`${row.equipmentId??''} · ${row.name}`
  const registered=Boolean(path),saved=state.saved.data.modules.some(item=>item.id===row.id)
  const status=registered?(root?'등록됨':'설비 공통'):'미등록'
  async function pick(){if(await model.pickModuleAlarm(row.id,selectFolder))setOpen(false)}
  return <>
    <Button ref={trigger} variant="ghost" size="icon-sm" className={`settings-alarm-action ${registered?'is-registered':'is-missing'}`} disabled={busy||!saved||Boolean(pathProblem(row.pathTemplate))} aria-label={`${name} 알람 경로 관리 — ${status}`} title={`알람 경로 ${status}`} onClick={()=>setOpen(true)}>
      {registered?<BellRingIcon aria-hidden="true"/>:<BellPlusIcon aria-hidden="true"/>}
    </Button>
    <Dialog open={open} onOpenChange={value=>{if(!busy)setOpen(value)}}><DialogContent className="settings-dialog settings-alarm-dialog" aria-describedby={undefined} showCloseButton={!busy} onCloseAutoFocus={event=>{event.preventDefault();trigger.current?.focus()}}>
      <DialogHeader><DialogTitle>알람 경로 관리</DialogTitle></DialogHeader>
      <p className="settings-alarm-module">{name}</p><Badge variant="outline">{status}</Badge>
      <p className="settings-alarm-dialog-path">{path||'등록된 알람 경로가 없어요.'}</p>
      {state.error&&<ErrorNotice className="settings-field-error" text={state.error}/>}
      <DialogFooter>{root&&<Button variant="outline" disabled={busy} aria-label={`${name} 알람 경로 지우기`} onClick={()=>void model.clearModuleAlarm(row.id).then(ok=>{if(ok)setOpen(false)})}><Trash2Icon aria-hidden="true"/>경로 삭제</Button>}<Button disabled={busy} aria-label={`${name} 알람 폴더 선택`} onClick={()=>void pick()}><FolderOpenIcon aria-hidden="true"/>{state.picking===`alarm:${row.id}`?'선택 중…':registered?'경로 변경':'폴더 선택'}</Button></DialogFooter>
    </DialogContent></Dialog>
  </>
}

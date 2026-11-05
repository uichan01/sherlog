import { SherlogSelect } from '../components/ui/select'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { XIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { selectFolder } from '../platform'
import { pathProblem, type SettingsModel } from './model.ts'
import { ModuleDiscoveryModel, candidateLabel } from './moduleDiscovery.ts'
import './module-registration.css'
import './module-discovery.css'
import './style.css'

export function ModuleDiscoveryDialog({settings,onClose,returnFocus}:{settings:SettingsModel;onClose:()=>void;returnFocus:HTMLButtonElement|null}) {
 const saved=useSyncExternalStore(settings.subscribe,settings.snapshot)
 const [model]=useState(()=>new ModuleDiscoveryModel(settings.discoverModules))
 const state=useSyncExternalStore(model.subscribe,model.snapshot)
 const [equipment,setEquipment]=useState('')
 const [picking,setPicking]=useState(false),[pickNotice,setPickNotice]=useState(''),[pickError,setPickError]=useState(''),[attempted,setAttempted]=useState(false)
 const panel=useRef<HTMLDivElement>(null)
 const alive=useRef(true)
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;model.dispose()}},[model])
 const locked=settings.busy()||picking||state.loading
 const rows=model.selected().map(row=>({name:row.pm,pathTemplate:row.candidate.path_template}))
 const errors:string[]=[]
 if(!equipment.trim()||equipment.trim()!==equipment)errors.push('설비 식별번호: 앞뒤 공백 없이 입력')
 if(!rows.length)errors.push('등록할 모듈 하나 이상 선택')
 if(saved.draft.modules.length+rows.length>50)errors.push('모듈은 최대 50개 · 선택 줄이기')
 const names=new Set<string>(),paths=new Set<string>()
 for(const row of rows){
  if(!row.name.trim()||row.name.trim()!==row.name||row.name.toLowerCase()==='alarm')errors.push('선택한 모듈의 PM 이름 확인 필요')
  if(names.has(row.name))errors.push('선택한 후보의 PM 이름 중복 · 이름 확인 또는 선택 해제')
  names.add(row.name)
  const problem=pathProblem(row.pathTemplate);if(problem)errors.push(problem)
  if(paths.has(row.pathTemplate))errors.push('같은 경로 두 번 등록 불가')
  paths.add(row.pathTemplate)
  if(saved.draft.modules.some(old=>old.equipmentId===equipment&&[old.name,...(old.aliases||[])].includes(row.name)))errors.push(`${row.name}: 같은 설비에 이미 등록된 PM 이름 또는 별칭`)
 }
 if(saved.conflict)errors.push('설정 충돌 · 최신 설정을 불러온 뒤 등록')
 // -315: picking another root (another PC's shared path) keeps what was ticked so far; all of it registers together
 async function pick(){
  if(locked)return
  setPicking(true);setPickError('');setPickNotice('')
  try{const result=await selectFolder();if(!alive.current)return;if(result.status==='cancelled'){setPickNotice('폴더 선택 취소 · 기존 후보와 입력 유지');return}if(result.status==='error')throw Error(result.message);model.keepSelected();model.setPath(result.path);setAttempted(false);setPicking(false);await model.load()}
  catch(error){if(alive.current)setPickError(error instanceof Error?error.message:'폴더 선택 실패')}
  finally{if(alive.current)setPicking(false)}
 }
 async function register(){setAttempted(true);if(locked)return;if(errors.length){requestAnimationFrame(()=>{if(!alive.current)return;const target=panel.current?.querySelector<HTMLElement>('[aria-invalid="true"]')||panel.current?.querySelector<HTMLElement>('input[type="checkbox"],button');target?.focus();target?.scrollIntoView({block:'center'})});return}const ok=await settings.registerModules(rows.map(row=>({...row,equipmentId:equipment,aliases:[],sourceType:'REAL',maskingScope:''})));if(ok&&alive.current)onClose()}
 const descriptions={no_modules:'선택한 폴더에 모듈 없음 · 로그가 있는 날짜 폴더나 다른 로그 루트 선택',date_missing:'로그 날짜 폴더 확인 실패 · 있는 날짜 폴더나 로그 루트 다시 선택',no_dates:'이 위치에 날짜 폴더 없음 · 날짜 폴더들이 든 로그 루트나 날짜 폴더 선택',found:''}
 const shown=new Set(state.choices.map(row=>row.candidate.path_template)),kept=state.kept.filter(row=>!shown.has(row.candidate.path_template))
 return <Dialog open onOpenChange={open=>{if(!open&&!settings.busy()&&!picking)onClose()}}><DialogContent ref={panel} className="settings-dialog module-registration module-discovery" showCloseButton={!settings.busy()&&!picking} onCloseAutoFocus={event=>{event.preventDefault();returnFocus?.focus()}}>
  <DialogHeader><DialogTitle>모듈 추가</DialogTitle><DialogDescription>로그 루트를 고르면 모듈 후보 표시 · 다른 PC의 모듈은 다른 경로를 더 골라 함께 등록</DialogDescription></DialogHeader>
  {settings.source==='mock'&&<p className="discovery-mock" role="note">시연용 목업 후보 · 실제 파일 탐색·서버 저장 없음</p>}
  <label className="settings-field"><span>설비 식별번호 <span className="module-required">필수</span></span><input aria-label="설비 식별번호" aria-required="true" aria-invalid={attempted&&(!equipment.trim()||equipment.trim()!==equipment)} value={equipment} disabled={locked} onChange={e=>setEquipment(e.target.value)} placeholder="예: ETCH-01"/></label>
  <div className="module-registration-folder"><div className="discovery-actions"><Button variant="outline" disabled={locked} onClick={()=>void pick()}>{state.path?'다른 경로 추가':'로그 루트 폴더 선택'}</Button><Button variant="outline" disabled={locked||!state.path} onClick={()=>void model.load()}>최근 날짜에서 다시 찾기</Button></div><span className={state.path?'mono-2':'caption'}>{state.path||'날짜 폴더들이 든 로그 루트 선택'}</span></div>
  {pickNotice&&<p className="caption" role="status">{pickNotice}</p>}{pickError&&<p role="alert">{pickError}</p>}
  {kept.length>0&&<section className="discovery-kept" aria-label="다른 경로에서 고른 모듈"><h3 className="title-3">다른 경로에서 고른 모듈 {kept.length}개</h3><ul>{kept.map(row=><li key={row.candidate.path_template}><strong>{candidateLabel(row.candidate)}</strong>{row.pm&&row.pm!==candidateLabel(row.candidate)&&<span className="caption">로그 속 PM: {row.pm}</span>}<span className="mono-2">{row.candidate.path_template}</span><Button variant="ghost" size="icon-sm" aria-label={`${candidateLabel(row.candidate)} 빼기`} disabled={locked} onClick={()=>model.unkeep(row.candidate.path_template)}><XIcon aria-hidden="true"/></Button></li>)}</ul></section>}
  {state.loading&&<p role="status">모듈 후보 찾는 중…</p>}{state.error&&<div role="alert"><p>{state.error}</p><Button variant="outline" disabled={locked} onClick={()=>void model.load()}>다시 시도</Button></div>}
  {state.result&&state.result.state!=='found'&&<p role="status">{descriptions[state.result.state]}</p>}
  {state.choices.length>0&&<section className="discovery-candidates" aria-label="발견한 모듈 후보"><h3 className="title-3">등록할 모듈 선택</h3>{state.choices.map((row,index)=><div className="discovery-candidate" key={row.candidate.path_template}>
   <label className="discovery-check"><input type="checkbox" aria-label={`${candidateLabel(row.candidate)} 등록`} checked={row.selected} disabled={locked} onChange={e=>model.toggle(index,e.target.checked)}/><strong>{candidateLabel(row.candidate)}</strong></label>
   <p className="mono-2">{row.candidate.path_template}</p><p className="caption">확인한 날짜: {row.candidate.first_date} ~ {row.candidate.last_date} ({row.candidate.date_count}일)</p>
   {row.candidate.log_names.length>1?<label className="settings-field"><span>사용할 PM 이름</span><SherlogSelect aria-label={`${candidateLabel(row.candidate)} PM 이름`} aria-invalid={attempted&&row.selected&&(!row.pm.trim()||state.choices.some((other,i)=>i!==index&&other.selected&&other.pm===row.pm))} value={row.pm} disabled={locked} onChange={e=>model.name(index,e.target.value)}>{row.candidate.log_names.map(name=><option key={name.pm} value={name.pm}>{name.pm}</option>)}</SherlogSelect></label>:row.candidate.log_names.length===0?<label className="settings-field"><span>PM 이름 직접 입력</span><input aria-label={`${candidateLabel(row.candidate)} PM 이름`} aria-invalid={attempted&&row.selected&&(!row.pm.trim()||state.choices.some((other,i)=>i!==index&&other.selected&&other.pm===row.pm))} value={row.pm} disabled={locked} onChange={e=>model.name(index,e.target.value)}/><span className="caption">표본에서 이름 못 찾음 · 폴더명이 아닌 로그에 적힌 PM 이름 입력</span></label>:null}
  </div>)}</section>}
  {attempted&&errors.length>0&&<div role="alert" className="module-validation-summary"><strong>등록 내용 확인 필요</strong><ul>{[...new Set(errors)].map(error=><li key={error}>{error}</li>)}</ul></div>}{saved.error&&<div role="alert"><p>{saved.error}</p><Button variant="outline" disabled={locked} onClick={()=>void settings.load()}>입력 유지하고 최신 목록 불러오기</Button></div>}
  <DialogFooter><span className="caption">선택 {rows.length}개 · 한 번에 저장</span><Button variant="outline" disabled={settings.busy()||picking} onClick={onClose}>취소</Button><Button disabled={locked} onClick={()=>void register()}>{saved.saving?'등록 중…':settings.source==='mock'?'선택한 모듈 등록 (목업)':'선택한 모듈 등록'}</Button></DialogFooter>
 </DialogContent></Dialog>
}

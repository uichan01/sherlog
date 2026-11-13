import { useEffect, useState, useSyncExternalStore } from 'react'
import { Button } from '../components/ui/button'
import { selectFolder } from '../platform'
import { PathTemplateModel, type InferPath } from './pathTemplate.ts'
import { ErrorNotice } from '../components/ErrorNotice'

export function PathTemplatePicker({pm,infer,onApply,disabled}:{pm:string;infer:InferPath;onApply:(value:string)=>void;disabled:boolean}){
  const [model]=useState(()=>new PathTemplateModel(infer,pm))
  const state=useSyncExternalStore(model.subscribe,model.snapshot),busy=model.busy(),reason=model.reason(),current=state.pm===pm
  useEffect(()=>{model.configure(pm)},[model,pm])
  useEffect(()=>()=>model.dispose(),[model])
  return <section className="settings-path-inference" aria-label="실제 날짜 경로 자동 추론">
    <h3 className="title-3">날짜 폴더로 경로 지정</h3>
    <label className="settings-field"><span>선택 폴더의 로그 날짜</span><input type="date" value={state.date} disabled={disabled||state.picking} onChange={event=>model.edit('date',event.target.value)}/></label>
    <label className="settings-field"><span>선택한 날짜 폴더</span><input className="mono-2" value={state.path} disabled={disabled||state.picking} onChange={event=>model.edit('path',event.target.value)} placeholder="D:\EQLog\20261014\PM1"/></label>
    <div className="settings-path-actions"><Button variant="outline" disabled={disabled||busy||!current||Boolean(reason)} onClick={()=>void model.pick(selectFolder)}>{state.picking?'폴더 선택 중…':'날짜 폴더 선택'}</Button><Button variant="outline" disabled={disabled||busy||!current||Boolean(reason)||!state.path.trim()} onClick={()=>void model.lookup()}>{state.loading?'경로 후보 조회 중…':'날짜 경로 후보 찾기'}</Button></div>
    {reason&&<p className="caption">{reason}</p>}{state.error&&<ErrorNotice className="settings-field-error" text={state.error}/>}{state.notice&&<p className="caption" role="status">{state.notice}</p>}
    {current&&state.result&&state.result.candidates.length>0&&<fieldset disabled={disabled||busy}><legend>적용할 날짜 경로 후보</legend>{state.result.candidates.map(candidate=><label className="sl-check settings-path-candidate" key={candidate}><input type="radio" name="path-template-candidate" checked={state.candidate===candidate} onChange={()=>model.choose(candidate)}/><span className="mono-2">{candidate}</span></label>)}<Button variant="outline" disabled={!model.selected(pm)} onClick={()=>{const value=model.selected(pm);if(value)onApply(value)}}>후보 적용</Button></fieldset>}
  </section>
}

import { useEffect, useState, useSyncExternalStore } from 'react'
import { Button } from '../components/ui/button'
import { selectFolder } from '../platform'
import { PathTemplateModel, type InferPath } from './pathTemplate.ts'

export function PathTemplatePicker({pm,infer,onApply,disabled}:{pm:string;infer:InferPath;onApply:(value:string)=>void;disabled:boolean}){
  const [model]=useState(()=>new PathTemplateModel(infer,pm))
  const state=useSyncExternalStore(model.subscribe,model.snapshot),busy=model.busy(),reason=model.reason(),current=state.pm===pm
  useEffect(()=>{model.configure(pm)},[model,pm])
  useEffect(()=>()=>model.dispose(),[model])
  return <section className="settings-path-inference" aria-label="실제 날짜 경로 자동 추론">
    <h3 className="title-3">날짜 폴더로 경로 지정</h3><p className="caption">고른 폴더에 들어 있는 로그 날짜를 지정해 주세요. 후보 적용은 편집 중인 경로만 바꾸며 서버 저장은 별도로 해요.</p>
    <label className="settings-field"><span>선택 폴더의 로그 날짜</span><input type="date" value={state.date} disabled={disabled||state.picking} onChange={event=>model.edit('date',event.target.value)}/></label>
    <label className="settings-field"><span>선택한 날짜 폴더</span><input className="mono-2" value={state.path} disabled={disabled||state.picking} onChange={event=>model.edit('path',event.target.value)} placeholder="D:\EQLog\20261014\PM1"/></label>
    <div className="settings-path-actions"><Button variant="outline" disabled={disabled||busy||!current||Boolean(reason)} onClick={()=>void model.pick(selectFolder)}>{state.picking?'폴더 선택 중…':'날짜 폴더 선택'}</Button><Button variant="outline" disabled={disabled||busy||!current||Boolean(reason)||!state.path.trim()} onClick={()=>void model.lookup()}>{state.loading?'실제 경로 후보 조회 중…':'날짜 경로 후보 찾기'}</Button></div>
    {reason&&<p className="caption">{reason}</p>}{state.error&&<p role="alert" className="settings-field-error">{state.error} 기존 경로 틀은 유지돼요.</p>}<p className="caption" role="status">{state.notice}</p>
    {current&&state.result&&state.result.candidates.length>0&&<fieldset disabled={disabled||busy}><legend>적용할 날짜 경로 후보</legend>{state.result.candidates.map(candidate=><label className="sl-check settings-path-candidate" key={candidate}><input type="radio" name="path-template-candidate" checked={state.candidate===candidate} onChange={()=>model.choose(candidate)}/><span className="mono-2">{candidate}</span></label>)}<Button variant="outline" disabled={!model.selected(pm)} onClick={()=>{const value=model.selected(pm);if(value)onApply(value)}}>선택한 후보를 경로 틀에 적용</Button></fieldset>}
    <p className="caption">후보는 서버에서 실제 경로를 확인해 생성해요. 모든 날짜·하위 파일의 접근이나 로그 내용까지 확인한 것은 아니에요.</p>
  </section>
}

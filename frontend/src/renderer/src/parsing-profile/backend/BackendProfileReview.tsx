import { SherlogSelect } from '../../components/ui/select'
import { useEffect, useState, useSyncExternalStore } from 'react'
import type { BackendProfileModel } from './model.ts'
import { reportAllows } from './model.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../../components/ui/dialog'
import { ValidationSummary } from './ValidationSummary'
import './proposal.css'

export function BackendProfileReview({model,onBack,onRepropose}:{model:BackendProfileModel;onBack:()=>void;onRepropose:(instructions:string)=>void}) {
  const state=useSyncExternalStore(model.subscribe,model.snapshot),record=state.record
  const [kind,setKind]=useState(''),[ruleId,setRuleId]=useState('$header'),[failedOnly,setFailedOnly]=useState(false),[pattern,setPattern]=useState(''),[template,setTemplate]=useState(''),[editing,setEditing]=useState(false),[feedback,setFeedback]=useState(''),[approval,setApproval]=useState(false)
  const profile=record?.profile,group=profile?.log_types.find(item=>item.log_type===kind)||profile?.log_types[0],rule=group?.rules.find(item=>item.id===ruleId),header=ruleId==='$header'
  const report=state.live||record?.validation||null,kindReport=report?.report.log_types.find(item=>item.log_type===group?.log_type),ruleReport=kindReport?.rules.find(item=>item.rule_id===ruleId)
  const busy=model.busy(),canEdit=profile?.status!=='approved'&&!state.conflict,locked=busy||editing
  useEffect(()=>{setEditing(false);setPattern(header?group?.header.regex||'':rule?.regex||'');setTemplate(rule?.template||'')},[record?.profile_version,state.etag,group?.log_type,ruleId])
  if(!record||!profile||!group)return <p role="alert">검토할 프로파일 불러오기 실패<Button onClick={onBack}>파싱 기준으로</Button></p>
  const reports=report?.report.log_types||[],total=reports.reduce((sum,row)=>sum+row.total,0),passed=reports.reduce((sum,row)=>sum+row.passed,0),problems=reports.reduce((sum,row)=>sum+row.rules.filter(item=>item.review?.length||Object.keys(item.problems||{}).length).length,0)
  const unmatched=Object.values(kindReport?.unmatched_examples||{}).flat().map(example=>({...example,failed:true}))
  const matched=(header?kindReport?.rules.flatMap(item=>item.examples||[]):ruleReport?.examples)||[]
  const examples=[...(!failedOnly?matched.map(example=>({...example,failed:false})):[]),...unmatched].filter((example,index,all)=>all.findIndex(item=>item.source_file===example.source_file&&item.line_no===example.line_no&&item.message===example.message)===index).slice(0,100)
  const reasons=record.generation.reasons,reason=typeof reasons==='object'&&reasons!==null?(reasons as Record<string,unknown>)[group.log_type]:undefined
  async function save(){
    if(!canEdit||!pattern.trim())return
    const next=structuredClone(record!.profile),target=next.log_types.find(item=>item.log_type===group!.log_type)!
    next.status='draft'
    if(header)target.header.regex=pattern
    else {const selected=target.rules.find(item=>item.id===ruleId);if(!selected)return;selected.regex=pattern;selected.template=template}
    if(await model.save(next,true))setEditing(false)
  }
  return <section className="actual-profile-review" aria-label="실제 프로파일 후보 검토">
    <div className="backend-profile-toolbar"><h2 className="title-2">{profile.name} v{profile.version} · 프로파일 검토</h2><Badge variant="outline">{profile.source==='llm'?'AI 제안':'수동 규칙'} · {{draft:'검토 전',validated:'표본 검증됨',approved:'승인됨'}[profile.status]}</Badge><Button variant="ghost" disabled={locked} onClick={onBack}>파싱 기준으로</Button></div>
    <p className="caption">현재 선택의 표본을 검사하고 규칙과 근거 확인 필요 · 저장된 후보는 승인 전까지 분석에 사용하지 않음</p>
    <div className="proposal-summary">{[['표본 읽음',total?`${(passed/total*100).toFixed(1)}%`:'검증 전'],['읽지 못한 표본',total?`${total-passed}줄`:'—'],['검토 신호가 있는 규칙',report?`${problems}개`:'—'],['검증한 로그 종류',report?`${reports.length}종류`:'—']].map(([label,value])=><Card key={label}><span className="caption">{label}</span><strong>{value}</strong></Card>)}</div>
    <div className="backend-profile-toolbar"><label>로그 종류<SherlogSelect aria-label="검토 로그 종류" value={group.log_type} disabled={locked} onChange={event=>{setKind(event.target.value);setRuleId('$header')}}>{profile.log_types.map(item=><option key={item.log_type} value={item.log_type}>{item.log_type}</option>)}</SherlogSelect></label><span className="caption">전체 로그 종류 한 번에 검증{reports.length?` · ${reports.map(row=>`${row.log_type} ${row.total?(row.passed/row.total*100).toFixed(1):'0'}%`).join(' · ')}`:''}</span></div>
    {!state.fresh&&report&&<p role="status" className="caption">이전 검증 기록 · 변경한 규칙·현재 날짜로 다시 검증 필요</p>}
    {state.error&&<p role="alert">{state.error}{!state.fresh&&!busy&&!state.conflict&&<Button variant="outline" size="sm" onClick={()=>void model.validate()}>표본 검사 다시 시도</Button>}</p>}
    {reason!==undefined&&<div className="proposal-reason"><strong>AI가 제안한 이유</strong>{Array.isArray(reason)?<ul>{reason.map((item,index)=><li key={index}>{typeof item==='string'?item:JSON.stringify(item)}</li>)}</ul>:<p>{typeof reason==='string'?reason:JSON.stringify(reason)}</p>}</div>}
    <div className="proposal-review-columns">
      <Card className="proposal-evidence" role="region" aria-label="후보 검증 표본"><div className="backend-profile-toolbar"><h3 className="title-3">표본 근거</h3><label className="sl-check"><input type="checkbox" checked={failedOnly} onChange={event=>setFailedOnly(event.target.checked)}/>미매칭 표본만</label></div><p className="caption">검증 API가 반환한 일부 메시지 예시 · 전체 원문·전체 파일의 실패율이 아님 · 규칙 선택 시 해당 규칙의 예시를 보여 줌</p>
        <div className="proposal-lines sl-log" tabIndex={0}>{examples.map(example=><div className={`proposal-line${example.failed?' is-failed':''}`} key={JSON.stringify([example.source_file,example.line_no,example.message])}><span className="caption">{example.source_file}:{example.line_no}{example.failed?' · 미매칭':' · 규칙 검토 예시'}</span><code>{example.message}</code></div>)}{!examples.length&&<p className="caption">{!report?'현재 후보를 표본 검증하면 반환된 근거가 여기에 표시됨':'서버가 반환한 해당 조건의 예시가 없음 · 모든 행이 통과했다는 뜻은 아님'}</p>}</div>
        {kindReport&&<details><summary>파일 오류·미매칭 상세</summary><pre>{JSON.stringify({failed_files:kindReport.failed_files,unmatched:kindReport.unmatched,ts_examples:kindReport.ts_examples},null,2)}</pre></details>}
      </Card>
      <Card className="proposal-rules" role="region" aria-label="후보 추출 규칙"><h3 className="title-3">추출 규칙</h3><div className="proposal-rule-list"><button type="button" disabled={locked} aria-pressed={header} onClick={()=>setRuleId('$header')}><strong>시각·헤더</strong><code>{group.header.regex}</code></button>{group.rules.map(item=>{const result=kindReport?.rules.find(row=>row.rule_id===item.id);return <button type="button" key={item.id} disabled={locked} aria-pressed={!header&&ruleId===item.id} onClick={()=>setRuleId(item.id)}><strong>{item.id}</strong><span className="caption">{item.event_type} · {result?`${result.passed}/${result.hits} 일치 표본 읽음`:'검증 전'}</span><code>{item.regex}</code>{result?.review?.length?<span className="proposal-rule-warning">검토 필요</span>:null}</button>})}</div>
        <label>{header?'시각·헤더':'선택 규칙'} 정규식<textarea aria-label="후보 규칙 정규식" spellCheck={false} value={pattern} disabled={!canEdit||busy} onChange={event=>{setPattern(event.target.value);setEditing(true)}}/></label>{!header&&<label>메시지 템플릿<input aria-label="후보 메시지 템플릿" value={template} disabled={!canEdit||busy} onChange={event=>{setTemplate(event.target.value);setEditing(true)}}/></label>}
        <p className="caption">규칙은 서버에서 검사함 · 변경 후 표본 검증과 경고 확인 다시 필요</p>
        {editing&&<div className="backend-profile-toolbar"><Button variant="outline" disabled={busy} onClick={()=>{setEditing(false);setPattern(header?group.header.regex:rule?.regex||'');setTemplate(rule?.template||'')}}>수정 취소</Button><Button disabled={busy||!pattern.trim()} onClick={()=>void save()}>규칙 수정 저장</Button></div>}
      </Card>
    </div>
    {report&&<Card className="proposal-warnings"><h3 className="title-3">승인 전 확인</h3><ValidationSummary value={report} fresh={state.fresh}/><p className="caption">{state.fresh?'현재 표본 검증':'이전 검증 기록'} · 파일당 앞 {report.report.max_lines??'제한된'}행 표본</p>{report.warnings.length?<><ul>{report.warnings.map(warning=><li key={warning}>{warning}</li>)}</ul><label className="sl-check"><input type="checkbox" checked={state.warningsAccepted} disabled={locked||!state.fresh} onChange={event=>model.acceptWarnings(event.target.checked)}/>반환된 검증 경고를 확인함</label></>:<p className="caption">서버가 반환한 경고가 없음</p>}{!reportAllows(report)&&<p role="status">필수 로그를 읽을 수 없음 · 규칙과 파일을 확인한 뒤 다시 검증 필요</p>}</Card>}
    <Card className="proposal-feedback"><label>다시 제안받을 때 알려줄 내용<textarea aria-label="후보 재제안 요청" maxLength={2000} value={feedback} disabled={locked} onChange={event=>setFeedback(event.target.value)} placeholder="예: 응답 뒤 설명이 없는 줄도 읽도록 제안 필요"/></label><Button variant="outline" disabled={locked} onClick={()=>onRepropose(feedback)}>AI에 다시 제안받기</Button><p className="caption">새 버전으로 생성함 · 기존 후보는 덮어쓰지 않음</p></Card>
    <AnalysisFooter className="selection-footer"><Button variant="outline" disabled={locked} onClick={onBack}>나중에 · 파싱 기준으로</Button><p className="caption" role="status">{editing?'수정한 규칙을 저장하거나 취소 필요':profile.status==='approved'?'승인된 프로파일 · 파싱 기준에서 이어갈 수 있음':model.approvalReason()||'표본 검증과 경고를 확인했으면 승인 필요'}</p>{profile.source==='llm'&&profile.status!=='approved'&&<Button variant="outline" disabled={locked} onClick={()=>void model.validate(true)}>전체 기간 시험 파싱</Button>}<Button disabled={locked||Boolean(model.approvalReason())} onClick={()=>setApproval(true)}>검토한 프로파일 승인</Button></AnalysisFooter>
    <Dialog open={approval} onOpenChange={open=>{if(!busy)setApproval(open)}}><DialogContent><DialogHeader><DialogTitle>후보 프로파일 승인</DialogTitle><DialogDescription>현재 표본 검증과 경고를 확인한 규칙을 승인함 · 승인된 규칙은 직접 수정 불가</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={busy} onClick={()=>setApproval(false)}>취소</Button><Button disabled={locked||Boolean(model.approvalReason())} onClick={async()=>{await model.approve();setApproval(false);if(model.snapshot().record?.profile.status==='approved')onBack()}}>승인하고 파싱 기준으로</Button></DialogFooter></DialogContent></Dialog>
  </section>
}

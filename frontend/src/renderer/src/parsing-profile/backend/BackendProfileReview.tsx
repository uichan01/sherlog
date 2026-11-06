import { SherlogSelect } from '../../components/ui/select'
import { ArrowLeftIcon, ChevronDownIcon, SparklesIcon } from 'lucide-react'
import { useEffect, useState, useSyncExternalStore } from 'react'
import type { BackendProfileModel } from './model.ts'
import { reportAllows } from './model.ts'
import { profileWarningLabel, profileWarningAction } from './ValidationSummary'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../../components/ui/dialog'
import './proposal.css'

export function BackendProfileReview({model,onBack,onRepropose}:{model:BackendProfileModel;onBack:()=>void;onRepropose:(instructions:string)=>void}) {
  const state=useSyncExternalStore(model.subscribe,model.snapshot),record=state.record
  const [kind,setKind]=useState(''),[ruleId,setRuleId]=useState('$header'),[pattern,setPattern]=useState(''),[template,setTemplate]=useState(''),[editing,setEditing]=useState(false),[feedback,setFeedback]=useState(''),[approval,setApproval]=useState(false)
  const profile=record?.profile,group=profile?.log_types.find(item=>item.log_type===kind)||profile?.log_types[0],rule=group?.rules.find(item=>item.id===ruleId),header=ruleId==='$header'
  const report=state.live||record?.validation||null,kindReport=report?.report.log_types.find(item=>item.log_type===group?.log_type)
  const busy=model.busy(),canEdit=profile?.status!=='approved'&&!state.conflict,locked=busy||editing
  useEffect(()=>{setEditing(false);setPattern(header?group?.header.regex||'':rule?.regex||'');setTemplate(rule?.template||'')},[record?.profile_version,state.etag,group?.log_type,ruleId])
  if(!record||!profile||!group)return <p role="alert">검토할 프로파일 불러오기 실패<Button onClick={onBack}>파싱 기준으로</Button></p>
  const approved=profile.status==='approved'
  const reports=report?.report.log_types||[],total=reports.reduce((sum,row)=>sum+row.total,0),passed=reports.reduce((sum,row)=>sum+row.passed,0),problems=reports.reduce((sum,row)=>sum+row.rules.filter(item=>item.review?.length||Object.keys(item.problems||{}).length).length,0)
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
    <div className="backend-profile-toolbar profile-review-heading"><h2 className="title-2">{profile.name} v{profile.version} · 프로파일 검토</h2><Badge variant="outline">{profile.source==='llm'?'AI 제안':'수동 규칙'} · {{draft:'검토 전',validated:'표본 검증됨',approved:'승인됨'}[profile.status]}</Badge><Button variant="outline" className="profile-review-back" disabled={locked} onClick={onBack}><ArrowLeftIcon aria-hidden="true"/>파싱 기준으로</Button></div>
    <p className="caption">{approved?'승인된 프로파일의 추출 규칙과 검증 결과를 확인해요. 규칙을 바꾸려면 새 버전으로 생성해 주세요.':'현재 선택의 표본 검증 결과와 추출 규칙 확인 필요 · 저장된 후보는 승인 전까지 분석에 사용하지 않음'}</p>
    <div className="proposal-summary">{[['표본 읽음',total?`${(passed/total*100).toFixed(1)}%`:'검증 전'],['읽지 못한 표본',total?`${total-passed}줄`:'—'],['검토 신호가 있는 규칙',report?`${problems}개`:'—'],['검증한 로그 종류',report?`${reports.length}종류`:'—']].map(([label,value])=><Card key={label}><span className="caption">{label}</span><strong>{value}</strong></Card>)}</div>
    <div className="backend-profile-toolbar"><label className="profile-review-kind"><span>로그 종류</span><SherlogSelect aria-label="검토 로그 종류" value={group.log_type} disabled={locked} onChange={event=>{setKind(event.target.value);setRuleId('$header')}}>{profile.log_types.map(item=><option key={item.log_type} value={item.log_type}>{item.log_type}</option>)}</SherlogSelect></label><span className="caption">전체 로그 종류 한 번에 검증{reports.length?` · ${reports.map(row=>`${row.log_type} ${row.total?(row.passed/row.total*100).toFixed(1):'0'}%`).join(' · ')}`:''}</span></div>
    {!state.fresh&&report&&<p role="status" className="caption">이전 검증 기록 · 변경한 규칙·현재 날짜로 다시 검증 필요</p>}
    {state.error&&<p role="alert">{state.error}{!state.fresh&&!busy&&!state.conflict&&<Button variant="outline" size="sm" onClick={()=>void model.validate()}>표본 검사 다시 시도</Button>}</p>}
    {reason!==undefined&&<details className="proposal-reason" key={group.log_type}><summary><SparklesIcon aria-hidden="true"/><strong>AI가 제안한 이유</strong><span className="proposal-reason-hint">자세히 보기</span><ChevronDownIcon className="proposal-reason-chevron" aria-hidden="true"/></summary><div className="proposal-reason-content">{Array.isArray(reason)?<ul>{reason.map((item,index)=><li key={index}>{typeof item==='string'?item:JSON.stringify(item)}</li>)}</ul>:<p>{typeof reason==='string'?reason:JSON.stringify(reason)}</p>}</div></details>}
    <div className="proposal-review-columns">
      <Card className="proposal-rules proposal-rule-catalog" role="region" aria-label="후보 추출 규칙"><h3 className="title-3">추출 규칙</h3><div className="proposal-rule-list"><button type="button" disabled={locked} aria-pressed={header} onClick={()=>setRuleId('$header')}><strong>시각·헤더</strong><code>{group.header.regex}</code></button>{group.rules.map(item=>{const result=kindReport?.rules.find(row=>row.rule_id===item.id);return <button type="button" key={item.id} disabled={locked} aria-pressed={!header&&ruleId===item.id} onClick={()=>setRuleId(item.id)}><strong>{item.id}</strong><span className="caption">{item.event_type} · {result?`${result.passed}/${result.hits} 일치 표본 읽음`:'검증 전'}</span><code>{item.regex}</code>{result?.review?.length?<span className="proposal-rule-warning">검토 필요</span>:null}</button>})}</div>
      </Card>
      <Card className="proposal-rules proposal-rule-editor" role="region" aria-label="선택 규칙 편집"><h3 className="title-3">{header?'시각·헤더':rule?.id||'선택 규칙'}</h3>
        <label>{header?'시각·헤더':'선택 규칙'} 정규식<textarea aria-label="후보 규칙 정규식" spellCheck={false} value={pattern} disabled={!canEdit||busy} onChange={event=>{setPattern(event.target.value);setEditing(true)}}/></label>{!header&&<label>메시지 템플릿<input aria-label="후보 메시지 템플릿" value={template} disabled={!canEdit||busy} onChange={event=>{setTemplate(event.target.value);setEditing(true)}}/></label>}
        <p className="caption">규칙은 서버에서 검사함 · 변경 후 표본 검증과 경고 확인 다시 필요</p>
        {editing&&<div className="backend-profile-toolbar"><Button variant="outline" disabled={busy} onClick={()=>{setEditing(false);setPattern(header?group.header.regex:rule?.regex||'');setTemplate(rule?.template||'')}}>수정 취소</Button><Button disabled={busy||!pattern.trim()} onClick={()=>void save()}>규칙 수정 저장</Button></div>}
      </Card>
    </div>
    {report&&(report.warnings.length>0||!reportAllows(report))&&<Card className="proposal-warnings"><h3 className="title-3">검증 시 주의사항</h3><p className="caption">{state.fresh?'현재 표본 검증':'이전 검증 기록'} · 파일당 앞 {report.report.max_lines??'제한된'}행 표본</p>{report.warnings.length?<><ul className="proposal-warning-list">{report.warnings.map(warning=><li key={warning}><strong>{profileWarningLabel(warning)}</strong><p>{profileWarningAction(warning)}</p></li>)}</ul>{!approved&&<label className="sl-check"><input type="checkbox" checked={state.warningsAccepted} disabled={locked||!state.fresh} onChange={event=>model.acceptWarnings(event.target.checked)}/>반환된 검증 경고를 확인함</label>}</>:<p className="caption">서버가 반환한 경고가 없음</p>}{!reportAllows(report)&&<p role="status">현재 조건으로는 진행할 수 없어요. 알람 제외 여부와 필수 로그의 파일·규칙을 확인해 주세요.</p>}</Card>}
    <Card className="proposal-feedback"><div className="proposal-regenerate-actions"><Button variant="outline" disabled={locked} onClick={()=>onRepropose(feedback)}>AI로 새 버전 만들기</Button><p className="caption">다음 화면에서 사용할 표본을 확인하고 생성해요.</p></div><details className="proposal-feedback-options"><summary><span>추가 요청 작성 (선택)</span><ChevronDownIcon aria-hidden="true"/></summary><label>AI에 알려줄 내용<textarea aria-label="후보 재제안 요청" maxLength={2000} value={feedback} disabled={locked} onChange={event=>setFeedback(event.target.value)} placeholder="원하는 변경이 있을 때만 입력해 주세요."/></label></details></Card>
    {approved?<AnalysisFooter className="selection-footer"><p className="caption">이미 승인된 프로파일이에요. 다시 승인할 필요 없이 파싱 기준에서 이어갈 수 있어요.</p><Button variant="outline" className="profile-review-back" disabled={locked} onClick={onBack}><ArrowLeftIcon aria-hidden="true"/>파싱 기준으로 돌아가기</Button></AnalysisFooter>:<AnalysisFooter className="selection-footer"><Button variant="outline" className="profile-review-back" disabled={locked} onClick={onBack}><ArrowLeftIcon aria-hidden="true"/>나중에 · 파싱 기준으로</Button><p className="caption" role="status">{editing?'수정한 규칙을 저장하거나 취소 필요':profile.status==='approved'?'승인된 프로파일 · 파싱 기준에서 이어갈 수 있음':model.approvalReason()||'표본 검증과 경고를 확인했으면 승인 필요'}</p><Button disabled={locked||Boolean(model.approvalReason())} onClick={()=>setApproval(true)}>검토한 프로파일 승인</Button></AnalysisFooter>}
    {!approved&&<Dialog open={approval} onOpenChange={open=>{if(!busy)setApproval(open)}}><DialogContent><DialogHeader><DialogTitle>후보 프로파일 승인</DialogTitle><DialogDescription>현재 표본 검증과 경고를 확인한 규칙을 승인함 · 승인된 규칙은 직접 수정 불가</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={busy} onClick={()=>setApproval(false)}>취소</Button><Button disabled={locked||Boolean(model.approvalReason())} onClick={async()=>{await model.approve();setApproval(false);if(model.snapshot().record?.profile.status==='approved')onBack()}}>승인하고 파싱 기준으로</Button></DialogFooter></DialogContent></Dialog>}
  </section>
}

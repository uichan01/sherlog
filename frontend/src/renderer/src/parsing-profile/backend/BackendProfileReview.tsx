import { SherlogSelect } from '../../components/ui/select'
import { ArrowLeftIcon } from 'lucide-react'
import { useEffect, useState, useSyncExternalStore } from 'react'
import type { BackendProfileModel } from './model.ts'
import { reportAllows } from './model.ts'
import { ProfileWarningNote } from './ValidationSummary'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../../components/ui/dialog'
import { ValidationSummary } from './ValidationSummary'
import { ErrorNotice } from '../../components/ErrorNotice'
import './proposal.css'

export function BackendProfileReview({model,onBack,onRepropose}:{model:BackendProfileModel;onBack:()=>void;onRepropose:()=>void}) {
  const state=useSyncExternalStore(model.subscribe,model.snapshot),record=state.record
  const [kind,setKind]=useState(''),[ruleId,setRuleId]=useState('$header'),[pattern,setPattern]=useState(''),[template,setTemplate]=useState(''),[editing,setEditing]=useState(false),[approval,setApproval]=useState(false)
  const profile=record?.profile,group=profile?.log_types.find(item=>item.log_type===kind)||profile?.log_types[0],rule=group?.rules.find(item=>item.id===ruleId),header=ruleId==='$header'
  const report=state.live||record?.validation||null,kindReport=report?.report.log_types.find(item=>item.log_type===group?.log_type)
  const busy=model.busy(),canEdit=profile?.status!=='approved'&&!state.conflict,locked=busy||editing
  useEffect(()=>{setEditing(false);setPattern(header?group?.header.regex||'':rule?.regex||'');setTemplate(rule?.template||'')},[record?.profile_version,state.etag,group?.log_type,ruleId])
  if(!record||!profile||!group)return <p role="alert">불러오기 실패<Button onClick={onBack}>파싱 기준으로</Button></p>
  const approved=profile.status==='approved'
  const reports=report?.report.log_types||[],total=reports.reduce((sum,row)=>sum+row.total,0),passed=reports.reduce((sum,row)=>sum+row.passed,0),problems=reports.reduce((sum,row)=>sum+row.rules.filter(item=>item.review?.length||Object.keys(item.problems||{}).length).length,0)
  // -562: after the full check, its read rate replaces the sample numbers; the rule review flags stay
  const trial=report?.full_trial,unread=trial?trial.unparsed_lines+trial.partial_lines:0
  const reasons=record.generation.reasons,reason=typeof reasons==='object'&&reasons!==null?(reasons as Record<string,unknown>)[group.log_type]:undefined
  async function save(){
    if(!canEdit||!pattern.trim())return
    const next=structuredClone(record!.profile),target=next.log_types.find(item=>item.log_type===group!.log_type)!
    next.status='draft'
    if(header)target.header.regex=pattern
    else {const selected=target.rules.find(item=>item.id===ruleId);if(!selected)return;selected.regex=pattern;selected.template=template}
    if(await model.save(next))setEditing(false)
  }
  return <section className="actual-profile-review" aria-label="실제 프로파일 후보 검토">
    <div className="backend-profile-toolbar profile-review-heading"><h2 className="title-2">{profile.name} v{profile.version}</h2><Badge variant="outline" className={`profile-review-status is-${profile.status}`}>{{draft:'검토 전',validated:'검증됨',approved:'승인됨'}[profile.status]}</Badge><Button variant="outline" className="profile-review-back" disabled={locked} onClick={onBack}><ArrowLeftIcon aria-hidden="true"/>돌아가기</Button></div>
    <div className="proposal-summary">{[
      ...(trial?[
        ['전체 검사 읽음',trial.lines?`${(100*(trial.lines-unread)/trial.lines).toFixed(1)}%`:'—',unread?'':'is-success'],
        ['못 읽음',`${unread.toLocaleString('ko-KR')}줄`,unread?'is-warning':''],
      ]:[
        ['표본 읽음',total?`${(passed/total*100).toFixed(1)}%`:'검사 전',total&&passed===total?'is-success':''],
        ['못 읽음',total?`${total-passed}줄`:'—',total&&passed<total?'is-warning':''],
      ]),
      ['검토 규칙',report?`${problems}개`:'—',problems?'is-warning':''],
      ['로그 종류',report?`${reports.length}종류`:'—',''],
    ].map(([label,value,tone])=><Card key={label} className={tone}><span className="caption">{label}</span><strong>{value}</strong></Card>)}</div>
    <div className="backend-profile-toolbar"><label className="profile-review-kind"><span>로그 종류</span><SherlogSelect aria-label="검토 로그 종류" value={group.log_type} disabled={locked} onChange={event=>{setKind(event.target.value);setRuleId('$header')}}>{profile.log_types.map(item=><option key={item.log_type} value={item.log_type}>{item.log_type}</option>)}</SherlogSelect></label></div>
    {!state.fresh&&report&&<p role="status" className="caption">다시 검증 필요</p>}
    {state.error&&<div role="alert"><ErrorNotice announce={false} text={state.error}/>{!state.fresh&&!busy&&!state.conflict&&<Button variant="outline" size="sm" onClick={()=>void model.validate()}>다시 검사</Button>}</div>}
    {reason!==undefined&&<Card className="proposal-reason" key={group.log_type} role="region" aria-label="선정 근거"><details><summary className="title-3">규칙 선정 근거</summary><div className="proposal-reason-content">{Array.isArray(reason)?<ul>{reason.map((item,index)=><li key={index}>{typeof item==='string'?item:JSON.stringify(item)}</li>)}</ul>:<p>{typeof reason==='string'?reason:JSON.stringify(reason)}</p>}</div></details></Card>}
    <div className="proposal-review-columns">
      <Card className="proposal-rules proposal-rule-catalog" role="region" aria-label="후보 추출 규칙"><h3 className="title-3">추출 규칙</h3><div className="proposal-rule-list"><button type="button" disabled={locked} aria-pressed={header} onClick={()=>setRuleId('$header')}><strong>시각·헤더</strong><code>{group.header.regex}</code></button>{group.rules.map(item=>{const result=kindReport?.rules.find(row=>row.rule_id===item.id);return <button type="button" key={item.id} disabled={locked} aria-pressed={!header&&ruleId===item.id} onClick={()=>setRuleId(item.id)}><strong>{item.id}</strong><span className="caption">{item.event_type}{trial?'':` · ${result?`${result.passed}/${result.hits} 일치 표본 읽음`:'검증 전'}`}</span><code>{item.regex}</code>{result?.review?.length?<span className="proposal-rule-warning">검토 필요</span>:null}</button>})}</div>
      </Card>
      <Card className="proposal-rules proposal-rule-editor" role="region" aria-label="선택 규칙 편집"><h3 className="title-3">{header?'시각·헤더':rule?.id||'선택 규칙'}</h3>
        <label>{header?'시각·헤더':'선택 규칙'} 정규식<textarea aria-label="후보 규칙 정규식" spellCheck={false} value={pattern} disabled={!canEdit||busy} onChange={event=>{setPattern(event.target.value);setEditing(true)}}/></label>{!header&&<label>메시지 템플릿<input aria-label="후보 메시지 템플릿" value={template} disabled={!canEdit||busy} onChange={event=>{setTemplate(event.target.value);setEditing(true)}}/></label>}
        {editing&&<div className="backend-profile-toolbar"><Button variant="outline" disabled={busy} onClick={()=>{setEditing(false);setPattern(header?group.header.regex:rule?.regex||'');setTemplate(rule?.template||'')}}>취소</Button><Button disabled={busy||!pattern.trim()} onClick={()=>void save()}>저장</Button></div>}
      </Card>
    </div>
    {report&&(report.full_trial||report.warnings.length>0||!reportAllows(report))&&<Card className="proposal-warnings"><h3 className="title-3">검증</h3>{report.full_trial&&<ValidationSummary value={report} fresh={state.fresh}/>} {report.warnings.length?<ul className="proposal-warning-list">{report.warnings.map(warning=><li key={warning}><ProfileWarningNote code={warning} value={report} strong/></li>)}</ul>:null}{!reportAllows(report)&&<p role="status" className="proposal-blocked">필수 로그·알람 확인 필요</p>}</Card>}
    {profile.source==='llm'&&<div className="proposal-regenerate-actions"><Button variant="outline" disabled={locked} onClick={onRepropose}>새 버전</Button></div>}
    {approved?<AnalysisFooter className="selection-footer"><Button variant="outline" className="profile-review-back" disabled={locked} onClick={onBack}><ArrowLeftIcon aria-hidden="true"/>돌아가기</Button></AnalysisFooter>:<AnalysisFooter className="selection-footer"><Button variant="outline" className="profile-review-back" disabled={locked} onClick={onBack}><ArrowLeftIcon aria-hidden="true"/>나중에</Button>{(editing||model.approvalReason())&&<p className="caption" role="status">{editing?'수정 내용 저장 필요':model.approvalReason()}</p>}<Button disabled={locked||Boolean(model.approvalReason())} onClick={()=>setApproval(true)}>승인</Button></AnalysisFooter>}
    {!approved&&<Dialog open={approval} onOpenChange={open=>{if(!busy)setApproval(open)}}><DialogContent className="profile-approval-dialog" aria-describedby={undefined}><DialogHeader><DialogTitle>프로파일 승인</DialogTitle></DialogHeader><DialogFooter><Button variant="outline" disabled={busy} onClick={()=>setApproval(false)}>취소</Button><Button disabled={locked||Boolean(model.approvalReason())} onClick={async()=>{await model.approve();setApproval(false);if(model.snapshot().record?.profile.status==='approved')onBack()}}>승인</Button></DialogFooter></DialogContent></Dialog>}
  </section>
}

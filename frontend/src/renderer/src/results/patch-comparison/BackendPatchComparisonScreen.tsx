import { useEffect, useId, useState, useSyncExternalStore } from 'react'
import { ArrowLeftRightIcon } from 'lucide-react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiJobListItem, ApiJobProgress } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { SherlogSelect } from '../../components/ui/select'
import { BackendPatchModel, patchBlocked } from './backendModel.ts'
import { eventSummary, patchChanges as changes, patchWarning } from './presentation.ts'
import './style.css'
import './backend.css'

const n=(value:number|null)=>value===null?'계산 불가':value.toLocaleString('ko-KR',{maximumFractionDigits:3})
const bands={none:'차이 작음',orange:'주의',red:'큰 차이',unavailable:'비교 불가'}
const reasons:Record<string,string>={not_in_before:'A에 관측 항목 없음',not_in_after:'B에 관측 항목 없음',zero_reference:'A 기준값이 0이에요',missing_item:'관측 항목 없음',reference_unavailable:'기준 항목 없음',unit_mismatch:'단위 불일치'}
const label=(job:ApiJobListItem)=>`${job.equipment_id} / ${job.pm} / ${job.target_date} / ${job.job_id}`
export function BackendPatchComparisonScreen({api,job,onBack,onOpen}:{api:BackendApi;job:ApiJobProgress;onBack:()=>void;onOpen:(job:ApiJobProgress)=>void}){
 const [model]=useState(()=>new BackendPatchModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 useEffect(()=>{void model.initialize(job);return model.dispose},[model,job])
 const selectId=useId()
 const result=s.result,blocked=patchBlocked(s)
 const choose=(side:'before'|'after')=>{const chosen=s[side],rows=[...(chosen&&!s.jobs?.items.some(x=>x.job_id===chosen.job_id)?[chosen]:[]),...(s.jobs?.items??[])];return <label><span id={`${selectId}-${side}`}>{side==='before'?'패치 전 분석 (A)':'패치 후 분석 (B)'}</span><SherlogSelect aria-labelledby={`${selectId}-${side}`} value={chosen?.job_id??''} disabled={s.busy} onChange={e=>model.choose(side,e.target.value)}><option value="">완료한 전체 분석 선택</option>{rows.map(x=><option key={x.job_id} value={x.job_id}>{label(x)}</option>)}</SherlogSelect>{chosen&&<span className="caption">프로파일 {chosen.profile_version} / module_id {chosen.module_id}</span>}</label>}
 const summary=result?[['B에서 새로 생긴 사건 종류',result.incidents.filter(x=>x.change==='added').length],['B에서 사라진 사건 종류',result.incidents.filter(x=>x.change==='removed').length],['횟수가 달라진 알람 종류',result.alarms.filter(x=>x.change!=='same').length],['관측 차이가 있는 시간 항목',result.steps.filter(x=>x.delta_ms!==null&&x.delta_ms!==0).length]] as const:[]
 return <main className="selection-main result-main backend-patch-main"><section className="patch-comparison backend-patch" aria-label="실제 패치 전후 비교">
 <div className="patch-heading"><div><h1 className="title-1" tabIndex={-1}>패치 전후 비교</h1><p className="body-3">두 분석의 사건·알람 횟수, WARN·ERROR 로그와 공정 수행 시간을 비교해요.</p></div><Button variant="outline" onClick={onBack}>실행 결과로</Button></div>
 <Card className="backend-patch-picker" role="region" aria-label="실제 패치 비교 대상"><div className="result-toolbar"><h2 className="title-3">비교할 분석</h2><Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs()}>분석 목록 새로 조회</Button></div><div className="backend-patch-inputs">{choose('before')}{choose('after')}</div>
 <div className="result-toolbar"><Button variant="outline" disabled={s.busy||!s.before||!s.after} onClick={()=>model.swap()}><ArrowLeftRightIcon aria-hidden="true"/>A/B 바꾸기</Button><Button variant="outline" disabled={s.busy||!s.jobs?.page.previous_cursor} onClick={()=>void model.jobs(s.jobs!.page.previous_cursor!)}>목록 이전 페이지</Button><Button variant="outline" disabled={s.busy||!s.jobs?.page.next_cursor} onClick={()=>void model.jobs(s.jobs!.page.next_cursor!)}>목록 다음 페이지</Button><Button disabled={s.busy||!!blocked} onClick={()=>void model.compare()}>패치 비교 실행</Button></div>
 {blocked&&<p role="status">{blocked}</p>}{s.jobs&&!s.jobs.items.length&&<p>현재 페이지에 완료한 전체 분석이 없어요.</p>}
 </Card>
 {s.busy&&<p role="status">서버에서 확인 중이에요…</p>}{s.error&&<div className="backend-patch-error" role="alert"><p>{s.error}</p><p>선택은 유지돼요. 연결이나 입력을 확인한 뒤 다시 실행해 주세요.</p></div>}
 {s.before&&s.after&&s.before.profile_version!==s.after.profile_version&&<p role="note">A와 B의 프로파일이 달라요. 비교 후 서버 경고도 함께 확인해 주세요.</p>}
 {result&&<>
 <div className="patch-targets"><span>A: {s.before&&label(s.before)}</span><span>B: {s.after&&label(s.after)}</span></div>
 {!!result.warnings.length&&<Card className="backend-patch-warnings" role="region" aria-label="패치 비교 경고"><h2 className="title-3">확인할 점</h2>{result.warnings.map((x,i)=><p key={i}>{patchWarning(x)} <span className="caption">({x})</span></p>)}</Card>}
 <div className="patch-summary" aria-label="실제 패치 비교 요약">{summary.map(([text,value])=><Card key={text} className="patch-summary-card"><span>{text}</span><strong>{value}<small>종류</small></strong><p>반환된 목록 기준</p></Card>)}</div>
 <div className="patch-disclosure" role="note">관측된 차이는 패치의 원인·책임이나 통계적 유의성을 확정하지 않아요. 사건은 규칙 후보의 반복 횟수, 알람은 ACT~CLR 구간 횟수예요. WARN·ERROR 로그는 문장 패턴별 줄 수이며 실행당 비율이 아니에요.</div>
 <Card className="patch-panel patch-events" role="region" aria-label="실제 패치 사건 변화"><header><h2 className="title-3">사건 변화</h2><span className="caption">일반 원문 이벤트 전체의 차이가 아닌 저장 사건 집계</span></header><div className="patch-table-scroll"><table className="sl-table"><thead><tr>{['변화','규칙 / 종류','PM / Submodule / Function','메시지 템플릿','A 횟수','B 횟수'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{result.incidents.map((x,i)=><tr key={i}><td><Badge variant="outline">{changes[x.change]}</Badge></td><th>{x.rule_id}<br/>{x.candidate_type}</th><td>{x.pm??'미기록'} / {x.submodule??'미기록'} / {x.function??'미기록'}</td><td>{x.template??'템플릿 없음'}</td><td>{n(x.before)}</td><td>{n(x.after)}</td></tr>)}</tbody></table></div>{!result.incidents.length&&<p>반환된 사건 집계가 없어요. 빈 결과만으로 정상 여부를 판단하지 않아요.</p>}</Card>
 <Card className="patch-panel" role="region" aria-label="실제 패치 로그 변화">
 <header><div><h2 className="title-3">WARN·ERROR 로그 변화</h2><p className="caption">{eventSummary(result.events)}</p></div></header>
 <p className="caption">알람 줄을 제외한 WARN·ERROR 로그를 같은 문장 패턴으로 묶었어요. INFO와 로그 순서는 비교하지 않아요.</p>
 <div className="patch-table-scroll" role="region" aria-label="WARN·ERROR 로그 변화 표" tabIndex={0}><table className="sl-table"><thead><tr>{['변화','수준','PM / Submodule','문장 패턴','A 줄 수','B 줄 수'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{result.events.map((x,i)=><tr key={i}><td><Badge variant="outline">{changes[x.change]}</Badge></td><td><span className={`backend-patch-level is-${x.level.toLowerCase()}`}>{x.level}</span></td><th scope="row">{x.pm??'미기록'} / {x.submodule??'미기록'}</th><td>{x.template}</td><td className="is-num">{n(x.before)}</td><td className="is-num">{n(x.after)}</td></tr>)}</tbody></table></div>
 {!result.events.length&&<p role="status">반환된 WARN·ERROR 로그 패턴이 없어요. 이 결과만으로 정상 여부를 판단하지 않아요.</p>}
 </Card>
 <div className="patch-grid"><Card className="patch-panel patch-frequency" role="region" aria-label="실제 패치 알람 변화"><header><h2 className="title-3">알람 횟수</h2></header><div className="patch-table-scroll"><table className="sl-table"><thead><tr>{['변화','PM / 알람 ID','A','B'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{result.alarms.map((x,i)=><tr key={i}><td><Badge variant="outline">{changes[x.change]}</Badge></td><th>{x.pm??'미기록'} / {x.alarm_id??'ID 미기록'}</th><td>{n(x.before)}</td><td>{n(x.after)}</td></tr>)}</tbody></table></div>{!result.alarms.length&&<p>반환된 알람 집계가 없어요.</p>}</Card>
 <Card className="patch-panel patch-duration" role="region" aria-label="실제 패치 수행 시간"><header><h2 className="title-3">공정·Step 수행 시간</h2></header><p className="caption">paired·SUCCESS 공정의 평균 / 단위 ms / A 기준 5%·10% 경계</p><div className="patch-table-scroll"><table className="sl-table"><thead><tr>{['Recipe / 공정 / 항목','A 평균·표본','B 평균·표본','차이 / 사유'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{result.steps.map((x,i)=><tr key={i}><th>{x.recipe} / {x.process_type}<br/>{x.key} #{x.occurrence}</th><td>{n(x.before_ms)} ms<br/>{x.before_count}개</td><td>{n(x.after_ms)} ms<br/>{x.after_count}개</td><td className={`backend-patch-band is-${x.band}`}><span>{n(x.delta_ms)} ms / {n(x.delta_percent)}%</span><br/>{bands[x.band]}{x.reason&&<p>{Object.hasOwn(reasons,x.reason)?reasons[x.reason]:x.reason} ({x.reason})</p>}</td></tr>)}</tbody></table></div>{!result.steps.length&&<p>반환된 수행 시간 항목이 없어요.</p>}</Card></div>
 <Card className="backend-patch-picker" role="region" aria-label="패치 원본 분석 탐색"><h2 className="title-3">원본 분석 확인</h2><p>비교 집계 API에는 행별 원문 이벤트 참조가 없어요. 원본 분석에서 사건·실행·파일과 행 근거를 확인해 주세요.</p><div className="result-toolbar">{(['before','after'] as const).map(side=><Button key={side} variant="outline" disabled={s.busy} onClick={()=>void model.open(side)?.then(value=>{if(value)onOpen(value)})}>{side==='before'?'A 원본 분석 보기':'B 원본 분석 보기'}</Button>)}</div></Card>
 </>}
 </section></main>
}

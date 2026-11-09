import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiBaselineChoice } from '../../../../shared/api-types.ts'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { AnalysisSteps } from '../../components/AnalysisSteps'
import { Button } from '../../components/ui/button'
import { Badge } from '../../components/ui/badge'
import { Check, Info, Plus, RefreshCw, Trash2, X } from 'lucide-react'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../../components/ui/dialog'
import { Popover } from 'radix-ui'
import { Card } from '../../components/ui/card'
import { SelectableTableRow } from '../../components/ui/selectable-table-row'
import type { BackendReadingSelection } from '../../parsing-profile/backend/model.ts'
import { BackendBaselineModel } from './model.ts'
import '../style.css'
import './style.css'
import { BaselineCreationDialog } from './BaselineCreationDialog'
const key=(x:{recipe:string;process_type:string})=>JSON.stringify([x.recipe,x.process_type])
export function BackendComparisonScreen({api,reading,onBack,onNext,blockedReason='',onBusy}:{onBusy?:(busy:boolean)=>void;api:BackendApi;reading:BackendReadingSelection;onBack:()=>void;onNext:(choices:ApiBaselineChoice[])=>void;blockedReason?:string}) {
 const [model]=useState(()=>new BackendBaselineModel(api,reading.logs.moduleId,reading.profile_version,reading.baselines)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const [editing,setEditing]=useState(false)
 useEffect(()=>{void model.initialize();return model.dispose},[model])
 useEffect(()=>{onBusy?.(s.busy||s.uncertain);return()=>onBusy?.(false)},[s.busy,s.uncertain,onBusy])
 const creationTrigger=useRef<HTMLButtonElement>(null)
 const [removal,setRemoval]=useState<{id:string;label:string;error:string}|null>(null)
 const selectedCount=Object.keys(s.selected).length
 const pageButtons=(page:{next_cursor:string|null;previous_cursor:string|null}|undefined,action:(cursor?:string)=>void,label:string)=>!page?.previous_cursor&&!page?.next_cursor?null:<div className="baseline-api-actions"><Button variant="outline" disabled={s.busy||!page?.previous_cursor} onClick={()=>action(page!.previous_cursor!)}>{label} 이전 페이지</Button><Button variant="outline" disabled={s.busy||!page?.next_cursor} onClick={()=>action(page!.next_cursor!)}>{label} 다음 페이지</Button></div>
 return <main className="selection-main profile-main baseline-main backend-comparison-main"><h1 className="title-1" tabIndex={-1}>새 분석 · 비교 기준</h1><AnalysisSteps current={3} logLabel={reading.logs.date} profileLabel={reading.profile_version}/>
 <section className="baseline-brief" aria-label="비교 기준 안내"><p>정상 기준을 선택하면 수행 시간과 센서 값의 편차를 함께 확인해요. 선택하지 않아도 분석할 수 있어요.</p><Popover.Root modal><Popover.Trigger asChild><Button variant="outline" size="icon" className="baseline-help-trigger" aria-label="정상 기준 적용 범위 도움말"><Info aria-hidden="true"/></Button></Popover.Trigger><Popover.Portal><Popover.Content className="baseline-scope-popover" sideOffset={8} collisionPadding={16} aria-label="정상 기준 적용 범위"><strong>정상 기준이 적용되는 범위</strong><p>레시피와 공정 종류가 같은 공정의 수행 시간을 비교해요. 같은 공정이 없거나 규칙 버전이 다르면 비교를 생략하며, 센서 값은 기준에 등록된 항목만 비교해요.</p><Popover.Close asChild><Button variant="outline" size="sm">닫기</Button></Popover.Close></Popover.Content></Popover.Portal></Popover.Root></section>
 {s.error&&!editing&&<p className="baseline-inline-error" role="alert">{s.error}</p>}{s.saved&&!editing&&<p className="baseline-saved-notice" role="status"><Check aria-hidden="true"/>정상 기준 v{s.saved.version}을 저장했어요. 아래 목록에서 사용할 기준을 선택해 주세요.</p>}{s.busy&&<p role="status">확인 중…</p>}
 <Card className="selection-panel baseline-panel baseline-api-card" role="region" aria-labelledby="baseline-table-title"><div className="baseline-panel-heading backend-comparison-heading"><div className="baseline-panel-title"><h2 id="baseline-table-title" className="title-3">레시피별 정상 기준</h2><span className="caption"><Badge variant="outline">선택</Badge> 서버에서 조회한 정상 기준 {s.catalog?.items.length??'—'}개</span></div><div className="baseline-api-actions"><Button variant="outline" size="icon" aria-label="기준 목록 새로 조회" title="기준 목록 새로 조회" disabled={s.busy} onClick={()=>void model.catalog()}><RefreshCw aria-hidden="true"/></Button><Button ref={creationTrigger} variant="default" disabled={s.busy||s.uncertain} onClick={()=>{setEditing(true);void model.jobs()}}><Plus aria-hidden="true"/>정상 기준 만들기</Button></div></div>
 <p className="caption baseline-compatibility">현재 모듈과 선택한 프로파일에 맞는 기준만 표시해요.</p>
 <div className="baseline-api-content">{s.catalog&&!s.catalog.items.length&&<p role="status">저장된 기준 없음 · 완료한 분석으로 새 기준을 만들거나 기준 없이 진행</p>}
 {s.catalog&&<><div className="baseline-table-scroll baseline-api-scroll"><table className="sl-table baseline-table" aria-label="레시피별 정상 기준"><thead><tr>{['Recipe / 공정','버전','포함 표본 / 항목','선택','삭제'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{s.catalog.items.map(row=>{const selected=s.selected[key(row)]?.baseline_id===row.baseline_id;return <SelectableTableRow key={row.baseline_id} aria-selected={selected} disabled={s.busy} onSelect={()=>void model.choose(row.baseline_id)}><th>{row.recipe}<span className="baseline-process caption">{row.process_type}</span></th><td>v{row.version}</td><td>{row.included_samples}개 / {row.item_count}개{row.deleted_sample_jobs>0&&<span className="caption baseline-deleted-samples">학습 표본 분석 {row.deleted_sample_jobs}개 삭제됨</span>}</td><td><Button className="baseline-choice-button" variant="outline" size="icon" disabled={s.busy} aria-pressed={selected} title={selected?'선택 해제':'선택'} aria-label={row.recipe+' '+row.process_type+' v'+row.version+(selected?' 선택 해제':' 선택')} onClick={()=>selected?model.remove(key(row)):void model.choose(row.baseline_id)}><Check aria-hidden="true"/></Button></td><td><Button className="baseline-delete-icon" variant="outline" size="icon" disabled={s.busy} title="정상 기준 삭제" aria-label={row.recipe+' '+row.process_type+' v'+row.version+' 삭제'} onClick={()=>setRemoval({id:row.baseline_id,label:`${row.recipe} · ${row.process_type} v${row.version}`,error:''})}><Trash2 aria-hidden="true"/></Button></td></SelectableTableRow>})}</tbody></table></div>{pageButtons(s.catalog.page,cursor=>void model.catalog(cursor),'기준')}</>}
 </div>
 <div className="baseline-summary baseline-selection-summary"><span role="status">{selectedCount?selectedCount+'개 기준 선택됨':'선택한 기준 없음 — 정상 기준 비교 없이 분석해요.'}</span>{selectedCount>0&&<Button variant="outline" size="sm" disabled={s.busy} onClick={()=>Object.keys(s.selected).forEach(id=>model.remove(id))}>전체 해제</Button>}</div></Card>
 <BaselineCreationDialog model={model} editing={editing} setEditing={setEditing} returnFocus={creationTrigger}/>
 <AnalysisFooter className="selection-footer profile-footer wizard-navigation-footer baseline-footer backend-comparison-footer"><span className="profile-footer-rule" aria-hidden="true"><span /></span><Button variant="secondary" size="lg" disabled={s.busy||s.uncertain} onClick={onBack}>이전</Button>{blockedReason&&<p role="status">{blockedReason}</p>}<Button size="lg" variant={editing?'outline':'default'} disabled={s.busy||s.uncertain||!!blockedReason} onClick={()=>onNext(model.choices())}>다음</Button></AnalysisFooter>
 <Dialog open={Boolean(removal)} onOpenChange={open=>{if(!open&&!s.busy)setRemoval(null)}}><DialogContent className="baseline-delete-dialog" showCloseButton={!s.busy}><DialogTitle>정상 기준 삭제</DialogTitle><DialogDescription className="baseline-delete-copy"><strong>{removal?.label} 정상 기준을 삭제할까요?</strong><span>삭제하면 되돌릴 수 없어요. 이 기준을 만들 때 쓴 분석 결과는 지워지지 않고 그대로 남아요.</span><span>이 기준으로 비교한 분석이 있으면 삭제할 수 없어요.</span></DialogDescription>
  {removal?.error&&<p className="baseline-inline-error" role="alert">삭제하지 않음 · {removal.error}</p>}
  <div className="baseline-api-actions"><Button variant="outline" disabled={s.busy} onClick={()=>setRemoval(null)}>{removal?.error?'닫기':'취소'}</Button>{!removal?.error&&<Button variant="destructive" disabled={s.busy} onClick={async()=>{if(!removal)return;const error=await model.deleteBaseline(removal.id);setRemoval(error?{...removal,error}:null)}}>{s.busy?'삭제 중…':'삭제'}</Button>}</div>
 </DialogContent></Dialog>
 </main>
}

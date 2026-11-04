import { useEffect, useId, useRef, useState } from 'react'
import { Plus, Trash2, AlertCircle } from 'lucide-react'
import type { ApiBaselineItemRequest, ApiRangePolicy } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { SherlogSelect } from '../../components/ui/select'
import { validRange } from './parameter.ts'

const displayNumber = (value: number | null | undefined, fallback = '') => value == null ? fallback : Number.isFinite(value) ? String(value) : ''

function ParameterRange({ item, disabled, onChange }: { item: ApiBaselineItemRequest; disabled: boolean; onChange: (range: ApiRangePolicy) => void }) {
  const range = item.range
  // Keep intermediate '-' / decimal input while the model rejects incomplete ranges.
  const [lower, setLower] = useState(displayNumber(range.lower))
  const [upper, setUpper] = useState(displayNumber(range.upper))
  const [percent, setPercent] = useState(displayNumber(range.percent, '5'))
  const number = (value: string) => value.trim() ? Number(value) : NaN
  return <div className="baseline-api-actions">
    <label>센서 정상 범위<SherlogSelect aria-label={`${item.key} 범위 계산`} disabled={disabled} value={range.mode} onChange={e => {
      const mode = e.target.value as ApiRangePolicy['mode']
      setLower(''); setUpper(''); setPercent('5')
      onChange(mode === 'percent' ? { mode, percent: 5 } : mode === 'manual' ? { mode, lower: NaN, upper: NaN } : { mode })
    }}><option value="min_max">최소~최대</option><option value="mean_3sigma">평균 ± 3σ</option><option value="percent">평균 대비 비율</option><option value="manual">직접 입력</option></SherlogSelect></label>
    {range.mode === 'percent' && <label>비율 (%)<input aria-label={`${item.key} 비율 (%)`} type="text" inputMode="decimal" disabled={disabled} value={percent} onChange={e => { setPercent(e.target.value); onChange({ mode: 'percent', percent: number(e.target.value) }) }}/></label>}
    {range.mode === 'manual' && <>
      <label>하한 ({item.unit})<input aria-label={`${item.key} 하한`} type="text" inputMode="decimal" disabled={disabled} value={lower} onChange={e => { setLower(e.target.value); onChange({ ...range, lower: number(e.target.value) }) }}/></label>
      <label>상한 ({item.unit})<input aria-label={`${item.key} 상한`} type="text" inputMode="decimal" disabled={disabled} value={upper} onChange={e => { setUpper(e.target.value); onChange({ ...range, upper: number(e.target.value) }) }}/></label>
    </>}
    {!validRange(range, 'parameter') && <p role="status">하한은 상한보다 작게, 비율은 0 초과 50 이하로 입력해 주세요.</p>}
  </div>
}

export function ParameterItems({ items, disabled, error, draft, onDraftChange, onAdd, onRemove, onPolicy }: {
  items: ApiBaselineItemRequest[]; disabled: boolean
  error: string
  draft: { owner: string; name: string; unit: string }
  onDraftChange: (draft: { owner: string; name: string; unit: string }) => void
  onAdd: (owner: string, name: string, unit: string) => boolean
  onRemove: (item: ApiBaselineItemRequest) => void
  onPolicy: (key: string, range: ApiRangePolicy) => void
}) {
  const {owner,name,unit}=draft
  const setOwner=(owner:string)=>onDraftChange({...draft,owner}),setName=(name:string)=>onDraftChange({...draft,name}),setUnit=(unit:string)=>onDraftChange({...draft,unit})
  const errorId = useId(), message = useRef<HTMLDivElement>(null)
  useEffect(() => { if (error) message.current?.scrollIntoView({ block: 'nearest' }) }, [error])
  return <section className="baseline-parameters" aria-label="센서 파라미터 기준">
    <div className="baseline-section-title"><span>3</span><div><h3 className="title-3">센서 파라미터 <small>선택 사항</small></h3><p>온도·전압처럼 기준에 포함할 센서를 추가해 주세요.</p></div></div>
    <div className="baseline-parameter-form">
      <label>값 주인 (선택)<input value={owner} disabled={disabled} maxLength={200} aria-describedby={error ? errorId : undefined} aria-invalid={!!error && /[:\r\n]/.test(owner)} placeholder="예: submodule2" onChange={e => setOwner(e.target.value)}/></label>
      <label>센서 이름 (필수)<input value={name} disabled={disabled} maxLength={200} aria-describedby={error ? errorId : undefined} aria-invalid={!!error} placeholder="예: temp" onChange={e => setName(e.target.value)}/></label>
      <label>로그에 기록된 단위 (선택)<input value={unit} disabled={disabled} maxLength={80} aria-describedby={error ? errorId : undefined} placeholder="없으면 비워 두세요" onChange={e => setUnit(e.target.value)}/></label>
      <Button variant="outline" disabled={disabled} onClick={() => { if (onAdd(owner, name, unit)) { onDraftChange({...draft,name:'',unit:''}) } }}><Plus aria-hidden="true"/>센서 항목 추가</Button>
    </div>
    {error && <div ref={message} id={errorId} role="alert" className="baseline-inline-error"><AlertCircle aria-hidden="true"/><p>{error}</p></div>}
    <p className="caption">로그에 기록된 이름을 그대로 입력해 주세요. 실제 값은 미리보기에서 확인해요.</p>
    <details className="baseline-help"><summary>센서 항목 입력 안내</summary><p>자동 후보 조회는 아직 제공되지 않아요. 단위가 없으면 unknown으로 요청해요. 같은 PM의 공정 시간에 관측된 값으로 서버가 계산하며 공정 원인이나 Step 소속을 확정하지 않아요.</p></details>
    {!items.length && <p className="baseline-empty" role="status">추가한 센서가 없어요. 수행 시간만으로 기준을 만들 수도 있어요.</p>}
    {items.map(item => <section className="baseline-parameter-item" aria-label={item.key} key={item.key}>
      <div className="baseline-parameter-heading"><div><strong>{item.key.slice(6).split(':').join(' / ')}</strong><p className="caption">{item.unit === 'unknown' ? '단위 미기록' : `단위 ${item.unit}`}</p></div><Button variant="outline" size="sm" disabled={disabled} aria-label={`${item.key} 삭제`} onClick={() => onRemove(item)}><Trash2 aria-hidden="true"/>삭제</Button></div>
      <ParameterRange item={item} disabled={disabled} onChange={range => onPolicy(item.key, range)}/>
    </section>)}
  </section>
}

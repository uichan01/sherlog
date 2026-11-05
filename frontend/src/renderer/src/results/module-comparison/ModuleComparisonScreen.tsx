import { SherlogSelect } from '../../components/ui/select'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { ChartNoAxesCombinedIcon } from 'lucide-react'
import { compareGroups, completeRuns, eligibility, groupProblem, topDifferences } from './model.ts'
import { createMockComparisonAdapter } from './mockAdapter.ts'
import { groupScopeKey, seedKey, type ComparisonAdapter, type ComparisonCatalog, type ComparisonSeed } from './types.ts'
import './style.css'

const numeric = (value: number | null, digits = 3) => value === null ? '—' : value.toLocaleString('ko-KR', { maximumFractionDigits: digits })
const signed = (value: number | null, suffix: string) => value === null ? '—' : `${value > 0 ? '+' : ''}${numeric(value, 2)}${suffix}`
export function ModuleComparisonScreen({ seed, adapter, onHeatmap, showSeed = true }: { seed: ComparisonSeed; adapter?: ComparisonAdapter; onHeatmap?: () => void; showSeed?: boolean }) {
  const [source] = useState(() => adapter || createMockComparisonAdapter())
  const [catalog, setCatalog] = useState<ComparisonCatalog | null>(null), [error, setError] = useState(''), [retry, setRetry] = useState(0)
  const [ids, setIds] = useState<string[]>([]), [basis, setBasis] = useState<'median' | 'first'>('median'), [display, setDisplay] = useState<'percent' | 'seconds'>('percent')
  const [rowId, setRowId] = useState(''), [groupId, setGroupId] = useState('')
  const [open, setOpen] = useState(false), [draftIds, setDraftIds] = useState<string[]>([]), [dialogError, setDialogError] = useState('')
  const addButton = useRef<HTMLButtonElement>(null)
  const basisSelect = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const controller = new AbortController(); let current = true
    setCatalog(null); setIds([]); setError(''); setRowId(''); setGroupId('')
    source.load(seed, controller.signal).then(value => {
      if (!current) return
      if (value.source !== 'mock' || value.seedKey !== seedKey(seed) || new Set(value.groups.map(group => group.id)).size !== value.groups.length) throw Error('선택한 공정군과 조회 결과가 일치하지 않아요.')
      setCatalog(value)
      const available = value.groups.filter(group => !eligibility(group, seed))
      setIds(available.filter((group,index) => available.findIndex(item => groupScopeKey(item) === groupScopeKey(group)) === index).slice(0,4).map(group => group.id))
    }).catch(reason => { if (current) setError(reason instanceof Error ? reason.message : '비교 공정군을 불러오지 못했어요.') })
    return () => { current = false; controller.abort() }
  }, [source, seed, retry])
  const selected = useMemo(() => (catalog?.groups || []).filter(group => ids.includes(group.id)).sort((a,b) => ids.indexOf(a.id) - ids.indexOf(b.id)), [catalog, ids])
  const analysis = useMemo(() => selected.length === ids.length ? compareGroups(selected, seed, basis) : { problem:'선택한 공정군을 찾을 수 없어요.',rows:[] }, [selected, ids, seed, basis])
  const top = useMemo(() => topDifferences(analysis.rows), [analysis.rows])
  const activeRow = analysis.rows.find(row => row.id === rowId) || top[0]?.row || analysis.rows[0]
  const activeCell = activeRow?.cells.find(cell => cell.groupId === groupId) || (activeRow ? [...activeRow.cells].sort((a,b) => Math.abs(b.deltaPercent || 0) - Math.abs(a.deltaPercent || 0))[0] : undefined)
  const activeGroup = selected.find(group => group.id === activeCell?.groupId)
  const max = Math.max(1, ...(activeRow?.cells.map(cell => cell.mean || 0) || []))
  const draftGroups = (catalog?.groups || []).filter(group => draftIds.includes(group.id)).sort((a,b) => draftIds.indexOf(a.id) - draftIds.indexOf(b.id))
  const draftProblem = groupProblem(draftGroups, seed)
  function chooseRow(row: string, group: string) { setRowId(row); setGroupId(group) }
  function toggleDraft(id: string, checked: boolean) {
    setDialogError('')
    if (checked && draftIds.length >= 6) { setDialogError('최대 6개 공정군을 비교할 수 있어요.'); return }
    setDraftIds(current => checked ? [...new Set([...current,id])] : current.filter(value => value !== id))
  }
  return <section className="module-comparison" aria-label="모듈 비교 결과">
    {showSeed&&<div className="comparison-seed" role="note"><strong>선택한 공정군을 넣었어요 · 합성 비교 예시</strong><span>{seed.module} · {seed.recipe} · {seed.process} · {seed.date}</span><span className="caption">추가 공정군은 합성 예시로 미리 선택돼요. 완료 공정의 Step 평균을 비교하며 웨이퍼 1:1·파라미터·패치 비교는 하지 않아요.</span></div>}
    {!catalog && !error && <p role="status">비교할 합성 공정군을 불러오고 있어요…</p>}
    {error && <Card className="result-panel comparison-error" role="alert"><p>{error}</p><Button variant="outline" onClick={() => setRetry(value => value + 1)}>공정군 다시 조회</Button></Card>}
    {catalog && <>
      <Card className="result-panel comparison-groups"><h2 className="title-3">비교할 공정</h2><p className="caption">PM · 레시피 · 날짜 · {seed.process} · 같은 프로파일 {seed.profileId} v{seed.profileVersion}</p><div className="comparison-group-list">{selected.map((group,index) => <div key={group.id} className="comparison-group"><strong>{group.module}</strong><span>{group.recipe} · {group.date} · {group.process}</span><span className="caption">완료 {completeRuns(group).length}회 · 제외 {group.runs.length - completeRuns(group).length}회{index === 0 ? ' · 첫 공정' : ''}</span><Button variant="ghost" size="sm" disabled={ids.length <= 2} aria-label={`${group.module} 비교에서 제거`} onClick={() => setIds(values => values.filter(id => id !== group.id))}>×</Button></div>)}<Button ref={addButton} variant="outline" disabled={ids.length >= 6} onClick={() => { setDraftIds([...ids]); setDialogError(''); setOpen(true) }}>＋ 공정 추가 {ids.length}/6</Button></div></Card>
      <div className="comparison-options"><label>비교 기준<SherlogSelect ref={basisSelect} aria-label="모듈 비교 기준" value={basis} onChange={event => setBasis(event.target.value as typeof basis)}><option value="median">공정별 평균의 중앙값</option><option value="first">첫 공정 평균</option></SherlogSelect></label><label>차이 표시<SherlogSelect aria-label="차이 표시 단위" value={display} onChange={event => setDisplay(event.target.value as typeof display)}><option value="percent">차이 %</option><option value="seconds">차이 초</option></SherlogSelect></label><span className="caption">|편차| 5% 이상 10% 미만 주황 · 10% 이상 빨강 · 정상 기준 탐지 임계치와 별도</span></div>
      {analysis.problem ? <p role="alert">{analysis.problem}</p> : <div className="comparison-workspace"><Card className="result-panel"><div className="result-panel-heading"><h2 className="title-3">단계별 수행 시간</h2><span className="caption">완료 paired/normal 표본의 평균 · 합성 · 원문 조회 아님</span></div><div className="result-table-scroll"><table className="sl-table comparison-table" aria-label="모듈별 단계 평균 비교"><thead><tr><th scope="col">단계 · 회차</th>{selected.map(group => <th key={group.id} scope="col">{group.module}</th>)}</tr></thead><tbody>{analysis.rows.map(row => <tr key={row.id}><th scope="row">{row.label}<span className="caption">회차 {row.occurrence} · 기준 {numeric(row.reference)}{row.unit}</span></th>{row.cells.map(cell => {
        const group = selected.find(item => item.id === cell.groupId)!
        return <td key={cell.groupId}><button className={`comparison-cell is-${cell.tone}${activeRow?.id === row.id && activeCell?.groupId === cell.groupId ? ' is-selected' : ''}`} aria-pressed={activeRow?.id === row.id && activeCell?.groupId === cell.groupId} aria-label={`${group.module} ${row.label} 회차 ${row.occurrence} 비교 선택`} onClick={() => chooseRow(row.id,cell.groupId)} title={[`표본 ${cell.count}, 결측 ${cell.missing}, 제외 ${cell.excluded}`,cell.reason,cell.warning,cell.deltaReason,cell.deltaPercent === null ? '' : `정밀 편차 ${cell.deltaPercent}%`].filter(Boolean).join(' · ')}><strong>{numeric(cell.mean)}{cell.mean === null ? '' : row.unit}</strong><span>{display === 'percent' ? signed(cell.deltaPercent,'%') : signed(cell.deltaSeconds,'s')}</span>{cell.reason && <span className="caption">{cell.reason}</span>}</button></td>
      })}</tr>)}</tbody></table>{!analysis.rows.length && <p className="result-empty" role="status">대응할 Step 항목이 없어요. 비교 불가를 0초로 바꾸지 않아요.</p>}</div></Card>
        <Card className="result-panel comparison-detail" role="region" aria-label="선택 비교 상세"><h2 className="title-3">차이가 큰 단계</h2><span className="caption">최대 절대 편차 기준 · 상위 4개 · 같은 항목 키/회차 순</span><div className="comparison-top">{top.map(({row,cell}) => <button key={row.id} className={`is-${cell.tone}`} aria-label={`${row.label} 큰 차이 보기`} onClick={() => chooseRow(row.id,cell.groupId)}><strong>{display === 'percent' ? signed(cell.deltaPercent,'%') : signed(cell.deltaSeconds,'s')}</strong><span>{selected.find(group => group.id === cell.groupId)?.module} · {row.label} · 회차 {row.occurrence}</span></button>)}{!top.length && <p>계산 가능한 편차율이 없어요.</p>}</div>
          {activeRow && activeCell && <><h3>{activeRow.label} · 회차 {activeRow.occurrence}</h3><div className="comparison-bars" role="img" aria-label={`${activeRow.label} 공정별 평균 수행 시간`}>{activeRow.cells.map(cell => <div key={cell.groupId}><span>{selected.find(group => group.id === cell.groupId)?.module}</span><div><i className={activeCell.groupId === cell.groupId ? 'is-selected' : ''} style={{ width:`${Math.min(100, Math.max(0, (cell.mean || 0) / max * 100))}%` }} /></div><strong>{numeric(cell.mean)}{cell.mean === null ? ' 비교 불가' : activeRow.unit}</strong></div>)}</div><div className="comparison-selected"><strong>선택한 공정 · {activeGroup?.module}</strong><span>{activeGroup?.recipe} · {activeGroup?.process} · {activeGroup?.date}</span><span>{basis === 'median' ? '공정 평균 중앙값' : '첫 공정 평균'} {numeric(activeRow.reference)}{activeRow.unit}</span><span>평균 {numeric(activeCell.mean)}{activeRow.unit} · 모집단 표준편차 {numeric(activeCell.stddev)} · 유효 {activeCell.count}회 · 결측 {activeCell.missing}회 · 제외 {activeCell.excluded}회</span>{(activeCell.reason || activeCell.warning || activeCell.deltaReason) && <p role="status">{[activeCell.reason,activeCell.warning,activeCell.deltaReason].filter(Boolean).join(' · ')}</p>}</div><div className="comparison-baseline-action"><p className="caption">현재 분석의 레시피·공정 범위를 실행별 히트맵으로 확인합니다.</p><Button disabled={!onHeatmap} onClick={onHeatmap}><ChartNoAxesCombinedIcon aria-hidden="true" />정상 기준 탭에서 보기</Button></div><p className="caption">이 기준은 공정군 평균 비교 기준이에요. 저장된 정상 기준의 통계나 실제 탐지 결과로 표시하지 않아요.</p></>}
        </Card></div>}
    </>}
    <Dialog open={open} onOpenChange={setOpen}><DialogContent className="profile-dialog comparison-dialog" onCloseAutoFocus={event => { event.preventDefault(); if (addButton.current && !addButton.current.disabled) addButton.current.focus(); else basisSelect.current?.focus() }}><DialogHeader><DialogTitle>비교 공정군 선택 · 합성</DialogTitle><DialogDescription>같은 레시피·공정 유형·프로파일의 공정군 2~6개만 비교해요. 취소하면 기존 선택을 유지해요.</DialogDescription></DialogHeader><div className="comparison-picker">{catalog?.groups.map(group => {
      const reason = eligibility(group, seed)
      return <label key={group.id} className="comparison-picker-row"><input type="checkbox" aria-label={`${group.module} ${group.id} 선택`} checked={draftIds.includes(group.id)} disabled={Boolean(reason) || (!draftIds.includes(group.id) && draftIds.length >= 6)} onChange={event => toggleDraft(group.id,event.target.checked)} /><span><strong>{group.module}</strong><span className="caption">{group.recipe} · {group.process} · 프로파일 v{group.profileVersion} · {group.date}</span><span className="caption">{reason || `완료 ${completeRuns(group).length}회 · 제외 ${group.runs.length - completeRuns(group).length}회 · 합성`}</span></span></label>
    })}</div><p role="status">{dialogError || draftProblem || `${draftIds.length}개 공정군 선택`}</p><DialogFooter><Button variant="outline" onClick={() => setOpen(false)}>취소</Button><Button disabled={Boolean(draftProblem)} onClick={() => { setIds([...draftIds]); setOpen(false) }}>선택 적용</Button></DialogFooter></DialogContent></Dialog>
  </section>
}

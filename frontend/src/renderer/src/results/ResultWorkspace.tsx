import { SherlogSelect } from '../components/ui/select'
import { SelectableTableRow } from '../components/ui/selectable-table-row'
import { BaselineHeatmapScreen } from './baseline-heatmap/BaselineHeatmapScreen'
import { createMockHeatmapAdapter } from './baseline-heatmap/mockAdapter.ts'
import type { HeatmapAdapter } from './baseline-heatmap/model.ts'
import { ModuleComparisonScreen } from './module-comparison/ModuleComparisonScreen'
import { PatchComparisonScreen } from './patch-comparison/PatchComparisonScreen'
import { seedKey, type ComparisonSeed } from './module-comparison/types.ts'
import { AnomalyScreen } from './AnomalyScreen'
import { Evidence } from './EvidenceTable'
import { useEffect, useRef, useState } from 'react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import type { ResultNavigationRequest } from '../components/navigation'
import { SideNavigation } from '../components/SideNavigation'
import type { ResultHandoff } from '../analysis-progress/types.ts'
import { createMockResultAdapter } from './mockAdapter.ts'
import { csv, filterEvents, initialFilter, nextError, statusLabels, waferCounts, waferStatus, type EventFilter } from './model.ts'
import type { ExecutionResult, Judgment, ResultAdapter, ResultDataset, ResultEvent, ResultStatus } from './types.ts'
import './style.css'

const clock = (time: string) => time.split(' ').at(-1) || time
function Status({ row }: { row: ExecutionResult }) { return <Badge variant="outline" className={`result-status is-${row.pairing === 'not_run' ? 'unknown' : row.status}`}>{row.pairing === 'not_run' ? '실행 안 됨' : `${statusLabels[row.status]} · ${row.endStatus === 'aborted' ? 'ABORTED' : row.pairing === 'range_cut' ? '범위 잘림' : row.status === 'normal' ? '목업' : '후보'}`}</Badge> }
export function ResultWorkspace({ handoff, adapter, onHome, onSettings, onEdit, onSectionChange, navigation }: { navigation?:ResultNavigationRequest; onSectionChange?: (section: string) => void; handoff: ResultHandoff; adapter?: ResultAdapter; onHome: () => void; onSettings: () => void; onEdit: () => void }) {
  const [source] = useState(() => adapter || createMockResultAdapter())
  const [data, setData] = useState<ResultDataset | null>(null), [error, setError] = useState(''), [retry, setRetry] = useState(0)
  const [view, setView] = useState<'list' | 'detail' | 'timeline' | 'anomaly' | 'comparison' | 'patch' | 'heatmap'>('list'), [executionId, setExecutionId] = useState(''), [eventId, setEventId] = useState('')
  const [heatmap, setHeatmap] = useState<{ context: string; adapter: HeatmapAdapter } | null>(null)
  const [comparisonSeed, setComparisonSeed] = useState<ComparisonSeed | null>(null)
  const [anomalyFocus, setAnomalyFocus] = useState<{ executionId: string; token: number } | undefined>()
  const [detailCandidate, setDetailCandidate] = useState('')
  const [judgments, setJudgments] = useState<Record<string, Judgment[]>>({})
  const externalSection = useRef<ResultNavigationRequest['section'] | null>(null)
  useEffect(() => {
    const controller = new AbortController(); let current = true
    setData(null); setError('')
    source.load(handoff, controller.signal).then(result => {
      if (!current) return
      if (result.source !== 'mock' || result.runId !== handoff.runId || result.requestKey !== handoff.snapshot.requestKey) throw Error('현재 작업과 조회 결과가 일치하지 않아요.')
      setData(result)
    }).catch(reason => { if (current) setError(reason instanceof Error ? reason.message : '결과를 불러오지 못했어요.') })
    return () => { current = false; controller.abort() }
  }, [source, handoff, retry])
  useEffect(() => { document.querySelector<HTMLElement>('.result-main h1')?.focus() }, [view, executionId, data])
  const execution = data?.executions.find(row => row.id === executionId)
  const open = (id: string, target: 'detail' | 'timeline', event = '', candidate = '') => { setDetailCandidate(candidate); setExecutionId(id); setEventId(event); setView(target) }
  const reading = handoff.request.selection.reading
  function compare(row: ExecutionResult) {
    const next: ComparisonSeed = { runId: data!.runId, executionId: row.id, module: reading.logs.moduleId.replace(/^module/, 'Module'), date: reading.logs.date, recipe: row.recipe, process: row.process, profileId: reading.profile.id, profileVersion: reading.profile.version }
    setComparisonSeed(current => current && current.runId === next.runId && current.recipe === next.recipe && current.process === next.process && current.profileId === next.profileId && current.profileVersion === next.profileVersion ? current : next)
    setView('comparison')
  }
  function openAnomaly(row: ExecutionResult) {
    if (!row.candidates.length) return
    setAnomalyFocus(current => ({ executionId: row.id, token: (current?.token || 0) + 1 }))
    setView('anomaly')
  }
  function openComparison() {
    if (comparisonSeed) setView('comparison')
    else { const first = data?.executions.find(row => row.pairing === 'paired' && row.endStatus === 'normal') || data?.executions[0]; if (first) compare(first) }
  }
  function openHeatmap(recipe?: string, process: 'PROC' | 'POST' = 'PROC') {
    if (!data) return
    if (!recipe && heatmap) { setView('heatmap'); return }
    const row = data.executions.find(item => (!recipe || item.recipe === recipe) && item.process === process)
    if (!row) return
    const context = JSON.stringify([data.runId, reading.logs.moduleId, reading.profile.id, reading.profile.version, row.recipe, row.process])
    setHeatmap(current => current?.context === context ? current : { context, adapter: createMockHeatmapAdapter(data, row.recipe, row.process) }); setView('heatmap')
  }
  useEffect(()=>{if(!navigation||!data)return;externalSection.current=navigation.section;if(navigation.section==='results')setView('list');else if(navigation.section==='anomaly')setView('anomaly');else if(navigation.section==='comparison')openComparison();else if(navigation.section==='patch')setView('patch');else openHeatmap()
    // Apply each external navigation once, including a repeat click on the same section.
  },[navigation?.sequence,data])
  useEffect(() => {
    if (!data) return
    const section = view === 'heatmap' ? 'heatmap' : view === 'anomaly' ? 'anomaly' : view === 'comparison' ? 'comparison' : view === 'patch' ? 'patch' : 'results'
    if (externalSection.current && externalSection.current !== section) return
    externalSection.current = null
    onSectionChange?.(section === 'heatmap' ? '정상 기준' : section === 'anomaly' ? '이상 분석' : section === 'comparison' ? '모듈 비교' : section === 'patch' ? '패치 비교' : '웨이퍼 결과')
  }, [data, view, onSectionChange])
  return <div className="app-with-navigation"><SideNavigation onHeatmap={data ? () => openHeatmap() : undefined} current={view === 'heatmap' ? 'heatmap' : view === 'anomaly' ? 'anomaly' : view === 'comparison' ? 'comparison' : view === 'patch' ? 'patch' : 'results'} onComparison={data?.executions.length ? openComparison : undefined} onPatch={data ? () => setView('patch') : undefined} onAnomaly={() => setView('anomaly')} onHome={onHome} onSettings={onSettings} onResults={() => setView('list')} /><main className="selection-main result-main">
    <h1 className="title-1" tabIndex={-1}>{view === 'heatmap' ? '정상 기준' : view === 'comparison' ? '모듈 비교' : view === 'patch' ? '패치 비교' : view === 'anomaly' ? '이상 분석' : view === 'list' || !execution ? '웨이퍼별 실행' : `Wafer #${String(execution.slot).padStart(2, '0')}${view === 'timeline' ? ' 타임라인' : ' 실행 상세'}`}</h1>
    <p className="result-disclosure" role="note">합성 결과 미리보기 · 실제 분석 결과가 아니에요. 파일·행·시각도 합성 근거예요. 실제 API·AI·DB 저장은 연결하지 않았어요.{handoff.snapshot.status === 'partial' && ' 목업 분석의 일부 실패 상태에서 열었어요.'}</p>
    <Card className="result-context"><span>{reading.logs.date} · {reading.logs.moduleId} · {reading.profile.name} v{reading.profile.version} · 요청의 선택 조건</span><Button variant="outline" size="sm" onClick={onEdit}>설정 바꾸기</Button></Card>
    {!data && !error && <p role="status">합성 결과를 불러오고 있어요…</p>}
    {error && <Card className="result-panel" role="alert"><p>{error}</p><Button variant="outline" onClick={() => setRetry(value => value + 1)}>결과 다시 조회</Button></Card>}
    {data && <div hidden={view !== 'anomaly'}><AnomalyScreen key={data.runId} data={data} selection={handoff.request.selection} focus={anomalyFocus} onOpen={open} onHeatmap={openHeatmap} /></div>}
    {data && comparisonSeed && <div hidden={view !== 'comparison'}><ModuleComparisonScreen key={seedKey(comparisonSeed)} seed={comparisonSeed} onHeatmap={() => openHeatmap(comparisonSeed.recipe, comparisonSeed.process)} /></div>}
    {data && <div hidden={view !== 'patch'}><PatchComparisonScreen module={reading.logs.moduleId.replace(/^module/, 'Module')} date={reading.logs.date} /></div>}
    {data && heatmap && <div hidden={view !== 'heatmap'}><BaselineHeatmapScreen key={heatmap.context} context={heatmap.context} adapter={heatmap.adapter} /></div>}
    {data && view !== 'heatmap' && view !== 'anomaly' && view !== 'comparison' && view !== 'patch' && (view === 'list' || !execution ? <ExecutionList data={data} onAnomaly={openAnomaly} onCompare={compare} onOpen={open} /> : view === 'detail' ? <ExecutionDetail key={`${execution.id}:${detailCandidate}`} initialCandidate={detailCandidate} row={execution} onCompare={() => compare(execution)} onList={() => setView('list')} onTimeline={id => open(execution.id, 'timeline', id)} judgments={judgments} onJudgment={(id, judgment) => setJudgments(rows => ({ ...rows, [id]: [...(rows[id] || []), judgment] }))} /> : <Timeline key={execution.id} row={execution} onCompare={() => compare(execution)} initialEvent={eventId} onList={() => setView('list')} onDetail={() => open(execution.id, 'detail')} onAdjacent={direction => {
      const rows = data.executions.filter(row => row.process === execution.process && row.pairing !== 'not_run')
      const index = rows.findIndex(row => row.id === execution.id) + direction
      if (rows[index]) open(rows[index].id, 'timeline')
    }} hasPrevious={data.executions.some(row => row.process === execution.process && row.pairing !== 'not_run' && row.slot < execution.slot)} hasNext={data.executions.some(row => row.process === execution.process && row.pairing !== 'not_run' && row.slot > execution.slot)} />)}
  </main></div>
}

function ExecutionList({ data, onOpen, onCompare, onAnomaly }: { onAnomaly: (row: ExecutionResult) => void; onCompare: (row: ExecutionResult) => void; data: ResultDataset; onOpen: (id: string, target: 'detail' | 'timeline', event?: string) => void }) {
  const [status, setStatus] = useState<ResultStatus | ''>(''), [sort, setSort] = useState('priority'), [process, setProcess] = useState('all'), [recipe, setRecipe] = useState(''), [selected, setSelected] = useState<string[]>([])
  const selectedRows = data.executions.filter(row => selected.includes(row.id))
  const selectedProblem = !selectedRows.length ? '공정을 먼저 골라 주세요.' : selectedRows.some(row => row.recipe !== selectedRows[0].recipe || row.process !== selectedRows[0].process) ? '같은 레시피·공정 유형을 골라 주세요.' : ''
  const counts = waferCounts(data.executions)
  const statuses = new Map(data.executions.map(row => [row.waferId, waferStatus(data.executions.filter(item => item.waferId === row.waferId))]))
  const ranks = { stopped: 0, unknown: 1, warning: 2, normal: 3 }
  const rows = data.executions.filter(row => (!status || statuses.get(row.waferId) === status) && (process === 'all' || row.process === process) && row.recipe.toLowerCase().includes(recipe.toLowerCase())).sort((a, b) => (sort === 'priority' ? ranks[statuses.get(a.waferId)!] - ranks[statuses.get(b.waferId)!] : 0) || a.slot - b.slot || (a.process === 'PROC' ? -1 : 1))
  const alarms = data.executions.flatMap(row => row.events).filter(event => event.kind === 'Alarm').length
  return <>
    <section className="result-counts" aria-label="웨이퍼 분석 요약"><button aria-pressed={!status} onClick={() => setStatus('')}><span>처리한 웨이퍼</span><strong>{counts.total}<small>장</small></strong></button>{(['stopped', 'warning', 'normal'] as const).map(value => <button key={value} className={`is-${value}`} aria-pressed={status === value} onClick={() => setStatus(status === value ? '' : value)}><span>{statusLabels[value]}</span><strong>{counts[value]}<small>장</small></strong></button>)}</section>
    <div className="result-metrics"><Card><span>알람 관측 · 합성</span><strong>{alarms}줄</strong></Card><Card><span>표시한 합성 로그</span><strong>{data.executions.reduce((sum, row) => sum + row.events.length, 0)}줄</strong></Card><Card><span>AI 최종 분류</span><strong>미요청</strong></Card><Card><span>실제 파싱 성공률</span><strong>미확인</strong></Card></div>
    <Card className="result-priority"><strong>중단 관측 웨이퍼부터 확인해요</strong>{data.executions.filter(row => row.process === 'PROC' && row.endStatus === 'aborted').map(row => <Button key={row.id} variant="outline" size="sm" onClick={() => onOpen(row.id, 'detail')}>{row.waferId} · ABORTED</Button>)}</Card>
    <Card className="result-panel result-list-panel"><div className="result-panel-heading"><h2 className="title-3">공정 실행 목록</h2><span className="caption">확인된 합성 웨이퍼 {counts.total}회 · PROC/POST 구분</span><div className="result-controls"><label>정렬<SherlogSelect aria-label="실행 정렬" value={sort} onChange={event => setSort(event.target.value)}><option value="priority">확인 우선순</option><option value="time">시작 시각순</option></SherlogSelect></label><label>공정<SherlogSelect aria-label="공정 종류" value={process} onChange={event => setProcess(event.target.value)}><option value="all">PROC + POST</option><option>PROC</option><option>POST</option></SherlogSelect></label><input aria-label="레시피 필터" value={recipe} onChange={event => setRecipe(event.target.value)} placeholder="레시피 검색" /></div></div>
      <div className="result-table-scroll"><table className="sl-table result-executions" aria-label="웨이퍼별 공정 실행"><thead><tr>{['선택', '슬롯', '실행 ID', '레시피', '공정', '시작', '소요', '진행', '후보', '알람', '상태', '보기'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{rows.map(row => { const checked = selected.includes(row.id); const disabled = row.pairing === 'not_run'; const choose = (value: boolean) => setSelected(ids => value ? [...ids, row.id] : ids.filter(id => id !== row.id)); return <SelectableTableRow key={row.id} aria-selected={checked} disabled={disabled} className={row.process === 'POST' ? 'result-post' : ''} onSelect={() => choose(!checked)}><td><input type="checkbox" aria-label={`${row.waferId} ${row.process} 선택`} checked={checked} disabled={disabled} onChange={event => choose(event.target.checked)} /></td><td>{row.slot}</td><th scope="row"><button className="result-link" disabled={disabled} onClick={() => onOpen(row.id, 'detail')}>{row.waferId}</button></th><td>{row.recipe}</td><td>{row.process}</td><td>{row.start || '—'}</td><td>{row.durationSeconds === null ? '—' : `${row.durationSeconds}s`}</td><td>{row.completedSteps}/{row.totalSteps}</td><td>{row.candidates.length}</td><td>{row.events.filter(event => event.kind === 'Alarm').length}</td><td><Status row={row} /></td><td><div className="result-row-actions"><Button variant="ghost" size="sm" disabled={disabled} onClick={() => onOpen(row.id, 'timeline')} aria-label={`${row.waferId} ${row.process} 타임라인`}>타임라인</Button><Button variant="ghost" size="sm" disabled={disabled} onClick={() => onOpen(row.id, 'detail')} aria-label={`${row.waferId} ${row.process} 상세`}>상세</Button>{!disabled && row.candidates.length > 0 && <Button variant="ghost" size="sm" onClick={() => onAnomaly(row)} aria-label={`${row.waferId} ${row.process} 이상 분석`}>이상 분석</Button>}<Button variant="ghost" size="sm" disabled={disabled} onClick={() => onCompare(row)} aria-label={`${row.waferId} ${row.process} 모듈 비교`}>모듈 비교</Button></div></td></SelectableTableRow> })}</tbody></table>{!rows.length && <p className="result-empty" role="status">조건에 맞는 실행이 없어요.</p>}</div><p className="caption result-panel-foot">{selected.length}개 실행 선택 · 모듈 비교는 같은 범위의 완료 공정 평균을 비교해요. 알람 수는 ACT/CLR 쌍 수가 아닌 합성 관측 행 수예요.</p><div className="result-panel-heading"><Button variant="outline" disabled={Boolean(selectedProblem)} onClick={() => onCompare(selectedRows[0])}>선택한 공정군 비교</Button><span className="caption">{selectedProblem || '동일 작업·레시피·공정은 한 공정군으로 넣어요. 다른 모듈은 합성 예시에서 추가해요.'}</span></div>
    </Card>
  </>
}

function ExecutionDetail({ row, initialCandidate, onCompare, onList, onTimeline, judgments, onJudgment }: { row: ExecutionResult; initialCandidate?: string; onCompare: () => void; onList: () => void; onTimeline: (event?: string) => void; judgments: Record<string, Judgment[]>; onJudgment: (id: string, judgment: Judgment) => void }) {
  const [candidateId, setCandidateId] = useState(row.candidates.find(candidate => candidate.id === initialCandidate)?.id || row.candidates[0]?.id || ''), [memo, setMemo] = useState('')
  const candidate = row.candidates.find(item => item.id === candidateId)
  const evidence = row.events.filter(event => candidate?.evidence.includes(event.id))
  const judge = (value: Judgment['value']) => { if (candidate) { onJudgment(candidate.id, { value, memo: memo.trim(), at: new Date().toISOString() }); setMemo('') } }
  return <>
    <div className="result-toolbar"><Button variant="ghost" onClick={onList}>‹ 웨이퍼별 실행</Button><span>{row.waferId} · {row.recipe} · {row.process} · {row.start || '—'} ~ {row.end || 'End 미확인'}</span><Status row={row} /><Button variant="outline" onClick={onCompare}>다른 공정군과 비교</Button><Button onClick={() => onTimeline()}>타임라인에서 보기</Button></div>
    <Card className="result-panel"><div className="result-panel-heading"><h2 className="title-3">실행 흐름 · {row.process}</h2><span className="caption">pairing: {row.pairing} · End: {row.endStatus || '미관측'} · 합성</span></div><div className="result-steps">{Array.from({ length: row.totalSteps }, (_, index) => <div key={index} className={row.endStatus === 'aborted' && index === row.completedSteps - 1 ? 'is-stopped' : index >= row.completedSteps ? 'is-pending' : ''}><strong>Step {index + 1}</strong><span>{index >= row.completedSteps ? '미관측' : row.endStatus === 'aborted' && index === row.completedSteps - 1 ? 'ABORTED 관련' : '관측 · 합성'}</span></div>)}</div></Card>
    <div className="result-detail-grid"><Card className="result-panel"><div className="result-panel-heading"><h2 className="title-3">특이사항 후보 {row.candidates.length}건</h2><span className="caption">AI 분류 전</span></div><div className="result-candidates">{row.candidates.map(item => <button key={item.id} aria-pressed={item.id === candidate?.id} onClick={() => { setCandidateId(item.id); setMemo('') }}><Badge variant="outline">{item.kind}</Badge><strong>{item.title}</strong><span className="caption">{row.events.find(event => event.id === item.evidence[0])?.file}:{row.events.find(event => event.id === item.evidence[0])?.line}</span></button>)}{!row.candidates.length && <p className="result-empty">이 합성 실행에는 후보가 없어요. 실제 이상 없음 판정이 아니에요.</p>}</div></Card>
      <Card className="result-panel result-detail-body">{candidate ? <>
        <Badge variant="outline">관측 사실 · 후보</Badge><h2 className="title-3">{candidate.title}</h2><h3>관찰 사실</h3><p>{candidate.fact}</p><p>{candidate.impact}</p>
        <h3>연결 근거</h3><Evidence events={evidence} onEvent={id => onTimeline(id)} /><p className="caption">시간이 가깝다는 이유로 인과관계를 확정하지 않아요.</p>
        <section className="result-ai"><h3>AI 해석 · 미요청</h3><p>사내 AI 연결 후 사용자가 요청한 근거만 분석해요. 현재는 원인 설명·최종 분류가 없어요.</p><Button variant="outline" disabled>AI 해석 요청 · 준비 중</Button></section>
        <h3>근거 원문 흐름</h3><Evidence events={row.events.filter(event => candidate.evidence.includes(event.id) || event.level === 'ERROR')} onEvent={id => onTimeline(id)} />
        <h3>확인할 것</h3><p>{candidate.check}</p><div className="result-feedback"><label htmlFor="result-memo">이 후보에 남길 메모 · 세션만 보관</label><textarea id="result-memo" maxLength={1000} value={memo} onChange={event => setMemo(event.target.value)} /><div><Button variant="outline" onClick={() => judge('checked')}>확인함</Button><Button variant="outline" onClick={() => judge('irrelevant')}>관련 없음</Button><Button variant="outline" disabled={!memo.trim()} onClick={() => judge('memo')}>메모 남기기</Button></div><p role="status">{(judgments[candidate.id] || []).length}개 판단 기록 · 원래 후보·End 상태·AI 분류는 변경하지 않아요.</p><ul>{(judgments[candidate.id] || []).map((entry, index) => <li key={index}>{entry.value === 'checked' ? '확인함' : entry.value === 'irrelevant' ? '관련 없음' : '메모'} · {entry.memo} <time>{entry.at}</time></li>)}</ul></div>
      </> : <p>후보가 없어요. 타임라인에서 합성 원문을 확인할 수 있어요.</p>}</Card>
    </div>
  </>
}

function Timeline({ row, initialEvent, onCompare, onList, onDetail, onAdjacent, hasPrevious, hasNext }: { row: ExecutionResult; initialEvent: string; onCompare: () => void; onList: () => void; onDetail: () => void; onAdjacent: (direction: 1 | -1) => void; hasPrevious: boolean; hasNext: boolean }) {
  const [filter, setFilter] = useState<EventFilter>(initialFilter), [selected, setSelected] = useState(initialEvent || row.events[0]?.id || ''), [notice, setNotice] = useState(''), [viewport, setViewport] = useState({ top: 0, height: 1 })
  const list = useRef<HTMLDivElement>(null), search = useRef<HTMLInputElement>(null)
  const visible = filterEvents(row.events, filter), event = row.events.find(item => item.id === selected)
  const toggle = (field: 'kinds' | 'levels' | 'types', value: string) => setFilter(state => ({ ...state, [field]: state[field].includes(value) ? state[field].filter(item => item !== value) : [...state[field], value] }))
  const pick = (id: string) => { setSelected(id); requestAnimationFrame(() => list.current?.querySelector<HTMLElement>(`[data-event-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: 'nearest' })) }
  useEffect(() => { if (initialEvent) pick(initialEvent) }, [initialEvent])
  useEffect(() => { const element = list.current; if (element) { element.scrollTop = 0; setViewport({ top: 0, height: Math.min(1, element.clientHeight / Math.max(1, element.scrollHeight)) }) } }, [filter])
  const jump = (direction: 1 | -1) => { const id = nextError(visible, selected, direction); if (id) { pick(id); setNotice('표시 중인 ERROR로 이동했어요.') } else setNotice('현재 필터에 ERROR가 없어요.') }
  function download() {
    const url = URL.createObjectURL(new Blob([csv(visible)], { type: 'text/csv;charset=utf-8;' }))
    const a = document.createElement('a'); a.href = url; a.download = `SHERLOG_MOCK_${row.waferId}_${row.process}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); setNotice(`표시 중인 합성 로그 ${visible.length}줄을 CSV로 내보냈어요.`)
  }
  const context = event ? row.events.filter(item => item.file === event.file && Math.abs(item.line - event.line) <= 15) : []
  return <>
    <div className="result-toolbar"><Button variant="ghost" onClick={onList}>‹ 웨이퍼별 실행</Button><span>{row.waferId} · {row.process}</span><Status row={row} /><Button variant="outline" disabled={!hasPrevious} onClick={() => onAdjacent(-1)}>이전 웨이퍼</Button><Button variant="outline" disabled={!hasNext} onClick={() => onAdjacent(1)}>다음 웨이퍼</Button><Button variant="outline" disabled={!visible.length} onClick={download}>목업 CSV 내보내기</Button><Button variant="outline" onClick={onCompare}>비교에 추가</Button><Button onClick={onDetail}>실행 상세 · 분석 결과</Button></div>
    <Card className="result-panel result-filters"><div className="result-filter-row"><span>파일 종류</span>{['Sequence', 'Submodule', 'Alarm'].map(value => <Button key={value} variant="outline" size="sm" aria-pressed={filter.kinds.includes(value)} onClick={() => toggle('kinds', value)}>{value}</Button>)}<label>서브모듈<SherlogSelect aria-label="서브모듈 필터" value={filter.submodule} onChange={event => setFilter(state => ({ ...state, submodule: event.target.value }))}><option value="">전체</option>{[...new Set(row.events.map(item => item.submodule))].filter(value => value !== '—').map(value => <option key={value}>{value}</option>)}</SherlogSelect></label></div>
      <div className="result-filter-row"><span>레벨</span>{['ERROR', 'WARN', 'INFO', 'DEBUG'].map(value => <Button key={value} variant="outline" size="sm" aria-pressed={filter.levels.includes(value)} onClick={() => toggle('levels', value)}>{value} {row.events.filter(event => event.level === value).length}</Button>)}</div>
      <div className="result-filter-row"><span>이벤트</span>{[['run', 'Run'], ['end', 'End'], ['alarm', '알람'], ['parameter', '파라미터']].map(([value, label]) => <Button key={value} variant="outline" size="sm" aria-pressed={filter.types.includes(value)} onClick={() => toggle('types', value)}>{label}</Button>)}<label><input type="checkbox" checked={filter.context} onChange={event => setFilter(state => ({ ...state, context: event.target.checked }))} />알람·ERROR 전후 15줄만</label><Button variant="outline" size="sm" onClick={() => setFilter(initialFilter())}>필터 초기화</Button></div>
      <div className="result-filter-row"><input ref={search} type="search" aria-label="로그 검색" value={filter.query} onChange={event => setFilter(state => ({ ...state, query: event.target.value }))} placeholder="메시지·파일·시각 검색" /><Button variant="outline" size="sm" onClick={() => jump(-1)}>이전 ERROR</Button><Button variant="outline" size="sm" onClick={() => jump(1)}>다음 ERROR</Button></div>
    </Card>
    <Card className="result-panel"><div className="result-panel-heading"><h2 className="title-3">통합 로그</h2><span>{visible.length}줄 / 합성 {row.events.length}줄</span><span className="caption">파일·행 번호는 합성 예시 · 시간순 정렬</span></div><div className="result-log-workspace"><div className="result-log-scroll" ref={list} tabIndex={0} aria-label="통합 로그 목록" onScroll={event => { const node = event.currentTarget; setViewport({ top: node.scrollTop / Math.max(1, node.scrollHeight), height: node.clientHeight / Math.max(1, node.scrollHeight) }) }} onKeyDown={event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f') { event.preventDefault(); search.current?.focus() }
      if (event.key === '[' || event.key === ']') { event.preventDefault(); jump(event.key === '[' ? -1 : 1) }
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); const index = visible.findIndex(item => item.id === selected); const target = visible[Math.max(0, Math.min(visible.length - 1, index + (event.key === 'ArrowDown' ? 1 : -1)))]; if (target) pick(target.id) }
    }}><table className="sl-table result-log-table"><thead><tr><th>시각</th><th>출처</th><th>레벨</th><th>유형</th><th>내용 / 메시지</th></tr></thead><tbody>{visible.map(item => <SelectableTableRow key={item.id} data-event-id={item.id} className={`is-${item.level.toLowerCase()}${selected === item.id ? ' is-selected' : ''}`} aria-selected={selected === item.id} onSelect={() => pick(item.id)}><td><button className="result-link" aria-label={`원문 ${item.file}:${item.line}`} onClick={() => pick(item.id)}>{clock(item.time)}</button></td><td>{item.submodule === '—' ? item.kind : item.submodule}</td><td>{item.level}</td><td>{item.type}</td><td>{item.message}</td></SelectableTableRow>)}</tbody></table>{!visible.length && <p role="status" className="result-empty">조건에 맞는 로그가 없어요. 필터를 초기화해 보세요.</p>}</div><div className="result-minimap" aria-label="로그 미니맵">{visible.map(item => <button key={item.id} className={`is-${item.level.toLowerCase()}`} title={`${item.level} ${clock(item.time)}`} aria-label={`미니맵 ${item.file}:${item.line}`} onClick={() => pick(item.id)} />)}<span className="result-minimap-viewport" style={{ top: `${viewport.top * 100}%`, height: `${Math.min(1, viewport.height) * 100}%` }} /></div></div></Card>
    <p role="status" className="caption">{notice}</p>
    <Card className="result-panel"><div className="result-panel-heading"><h2 className="title-3">원문 로그 · 합성</h2><span className="caption">등록된 합성 행만 표시 · 실제 연속 원문 조회 아님</span><span>{event ? `${event.file} : L${event.line}` : '선택한 행 없음'}</span></div>{event && <div className="result-source-grid"><div className="result-source-lines" tabIndex={0} aria-label="선택 원문 문맥">{context.map(item => <div key={item.id} className={item.id === event.id ? 'is-selected' : ''}><span>{item.line}</span><code>{item.raw}</code></div>)}</div><dl><dt>시각</dt><dd>{event.time}</dd><dt>출처</dt><dd>{event.file}:{event.line}</dd><dt>종류</dt><dd>{event.kind}</dd><dt>레벨</dt><dd>{event.level}</dd><dt>이벤트</dt><dd>{event.type}</dd><dt>실행</dt><dd>{row.waferId} · {row.process}</dd></dl></div>}</Card>
  </>
}

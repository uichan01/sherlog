import { SherlogSelect } from '../components/ui/select'
import { useEffect, useMemo, useState } from 'react'
import { RotateCcwIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Badge } from '../components/ui/badge'
import { Card } from '../components/ui/card'
import type { ComparisonSelection } from '../baseline-selection/types.ts'
import type { ResultDataset } from './types.ts'
import { Evidence } from './EvidenceTable'
import { alarmHistogram, anomalyGroups, visibleGroups } from './anomalyModel.ts'
import './anomaly.css'

const kindLabels = { interruption: '중단 관련 후보', parameter: '값 이상 후보', alarm: '알람 관련 후보', other: '기타 후보' }
export function AnomalyScreen({ data, selection, focus, onOpen, onHeatmap }: { focus?: { executionId: string; token: number }; onHeatmap?: (recipe: string, process: 'PROC' | 'POST') => void; data: ResultDataset; selection: ComparisonSelection; onOpen: (id: string, view: 'detail' | 'timeline', event?: string, candidate?: string) => void }) {
  const groups = useMemo(() => anomalyGroups(data), [data])
  const distribution = useMemo(() => {
    try { return { bins: alarmHistogram(data.executions.flatMap(row => row.events)), error: '' } }
    catch (error) { return { bins: [], error: error instanceof Error ? error.message : '분포를 표시하지 못했어요.' } }
  }, [data])
  const [kind, setKind] = useState(''), [query, setQuery] = useState(''), [minute, setMinute] = useState<number | null>(null), [selectedId, setSelectedId] = useState('')
  useEffect(() => {
    if (!focus) return
    setKind(''); setQuery(''); setMinute(null)
    setSelectedId(groups.find(group => group.execution.id === focus.executionId)?.id || '')
  }, [focus, groups])
  const visible = useMemo(() => visibleGroups(groups, kind, query, minute), [groups, kind, query, minute])
  const selected = visible.find(group => group.id === selectedId) || visible[0]
  const total = distribution.bins.reduce((sum, bin) => sum + bin.count, 0), maximum = Math.max(1, ...distribution.bins.map(bin => bin.count))
  const selectedBaseline = selected && selection.choices.find(choice => choice.recipe === selected.execution.recipe && choice.processType === selected.execution.process)?.baseline
  function reset() { setKind(''); setQuery(''); setMinute(null); setSelectedId('') }
  return <section className="anomaly-screen" aria-label="이상 분석 결과">
    <p className="caption">{groups.length}개 미분류 합성 후보 묶음 · 같은 실행의 근거만 모으며 실제 사건 분석·AI 최종 선별은 수행하지 않아요.</p>
    <Card className="result-panel"><div className="result-panel-heading"><h2 className="title-3">알람 개수</h2><span className="caption">1분 단위 · ACT 관측 행 {total}개 · 후보 수와 다름</span>{minute !== null && <Button variant="outline" size="sm" onClick={() => setMinute(null)}>시간 선택 해제</Button>}</div>
      {distribution.error ? <p className="result-empty" role="alert">{distribution.error}</p> : !distribution.bins.length ? <p className="result-empty" role="status">알람 관측 범위를 알 수 없어요. 미관측을 0건으로 확정하지 않아요.</p> : <>
        <div className="anomaly-histogram" role="group" aria-label="1분별 합성 알람 분포">{distribution.bins.map(bin => <button key={bin.start} type="button" aria-pressed={minute === bin.start} aria-label={`${bin.label} ACT ${bin.count}개`} title={`${bin.label} 이상 다음 분 미만 · ACT ${bin.count}개`} onClick={() => { setMinute(minute === bin.start ? null : bin.start); setSelectedId('') }}><span className={`anomaly-bar${minute === bin.start ? ' is-selected' : ''}`} style={{ height: `${Math.max(3, bin.count / maximum * 100)}%` }} /><span className="anomaly-bin-count">{bin.count}</span></button>)}</div><div className="anomaly-chart-labels"><span>{distribution.bins[0].label}</span><span>막대를 선택하면 그 분에 근거가 있는 후보만 보여요. 높이는 원인·중요도 판정이 아니에요.</span><span>{distribution.bins.at(-1)!.label}</span></div>
      </>}
    </Card>
    <div className="anomaly-classification" role="group" aria-label="AI 최종 분류 상태"><strong>미분류 후보 {groups.length}</strong>{['핵심 오류', '특이사항', '관련 알람', '참고 알람'].map(label => <Button key={label} variant="ghost" size="sm" disabled>{label} —</Button>)}<span className="caption">AI 미요청 · 0건 판정 아님</span></div>
    <Card className="result-panel anomaly-filters"><label>후보 종류<SherlogSelect aria-label="이상 후보 종류" value={kind} onChange={event => setKind(event.target.value)}><option value="">전체</option>{Object.entries(kindLabels).map(([value,label]) => <option key={value} value={value}>{label}</option>)}</SherlogSelect></label><input type="search" aria-label="이상 후보 검색" value={query} onChange={event => setQuery(event.target.value)} placeholder="웨이퍼·메시지·파일 검색" /><Button className="anomaly-reset-button" variant="secondary" size="sm" onClick={reset}><RotateCcwIcon aria-hidden="true" />필터 초기화</Button><span className="caption" role="status">표시 {visible.length}/{groups.length}개{minute !== null ? ' · 시간 필터 적용' : ''}</span></Card>
    <div className="anomaly-workspace"><Card className="result-panel anomaly-candidate-panel"><h2 className="visually-hidden">이상 후보 목록</h2><div className="anomaly-candidate-list">{visible.map(group => <button key={group.id} className={`anomaly-candidate is-${group.kind}`} aria-pressed={selected?.id === group.id} onClick={() => setSelectedId(group.id)}><div><Badge variant="outline">{kindLabels[group.kind]}</Badge><time>{group.representative.time.split(' ').at(-1)}</time></div><strong>{group.title}</strong><span className="caption">{group.execution.waferId} · {group.execution.process} · {group.evidence.length}개 합성 근거</span></button>)}{!visible.length && <p role="status" className="result-empty">조건에 맞는 후보가 없어요. 필터를 초기화해 보세요.</p>}</div></Card>
      <Card className="result-panel anomaly-detail" role="region" aria-label="선택 이상 후보 상세">{selected ? <>
        <div className="anomaly-detail-heading"><h2 className="title-3">{selected.title}</h2><Badge variant="outline">미분류 · {kindLabels[selected.kind]}</Badge></div>
        <dl className="anomaly-facts"><dt>실행 영향</dt><dd>{selected.execution.waferId} · {selected.execution.process} {selected.execution.completedSteps}/{selected.execution.totalSteps} · {selected.execution.reason}</dd><dt>관측 범위</dt><dd>{selected.evidence[0].time} ~ {selected.evidence.at(-1)!.time}</dd><dt>묶음 근거</dt><dd>동일한 합성 실행 · {selected.evidence.length}개 근거 · {selected.candidates.length}개 후보</dd><dt>정상 기준</dt><dd>{selectedBaseline ? `${selectedBaseline.name} v${selectedBaseline.version} 선택 · 실제 비교값 미연결` : '이 범위는 정상 기준 비교 안 함'} </dd><dt>연결 범위</dt><dd>{[...new Set(selected.evidence.map(event => event.submodule === '—' ? event.kind : event.submodule))].join(' · ')}</dd></dl>
        <section className="result-ai"><h3>AI 해석 · 미요청</h3><p>현재는 관측된 합성 근거만 표시해요. AI 최종 분류·예상 원인 설명은 연결하지 않았어요. 시간 순서만으로 인과관계를 확정하거나 로그에 없는 HW 상태를 추정하지 않아요.</p><Button variant="outline" disabled>AI 해석 요청 · 준비 중</Button></section>
        <div className="anomaly-evidence-heading"><h3>묶인 기록 {selected.evidence.length}건</h3><span className="caption">파일·행·시각은 합성 예시 · 인과관계 미확정</span></div><Evidence events={selected.evidence} onEvent={event => onOpen(selected.execution.id, 'timeline', event)} />
        <div className="anomaly-actions"><Button onClick={() => onOpen(selected.execution.id, 'detail', '', selected.candidates[0].id)}>확인 지점 보기</Button><Button variant="outline" onClick={() => onOpen(selected.execution.id, 'timeline', selected.representative.id)}>타임라인에서 보기</Button><Button variant="outline" disabled={!onHeatmap} onClick={() => onHeatmap?.(selected.execution.recipe, selected.execution.process)}>정상 기준 히트맵 · 합성</Button></div><p className="caption">실행 상세에서 관측 사실과 세션 판단을 확인할 수 있어요. 실제 정상 기준 수치 비교와 AI 호출은 후속 연동이에요.</p>
      </> : <p className="result-empty">표시할 후보가 없어요. 이전 후보의 상세를 그대로 표시하지 않아요.</p>}</Card>
    </div>
  </section>
}

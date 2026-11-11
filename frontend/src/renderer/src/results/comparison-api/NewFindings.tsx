import { useState } from 'react'
import { ChevronDownIcon, ChevronRightIcon, FileTextIcon, TriangleAlertIcon } from 'lucide-react'
import type { ApiBaselineComparison, ApiSourceExcerpt } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Tooltip, TooltipContent, TooltipTrigger } from '../../components/ui/tooltip'
import { findingGroups, newFindingWarning } from './heatmapPresentation.ts'

// -546: 정상 기준에 없던 로그·알람을 분석 대기 목록처럼 그룹마다 접고 편다(처음엔 접힘). 한 줄 = [뱃지] 이름 · 위치·횟수 · 원문 아이콘
// 행이 없는 그룹은 제목 옆 개수(0)만 보이고 펼쳐도 아래에 아무것도 없다
// onAnomaly: 오른쪽 위 아이콘은 이 분석의 이상 분석, 행의 ⚠ 아이콘은 그 줄이 든 공정의 이상 분석을 연다(없으면 아이콘도 없음)
export function NewFindings({ heat, picked, source, onSource, onClose, onAnomaly }: { heat: ApiBaselineComparison; picked: number; source: ApiSourceExcerpt | null; onSource: (job_id: string, event_id: string) => void; onClose: () => void; onAnomaly?: (processId?: string) => void }) {
  const [opened, setOpened] = useState<string[]>([])
  const warned = heat.warnings.map(newFindingWarning).filter((x): x is string => !!x)
  return <Card className="actual-comparison-panel heat-findings" role="region" aria-label="정상 기준에 없던 로그·알람">
    {onAnomaly && <Tooltip><TooltipTrigger asChild><Button className="heat-findings-anomaly" variant="outline" size="icon-sm" aria-label="이 분석의 이상 분석 보기" onClick={() => onAnomaly()}><TriangleAlertIcon aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>이상 분석 보기</TooltipContent></Tooltip>}
    {warned.length > 0 && <p className="caption" role="note">{warned.join(' · ')}</p>}
    {!heat.baseline_processes ? <p>비교할 정상 기준 표본 없음</p> : findingGroups(heat).map(group => {
      const open = opened.includes(group.key), id = `heat-findings-${group.key}`
      return <section key={group.key} className="heat-findings-group">
        <h2 className="heat-findings-heading"><button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpened(open ? opened.filter(x => x !== group.key) : [...opened, group.key])}>
          {open ? <ChevronDownIcon aria-hidden="true" /> : <ChevronRightIcon aria-hidden="true" />}{group.title}<span className={`heat-findings-count${group.rows.length ? ' is-some' : ''}`}>{group.rows.length}</span></button></h2>
        {open && group.rows.length > 0 && <div id={id}><ul className="heat-findings-list">{group.rows.map(x => {
          const shown = source?.job_id === x.job_id && source.event_id === x.event_id
          return <li key={`${x.job_id}:${x.event_id}`}>
            <span className={`heat-finding-badge is-${x.tone}`}>{x.badge}</span>
            <strong className="heat-findings-title" title={x.title}>{x.title}</strong>
            <span className="heat-findings-meta">{x.context} · {x.count.toLocaleString('ko-KR')}회 · 공정 {x.processes}/{picked}개</span>
            <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={`${x.title} 원문 ${shown ? '닫기' : '보기'}`} aria-pressed={shown} onClick={() => shown ? onClose() : onSource(x.job_id, x.event_id)}><FileTextIcon aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>{shown ? '원문 닫기' : '원문 보기'}</TooltipContent></Tooltip>
            {onAnomaly && x.process ? <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={`${x.title} 나온 공정의 이상 분석 보기`} onClick={() => onAnomaly(x.process)}><TriangleAlertIcon aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>이 공정의 이상 분석</TooltipContent></Tooltip> : <span aria-hidden="true" />}
            {shown && <div className="actual-source">{source.lines.map(l => <div key={l.line_no} className={l.is_target ? 'is-target' : ''}><span>{l.line_no}</span><code>{l.text}</code></div>)}</div>}
          </li>
        })}</ul></div>}
      </section>
    })}
  </Card>
}

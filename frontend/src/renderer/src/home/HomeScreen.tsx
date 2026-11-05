import { ActiveJobQueue } from './ActiveJobQueue'
import { SherlogSelect } from '../components/ui/select'
import { BackendHistory } from './BackendHistoryPanel'
import type { BackendHistoryModel } from './backendHistory.ts'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { useState, type ReactNode } from 'react'
import { ArchiveIcon, PlusIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { monthCells, moveMonth, formatDate } from '../log-selection/calendar.ts'
import { STAGE_NAMES } from '../analysis-progress/types.ts'
import { activeEntry, emptyFilter, entryStatus, filteredHistory, pageHistory, statusName, type HistoryEntry, type HistoryFilter } from './model.ts'
import { SideNavigation } from '../components/SideNavigation'
import { useCalendarKeyboard } from '../components/useCalendarKeyboard'
import type { ResultLinks } from '../components/navigation'
import './style.css'

export interface AnalysisDraftSummary {
  id: string
  savedAt: number
  title: string
  subtitle: string
  stepLabel: string
}

interface HomeScreenProps extends ResultLinks {
  entries: HistoryEntry[]
  onNew: () => void
  onOpen: (entry: HistoryEntry) => void
  onSettings?: () => void
  onResults?: () => void
  currentId?: string
  canStart?: boolean
  realMode?: boolean
  realHistory?: BackendHistoryModel | null
  onRealOpen?: (job: ApiJobListItem, result: boolean) => Promise<void>
  realJobPanel?: ReactNode
  drafts?: AnalysisDraftSummary[]
  onOpenDraft?: (id: string) => void
  onDeleteDraft?: (id: string) => void
}

export function HomeScreen({ entries, onNew, onOpen, onSettings, onResults, onAnomaly, onComparison, onPatch, onHeatmap, actual, currentId, canStart = true, realJobPanel, realMode = false, realHistory, onRealOpen, drafts = [], onOpenDraft, onDeleteDraft }: HomeScreenProps) {
  const [filter, setFilter] = useState(emptyFilter)
  const [month, setMonth] = useState('2026-10')
  const [page, setPage] = useState(1)
  const [draftsOpen, setDraftsOpen] = useState(false)
  const [deletingDraft, setDeletingDraft] = useState('')
  const active = entries.find(activeEntry)
  const rows = filteredHistory(entries, filter)
  const pagination = pageHistory(rows, page)
  const dates = new Set(entries.map(row => row.receipt.request.selection.reading.logs.date))
  const calendar = useCalendarKeyboard(monthCells(month).filter((date): date is string => date !== null), filter.date)
  const modules = [...new Set(entries.map(row => row.receipt.request.selection.reading.logs.moduleId))]
  const selectedDateRange = filter.date
    ? `${filter.date.slice(4, 6)}/${filter.date.slice(6, 8)}`
    : filter.start && filter.end
      ? `${filter.start.slice(5).replace('-', '/')}–${filter.end.slice(5).replace('-', '/')}`
      : filter.start
        ? `${filter.start.slice(5).replace('-', '/')}부터`
        : filter.end
          ? `${filter.end.slice(5).replace('-', '/')}까지`
          : ''
  const moduleName = (id: string) => id.replace(/^module/, 'Module')
  const phase = active?.update.snapshot?.stages.findIndex(row => row.status === 'running') ?? -1
  const shortLogDate = (date: string) => `${date.slice(4, 6)}/${date.slice(6, 8)}`
  const shortStartedAt = (value: number) => {
    const date = new Date(value)
    const pad = (part: number) => String(part).padStart(2, '0')
    return `${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
  }
  const savedAt = (value: number) => new Date(value).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' })

  function change(change: Partial<HistoryFilter>) {
    setFilter(value => ({ ...value, ...change }))
    setPage(1)
  }

  function resetFilters() {
    setFilter(emptyFilter())
    setPage(1)
  }

  return <div className="app-with-navigation home-shell">
    <SideNavigation current="home" onSettings={onSettings} onResults={onResults} onAnomaly={onAnomaly} onComparison={onComparison} onPatch={onPatch} onHeatmap={onHeatmap} actual={actual} />
    <main className="selection-main profile-main home-main">
      <div className="home-heading">
        <div>
          <h1 className="title-1" tabIndex={-1}>분석</h1>
          <p className="caption">로그를 고르고 기준을 정해 분석을 시작하세요.</p>
        </div>
        <div className="home-heading-actions">
          <Button variant="outline" className="home-drafts-action" disabled={Boolean(active) || !canStart} onClick={() => { setDeletingDraft(''); setDraftsOpen(true) }}><ArchiveIcon aria-hidden="true" />임시 보관함{drafts.length > 0 && <span className="home-drafts-count" aria-label={`${drafts.length}개`}>{drafts.length}</span>}</Button>
          <Button className="home-primary-action" disabled={Boolean(active) || !canStart} onClick={onNew}><PlusIcon aria-hidden="true" />새 분석 시작</Button>
        </div>
      </div>

      <Dialog open={draftsOpen} onOpenChange={open => { setDraftsOpen(open); if (!open) setDeletingDraft('') }}>
        <DialogContent className="home-drafts-dialog">
          <DialogHeader>
            <DialogTitle>임시 보관함</DialogTitle>
            <DialogDescription>현재 앱을 실행하는 동안 보관한 분석이에요. 이어서 작성할 초안을 선택하세요.</DialogDescription>
          </DialogHeader>
          {drafts.length ? <ul className="home-drafts-list" aria-label="임시 보관한 분석">
            {drafts.map(item => <li key={item.id}>
              <div className="home-draft-copy">
                <strong>{item.title}</strong>
                <span>{item.subtitle}</span>
                <span>{item.stepLabel} · {savedAt(item.savedAt)} 보관</span>
              </div>
              <div className="home-draft-actions">
                {deletingDraft === item.id ? <>
                  <span>삭제할까요?</span>
                  <Button variant="ghost" size="sm" onClick={() => setDeletingDraft('')}>취소</Button>
                  <Button variant="outline" size="sm" className="home-draft-delete-confirm" onClick={() => { onDeleteDraft?.(item.id); setDeletingDraft('') }}>삭제</Button>
                </> : <>
                  <Button variant="ghost" size="sm" onClick={() => setDeletingDraft(item.id)}>삭제</Button>
                  <Button size="sm" onClick={() => { setDraftsOpen(false); onOpenDraft?.(item.id) }}>이어 작성</Button>
                </>}
              </div>
            </li>)}
          </ul> : <div className="home-drafts-empty" role="status"><ArchiveIcon aria-hidden="true" /><strong>임시 보관한 분석이 없어요.</strong><span>분석 창을 닫을 때 ‘임시 저장’을 선택하면 여기에 모여요.</span></div>}
        </DialogContent>
      </Dialog>

      {realJobPanel}
      {realMode && realHistory && onRealOpen && <ActiveJobQueue model={realHistory} onOpen={onRealOpen}/>}

      {active && <Card role="region" aria-label="진행 중인 분석" className="home-active">
        <div>
          <h2 className="title-3">
            {formatDate(active.receipt.request.selection.reading.logs.date)} · {moduleName(active.receipt.request.selection.reading.logs.moduleId)} 분석 {active.update.cancelling ? '취소 요청 중' : active.update.starting ? '준비 중' : '진행 중'} {active.update.snapshot?.percent ?? 0}%
          </h2>
          <p className="caption">{phase >= 0 ? STAGE_NAMES[phase] : '상태 확인 중'} · {active.receipt.request.selection.reading.profile.name} v{active.receipt.request.selection.reading.profile.version}</p>
          <div className="sl-progress" role="progressbar" aria-label="홈 분석 진행률" aria-valuemin={0} aria-valuemax={100} aria-valuenow={active.update.snapshot?.percent ?? 0}>
            <i style={{ width: `${active.update.snapshot?.percent ?? 0}%` }} />
          </div>
          {active.update.error && <p role="status">{active.update.error}</p>}
        </div>
        <Button variant="outline" onClick={() => onOpen(active)}>진행 상태 보기</Button>
      </Card>}

      {realMode && realHistory && onRealOpen && <BackendHistory model={realHistory} onOpen={onRealOpen}/>}
      {!realMode && <div className="home-columns">
        <Card className="home-calendar" role="region" aria-label="분석 이력 달력">
          <div className="home-calendar-heading">
            <h2 className="title-3">{month.replace('-', '년 ')}월</h2>
            <Button variant="ghost" size="icon" aria-label="이력 달력 이전 달" onClick={() => setMonth(moveMonth(month, -1))}>‹</Button>
            <Button variant="ghost" size="icon" aria-label="이력 달력 다음 달" onClick={() => setMonth(moveMonth(month, 1))}>›</Button>
          </div>
          <p id={calendar.helpId} className="visually-hidden">방향키로 날짜를 탐색하고 Enter 또는 Space로 이력 날짜 필터를 적용하거나 해제해요. 위아래는 일주일, Home과 End는 같은 주의 처음과 마지막 날짜예요. 월은 이전 달과 다음 달 버튼으로 바꿔요.</p>
          <div className="home-calendar-grid" {...calendar.groupProps} aria-label={`${month} 분석 이력 날짜`}>
            {['일', '월', '화', '수', '목', '금', '토'].map(day => <span className="caption" key={day}>{day}</span>)}
            {monthCells(month).map((date, index) => date
              ? <button key={date} className="home-day" {...calendar.dateProps(date)} aria-label={`${formatDate(date)}${dates.has(date) ? ' 로그 있음 · 분석함' : ' 로그 없음'}`} aria-pressed={filter.date === date} onClick={() => change({ date: filter.date === date ? '' : date })}>
                {Number(date.slice(6))}{dates.has(date) && <span className="home-history-dot" aria-hidden="true" />}
              </button>
              : <span key={`empty-${index}`} />)}
          </div>
          <div className="home-calendar-legends caption" aria-label="달력 표시 안내">
            <span><i className="home-calendar-key is-log" aria-hidden="true" />로그 있음</span>
            <span><i className="home-calendar-key is-analyzed" aria-hidden="true" />분석함</span>
          </div>
          <p className="caption">날짜를 누르면 그날 로그의 분석만 보여요.</p>
          {filter.date && <p className="caption">{formatDate(filter.date)} 이력만 표시 중</p>}
        </Card>

        <Card className="home-history" role="region" aria-label="최근 분석 이력">
          <div className="home-history-heading">
            <div className="home-history-title">
              <h2 className="title-3">최근 분석 이력</h2>
              <span className="caption" aria-live="polite">{rows.length}건 · 로그 날짜{selectedDateRange && ` ${selectedDateRange}`}</span>
            </div>
            <div className="home-history-retention caption">
              <span>이 PC에서 한 분석 · 최근 50건까지 보관</span>
              <Button variant="link" size="sm" disabled={!onSettings} onClick={onSettings}>보관 설정</Button>
            </div>
          </div>
          <div className="home-filters">
            <label>시작<span className="home-date-field"><input type="date" aria-label="이력 시작 날짜" value={filter.start} onChange={event => change({ start: event.target.value })} /><span className="home-filter-calendar" aria-hidden="true" /></span></label>
            <label>끝<span className="home-date-field"><input type="date" aria-label="이력 끝 날짜" value={filter.end} onChange={event => change({ end: event.target.value })} /><span className="home-filter-calendar" aria-hidden="true" /></span></label>
            <label>모듈<span className="home-select-field"><SherlogSelect aria-label="이력 모듈" value={filter.module} onChange={event => change({ module: event.target.value })}><option value="">전체 모듈</option>{modules.map(id => <option key={id} value={id}>{moduleName(id)}</option>)}</SherlogSelect></span></label>
            <div className="home-status-filters" role="group" aria-label="이력 상태">
              {[['', '전체'], ['completed', '완료'], ['running', '분석중'], ['failed', '실패']].map(([value, label]) => <button key={label} type="button" aria-pressed={filter.status === value} onClick={() => change({ status: value })}>{label}</button>)}
            </div>
            <Button variant="ghost" size="sm" onClick={resetFilters}>조건 초기화</Button>
          </div>
          {filter.start && filter.end && filter.start > filter.end && <p role="alert" className="home-filter-error">시작 날짜가 끝 날짜보다 늦어요.</p>}
          <div className="home-table-wrap">
            <table className="sl-table">
              <thead><tr>{['분석 일시', '로그 날짜', '모듈', '레시피', '프로파일', '정상 기준', '상태', '열기'].map(name => <th key={name} scope="col">{name}</th>)}</tr></thead>
              <tbody>{pagination.items.map(row => {
                const { logs, profile } = row.receipt.request.selection.reading
                const status = entryStatus(row)
                const choices = row.receipt.request.selection.choices
                const label = status === 'running' ? '진행 보기' : status === 'failed' ? '다시 설정' : '열기'
                return <tr key={row.id} className={activeEntry(row) ? 'home-row-active' : undefined}>
                  <td className="mono-2" title={new Date(row.startedAt).toLocaleString('ko-KR')}>{shortStartedAt(row.startedAt)}</td>
                  <td className="mono-2">{shortLogDate(logs.date)}</td>
                  <td>{moduleName(logs.moduleId)}</td>
                  <td>{logs.summary.recipes.join(' · ') || '미확인'}</td>
                  <td>{profile.name} v{profile.version}</td>
                  <td>{choices.filter(choice => choice.baseline).map(choice => `${choice.recipe} ${choice.processType} · ${choice.baseline!.name} v${choice.baseline!.version}`).join(' / ') || '비교 안 함'}</td>
                  <td><Badge variant="outline" className={`home-status is-${status}`}>{statusName[status]}{activeEntry(row) ? ` ${row.update.snapshot?.percent ?? 0}%` : ''}</Badge></td>
                  <td><Button variant="outline" size="sm" className={`home-row-action is-${status}`} aria-label={`${formatDate(logs.date)} ${moduleName(logs.moduleId)} ${label}`} disabled={Boolean(active && currentId !== row.id)} onClick={() => onOpen(row)}>{label}</Button></td>
                </tr>
              })}</tbody>
            </table>
            {!rows.length && <p className="home-empty" role="status">{entries.length ? '조건에 맞는 분석 이력이 없습니다.' : '아직 분석 이력이 없습니다.'}</p>}
          </div>
          <nav aria-label="이력 페이지" className="home-pagination">
            <Button variant="ghost" disabled={pagination.page === 1} onClick={() => setPage(pagination.page - 1)}><span className="home-prev-icon" aria-hidden="true" />Previous</Button>
            <span aria-current="page">{pagination.page} / {pagination.count}</span>
            {pagination.count > 2 && <span className="home-dots" aria-hidden="true" />}
            <Button variant="ghost" disabled={pagination.page === pagination.count} onClick={() => setPage(pagination.page + 1)}>Next<span className="home-next-icon" aria-hidden="true" /></Button>
          </nav>
        </Card>
      </div>}
    </main>
  </div>
}

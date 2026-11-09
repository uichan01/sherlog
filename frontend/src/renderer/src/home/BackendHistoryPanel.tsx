import { SherlogSelect } from '../components/ui/select'
import { useRef, useState, useSyncExternalStore } from 'react'
import { RotateCcwIcon, Trash2Icon } from 'lucide-react'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { Card } from '../components/ui/card'
import { Button } from '../components/ui/button'
import { Badge } from '../components/ui/badge'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { formatDate, monthCells, moveMonth } from '../log-selection/calendar.ts'
import { jobStatus } from '../analysis-progress/backend/model.ts'
import { useCalendarKeyboard } from '../components/useCalendarKeyboard'
import { activeJob, calendarMonth, emptyHistoryFilter, type BackendHistoryModel, type HistoryFilter } from './backendHistory.ts'
import { HistoryPagination } from './HistoryPagination'
import './backend-history.css'

export function BackendHistory({ model, onOpen }: { model: BackendHistoryModel; onOpen: (job: ApiJobListItem, result: boolean) => Promise<void> }) {
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const [opening, setOpening] = useState(''), [error, setError] = useState(''), [deleting, setDeleting] = useState('')
  const [picked, setMonth] = useState('')  // '' until the user moves the calendar
  const { filter } = state
  const historyRows = state.rows.filter(row=>!activeJob(row.job))
  const pageCount = Math.max(1, Math.ceil(historyRows.length / 10))
  const currentPage = Math.min(state.pageNumber, pageCount)
  const rows = historyRows.slice((currentPage - 1) * 10, currentPage * 10)
  const shown = useRef('')  // keeps the month while a filter or reload empties the rows
  const now = new Date(), month = calendarMonth(picked, filter.start, state.calendarDates, state.loading, shown.current, `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}`)
  shown.current = month
  const calendar = useCalendarKeyboard(monthCells(month).filter((date): date is string => date !== null), filter.start === filter.end ? filter.start.replaceAll('-', '') : '')
  const mutating = Boolean(state.deleting) || Boolean(state.cancelling)
  const busy = mutating || Boolean(opening)
  const deleteTarget = rows.find(row => row.id === deleting)?.job
  const warning = state.baselineWarning
  const dates = new Set(state.calendarDates)
  function change(values: Partial<HistoryFilter>) { setError(''); setDeleting(''); model.setFilter(values) }
  async function open(job: ApiJobListItem) {
    if (opening || busy) return
    setOpening(job.job_id); setError('')
    try { await onOpen(job, !activeJob(job)); if (job.status === 'completed') model.markSeen(job.job_id) }
    catch (failure) { setError(failure instanceof Error ? failure.message : '작업 열기 실패 · 다시 시도') }
    finally { setOpening('') }
  }
  return <div className="home-columns backend-home-columns">
    <Card className="home-calendar" role="region" aria-label="분석 이력 달력">
      <div className="home-calendar-heading"><h2 className="title-3">{month.replace('-','년 ')}월</h2><Button variant="ghost" size="icon" aria-label="이력 달력 이전 달" onClick={() => setMonth(moveMonth(month,-1))}>‹</Button><Button variant="ghost" size="icon" aria-label="이력 달력 다음 달" onClick={() => setMonth(moveMonth(month,1))}>›</Button></div>
      <p id={calendar.helpId} className="visually-hidden">방향키로 날짜 이동 · Enter 또는 Space로 이력 날짜 필터 적용·해제 · 위아래는 일주일 · Home과 End는 같은 주의 처음과 마지막 날짜 · 달은 이전·다음 달 버튼으로 바꿈</p>
      <div className="home-calendar-grid" {...calendar.groupProps} aria-label={`${month} 분석 이력 날짜`}>{['일','월','화','수','목','금','토'].map(day => <span className="caption" key={day}>{day}</span>)}{monthCells(month).map((date,index) => {
        if (!date) return <span key={`blank-${index}`}/>
        const value = `${date.slice(0,4)}-${date.slice(4,6)}-${date.slice(6)}`
        const selected = filter.start === value && filter.end === value
        return <button key={date} type="button" className={`home-day${dates.has(date)?' has-history':''}`} {...calendar.dateProps(date)} disabled={mutating} aria-label={`${formatDate(date)}${dates.has(date)?' 분석 이력 있음':''}`} aria-pressed={selected} onClick={() => change({start:selected?'':value,end:selected?'':value})}>{Number(date.slice(6))}{dates.has(date)&&<i className="home-history-dot" aria-hidden="true"/>}</button>
      })}</div>
      <p className="caption home-calendar-legends"><span><i className="home-calendar-history-key" aria-hidden="true"/>분석 이력 있음</span></p>
      {state.calendarError && <div className="home-calendar-feedback"><p className="caption" role="status">{state.calendarError}</p><Button variant="ghost" size="sm" disabled={state.loading || busy} onClick={() => void model.refresh()}>달력 다시 확인</Button></div>}
      {filter.start && filter.start === filter.end && <Button variant="ghost" size="sm" disabled={mutating} onClick={() => change({start:'',end:''})}>날짜 선택 해제</Button>}
    </Card>
    <Card className="home-history backend-home-history" role="region" aria-label="최근 분석 이력">
      <div className="home-history-heading"><div className="home-history-title"><h2 className="title-3">최근 분석 이력</h2><span className="caption" role="status">{historyRows.length}건 · {currentPage}/{pageCount} 페이지</span></div></div>
      <div className="home-filters">
        <label>시작<input type="date" aria-label="실제 이력 시작 날짜" disabled={Boolean(state.deleting)} value={filter.start} onChange={event => change({start:event.target.value})}/></label>
        <label>끝<input type="date" aria-label="실제 이력 끝 날짜" disabled={Boolean(state.deleting)} value={filter.end} onChange={event => change({end:event.target.value})}/></label>
        <label>설비 / PM<SherlogSelect aria-label="실제 이력 모듈" disabled={Boolean(state.deleting)} value={filter.module} onChange={event => change({module:event.target.value})}><option value="">전체 모듈</option>{state.modules.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</SherlogSelect></label>
        <label>상태<SherlogSelect aria-label="실제 이력 상태" disabled={Boolean(state.deleting)} value={filter.status} onChange={event => change({status:event.target.value as HistoryFilter['status']})}><option value="">전체 상태</option>{Object.entries(jobStatus).filter(([value])=>['completed','failed','cancelled'].includes(value)).map(([value,label]) => <option key={value} value={value}>{label}</option>)}</SherlogSelect></label>
        <label>분석 종류<SherlogSelect aria-label="실제 이력 분석 종류" disabled={Boolean(state.deleting)} value={filter.mode} onChange={event => change({mode:event.target.value as HistoryFilter['mode']})}><option value="full">전체 분석</option><option value="process_index">공정 색인</option></SherlogSelect></label>
        <Button variant="ghost" size="icon" className="home-filter-reset" title="조건 초기화" aria-label="조건 초기화" disabled={mutating} onClick={() => change(emptyHistoryFilter())}><RotateCcwIcon aria-hidden="true" /></Button>
      </div>
      {(state.error || error || state.deleteError) && <div className="backend-history-notice" role="alert"><p>{error || state.deleteError || state.error}</p></div>}
      {state.notice && <p className="backend-history-note" role="status">{state.notice}</p>}
      {state.page.provisional && <p className="backend-history-note" role="status">진행 중인 분석 있음 · 목록이 바뀔 수 있음</p>}
      <div className="home-table-wrap"><table className="sl-table" aria-label="실제 분석 작업 이력"><thead><tr>{['분석 일시','로그 날짜','모듈','프로파일','상태','작업'].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead><tbody>{rows.map(row => {
        const job = row.job
        return <tr key={row.id} data-job-id={row.id} title={`작업 ID: ${row.id}`} className={activeJob(job)?'home-row-active':undefined}>
          <td className="mono-2">{new Date(job.created_at).toLocaleString('ko-KR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})}</td><td className="mono-2">{job.target_date.slice(4,6)}/{job.target_date.slice(6)}</td><td className="backend-history-module">{job.equipment_id} · {job.pm}</td><td className="mono-2">{job.profile_version}</td>
          <td><div className="backend-history-status">{state.freshCompleted.includes(row.id)&&<span className="backend-history-new" aria-label="새 분석 결과">NEW</span>}<Badge variant="outline" className={`home-status is-${job.status}`}>{jobStatus[job.status]}{activeJob(job)?` ${job.progress}%`:''}</Badge></div>{job.status==='queued'&&job.stage==='awaiting_executor'&&<span className="caption backend-history-id">실행기 연결 대기</span>}</td>
          <td><div className="backend-history-actions"><Button variant="outline" size="xs" disabled={busy||Boolean(opening)} aria-label={`${row.id} ${activeJob(job)?'상태 보기':'결과 보기'}`} onClick={() => void open(job)}>{opening===row.id?'여는 중…':activeJob(job)?'상태 보기':'결과 보기'}</Button><Button variant="outline" size="icon" className="backend-history-delete-icon" title="분석 결과 삭제" aria-label={`${row.id} 삭제`} disabled={busy||Boolean(opening)||activeJob(job)} onClick={() => {setError('');setDeleting(row.id)}}><Trash2Icon aria-hidden="true"/></Button></div></td>
        </tr>
      })}</tbody></table>{!rows.length&&<p className="home-empty" role="status">{state.loading?'분석 이력 불러오는 중…':state.error?'목록 불러오기 실패 · 새로고침':'조건에 맞는 저장된 분석 없음'}</p>}</div>
      <HistoryPagination current={currentPage} total={pageCount} disabled={mutating} onPage={page => {setDeleting('');model.page(page)}}/>
    </Card>
    <Dialog open={Boolean(deleting)} onOpenChange={open => { if (!open && !state.deleting) setDeleting('') }}>
      <DialogContent className="backend-history-delete-dialog">
        <DialogHeader>
          <DialogTitle>분석 결과를 삭제할까요?</DialogTitle>
          <DialogDescription>삭제한 결과는 복구할 수 없음 · 원본 로그는 유지</DialogDescription>
        </DialogHeader>
        {deleteTarget && <p className="backend-history-delete-target">{deleteTarget.equipment_id} · {deleteTarget.pm} · {formatDate(deleteTarget.target_date)}</p>}
        <DialogFooter>
          <Button variant="outline" disabled={Boolean(state.deleting)} onClick={() => setDeleting('')}>취소</Button>
          <Button variant="destructive" disabled={Boolean(state.deleting)} onClick={() => { const id=deleting; setDeleting(''); void model.remove(id) }}>{state.deleting?'삭제 중…':'삭제'}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <Dialog open={Boolean(warning)} onOpenChange={open => { if (!open) model.cancelBaselineWarning() }}>
      <DialogContent className="backend-history-baseline-dialog">
        <DialogHeader><DialogTitle>정상 기준 학습 표본 분석 삭제</DialogTitle><DialogDescription>이 분석은 아래 정상 기준의 학습 표본 · 기준의 평균·표준편차·범위는 그대로 유지 · 이 분석에서 온 학습 원문 근거(파일·행)만 사라짐 · 되돌릴 수 없음</DialogDescription></DialogHeader>
        {warning && warning.baselines.length > 0 && <ul className="backend-history-baselines" aria-label="학습 표본으로 쓴 정상 기준">{warning.baselines.map(label => <li key={label}>{label}</li>)}</ul>}
        <DialogFooter><Button variant="outline" onClick={() => model.cancelBaselineWarning()}>취소</Button><Button variant="destructive" onClick={() => { if (warning) void model.remove(warning.id, true).then(done => { if (done) setDeleting('') }) }}>기준 유지하고 삭제</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
}

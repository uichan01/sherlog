import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { ArrowLeftRight, CalendarDays, Clock, Cpu, Factory, FileCog, RefreshCw, RotateCcw } from 'lucide-react'
import type { ApiJobProgress } from '../../../../shared/api-types.ts'
import type { BackendApi } from '../../../../shared/backend.ts'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '../../components/ui/dialog'
import { SherlogSelect } from '../../components/ui/select'
import { ResultTargetModel, defaultTargetFilter, targetDate, targetStatus, targetTime, type TargetFilter } from './resultTargetModel.ts'
import './result-target.css'

export function ResultTargetSwitcher({ api, job, onOpen, compact = false }: { api: BackendApi; job: ApiJobProgress | null; onOpen: (job: ApiJobProgress) => void; compact?: boolean }) {
  const [open, setOpen] = useState(false)
  const titleRef = useRef<HTMLHeadingElement | null>(null)
  return <Dialog open={open} onOpenChange={setOpen}>
    <section className={`result-target-bar${compact ? ' is-compact' : ''}`} aria-label={job ? '현재 분석 대상' : '저장된 분석'}>
      {job && (compact ? <p className="result-target-summary"><strong>{job.target_date}</strong><span>·</span><span>{job.equipment_id}</span><span>·</span><span>{job.pm}</span><span>·</span><span>프로파일 {job.profile_version}</span></p> : <dl><div><dt><CalendarDays size={14}/>로그 날짜</dt><dd>{targetDate(job.target_date)}</dd></div><div><dt><Factory size={14}/>설비</dt><dd>{job.equipment_id}</dd></div><div><dt><Cpu size={14}/>모듈</dt><dd>{job.pm}</dd></div><div><dt><Clock size={14}/>분석 시각</dt><dd>{targetTime(job.created_at)}</dd></div><div><dt><FileCog size={14}/>프로파일</dt><dd>{job.profile_version}</dd></div></dl>)}
      <DialogTrigger asChild><Button variant={job ? 'outline' : 'default'} className="result-target-change"><ArrowLeftRight size={16}/>{job ? '다른 분석 보기' : '저장된 분석 선택'}</Button></DialogTrigger>
    </section>
    <DialogContent className="result-target-dialog" onOpenAutoFocus={event => { event.preventDefault(); titleRef.current?.focus() }}>
      <DialogHeader><DialogTitle ref={titleRef} tabIndex={-1}>다른 분석 결과 선택</DialogTitle><DialogDescription>날짜·설비·모듈로 저장된 결과 찾기 · 결과를 바꿔도 현재 메뉴 유지</DialogDescription></DialogHeader>
      {open && <TargetPicker api={api} current={job} onOpen={next => { setOpen(false); onOpen(next) }}/>}
    </DialogContent>
  </Dialog>
}

function TargetPicker({ api, current, onOpen }: { api: BackendApi; current: ApiJobProgress | null; onOpen: (job: ApiJobProgress) => void }) {
  const [model] = useState(() => new ResultTargetModel(api, current))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const [filter, setFilter] = useState<TargetFilter>(defaultTargetFilter)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; void model.initialize(); return () => { mounted.current = false; model.dispose() } }, [model])
  const choose = async (row: typeof state.rows[number]) => { const next = await model.choose(row); if (mounted.current && next) onOpen(next) }
  // -329: a new condition applies at once; no separate '조회'
  const update = (next: TargetFilter) => { setFilter(next); void model.apply(next) }
  return <>
    <form className="result-target-filters" onSubmit={event => event.preventDefault()}>
      <div className="result-target-filter-heading"><strong>조회 조건</strong><div className="result-target-filter-actions"><Button variant="outline" size="sm" disabled={state.loading} onClick={() => update(defaultTargetFilter())}><RotateCcw aria-hidden="true"/>조건 초기화</Button><Button variant="outline" size="sm" disabled={state.loading} onClick={() => void model.refresh()}><RefreshCw aria-hidden="true"/>목록 새로고침</Button></div></div>
      <fieldset disabled={Boolean(state.selecting)}><legend className="sr-only">분석 결과 조회 조건</legend>
        <label>시작 날짜<input type="date" value={filter.start} onChange={e => update({ ...filter, start: e.target.value })}/></label>
        <label>끝 날짜<input type="date" value={filter.end} onChange={e => update({ ...filter, end: e.target.value })}/></label>
        <label>설비 / 모듈<SherlogSelect value={filter.module} onChange={e => update({ ...filter, module: e.target.value })}><option value="">전체 설비·모듈</option>{state.modules.map(module => <option key={module.id} value={module.id}>{module.label}</option>)}</SherlogSelect></label>
        <label>분석 상태<SherlogSelect value={filter.status} onChange={e => update({ ...filter, status: e.target.value as TargetFilter['status'] })}><option value="completed">완료</option><option value="failed">실패</option><option value="cancelled">취소</option><option value="">종료된 분석 전체</option></SherlogSelect></label>
      </fieldset>
    </form>
    <div className="result-target-messages" aria-live="polite">
      {state.settingsNotice && <p>{state.settingsNotice}</p>}{state.notice && <p>{state.notice}</p>}
      {state.loading && <p role="status">분석 목록 불러오는 중…</p>}
      {state.selecting && <p role="status">선택한 분석 상태 확인 중…</p>}
      {state.error && <div className="result-target-error" role="alert"><span>{state.error}</span><Button variant="outline" disabled={Boolean(state.selecting)} onClick={() => void model.apply(filter)}>다시 조회</Button></div>}
    </div>
    <div className="result-target-list" aria-label="선택 가능한 분석 결과" aria-busy={state.loading}>
      {!state.loading && !state.error && !state.rows.length && <p className="result-target-empty" role="status">{state.page.next_cursor ? '이 페이지에 종료된 결과 없음 · 다음 페이지 확인' : '조건에 맞는 저장 결과 없음 · 날짜·설비·상태 변경'}</p>}
      {state.rows.length > 0 && <table className="sl-table result-target-table"><thead><tr><th scope="col">로그 날짜</th><th scope="col">설비 · 모듈</th><th scope="col">프로파일</th><th scope="col">상태</th><th scope="col">분석 시각</th><th scope="col"><span className="sr-only">열기</span></th></tr></thead>
        <tbody>{state.rows.map(row => <tr key={row.job_id} className={row.job_id === current?.job_id ? 'is-current' : ''}>
          <td>{targetDate(row.target_date)}</td><td>{row.equipment_id} · {row.pm}</td><td>{row.profile_version}</td>
          <td><span className={`result-target-status is-${row.status}`}>{targetStatus(row.status)}</span></td><td>{targetTime(row.created_at)}</td>
          <td><Button size="sm" variant="outline" aria-label={`${targetDate(row.target_date)} ${row.equipment_id} ${row.pm} ${targetTime(row.created_at)} 결과 열기`} disabled={row.job_id === current?.job_id || state.loading || Boolean(state.selecting)} onClick={() => void choose(row)}>{state.selecting === row.job_id ? '확인 중…' : row.job_id === current?.job_id ? '현재 결과' : '열기'}</Button></td>
        </tr>)}</tbody></table>}
    </div>
    <footer className="result-target-footer"><p>실패·취소한 분석은 저장된 부분 결과만 표시</p><nav aria-label="분석 선택 목록 페이지"><Button variant="outline" disabled={state.loading || Boolean(state.selecting) || !state.page.previous_cursor} onClick={() => void model.page(state.page.previous_cursor!, -1)}>이전</Button><span>{state.pageNumber}페이지</span><Button variant="outline" disabled={state.loading || Boolean(state.selecting) || !state.page.next_cursor} onClick={() => void model.page(state.page.next_cursor!, 1)}>다음</Button></nav></footer>
  </>
}

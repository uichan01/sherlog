import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { ArrowLeftRight, CalendarDays, Factory, RefreshCw } from 'lucide-react'
import type { ApiJobProgress } from '../../../../shared/api-types.ts'
import type { BackendApi } from '../../../../shared/backend.ts'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '../../components/ui/dialog'
import { SherlogSelect } from '../../components/ui/select'
import { ResultTargetModel, defaultTargetFilter, targetDate, targetStatus, targetTime, type TargetFilter } from './resultTargetModel.ts'
import './result-target.css'

export function ResultTargetSwitcher({ api, job, onOpen, compact = false }: { api: BackendApi; job: ApiJobProgress | null; onOpen: (job: ApiJobProgress) => void; compact?: boolean }) {
  const [open, setOpen] = useState(false)
  return <Dialog open={open} onOpenChange={setOpen}>
    <section className={`result-target-bar${compact ? ' is-compact' : ''}`} aria-label={job ? '현재 분석 대상' : '분석 결과 선택'}>
      <div className="result-target-label"><ArrowLeftRight size={18}/><strong>{job ? '현재 분석 대상' : '분석 결과 선택'}</strong></div>
      {job && (compact ? <p className="result-target-summary"><strong>{job.target_date}</strong><span>·</span><span>{job.equipment_id}</span><span>·</span><span>{job.pm}</span><span>·</span><span>프로파일 {job.profile_version}</span></p> : <dl><div><dt><CalendarDays size={14}/>로그 날짜</dt><dd>{targetDate(job.target_date)}</dd></div><div><dt><Factory size={14}/>설비</dt><dd>{job.equipment_id}</dd></div><div><dt>모듈</dt><dd>{job.pm}</dd></div><div><dt>분석 시각</dt><dd>{targetTime(job.created_at)}</dd></div></dl>)}
      <DialogTrigger asChild><Button variant={job ? 'outline' : 'default'} className="result-target-change"><ArrowLeftRight size={16}/>{job ? '분석 대상 변경' : '저장된 분석 선택'}</Button></DialogTrigger>
    </section>
    <DialogContent className="result-target-dialog">
      <DialogHeader><DialogTitle>다른 분석 결과 선택</DialogTitle><DialogDescription>날짜와 설비·모듈로 저장된 결과를 찾으세요. 결과를 바꿔도 현재 메뉴를 유지해요.</DialogDescription></DialogHeader>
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
  const changed = Object.keys(filter).some(key => filter[key as keyof TargetFilter] !== state.filter[key as keyof TargetFilter])
  const choose = async (row: typeof state.rows[number]) => { const next = await model.choose(row); if (mounted.current && next) onOpen(next) }
  return <>
    <form className="result-target-filters" onSubmit={event => { event.preventDefault(); void model.apply(filter) }}>
      <fieldset disabled={Boolean(state.selecting)}><legend className="sr-only">분석 결과 조회 조건</legend>
        <label>시작 날짜<input type="date" value={filter.start} onChange={e => setFilter({ ...filter, start: e.target.value })}/></label>
        <label>끝 날짜<input type="date" value={filter.end} onChange={e => setFilter({ ...filter, end: e.target.value })}/></label>
        <label>설비 / 모듈<SherlogSelect value={filter.module} onChange={e => setFilter({ ...filter, module: e.target.value })}><option value="">전체 설비·모듈</option>{state.modules.map(module => <option key={module.id} value={module.id}>{module.label}</option>)}</SherlogSelect></label>
        <label>분석 상태<SherlogSelect value={filter.status} onChange={e => setFilter({ ...filter, status: e.target.value as TargetFilter['status'] })}><option value="completed">완료</option><option value="failed">실패</option><option value="cancelled">취소</option><option value="">종료된 분석 전체</option></SherlogSelect></label>
        <div className="result-target-filter-actions"><Button type="submit" disabled={state.loading}>조회</Button><Button variant="outline" disabled={state.loading} onClick={() => { const next = defaultTargetFilter(); setFilter(next); void model.apply(next) }}>초기화</Button></div>
      </fieldset>
    </form>
    <div className="result-target-list-heading"><strong>저장된 분석</strong><Button variant="outline" disabled={state.loading || Boolean(state.selecting)} onClick={() => void model.refresh()}><RefreshCw size={14}/>목록 새로고침</Button></div>
    <div className="result-target-messages" aria-live="polite">
      {state.settingsNotice && <p>{state.settingsNotice}</p>}{state.notice && <p>{state.notice}</p>}
      {changed && <p>조회 버튼을 눌러 바꾼 조건을 적용해 주세요.</p>}
      {state.loading && <p role="status">분석 목록을 불러오는 중이에요…</p>}
      {state.selecting && <p role="status">선택한 분석 상태를 확인하고 있어요…</p>}
      {state.error && <div className="result-target-error" role="alert"><span>{state.error}</span><Button variant="outline" disabled={Boolean(state.selecting)} onClick={() => void model.apply(filter)}>다시 조회</Button></div>}
    </div>
    <div className="result-target-list" aria-label="선택 가능한 분석 결과" aria-busy={state.loading}>
      {!state.loading && !state.error && !state.rows.length && <p className="result-target-empty" role="status">{state.page.next_cursor ? '이 페이지에 선택할 종료 결과가 없어요. 다음 페이지를 확인해 주세요.' : '조건에 맞는 저장 결과가 없어요. 날짜·설비·상태를 바꾸고 다시 조회해 주세요.'}</p>}
      {state.rows.map(row => <article key={row.job_id} className={row.job_id === current?.job_id ? 'is-current' : ''}>
        <div className="result-target-row-heading"><strong>{targetDate(row.target_date)}</strong><span className={`result-target-status is-${row.status}`}>{targetStatus(row.status)}</span>{row.job_id === current?.job_id && <span className="result-target-current">현재 보고 있음</span>}</div>
        <dl><div><dt>설비</dt><dd>{row.equipment_id}</dd></div><div><dt>모듈</dt><dd>{row.pm}</dd></div><div><dt>분석 시각</dt><dd>{targetTime(row.created_at)}</dd></div><div><dt>프로파일</dt><dd>{row.profile_version}</dd></div></dl>
        <Button variant="outline" aria-label={`${targetDate(row.target_date)} ${row.equipment_id} ${row.pm} ${targetTime(row.created_at)} 결과 열기`} disabled={row.job_id === current?.job_id || state.loading || changed || Boolean(state.selecting)} onClick={() => void choose(row)}>{state.selecting === row.job_id ? '확인 중…' : row.job_id === current?.job_id ? '현재 결과' : '이 결과 열기'}</Button>
      </article>)}
    </div>
    <footer className="result-target-footer"><p>실패·취소한 분석은 저장된 부분 결과만 보여요.</p><nav aria-label="분석 선택 목록 페이지"><Button variant="outline" disabled={state.loading || changed || Boolean(state.selecting) || !state.page.previous_cursor} onClick={() => void model.page(state.page.previous_cursor!, -1)}>이전</Button><span>{state.pageNumber}페이지</span><Button variant="outline" disabled={state.loading || changed || Boolean(state.selecting) || !state.page.next_cursor} onClick={() => void model.page(state.page.next_cursor!, 1)}>다음</Button></nav></footer>
  </>
}

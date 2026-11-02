import { SherlogSelect } from '../components/ui/select'
import { useState, useSyncExternalStore } from 'react'
import type { ApiJobProgress } from '../../../shared/api-types.ts'
import { Card } from '../components/ui/card'
import { Button } from '../components/ui/button'
import { Badge } from '../components/ui/badge'
import { formatDate, monthCells, moveMonth } from '../log-selection/calendar.ts'
import { jobStatus } from '../analysis-progress/backend/model.ts'
import { activeJob, type BackendHistoryModel } from './backendHistory.ts'
import './backend-history.css'

export function BackendHistory({ model, onOpen }: { model: BackendHistoryModel; onOpen: (job: ApiJobProgress, result: boolean) => Promise<void> }) {
  const state = useSyncExternalStore(model.subscribe,model.snapshot)
  const [filter,setFilter] = useState({start:'',end:'',module:'',status:''}), [page,setPage] = useState(1), [opening,setOpening] = useState(''), [error,setError] = useState('')
  const [month,setMonth] = useState(() => { const now=new Date();return `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}` }), [selectedDate,setSelectedDate] = useState('')
  const dates=new Set(state.rows.flatMap(row=>row.job?[row.job.target_date]:[]))
  const modules = [...new Map(state.rows.flatMap(row => row.job ? [[row.job.module_id, {id:row.job.module_id,label:row.job.equipment_id+' · '+row.job.pm}] as const] : [])).values()].sort((a,b)=>a.label.localeCompare(b.label))
  const invalidRange = Boolean(filter.start && filter.end && filter.start > filter.end)
  const rows = state.rows.filter(row => {
    if (invalidRange) return false
    if (selectedDate && row.job?.target_date!==selectedDate) return false
    if (!row.job) return !Object.values(filter).some(Boolean)
    return (!filter.start || row.job.target_date >= filter.start.replaceAll('-','')) && (!filter.end || row.job.target_date <= filter.end.replaceAll('-','')) && (!filter.module || row.job.module_id === filter.module) && (!filter.status || row.job.status === filter.status)
  }).sort((a,b) => (Date.parse(b.job?.created_at||'')||0)-(Date.parse(a.job?.created_at||'')||0) || b.id.localeCompare(a.id))
  const count = Math.max(1,Math.ceil(rows.length/10)), current = Math.min(page,count)
  function change(values: Partial<typeof filter>) { setFilter(value => ({...value,...values}));setPage(1) }
  async function open(job:ApiJobProgress,result:boolean) {
    if (opening) return
    setOpening(job.job_id);setError('')
    try { await onOpen(job,result) } catch (failure) { setError(failure instanceof Error ? failure.message : '작업을 열지 못했어요. 다시 시도해 주세요.') }
    finally { setOpening('') }
  }
  return <div className="home-columns backend-home-columns">
    <Card className="home-calendar" role="region" aria-label="분석 이력 달력">
      <div className="home-calendar-heading"><h2 className="title-3">{month.replace('-','년 ')}월</h2><Button variant="ghost" size="icon" aria-label="이력 달력 이전 달" onClick={()=>setMonth(moveMonth(month,-1))}>‹</Button><Button variant="ghost" size="icon" aria-label="이력 달력 다음 달" onClick={()=>setMonth(moveMonth(month,1))}>›</Button></div>
      <div className="home-calendar-grid">{['일','월','화','수','목','금','토'].map(day=><span className="caption" key={day}>{day}</span>)}{monthCells(month).map((date,index)=>date?<button key={date} type="button" className="home-day" aria-label={`${formatDate(date)}${dates.has(date)?' 분석 이력 있음':''}`} aria-pressed={selectedDate===date} onClick={()=>{setSelectedDate(selectedDate===date?'':date);setPage(1)}}>{Number(date.slice(6))}{dates.has(date)&&<i className="home-history-dot" aria-hidden="true"/>}</button>:<span key={`blank-${index}`}/>)}</div>
      <p className="caption home-calendar-legends"><span><i className="home-history-dot" aria-hidden="true"/>분석 이력 있음</span></p>
      {selectedDate&&<Button variant="ghost" size="sm" onClick={()=>{setSelectedDate('');setPage(1)}}>날짜 선택 해제</Button>}
    </Card>
    <Card className="home-history backend-home-history" role="region" aria-label="최근 분석 이력">
    <div className="home-history-heading"><div className="home-history-title"><h2 className="title-3">최근 분석 이력</h2><span className="caption" role="status">{rows.length}건{selectedDate?` · ${formatDate(selectedDate)}`:''}</span></div><Button variant="ghost" size="sm" disabled={state.loading} onClick={()=>void model.refresh()}>{state.loading?'조회 중…':'새로고침'}</Button></div>
    <div className="home-filters"><label>시작<input type="date" aria-label="실제 이력 시작 날짜" value={filter.start} onChange={event=>change({start:event.target.value})}/></label><label>끝<input type="date" aria-label="실제 이력 끝 날짜" value={filter.end} onChange={event=>change({end:event.target.value})}/></label><label>모듈<SherlogSelect aria-label="실제 이력 모듈" value={filter.module} onChange={event=>change({module:event.target.value})}><option value="">전체 모듈</option>{modules.map(item=><option key={item.id} value={item.id}>{item.label}</option>)}</SherlogSelect></label><label>상태<SherlogSelect aria-label="실제 이력 상태" value={filter.status} onChange={event=>change({status:event.target.value})}><option value="">전체 상태</option>{Object.entries(jobStatus).map(([value,label])=><option key={value} value={value}>{label}</option>)}</SherlogSelect></label><Button variant="ghost" onClick={()=>{setSelectedDate('');change({start:'',end:'',module:'',status:''})}}>조건 초기화</Button></div>
    {(invalidRange || state.error || error || state.persistenceError) && <div className="backend-history-notice" role="alert">
      {invalidRange && <p>시작 날짜가 끝 날짜보다 늦어요.</p>}
      {(state.error || error) && <p>{error || state.error}</p>}
      {state.persistenceError && <p>{state.persistenceError}</p>}
    </div>}
    <div className="home-table-wrap"><table className="sl-table" aria-label="실제 분석 작업 이력"><thead><tr>{['분석 일시','로그 날짜','모듈','프로파일','상태','열기'].map(label=><th scope="col" key={label}>{label}</th>)}</tr></thead><tbody>{rows.slice((current-1)*10,current*10).map(row=>{
      const job=row.job
      return <tr key={row.id} data-job-id={row.id} title={`작업 ID: ${row.id}`} className={activeJob(job)?'home-row-active':undefined}><td className="mono-2">{job?new Date(job.created_at).toLocaleString('ko-KR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'—'}</td><td className="mono-2">{job?`${job.target_date.slice(4,6)}/${job.target_date.slice(6)}`:'—'}</td><td>{job?`${job.equipment_id} · ${job.pm}`:'—'}</td><td className="mono-2">{job?.profile_version||'—'}</td><td>{job?<><Badge variant="outline" className={`home-status is-${job.status}`}>{jobStatus[job.status]}{activeJob(job)?` ${job.progress}%`:''}</Badge>{job.status==='queued'&&job.stage==='awaiting_executor'&&<span className="caption backend-history-id">실행기 연결 대기</span>}</>:'상태 미확인'}{row.error&&<p role="alert" className="caption">{row.error} {job?'마지막 확인 상태예요.':''}</p>}</td><td><Button variant="outline" size="sm" disabled={!job||row.notFound||Boolean(opening)} aria-label={`${row.id} ${job?.status==='completed'?'결과 보기':'상태 보기'}`} onClick={()=>job&&void open(job,job.status==='completed')}>{opening===row.id?'여는 중…':job?.status==='completed'?'결과 보기':'상태 보기'}</Button></td></tr>
    })}</tbody></table>{!rows.length&&<p className="home-empty" role="status">{state.rows.length?'조건에 맞는 작업이 없어요.':'아직 이 앱에서 기록한 실제 작업이 없어요. 새 분석을 접수하면 여기에 표시돼요.'}</p>}</div>
    <div className="home-pagination"><Button variant="outline" disabled={current<=1} onClick={()=>setPage(current-1)}>이전 이력</Button><span>{current} / {count}</span><Button variant="outline" disabled={current>=count} onClick={()=>setPage(current+1)}>다음 이력</Button></div>
    <div className="backend-history-note"><span className="caption">이 앱에서 기록한 최근 50건</span><details><summary>목록 안내</summary><p className="caption">이 앱에서 접수·조회한 작업을 표시해요. 다른 PC의 작업과 기록되지 않은 서버 작업은 포함하지 않아요. 대기·진행 상태는 자동으로 갱신해요.</p></details></div>
  </Card></div>
}

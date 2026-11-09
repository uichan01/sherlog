import { useState, useSyncExternalStore } from 'react'
import { ActivityIcon, CheckIcon, ChevronDownIcon, ChevronUpIcon, FileChartColumnIcon, LoaderCircleIcon, XIcon } from 'lucide-react'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { Button } from './ui/button'
import { Badge } from './ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from './ui/tooltip'
import { formatDate } from '../log-selection/calendar.ts'
import { jobName, type JobWatchModel } from './jobWatch.ts'
import './job-activity.css'

type Open = (job: ApiJobListItem, result: boolean) => Promise<void> | void
const noSubscription = () => () => {}
const empty = { active: [], finished: [], toast: null, collapsed: false, ready: false }
function useWatch(model: JobWatchModel | null) {
  return useSyncExternalStore(model?.subscribe || noSubscription, model?.snapshot || (() => empty))
}

/** -527: thin moving strip under the app bar while analyses run (every screen). */
export function JobStrip({ model }: { model: JobWatchModel | null }) {
  const { active } = useWatch(model)
  return active.length ? <span className="job-strip" role="status" aria-label={`분석 ${active.length}건 진행 중`}><i /></span> : null
}

function JobRow({ job, finished, onOpen }: { job: ApiJobListItem; finished?: 'completed' | 'failed' | 'cancelled'; onOpen: Open }) {
  const [opening, setOpening] = useState(false)
  const waiting = job.status === 'queued'
  const action = finished === 'completed' ? '결과 보기' : '상태 보기'
  const state = finished === 'completed' ? ['done', '완료'] : finished === 'failed' ? ['fail', '실패'] : finished === 'cancelled' ? ['wait', '취소'] : waiting ? ['wait', '대기'] : ['run', '진행']
  const open = async () => { if (opening) return; setOpening(true); try { await onOpen(job, finished === 'completed') } finally { setOpening(false) } }
  return <li className={finished ? `is-${finished}` : waiting ? 'is-waiting' : 'is-running'}>
    <div className="job-row-main"><div className="job-row-head"><Badge variant="outline" className={`job-state is-${state[0]}`}>{state[1]}</Badge><strong>{jobName(job)}</strong><span>{formatDate(job.target_date)}</span></div><Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={`${jobName(job)} ${action}`} disabled={opening} onClick={() => void open()}>{opening ? <LoaderCircleIcon className="job-spin" aria-hidden="true" /> : finished === 'completed' ? <FileChartColumnIcon aria-hidden="true" /> : <ActivityIcon aria-hidden="true" />}</Button></TooltipTrigger><TooltipContent>{action}</TooltipContent></Tooltip></div>
    {!finished && !waiting && <div className="job-row-bar"><div className="sl-progress is-live" role="progressbar" aria-label={`${jobName(job)} 진행률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}><i style={{ width: `${job.progress}%` }} /></div><span className="job-row-pct">{job.progress}%</span></div>}
  </li>
}

/** -527: bottom-right panel on screens other than home; collapsible, remembered, reopened when a new job starts. */
export function JobPanel({ model, visible, onOpen }: { model: JobWatchModel | null; visible: boolean; onOpen: Open }) {
  const { active, finished, collapsed } = useWatch(model)
  if (!model || !visible || (!active.length && !finished.length)) return null
  const title = active.length ? `분석 ${active.length}건 진행 중` : '분석 끝남'
  return <section className={`job-panel${collapsed ? ' is-collapsed' : ''}`} aria-label="분석 작업">
    <header>
      {active.length ? <LoaderCircleIcon className="job-spin" aria-hidden="true" /> : <CheckIcon className="job-done-icon" aria-hidden="true" />}
      <strong>{title}</strong>
      <Button variant="ghost" size="icon-sm" aria-label={collapsed ? '작업 패널 펼치기' : '작업 패널 접기'} aria-expanded={!collapsed} onClick={() => model.setCollapsed(!collapsed)}>{collapsed ? <ChevronUpIcon aria-hidden="true" /> : <ChevronDownIcon aria-hidden="true" />}</Button>
      {!active.length && <Button variant="ghost" size="icon-sm" aria-label="끝난 작업 지우기" onClick={() => model.clearFinished()}><XIcon aria-hidden="true" /></Button>}
    </header>
    {!collapsed && <ul>
      {active.map(job => <JobRow key={job.job_id} job={job} onOpen={onOpen} />)}
      {finished.map(item => <JobRow key={item.job.job_id} job={item.job} finished={item.status} onOpen={onOpen} />)}
    </ul>}
  </section>
}

/** -527: completion toast (design system Toast: bottom centre, 4 s, one action, inverted surface). */
export function JobToast({ model, onOpen }: { model: JobWatchModel | null; onOpen: Open }) {
  const { toast } = useWatch(model)
  if (!model || !toast) return null
  return <div className="job-toast-host" role="status" aria-live="polite">
    <div className="sl-toast job-toast" key={toast.id}>
      <CheckIcon aria-hidden="true" /><span>{toast.text}</span>
      <button type="button" className="job-toast-action" onClick={() => { model.dismissToast(); void onOpen(toast.job, true) }}>결과 보기</button>
    </div>
  </div>
}

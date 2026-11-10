import { useState, useSyncExternalStore } from 'react'
import { ActivityIcon, ArrowRightIcon, CheckIcon, ChevronDownIcon, ChevronUpIcon, CircleAlertIcon, LoaderCircleIcon, XIcon } from 'lucide-react'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { Button } from './ui/button'
import { Badge } from './ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from './ui/tooltip'
import { formatDate } from '../log-selection/calendar.ts'
import { jobName, runId, type JobWatchModel } from './jobWatch.ts'
import { proposalRuns, subscribeProposalRuns, type ProposalRun } from '../parsing-profile/backend/proposalModel.ts'
import './job-activity.css'

type Open = (job: ApiJobListItem, result: boolean) => Promise<void> | void
/** -528: open the analysis that started an AI profile generation at its ② step */
export type OpenRun = (key: string) => Promise<void> | void
const noSubscription = () => () => {}
const empty = { active: [], finished: [], toast: null, collapsed: false, ready: false, clearedRuns: [] }
export function useWatch(model: JobWatchModel | null) {
  return useSyncExternalStore(model?.subscribe || noSubscription, model?.snapshot || (() => empty))
}
/** -528: AI profile generations kept for this app run (running, or finished and not reviewed yet). */
export function useProposalRuns() { return useSyncExternalStore(subscribeProposalRuns, proposalRuns) }
/** -536: generations to list: running, or finished and not opened or dismissed yet (a cancelled one has neither result) */
export const shownRuns = (runs: ProposalRun[], cleared: string[]) => runs.filter(run => run.state.startedAt !== null && (run.state.working || ((run.state.created || run.state.failed) && !cleared.includes(runId(run.key, run.state)))))
export const runPlace = (run: ProposalRun) => `${run.logs.moduleName || run.logs.moduleId} · ${formatDate(run.logs.date)}`

/** -527: thin moving strip under the app bar while analyses or AI profile generations run (every screen). */
export function JobStrip({ model }: { model: JobWatchModel | null }) {
  const { active } = useWatch(model)
  const count = active.length + useProposalRuns().filter(run => run.state.working).length
  return count ? <span className="job-strip" role="status" aria-label={`작업 ${count}건 진행 중`}><i /></span> : null
}

function JobRow({ job, finished, onOpen }: { job: ApiJobListItem; finished?: 'completed' | 'failed'; onOpen: Open }) {
  const [opening, setOpening] = useState(false)
  const waiting = job.status === 'queued'
  const action = finished === 'completed' ? '결과 보기' : '상태 보기'
  const state = finished === 'completed' ? ['done', '완료'] : finished === 'failed' ? ['fail', '실패'] : waiting ? ['wait', '대기'] : ['run', '진행']
  const open = async () => { if (opening) return; setOpening(true); try { await onOpen(job, finished === 'completed') } finally { setOpening(false) } }
  return <li className={finished ? `is-${finished}` : waiting ? 'is-waiting' : 'is-running'}>
    <div className="job-row-main"><div className="job-row-head"><Badge variant="outline" className={`job-state is-${state[0]}`}>{state[1]}</Badge><strong>{jobName(job)}</strong><span>{formatDate(job.target_date)}</span></div><Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={`${jobName(job)} ${action}`} disabled={opening} onClick={() => void open()}>{opening ? <LoaderCircleIcon className="job-spin" aria-hidden="true" /> : finished ? <ArrowRightIcon aria-hidden="true" /> : <ActivityIcon aria-hidden="true" />}</Button></TooltipTrigger><TooltipContent>{action}</TooltipContent></Tooltip></div>
    {!finished && !waiting && <div className="job-row-bar"><div className="sl-progress is-live" role="progressbar" aria-label={`${jobName(job)} 진행률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}><i style={{ width: `${job.progress}%` }} /></div><span className="job-row-pct">{job.progress}%</span></div>}
  </li>
}

function RunRow({ run, onOpenRun }: { run: ProposalRun; onOpenRun: OpenRun }) {
  const [opening, setOpening] = useState(false)
  const { state } = run, failed = !state.working && Boolean(state.failed), done = !state.working && !failed
  const action = done ? '검토' : failed ? '확인' : '상태 보기'
  const badge = done ? ['done', '완료'] : failed ? ['fail', '실패'] : ['run', '진행']
  const open = async () => { if (opening) return; setOpening(true); try { await onOpenRun(run.key) } catch { /* the queue on home explains a missing draft */ } finally { setOpening(false) } }
  return <li className={done ? 'is-completed' : failed ? 'is-failed' : 'is-running'}>
    <div className="job-row-main"><div className="job-row-head"><Badge variant="outline" className={`job-state is-${badge[0]}`}>{badge[1]}</Badge><strong>{state.name}</strong><span>{runPlace(run)}</span></div><Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={`${state.name} ${action}`} disabled={opening} onClick={() => void open()}>{opening ? <LoaderCircleIcon className="job-spin" aria-hidden="true" /> : state.working ? <ActivityIcon aria-hidden="true" /> : <ArrowRightIcon aria-hidden="true" />}</Button></TooltipTrigger><TooltipContent>{action}</TooltipContent></Tooltip></div>
    {state.working && <div className="job-row-bar"><div className="sl-progress is-live" role="progressbar" aria-label={`${state.name} 생성 진행률`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={state.progressPercent}><i style={{ width: `${state.progressPercent}%` }} /></div><span className="job-row-pct">{state.progressPercent}%</span></div>}
  </li>
}

/** -527: bottom-right panel on screens other than home; collapsible, remembered, reopened when a new job starts.
 *  -528: analyses and AI profile generations under their own subheadings. */
export function JobPanel({ model, visible, onOpen, onOpenRun }: { model: JobWatchModel | null; visible: boolean; onOpen: Open; onOpenRun: OpenRun }) {
  const { active, finished, collapsed, clearedRuns } = useWatch(model)
  const runs = shownRuns(useProposalRuns(), clearedRuns)
  const running = active.length + runs.filter(run => run.state.working).length
  if (!model || !visible || (!active.length && !finished.length && !runs.length)) return null
  const jobs = active.length + finished.length
  return <section className={`job-panel${collapsed ? ' is-collapsed' : ''}`} aria-label="작업">
    <header>
      {running ? <LoaderCircleIcon className="job-spin" aria-hidden="true" /> : <CheckIcon className="job-done-icon" aria-hidden="true" />}
      <strong>{running ? `작업 ${running}건 진행 중` : '작업 끝남'}</strong>
      <Button variant="ghost" size="icon-sm" aria-label={collapsed ? '작업 패널 펼치기' : '작업 패널 접기'} aria-expanded={!collapsed} onClick={() => model.setCollapsed(!collapsed)}>{collapsed ? <ChevronUpIcon aria-hidden="true" /> : <ChevronDownIcon aria-hidden="true" />}</Button>
      {!running && <Button variant="ghost" size="icon-sm" aria-label="끝난 작업 지우기" onClick={() => model.clearFinished(runs.map(run => runId(run.key, run.state)))}><XIcon aria-hidden="true" /></Button>}
    </header>
    {!collapsed && <div className="job-panel-body">
      {jobs > 0 && <><h3 className="job-group">로그 분석 <span>{jobs}</span></h3><ul>
        {active.map(job => <JobRow key={job.job_id} job={job} onOpen={onOpen} />)}
        {finished.map(item => <JobRow key={item.job.job_id} job={item.job} finished={item.status} onOpen={onOpen} />)}
      </ul></>}
      {runs.length > 0 && <><h3 className="job-group">프로파일 생성 <span>{runs.length}</span></h3><ul>
        {runs.map(run => <RunRow key={run.key} run={run} onOpenRun={onOpenRun} />)}
      </ul></>}
    </div>}
  </section>
}

/** -527: completion toast (design system Toast: bottom centre, 4 s, one action, inverted surface). */
export function JobToast({ model, onOpen, onOpenRun }: { model: JobWatchModel | null; onOpen: Open; onOpenRun: OpenRun }) {
  const { toast } = useWatch(model)
  if (!model || !toast) return null
  const act = () => { model.dismissToast(); if (toast.run) void Promise.resolve(onOpenRun(toast.run)).catch(() => {}); else if (toast.job) void onOpen(toast.job, true) }
  return <div className="job-toast-host" role="status" aria-live="polite">
    <div className="sl-toast job-toast" key={toast.id}>
      {toast.failed ? <CircleAlertIcon aria-hidden="true" /> : <CheckIcon aria-hidden="true" />}<span>{toast.text}</span>
      {toast.action && <button type="button" className="job-toast-action" onClick={act}>{toast.action}</button>}
    </div>
  </div>
}

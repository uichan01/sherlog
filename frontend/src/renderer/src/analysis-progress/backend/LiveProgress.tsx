import { CheckIcon, CircleIcon, LoaderCircleIcon, OctagonXIcon, BanIcon } from 'lucide-react'
import type { ApiJobProgress } from '../../../../shared/api-types.ts'
import { Badge } from '../../components/ui/badge'
import { progressView } from './progress.ts'

export function LiveProgress({job,stale}:{job:ApiJobProgress;stale:boolean}) {
  const view=progressView(job)
  const count=(value:number|null)=>value===null?'집계 전':value.toLocaleString('ko-KR')
  return <section className="live-progress" aria-label="분석 실행 진행">
    <div className="progress-meter"><div className="live-progress-heading progress-total"><h3 className="title-3" role="status">{view.label}</h3><strong className="num-l">{job.progress}%</strong></div>
    <div className="sl-progress" role="progressbar" aria-label="실제 서버 진행률" aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress} aria-valuetext={`${view.label}, 서버 진행률 ${job.progress}%${stale?', 마지막 확인값':''}`}><i style={{width:`${job.progress}%`}}/></div></div>
    {stale&&<p role="status" className="caption">연결 확인 필요 · 마지막으로 받은 상태</p>}
    <ol className="live-progress-stages progress-stages" aria-label="서버 분석 단계">{view.steps.map((step,index)=>{
      const Icon=step.state==='completed'?CheckIcon:step.state==='current'?LoaderCircleIcon:step.state==='failed'?OctagonXIcon:step.state==='cancelled'?BanIcon:CircleIcon
      const status=step.state==='completed'?'완료':step.state==='current'?'진행 중':step.state==='failed'?'실패':step.state==='cancelled'?'취소':'미확인'
      const designState=step.state==='current'?'running':step.state
      return <li key={step.id} className={`progress-stage is-${designState}`} aria-current={step.state==='current'?'step':undefined}><span className="progress-stage-icon" aria-hidden="true"><Icon/></span><div><h3 className="title-3">{index+1}. {step.label}</h3></div><div className="progress-stage-meta"><Badge variant="outline" className={`progress-status is-${designState}`}>{status}</Badge></div></li>
    })}</ol>
    <dl className="live-progress-counts"><div><dt>처리 파일</dt><dd>{count(job.files_done)} / {count(job.files_total)}</dd></div><div><dt>읽은 행</dt><dd>{count(job.lines_read)}</dd></div><div><dt>읽기 경고</dt><dd>{job.has_issues?'있음':'없음'}</dd></div></dl>
    {job.has_issues&&<p role="status" className="caption">읽기 경고 있음 · 결과 화면에서 경고와 관측 범위 확인</p>}
    {job.status==='failed'&&<p role="status">분석 미완료 · 결과 화면에서 진단과 부분 결과 확인</p>}
    {job.status==='cancelled'&&<p role="status">분석 취소됨 · 취소 전 저장된 부분 결과는 결과 화면에서 확인</p>}
  </section>
}

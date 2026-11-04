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
    {stale&&<p role="status" className="caption">연결 확인이 필요해 마지막으로 받은 상태를 표시하고 있어요. 자동으로 진행률을 올리지 않아요.</p>}
    <ol className="live-progress-stages progress-stages" aria-label="서버 분석 단계">{view.steps.map((step,index)=>{
      const Icon=step.state==='completed'?CheckIcon:step.state==='current'?LoaderCircleIcon:step.state==='failed'?OctagonXIcon:step.state==='cancelled'?BanIcon:CircleIcon
      const status=step.state==='completed'?'완료':step.state==='current'?'진행 중':step.state==='failed'?'실패':step.state==='cancelled'?'취소':'미확인'
      const designState=step.state==='current'?'running':step.state
      return <li key={step.id} className={`progress-stage is-${designState}`} aria-current={step.state==='current'?'step':undefined}><span className="progress-stage-icon" aria-hidden="true"><Icon/></span><div><h3 className="title-3">{index+1}. {step.label}</h3><p className="caption">서버에서 받은 실제 분석 단계예요.</p></div><div className="progress-stage-meta"><Badge variant="outline" className={`progress-status is-${designState}`}>{status}</Badge></div></li>
    })}</ol>
    <dl className="live-progress-counts"><div><dt>처리 파일</dt><dd>{count(job.files_done)} / {count(job.files_total)}</dd></div><div><dt>읽은 행</dt><dd>{count(job.lines_read)}</dd></div><div><dt>진단 기록</dt><dd>{job.has_issues?'있음':'없음'}</dd></div></dl>
    <p className="caption">서버에서 받은 단계와 진행률이에요. 짧은 단계는 조회 사이에 끝나 표시가 건너뛸 수 있어요.</p>
    {job.has_issues&&<p role="status" className="caption">진단 기록이 있어요. 종료 후 저장 결과에서 경고와 관측 범위를 확인해 주세요.</p>}
    {job.status==='failed'&&<p role="status">분석을 마치지 못했어요. 결과 화면에서 진단 내용과 부분 결과의 저장 여부를 확인해 주세요.</p>}
    {job.status==='cancelled'&&<p role="status">분석이 취소됐어요. 취소 전에 저장된 부분 결과가 있는지는 결과 화면에서 확인해 주세요.</p>}
  </section>
}

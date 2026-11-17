import {useMemo} from 'react'
import type {ApiIncidentHistogram,ApiIncidentBin} from '../../../../shared/api-types.ts'
import {Card} from '../../components/ui/card'
import {Button} from '../../components/ui/button'
import {alarmBars} from './followupModel'

export const candidateLabels:Record<string,string>={alarm:'알람 관련 후보',error:'오류 관련 후보',structure:'구조 이상 후보',duration:'시간 이상 후보',parameter:'값 이상 후보'}
const label=(value:string)=>`${value.slice(5,10).replace('-','/')} ${value.slice(11,16)}`

export function IncidentDistribution({histogram,kind,start,end,disabled,onSelect}:{
  histogram:ApiIncidentHistogram|null|undefined;kind?:string|null;start?:string|null;end?:string|null;disabled:boolean;
  onSelect:(bin:ApiIncidentBin|null)=>void
}){
  const bins=histogram?.bins??[]
  const bars=useMemo(()=>alarmBars(bins,60),[bins])
  const timed=bins.reduce((sum,bin)=>sum+bin.count,0),total=timed+(histogram?.untimed_count??0)
  const title=kind?candidateLabels[kind]:'후보'
  const from=bins.length?Date.parse(bins[0].start):0,span=bins.length?Math.max(1,Date.parse(bins.at(-1)!.end)-from):1
  const maximum=Math.max(1,...bars.map(bin=>bin.count))
  return <Card className="actual-anomaly-histogram result-panel" role="region" aria-label="후보 시간 분포">
    <div className="result-panel-heading"><h2>{title} {histogram?`${total.toLocaleString('ko-KR')}건`:'분포 확인 불가'}</h2></div>
    {histogram&&<>
      {bars.length>0?<><div className="actual-anomaly-bars">{bars.map(bin=><button type="button" key={bin.start} disabled={disabled}
        style={{left:`${Math.min((Date.parse(bin.start)-from)/span,1-1/60)*100}%`,width:`${100/60}%`}}
        aria-pressed={start===bin.start&&end===bin.end} aria-label={`${label(bin.start)} ${title} ${bin.count}건`}
        title={`${label(bin.start)} ~ ${label(bin.end)} · ${title} ${bin.count}건`}
        onClick={()=>onSelect(start===bin.start&&end===bin.end?null:bin)}><i style={{height:`${Math.max(15,bin.count/maximum*100)}%`}}/></button>)}</div>
        <div className="actual-anomaly-chart-labels"><span>{label(bins[0].start)}</span><span>{label(bins.at(-1)!.end)}</span></div></>
        :<p role="status">{total?'시각이 확인된 후보 없음':'조건에 맞는 후보 없음'}</p>}
      {histogram.untimed_count>0&&<p className="caption">시각 미상 {histogram.untimed_count.toLocaleString('ko-KR')}건 · 시간 분포에서 제외</p>}
      {start&&end&&<p className="caption">선택 구간 {label(start)} ~ {label(end)}<Button variant="link" size="sm" disabled={disabled} onClick={()=>onSelect(null)}>구간 선택 해제</Button></p>}
    </>}
  </Card>
}

import type { ResultDataset } from '../types.ts'
import type { HeatmapAdapter, HeatmapData, HeatmapItem } from './model.ts'

export function makeHeatmapData(context: string, results: ResultDataset, recipe: string, process: 'PROC' | 'POST'): HeatmapData {
  const items: HeatmapItem[] = [
    { key:'step2', label:`${process} 2 수행 시간`, unit:'s', category:'duration', occurrence:1 },
    { key:'step4', label:`${process} 4 수행 시간`, unit:'s', category:'duration', occurrence:1 },
    { key:'step5', label:`${process} 5 수행 시간`, unit:'s', category:'duration', occurrence:1 },
    { key:'voltMean', label:'Sensor Volt 평균', unit:'V', category:'parameter', occurrence:1 },
    { key:'voltMin', label:'Sensor Volt 최소', unit:'V', category:'parameter', occurrence:1 },
    { key:'pressure', label:'Pressure', unit:'Torr', category:'parameter', occurrence:1 },
    { key:'power', label:'RF Power', unit:'W', category:'parameter', occurrence:1 },
    { key:'temp', label:'Temp', unit:'°C', category:'parameter', occurrence:1 },
  ]
  const means = [12.6,22.4,34,24,23.85,1.2,500,65], spreads = [.1,.15,.25,.02,.02,.001,.6,.1]
  return { source:'mock', context, scopeLabel: `${recipe} · ${process}`, name:'정상기준_합성', version:1, items,
    training: Array.from({length:8},(_,index) => ({ id:`MOCK-TRAIN-${index+1}`, label:`정상 학습 ${index+1} · 합성`, complete:true, values:Object.fromEntries(items.map((item,col) => [item.key,{ value:means[col] + spreads[col] * (index - 3.5), unit:item.unit, evidence:`합성 학습 ${index+1} · ${item.label} · 실제 파일 아님` }])) })),
    targets: results.executions.filter(row => row.recipe === recipe && row.process === process && row.pairing !== 'not_run').map((row,index) => ({ id:row.id,label:`${row.waferId} · ${row.status === 'warning' ? '주의 후보' : '완료'}`, complete:row.pairing === 'paired' && row.endStatus === 'normal', values:Object.fromEntries(items.map((item,col) => [item.key,{ value: index === 5 && col === 7 ? null : means[col] + spreads[col] * (col === 4 ? -(index + 1) : col === 2 && index === 4 ? 9 : (index % 5 - 2)), unit:item.unit, evidence:`${row.events[0]?.file || 'MOCK'}:${row.events[0]?.line || 1} · ${row.events[0]?.time || '시각 없음'} · 합성 셀 예시 (원문에서 추출한 값 아님)` }])) })) }
}
export function createMockHeatmapAdapter(results: ResultDataset, recipe: string, process: 'PROC' | 'POST'): HeatmapAdapter {
  return { async load(context, signal) {
    await new Promise<void>((resolve,reject) => { const abort=()=>{clearTimeout(timer);reject(new DOMException('Aborted','AbortError'))};const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve()},100);if(signal.aborted)abort();else signal.addEventListener('abort',abort,{once:true}) })
    return makeHeatmapData(context,results,recipe,process)
  } }
}

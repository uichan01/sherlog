import { useEffect, useRef, useState } from 'react'
import { Button } from '../../components/ui/button'
import type { TimelineFilters } from './model.ts'
const errors:Record<string,string>={EXPORT_BUSY:'다른 CSV 저장이 진행 중이에요.',EXPORT_TOO_LARGE:'10만 행을 초과했어요. 필터를 좁혀 주세요.',EXPORT_BYTE_LIMIT:'데스크톱 저장 한도 256MiB를 초과했어요. 필터를 좁혀 주세요.',EXPORT_TIMEOUT:'저장 시간이 초과됐어요.',JOB_NOT_TERMINAL:'종료된 작업만 내보낼 수 있어요.',EXPORT_FAILED:'전송 또는 파일 저장에 실패했어요.',BACKEND_NOT_READY:'백엔드 연결을 확인해 주세요.',EXPORT_PROTOCOL_ERROR:'CSV 응답을 확인할 수 없어요.'}
export function CsvExport({jobId,processId,filters}:{jobId:string;processId:string;filters:TimelineFilters}){
  const [busy,setBusy]=useState(false),[message,setMessage]=useState(''),[failed,setFailed]=useState(false),alive=useRef(true),pending=useRef(false)
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;if(pending.current)void window.sherlog?.cancelTimelineExport()}},[])
  async function save(){const api=window.sherlog;if(pending.current||!api?.exportTimeline)return;pending.current=true;setBusy(true);setFailed(false);setMessage('저장할 위치를 선택해 주세요. 전송 중에는 이 화면을 유지해 주세요.');const scope={path:{job_id:jobId},query:{...filters,execution_id:processId}}
    try{const r=await api.exportTimeline(scope);if(!alive.current)return;setFailed(r.status==='error');setMessage(r.status==='saved'?`CSV 저장 완료: ${r.path} · ${r.bytes.toLocaleString()}바이트 · 저장 시작 시 적용된 필터 전체`:r.status==='cancelled'?'CSV 저장을 취소했어요.':errors[r.code]||`CSV 저장 실패 (${r.code})`)}catch{if(alive.current){setFailed(true);setMessage('CSV 저장 연결에 실패했어요.')}}finally{pending.current=false;if(alive.current)setBusy(false)}
  }
  return <div className="actual-csv"><Button variant="outline" disabled={busy||!window.sherlog?.exportTimeline} onClick={()=>void save()}>현재 조건 CSV 저장</Button>{busy&&<Button variant="outline" onClick={()=>void window.sherlog?.cancelTimelineExport()}>CSV 전송 취소</Button>}{message&&<p role={failed?'alert':'status'}>{message}</p>}<span className="caption">현재 페이지가 아닌 적용한 필터 전체 · 최대 10만 행/256MiB · 저장 중 조건을 바꿔도 요청 조건은 유지돼요.</span></div>
}

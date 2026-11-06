import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import { Button } from '../../components/ui/button'
import type { TimelineFilters } from './model.ts'
const errors:Record<string,string>={EXPORT_BUSY:'다른 CSV 저장 진행 중',EXPORT_TOO_LARGE:'10만 행 초과 · 필터를 좁혀 다시 저장',EXPORT_BYTE_LIMIT:'저장 한도 256MiB 초과 · 필터를 좁혀 다시 저장',EXPORT_TIMEOUT:'저장 시간 초과',JOB_NOT_TERMINAL:'종료된 작업만 내보내기 가능',EXPORT_FAILED:'전송 또는 파일 저장 실패',BACKEND_NOT_READY:'백엔드 연결 확인 필요',EXPORT_PROTOCOL_ERROR:'CSV 응답 확인 불가'}
export function CsvExport({jobId,processId,filters}:{jobId:string;processId:string;filters:TimelineFilters}){
  const [busy,setBusy]=useState(false),[message,setMessage]=useState(''),[failed,setFailed]=useState(false),alive=useRef(true),pending=useRef(false)
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;if(pending.current)void window.sherlog?.cancelTimelineExport()}},[])
  async function save(){const api=window.sherlog;if(pending.current||!api?.exportTimeline)return;pending.current=true;setBusy(true);setFailed(false);setMessage('저장 위치 선택 · 전송 중에는 화면 유지');const scope={path:{job_id:jobId},query:{...filters,execution_id:processId}}
    try{const r=await api.exportTimeline(scope);if(!alive.current)return;setFailed(r.status==='error');setMessage(r.status==='saved'?`CSV 저장 완료: ${r.path} · ${r.bytes.toLocaleString()}바이트 · 저장 시작 시 적용된 필터 전체`:r.status==='cancelled'?'CSV 저장 취소됨':errors[r.code]||`CSV 저장 실패 (${r.code})`)}catch{if(alive.current){setFailed(true);setMessage('CSV 저장 연결 실패')}}finally{pending.current=false;if(alive.current)setBusy(false)}
  }
  return <div className="actual-csv"><Button variant="outline" size="sm" aria-label="현재 조건 CSV 저장" title="현재 조건 CSV 저장 · 적용한 필터의 전체 이벤트(현재 페이지만이 아님) · 최대 10만 행" disabled={busy||!window.sherlog?.exportTimeline} onClick={()=>void save()}><Download aria-hidden="true"/>CSV</Button>{busy&&<Button variant="outline" onClick={()=>void window.sherlog?.cancelTimelineExport()}>CSV 전송 취소</Button>}{message&&<p role={failed?'alert':'status'}>{message}</p>}</div>
}

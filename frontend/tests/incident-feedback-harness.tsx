import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { IncidentFeedback } from '../src/renderer/src/results/backend/IncidentFeedback'
import type { FeedbackApi } from '../src/renderer/src/results/backend/feedbackModel.ts'
import type { ApiFeedback } from '../src/shared/api-types.ts'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import './harness.css'
import '../src/renderer/src/style.css'
const scenario = new URLSearchParams(location.search).get('scenario')
const rows: Record<string, ApiFeedback[]> = {a:[],b:[]}
let posts=0, failRead=true
const ok = (data: unknown) => ({ok:true,status:200,data,etag:null})
const fail = (code: string) => ({ok:false,status:503,error:{code},etag:null})
const api = {
  async getJob() { return ok({job_id:'fixture',status:scenario==='active'?'parsing':scenario==='failed'?'failed':scenario==='cancelled'?'cancelled':'completed'}) },
  async getIncident(input: {path:{incident_id:string}}) {
    if (scenario==='read-failure' && posts && failRead) { failRead=false;return fail('QUERY_BUDGET_EXCEEDED') }
    return ok({incident:{job_id:'fixture',incident_id:input.path.incident_id,feedback:structuredClone(rows[input.path.incident_id])}})
  },
  async appendFeedback(input: {path:{incident_id:string};body:{action:ApiFeedback['action'];note?:string}}) {
    posts++;await new Promise(resolve=>setTimeout(resolve,250))
    if (scenario==='failure' && posts===1) return fail('BACKEND_NOT_READY')
    const entry:ApiFeedback={action:input.body.action,note:input.body.note??null,created_at:new Date().toISOString(),analysis_id:null,before:null,after:null}
    rows[input.path.incident_id].push(entry);return ok(entry)
  },
} as FeedbackApi
function Harness() {
  const [incident,setIncident]=useState('a'),[theme,setTheme]=useState('light'),[count,setCount]=useState(0)
  return <main style={{maxWidth:820,margin:'32px auto',padding:24}}><h1>사용자 판단 목업 검증</h1><p role="note">테스트 전용 합성 응답이며 실제 서버에 저장하지 않아요.</p><button onClick={()=>setIncident(incident==='a'?'b':'a')}>다른 사건 보기</button><button onClick={()=>{const next=theme==='light'?'dark':'light';setTheme(next);document.documentElement.dataset.theme=next}}>테마 전환</button><p>사건 {incident}</p><IncidentFeedback key={incident} api={api} jobId="fixture" incidentId={incident}/><button onClick={()=>setCount(posts)}>전송 횟수 확인</button><output aria-label="전송 횟수">{count}</output></main>
}
createRoot(document.getElementById('root')!).render(<StrictMode><Harness/></StrictMode>)

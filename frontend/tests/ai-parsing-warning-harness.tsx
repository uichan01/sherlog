import {useState} from 'react'
import {createRoot} from 'react-dom/client'
import {AiParsingWarning} from '../src/renderer/src/results/backend/AiParsingWarning'
import {AiAnalysisResult} from '../src/renderer/src/results/backend/AiAnalysisResult'
import {ErrorNotice} from '../src/renderer/src/components/ErrorNotice'
import {parsingWarnings} from '../src/renderer/src/results/backend/parsingWarnings'
import '../src/renderer/src/shadcn.css'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import '../src/renderer/src/style.css'
import '../src/renderer/src/results/style.css'
import '../src/renderer/src/results/backend/style.css'

const warnings=parsingWarnings([{source_root:'PM1',state:'partial',stats:{partial:2,unparsed:1},
 issues:[{code:'FILE_TOO_LARGE',stage:'read',source_root:'PM1'}]}])
const response={engine:'legacy',suspected_points:[],selection_evidence_refs:[],evidence:[],observed_facts:[],next_checks:[],limitations:[],usage:{input_tokens:null,output_tokens:null}}
const analysis={analysis_id:'a',job_id:'j',incident_id:'i',validation:{},requested_at:null,finished_at:null}
function Harness(){
 const [opened,setOpened]=useState(false)
 return <main style={{maxWidth:760,padding:16,margin:'auto',display:'grid',gap:16}}>
  <h1>AI 로그 경고 검사</h1>
  <section aria-label="AI 요청 전"><h2>AI 요청 전</h2><AiParsingWarning warnings={warnings} onDetails={()=>setOpened(true)}/></section>
  <section aria-label="AI 결과 후"><h2>AI 결과 후</h2><AiAnalysisResult analysis={analysis as any} response={response as any} logWarnings={warnings} onEvidence={()=>{}} onLogDetails={()=>setOpened(true)}/></section>
  <section aria-label="AI 연결 오류"><ErrorNotice text="AI 응답 시간 초과"/></section>
  <section aria-label="정상 로그"><AiParsingWarning warnings={[]}/></section>
  {opened&&<p>파일 처리 내역 이동 요청됨</p>}
 </main>
}
createRoot(document.getElementById('root')!).render(<Harness/> )

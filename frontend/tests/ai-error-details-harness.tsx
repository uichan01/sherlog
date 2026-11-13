import {createRoot} from 'react-dom/client'
import {AiErrorDetails} from '../src/renderer/src/ai-errors/AiErrorDetails'
import {apiAiDiagnostic} from '../src/renderer/src/ai-errors/diagnostics'
import {analysisDiagnostic} from '../src/renderer/src/results/backend/followupModel'
import '../src/renderer/src/shadcn.css'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import '../src/renderer/src/style.css'

const profile=apiAiDiagnostic({code:'TOKEN_BUDGET_EXCEEDED',request_id:'a'.repeat(32),message:'PRIVATE RESPONSE',details:[{field:'generation.stage',reason:'preparing_input'},{field:'generation.log_type',reason:'submodule'}]},'profile')!
const connection=apiAiDiagnostic({code:'AI_UNAVAILABLE',details:[{field:'ai.reason',reason:'AI_ACCESS_DENIED'},{field:'ai.http_status',reason:'403'}]},'connection')!
const analysis=analysisDiagnostic('AI_TOKENIZER_DOWNLOAD_FAILED: PRIVATE RESPONSE')
createRoot(document.getElementById('root')!).render(<main style={{maxWidth:720,padding:16,margin:'auto',display:'grid',gap:16}}><h1>AI 오류 상세 검사</h1><AiErrorDetails info={profile}/><AiErrorDetails info={connection}/><AiErrorDetails info={analysis} analysisId={'b'.repeat(32)}/></main>)

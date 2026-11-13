import test from 'node:test'
import assert from 'node:assert/strict'
import {aiDiagnostic,apiAiDiagnostic,diagnosticCopy} from '../src/renderer/src/ai-errors/diagnostics.ts'
import {analysisDiagnostic} from '../src/renderer/src/results/backend/followupModel.ts'

test('profile budgets and tokenizer failures have different corrective actions',()=>{
 const budget=aiDiagnostic('TOKEN_BUDGET_EXCEEDED','profile')
 assert.match(budget.description,/22,000/);assert.match(budget.description,/8,000/);assert.match(budget.action,/표본 파일 수/)
 assert.match(aiDiagnostic('AI_TOKENIZER_DOWNLOAD_FAILED').action,/캐시/)
 assert.match(aiDiagnostic('AI_TOKENIZER_CACHE_DENIED').action,/권한/)
 assert.match(aiDiagnostic('AI_AUTH_FAILED').action,/키/)
 assert.match(aiDiagnostic('AI_ACCESS_DENIED').action,/IP 허용/)
})
test('copied diagnostics contain only reviewed fields and valid correlation ids',()=>{
 const info=apiAiDiagnostic({code:'AI_UNAVAILABLE',message:'PRIVATE RESPONSE',request_id:'a'.repeat(32),details:[
 {field:'ai.reason',reason:'AI_SERVER_ERROR'},{field:'ai.http_status',reason:'503'},{field:'generation.stage',reason:'repairing_full_trial'},
 {field:'generation.log_type',reason:'alarm'},{field:'PRIVATE',reason:'PRIVATE KEY'}]},'profile')
 const copied=diagnosticCopy(info,'b'.repeat(32))
 assert.match(copied,/503/);assert.match(copied,/실패 규칙 수정/);assert.match(copied,/Alarm/);assert.match(copied,new RegExp('a'.repeat(32)));assert.match(copied,new RegExp('b'.repeat(32)));assert.doesNotMatch(copied,/PRIVATE/)
})
test('unknown and prototype-valued diagnostics are rejected without echoing secrets',()=>{
 for(const bad of ['PRIVATE KEY','__proto__','constructor','toString']){
  assert.equal(aiDiagnostic(bad),null)
  assert.equal(analysisDiagnostic(bad).title,'AI 분석 미완료')
  const info=apiAiDiagnostic({code:'AI_UNAVAILABLE',message:bad,request_id:bad,details:[{field:'ai.reason',reason:bad},{field:'generation.stage',reason:bad},{field:'generation.log_type',reason:bad},{field:'ai.http_status',reason:bad},{field:'ai.validation',reason:bad}]},'profile')
  assert.doesNotMatch(diagnosticCopy(info,bad),/PRIVATE|__proto__|constructor|toString/)
 }
})
test('stored failures show remediation but never repeat arbitrary model response text',()=>{
 const info=analysisDiagnostic('AI_TOKENIZER_DOWNLOAD_FAILED: PRIVATE URL')
 assert.match(info.description,/다운로드/);assert.doesNotMatch(diagnosticCopy(info),/PRIVATE/)
 assert.equal(analysisDiagnostic('PRIVATE CODE: PRIVATE RESPONSE').code,'UNKNOWN')
})
test('legacy combined input errors remain explicitly uncertain',()=>{
 const info=apiAiDiagnostic({code:'AI_UNAVAILABLE',message:'AI 제공자 또는 토크나이저를 사용할 수 없습니다.'},'profile')
 assert.match(info.description,/구분할 수 없/);assert.match(info.action,/표본.*캐시/)
})
test('truncated and incompatible model replies have distinct guidance',()=>{
 for(const [reason,expected] of [['response_truncated',/잘려/],['response_refused',/거부/],['response_envelope_invalid',/choices/]]){
  const info=apiAiDiagnostic({code:'UNSUPPORTED_PROFILE',details:[{field:'ai.validation',reason}]},'profile')
  assert.match(info.description,expected)
 }
})

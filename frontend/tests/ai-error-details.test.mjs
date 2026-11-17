import test from 'node:test'
import assert from 'node:assert/strict'
import {aiDiagnostic,apiAiDiagnostic,diagnosticCopy,failureSummary} from '../src/renderer/src/ai-errors/diagnostics.ts'
import {analysisDiagnostic} from '../src/renderer/src/results/backend/followupModel.ts'

test('profile budgets and tokenizer failures have different corrective actions',()=>{
 const budget=aiDiagnostic('TOKEN_BUDGET_EXCEEDED','profile')
 assert.match(budget.description,/18,000/);assert.match(budget.description,/8,000/);assert.match(budget.action,/표본 파일 수/)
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
 for(const [reason,expected] of [['response_truncated',/출력 한도/],['response_refused',/거부/],['response_envelope_invalid',/choices/]]){
  const info=apiAiDiagnostic({code:'UNSUPPORTED_PROFILE',details:[{field:'ai.validation',reason}]},'profile')
  assert.match(info.description,expected)
 }
})

test('-607: a broken reply names the part that broke, not every possible one',()=>{
 const shown=part=>apiAiDiagnostic({code:'UNSUPPORTED_PROFILE',details:[{field:'ai.validation',reason:'response_envelope_invalid'},{field:'ai.envelope',reason:part}]},'profile')
 assert.match(shown('finish_reason:eos').description,/finish_reason.*eos/)
 assert.match(shown('reasoning_only').description,/reasoning_content/);assert.match(shown('reasoning_only').action,/추론/)
 assert.match(shown('not_json').description,/JSON이 아닙니다/)
 assert.match(shown('output_over').description,/출력 토큰/)
 for(const part of ['finish_reason:eos','reasoning_only','not_json','output_over','choices','tool_calls','content_empty','usage_invalid'])
  assert.doesNotMatch(shown(part).description,/choices·message·종료 상태/)
 assert.match(shown('finish_reason:<script>').description,/choices·message·종료 상태/)  // unknown part: the general text stays
})

test('-604: a failed profile check shows the cause in one line and a short code with the same numbers',()=>{
  const details=[{field:'generation.stage',reason:'sample'},{field:'generation.log_type',reason:'sequence'},
    {field:'generation.summary',reason:'t=300;p=261;pt=5;pp=4;c=41;N=36;R=3'}]
  assert.deepEqual(failureSummary(details),[
    '원인 요약: Sequence 표본 300줄 중 261줄(87%) 읽음 · 맞는 규칙이 없는 줄 36 · 시작·끝·오류 역할을 틀리게 읽음 3 · 이름 바꿔 넣기 검사 4/5 · 모델 호출 41회',
    '진단 코드: SEQ-S 261/300 N36 R3 P4/5 C41'])
  assert.deepEqual(failureSummary([{field:'generation.stage',reason:'full_trial'},{field:'generation.summary',reason:'t=14647;p=14524;u=120;q=3;a=5'}]),[
    '원인 요약: 전체 기간 14,647줄 중 14,524줄(99%) 읽음 · 못 읽은 줄 120 · 일부만 읽은 줄 3 · 자동 수정 5회',
    '진단 코드: ALL-F 14524/14647 U120 Q3 A5'])
  for(const reason of ['t=1;p=2','t=3;p=1;PRIVATE=LOG','x','t=3;p=1;N=PRIVATE'])assert.deepEqual(failureSummary([{field:'generation.summary',reason}]),[])
  assert.deepEqual(failureSummary([]),[]);assert.deepEqual(failureSummary(undefined),[])
  const info=apiAiDiagnostic({code:'UNSUPPORTED_PROFILE',details},'profile')
  assert.equal(info.summary.length,2)
  assert.match(diagnosticCopy(info),/진단 코드: SEQ-S 261\/300 N36 R3 P4\/5 C41$/)
})

test('-609: each failure says the cause it actually had',()=>{
 const profile=(code,details,message)=>apiAiDiagnostic({code,message,details},'profile')
 // a whole-day file that cannot be read is not fixed by changing samples
 let info=profile('UNSUPPORTED_PROFILE',[{field:'generation.stage',reason:'full_trial_file'}],'전체 기간 파일 읽기 실패는 AI 규칙 수정으로 해결할 수 없습니다.')
 assert.equal(info.title,'전체 기간 파일 읽기 실패');assert.match(info.description,/끝까지 읽지 못한 파일/);assert.match(info.action,/AI 규칙을 고쳐서는 해결되지 않습니다/)
 info=profile('UNSUPPORTED_PROFILE',[{field:'generation.stage',reason:'reading_samples'},{field:'generation.log_type',reason:'sequence'}],'PRIVATE_TEXT')
 assert.equal(info.title,'표본 읽기 실패');assert.match(info.description,/Sequence 표본 파일.*빈 파일/);assert.doesNotMatch(info.description,/PRIVATE/)
 // our own rule checker failing is not a model reply problem
 info=profile('UNSUPPORTED_PROFILE',[{field:'generation.stage',reason:'rules'},{field:'ai.validation',reason:'check_failed'}])
 assert.equal(info.title,'AI 후보 검사 오류');assert.match(info.description,/모델 응답의 문제가 아닙니다/)
 // a local error after the AI reply is not an AI connection problem
 info=profile('AI_UNAVAILABLE',[{field:'generation.stage',reason:'generating'},{field:'ai.reason',reason:'AI_UNAVAILABLE'}])
 assert.match(info.description,/AI 접속 문제가 아닙니다/);assert.doesNotMatch(info.action,/재시작/)
 // a later call over the input budget is not solved by fewer files alone
 info=profile('TOKEN_BUDGET_EXCEEDED',[{field:'generation.stage',reason:'generating'},{field:'ai.reason',reason:'TOKEN_BUDGET_EXCEEDED'}])
 assert.match(info.description,/요청 한 번/)
 info=profile('TOKEN_BUDGET_EXCEEDED',[{field:'generation.stage',reason:'preparing_input'},{field:'ai.reason',reason:'TOKEN_BUDGET_EXCEEDED'}])
 assert.match(info.action,/표본 파일 수를 줄이고/)
 // profile generation's SOURCE_CHANGED is about sample files, not incidents
 assert.doesNotMatch(profile('SOURCE_CHANGED',[]).description,/사건/)
 // an incident's evidence cannot be narrowed
 for(const code of ['EVIDENCE_BUDGET_EXCEEDED','EVIDENCE_TOO_LARGE','TOKEN_BUDGET_EXCEEDED'])
  assert.doesNotMatch(apiAiDiagnostic({code,details:[]},'analysis').action,/범위를 줄여/)
 assert.doesNotMatch(apiAiDiagnostic({code:'AI_RESPONSE_INVALID',details:[]},'analysis').action,/표본/)
})

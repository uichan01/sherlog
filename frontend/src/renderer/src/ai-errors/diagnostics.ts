// Only reviewed codes/fields reach the UI; never echo a provider body or exception text.
export type AiDiagnostic = {title:string;description:string;action:string;code:string;stage:string;requestId?:string;httpStatus?:string;exceptionType?:string;logType?:string;notes:string[];summary?:string[]}
type PublicError = {code:string;message?:string;request_id?:string;details?:{field?:string|null;reason:string}[]}
type Context = 'profile'|'analysis'|'connection'
const catalog:Record<string,[string,string,string,string]> = {
  AI_UNAVAILABLE:['AI 기능 준비 실패','AI 제공자를 사용할 수 없거나 처리 중 예기치 않은 오류가 발생했습니다.','AI 접속 설정을 저장하고 앱을 재시작하세요. 반복되면 오류 상세를 전달하세요.','AI 기능 준비'],
  AI_INPUT_INVALID:['AI 입력 준비 실패','표본 또는 사건 근거를 AI 요청으로 구성하지 못했습니다.','표본과 파싱 결과를 확인하세요. 같은 오류가 반복되면 오류 상세를 전달하세요.','AI 입력 구성'],
  AI_TOKENIZER_FAILED:['토큰 계산 실패','모델 요청 전 로컬 토크나이저로 입력 크기를 계산하지 못했습니다.','설치본의 토크나이저 파일·캐시 손상과 실행 환경을 확인하세요. 연결 확인은 토크나이저를 검사하지 않습니다.','입력 토큰 계산'],
  AI_TOKENIZER_DOWNLOAD_FAILED:['토크나이저 다운로드 실패','토큰 계산에 필요한 파일을 다운로드하지 못했습니다.','폐쇄망에서는 토큰 캐시가 포함된 설치본을 사용하세요. TIKTOKEN_CACHE_DIR가 다른 폴더를 가리키는지도 확인하세요.','토크나이저 로딩'],
  AI_TOKENIZER_CACHE_DENIED:['토크나이저 캐시 접근 거부','토크나이저 파일을 읽거나 캐시를 갱신할 권한이 없습니다.','설치 폴더와 토큰 캐시의 읽기·쓰기 권한을 확인하세요.','토크나이저 로딩'],
  AI_AUTH_FAILED:['AI 인증 실패','서버가 API 인증을 거부했습니다.','AI 접속 설정의 키를 확인하고 연결 확인을 실행하세요.','AI 서버 인증'],
  AI_ACCESS_DENIED:['AI 접근 권한 없음','서버가 현재 PC 또는 계정의 접근을 거부했습니다.','사내망 접속, PC의 IP 허용 목록과 모델 사용 권한을 관리자에게 확인하세요.','AI 서버 권한 확인'],
  AI_MODEL_NOT_FOUND:['AI 모델 또는 경로 없음','설정한 모델 또는 API 요청 경로를 찾지 못했습니다.','전체 요청 URL과 서버에 등록된 정확한 모델 ID를 확인하세요.','AI 서버 요청'],
  AI_NOT_FOUND:['AI 주소 또는 모델 없음','서버에서 요청 경로 또는 모델을 찾지 못했습니다.','전체 요청 URL과 모델 ID를 확인하세요.','연결 확인'],
  AI_REDIRECT_BLOCKED:['AI 요청 주소 이동','설정한 주소가 다른 주소로 이동하도록 응답했습니다.','관리자에게 최종 API 요청 URL을 확인해 설정하세요.','AI 서버 요청'],
  AI_REQUEST_REJECTED:['AI 요청 형식 거부','서버가 요청을 받았지만 처리할 수 없는 요청으로 거부했습니다.','모델 ID, 채팅 API, JSON 응답 형식과 출력 토큰 옵션 지원 여부를 확인하세요.','AI 서버 요청'],
  AI_RATE_LIMITED:['AI 요청 한도 초과','서버의 호출량 또는 사용량 한도에 걸렸습니다.','잠시 후 재시도하고 계속되면 서버 사용량 한도를 확인하세요.','AI 서버 요청'],
  AI_SERVER_ERROR:['AI 서버 오류','서버가 오류 응답을 반환했습니다.','서버 상태를 확인한 뒤 다시 요청하세요. 반복되면 HTTP 상태와 오류 상세를 관리자에게 전달하세요.','AI 서버 응답'],
  AI_CONNECTION_FAILED:['AI 서버 연결 실패','서버와 통신을 시작하거나 유지하지 못했습니다.','전체 요청 URL, 사내망·VPN, 방화벽과 인증서를 확인하고 연결 확인을 실행하세요.','AI 서버 접속'],
  AI_TIMEOUT:['AI 처리 시간 초과','허용 시간 안에 작업을 마치지 못했습니다.','서버 응답 속도·혼잡을 확인하고 표본 또는 분석 범위를 줄여 다시 요청하세요.','AI 작업 처리'],
  TOKEN_BUDGET_EXCEEDED:['AI 입력 한도 초과','입력과 예약 출력의 합이 요청당 30,000토큰 한도를 초과했습니다.','표본 또는 분석 범위를 줄여 다시 요청하세요.','입력 토큰 검사'],
  EVIDENCE_BUDGET_EXCEEDED:['AI 근거 용량 초과','이 사건의 필수 근거 또는 조회 기록이 AI에 한 번에 보낼 수 있는 양을 넘었습니다.','이 사건은 근거가 커서 AI 해석으로 다루기 어렵습니다. 타임라인과 원문으로 확인하세요.','AI 근거 구성'],
  EVIDENCE_TOO_LARGE:['AI 근거 용량 초과','이 사건의 근거가 AI에 한 번에 보낼 수 있는 양을 넘었습니다.','이 사건은 근거가 커서 AI 해석으로 다루기 어렵습니다. 타임라인과 원문으로 확인하세요.','AI 근거 구성'],
  AI_RESPONSE_INVALID:['AI 응답 검증 실패','응답이 필요한 JSON 구조가 아니거나, 응답을 근거와 맞춰 보는 처리에서 실패했습니다.','같은 요청을 다시 해 반복되는지 확인하세요. 반복되면 모델의 JSON 응답 지원을 확인하고 오류 코드와 디버그 로그를 전달하세요.','AI 응답 검증'],
  AI_OUTPUT_LIMIT:['AI 출력 한도 도달','예약한 출력량 안에서 필요한 답변을 완료하지 못했습니다.','모델의 출력·추론 토큰 설정을 관리자에게 확인하세요.','AI 서버 응답'],
  AI_WORKER_FAILED:['AI 작업 프로세스 오류','AI 작업 프로세스가 처리를 완료하지 못했습니다.','앱을 재시작하세요. 반복되면 오류 코드와 분석 ID를 전달하세요.','AI 작업 실행'],
  AI_STORAGE_FAILED:['AI 결과 저장 실패','AI 처리 결과를 저장하지 못했습니다.','결과 저장 폴더 권한·디스크 공간과 DB 상태를 확인하세요.','AI 결과 저장'],
  UNSUPPORTED_PROFILE:['AI 후보 검증 실패','생성한 파싱 후보가 표본·규칙 검사를 통과하지 못했습니다.','아래 검증 사유와 표본의 로그 종류를 확인한 뒤 대표 표본을 조정해 다시 생성하세요.','프로파일 검증'],
  SOURCE_CHANGED:['AI 근거 변경됨','분석 도중 파일·설정 또는 사건 근거가 변경됐습니다.','사건과 파일 목록을 다시 조회한 뒤 요청하세요.','근거 확인'],
  PROCESS_INTERRUPTED:['AI 분석 중단됨','앱 또는 분석 엔진이 종료돼 작업이 끝나지 않았습니다.','앱을 다시 실행한 뒤 해당 사건의 AI 분석을 요청하세요.','AI 작업 실행'],
}
const stages:Record<string,string>={reading_samples:'표본 읽기',full_trial_file:'전체 기간 파일 읽기',initializing:'AI 생성기 초기화',preparing_input:'AI 입력 준비·토큰 검사',generating:'AI 규칙 생성',repairing_full_trial:'실패 규칙 수정',settings:'파일·머리말 설정',rules:'파싱 규칙',sample:'표본 검증',schema:'응답 구조 검사',call_limit:'자동 수정 횟수 검사',full_trial:'전체 기간 시험 파싱'}
const kinds:Record<string,string>={sequence:'Sequence',submodule:'Submodule',alarm:'Alarm'}
const safeId=(value?:string)=>value&&/^[a-f0-9]{32}$|^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(value)?value:undefined
// -604: `generation.summary` (t=300;p=261;pt=5;pp=4;c=41;N=36;R=3 — integers and family letters only) becomes a sentence
// the user can read on the screen and a short code they can read out or type. The code holds the same numbers.
const stageLetters:Record<string,string>={settings:'T',rules:'R',sample:'S',schema:'X',call_limit:'L',full_trial:'F',full_trial_file:'G'}
const kindCodes:Record<string,string>={sequence:'SEQ',submodule:'SUB',alarm:'ALM'}
const families:[string,string][]=[['N','맞는 규칙이 없는 줄'],['H','머리말이 안 맞는 줄'],['R','시작·끝·오류 역할을 틀리게 읽음'],['W','값을 잘못 뽑음'],['T','시각을 못 읽음'],['I','다른 이름에는 안 맞는 규칙'],['F','파일 규칙 불일치'],['M','그 밖의 문제']]
export function failureSummary(details?:{field?:string|null;reason:string}[]):string[] {
  const raw=details?.find(d=>d.field==='generation.summary')?.reason
  if(!raw||!/^t=\d{1,9};p=\d{1,9}(;[A-Za-z]{1,2}=\d{1,9}){0,14}$/.test(raw))return []
  const v:Record<string,number>=Object.fromEntries(raw.split(';').map(x=>{const [key,value]=x.split('=');return [key,Number(value)]}))
  if(v.p>v.t)return []
  const stage=details?.find(d=>d.field==='generation.stage')?.reason??'',kind=details?.find(d=>d.field==='generation.log_type')?.reason??''
  const whole=stage.startsWith('full_trial'),n=(x:number)=>x.toLocaleString('ko-KR')
  const text=[`${Object.hasOwn(kinds,kind)?kinds[kind]+' ':''}${whole?'전체 기간':'표본'} ${n(v.t)}줄 중 ${n(v.p)}줄(${v.t?Math.floor(v.p*100/v.t):0}%) 읽음`]
  const code=[`${kindCodes[kind]??'ALL'}-${stageLetters[stage]??'X'}`,`${v.p}/${v.t}`]
  if(v.u!==undefined){text.push(`못 읽은 줄 ${n(v.u)}`);code.push(`U${v.u}`)}
  if(v.q!==undefined){text.push(`일부만 읽은 줄 ${n(v.q)}`);code.push(`Q${v.q}`)}
  for(const [letter,label] of families)if(v[letter]){text.push(`${label} ${n(v[letter])}`);code.push(`${letter}${v[letter]}`)}
  if(v.pt){text.push(`이름 바꿔 넣기 검사 ${v.pp??0}/${v.pt}`);code.push(`P${v.pp??0}/${v.pt}`)}
  if(v.a!==undefined){text.push(`자동 수정 ${v.a}회`);code.push(`A${v.a}`)}
  if(v.c!==undefined){text.push(`모델 호출 ${v.c}회`);code.push(`C${v.c}`)}
  return [`원인 요약: ${text.join(' · ')}`,`진단 코드: ${code.join(' ')}`]
}
export function aiDiagnostic(code:string,context:Context='analysis'):AiDiagnostic|null {
  const item=Object.hasOwn(catalog,code)?catalog[code]:null;if(!item)return null
  const [title,description,action,stage]=item
  const info:AiDiagnostic={title,description,action,stage,code,notes:[]}
  if(code==='TOKEN_BUDGET_EXCEEDED'&&context==='profile'){
    info.description='호출 하나의 입력 한도는 18,000토큰입니다(전체 30,000토큰 중 출력 8,000토큰 예약, 서버마다 토큰을 더 많이 세는 차이 여유 포함). 대표 원문을 줄인 뒤에도 한도를 넘었습니다.'
    info.action='표본 파일 수를 줄이고 필요한 로그 형식을 대표하는 파일만 선택해 다시 생성하세요. 반복 재시도만으로는 입력량이 줄지 않습니다.'
  }
  if(code==='AI_TIMEOUT'&&context==='connection')info.description='연결 확인 요청에 30초 안에 응답이 오지 않았습니다.'
  // -609: wording that fits the flow it happened in
  if(code==='SOURCE_CHANGED'&&context==='profile'){
    info.title='표본 파일 변경됨';info.stage='AI 프로파일 생성'
    info.description='생성하는 동안 선택한 표본 파일이나 설정이 바뀌었습니다. 설비가 아직 쓰고 있는 오늘 날짜 파일이면 생기는 일입니다.'
    info.action='설비가 쓰는 중인 파일을 표본에서 빼거나 지난 날짜를 골라 다시 생성하세요.'
  }
  if(code==='TOKEN_BUDGET_EXCEEDED'&&context==='analysis')info.action='이 사건은 근거가 커서 AI 해석으로 다루기 어렵습니다. 타임라인과 원문으로 확인하세요.'
  return info
}
export function apiAiDiagnostic(error:PublicError,context:Context):AiDiagnostic|null {
  const reason=error.details?.find(d=>d.field==='ai.reason')?.reason
  const info=aiDiagnostic(reason&&Object.hasOwn(catalog,reason)?reason:error.code,context)
  if(!info)return null
  const validation=error.details?.find(d=>d.field==='ai.validation')?.reason
  const validationText:Record<string,[string,string]>={
    // -610: rule generation first retries a cut reply in halves (a full-period repair does not)
    response_truncated:['모델이 답을 출력 한도(8,000토큰) 안에 끝내지 못했습니다. 설명 문장(reasons)을 길게 쓰는 모델에서 생깁니다.','같은 표본으로 다시 생성해 보세요. 반복되면 모델의 출력·추론 설정을 관리자에게 확인하세요.'],
    response_refused:['모델이 답변을 거부하거나 응답 필터가 작동했습니다.','표본·추가 지시와 사내 모델의 이용 정책을 확인하세요.'],
    response_envelope_invalid:['서버 응답의 choices·message·종료 상태 또는 토큰 사용량 형식이 예상과 다릅니다.','서버의 OpenAI 호환 채팅 응답 형식과 JSON 응답 지원을 확인하세요.'],
    response_too_large:['서버 응답이 허용한 최대 크기를 초과했습니다.','표본 범위를 줄이고 모델의 출력 설정을 확인하세요.'],
    check_failed:['앱이 AI 후보 규칙을 표본에 적용해 보는 검사에서 오류가 났습니다. 모델 응답의 문제가 아닙니다.','같은 표본으로 다시 생성해 보세요. 반복되면 오류 상세와 디버그 로그를 전달하세요.'],
  }
  if(validation&&Object.hasOwn(validationText,validation)){[info.description,info.action]=validationText[validation];info.title=validation==='check_failed'?'AI 후보 검사 오류':'AI 응답 검증 실패'}
  // -607: the server names which part of the reply broke; say that one instead of every possible one.
  const part=validation==='response_envelope_invalid'?error.details?.find(d=>d.field==='ai.envelope')?.reason:undefined
  const finish=part?.match(/^finish_reason:([A-Za-z_]{1,32})$/)?.[1]
  const envelopeText:Record<string,[string,string]>={
    not_json:['서버 응답 본문이 JSON이 아닙니다.','접속 주소가 채팅 API(…/chat/completions)인지, 중간 프록시가 응답을 바꾸지 않는지 확인하세요.'],
    choices:['서버 응답에 choices가 정확히 하나 있지 않거나 message가 없습니다.','서버가 OpenAI 호환 채팅 응답 형식을 따르는지 관리자에게 확인하세요.'],
    tool_calls:['모델이 답 대신 도구 호출(tool_calls)을 돌려줬습니다.','도구 호출을 쓰지 않는 채팅 모델·서버 설정인지 관리자에게 확인하세요.'],
    content_empty:['서버 응답의 내용(content)이 비어 있습니다.','모델이 빈 답을 내는지 관리자에게 확인하세요. 같은 표본으로 다시 생성해 반복되는지도 확인하세요.'],
    reasoning_only:['모델이 답을 reasoning_content에만 넣고 content를 비웠습니다(추론형 모델).','서버에서 추론 출력을 끄거나 추론형이 아닌 모델을 쓰도록 관리자에게 요청하세요.'],
    usage_invalid:['서버 응답의 토큰 사용량(usage) 값 형식이 잘못됐습니다.','서버의 usage 응답(prompt_tokens·completion_tokens가 0 이상의 정수인지)을 관리자에게 확인하세요.'],
    output_over:['서버 응답의 출력 토큰이 요청한 최대치를 넘었습니다.','서버가 max_tokens 옵션을 지키는지 관리자에게 확인하세요.'],
  }
  if(finish)[info.description,info.action]=[`서버 응답의 종료 상태(finish_reason)가 stop이 아니라 ${finish}입니다.`,'서버가 답을 끝까지 마쳤는지, 종료 상태 값이 무엇을 뜻하는지 관리자에게 확인하세요.']
  else if(part&&Object.hasOwn(envelopeText,part))[info.description,info.action]=envelopeText[part]
  if(error.code==='AI_UNAVAILABLE'&&!reason){
    if(error.message==='AI 제공자 또는 토크나이저를 사용할 수 없습니다.'){
      info.title='AI 입력 준비 실패';info.stage='AI 입력 구성'
      info.description='이전 엔진의 통합 오류여서 토큰 한도 초과와 토크나이저 실패를 구분할 수 없습니다.'
      info.action='대표 표본 수와 설치본의 토큰 캐시를 확인하세요. 상세 원인 구분이 반영된 엔진으로 갱신하세요.'
    }else if(error.message==='AI 프로파일 생성기가 연결되지 않았습니다.')info.stage='AI 생성기 초기화'
    else if(error.message==='AI 제공자를 사용할 수 없습니다.')info.title='AI 요청 처리 오류'
  }
  const stage=error.details?.find(d=>d.field==='generation.stage')?.reason
  if(stage&&Object.hasOwn(stages,stage))info.stage=stages[stage]
  // -609: failures that are not about the AI candidate get their own sentence (never the server's free text)
  if(error.code==='UNSUPPORTED_PROFILE'&&(stage==='full_trial_file'||stage==='reading_samples')){
    const unknownKind=error.details?.some(d=>d.field==='generation.log_type'&&d.reason==='unknown_log_type')
    info.title=stage==='reading_samples'?'표본 읽기 실패':unknownKind?'종류를 모르는 파일':'전체 기간 파일 읽기 실패'
    const kindName=kinds[error.details?.find(d=>d.field==='generation.log_type')?.reason??'']
    info.description=stage==='reading_samples'?`선택한 ${kindName?kindName+' ':''}표본 파일에서 읽을 줄을 찾지 못했습니다. 빈 파일이거나 읽는 중 오류가 났습니다.`
      :unknownKind?'전체 기간에 종류를 확인할 수 없는 파일이 있습니다.'
      :'선택한 날짜의 파일 가운데 끝까지 읽지 못한 파일이 있습니다(크기 상한 초과·시간 초과·접근 거부).'
    info.action=stage==='reading_samples'?'빈 파일을 표본에서 빼거나 다른 파일을 고르세요. 반복되면 오류 상세와 디버그 로그를 전달하세요.'
      :unknownKind?'실패 기록의 파일을 표본에 추가하고 로그 종류를 지정해 다시 생성하세요.'
      :'선택한 날짜에 크기 상한(일반 8MiB·알람 16MiB)을 넘거나, 설비가 쓰는 중이거나, 읽을 권한이 없는 파일이 있는지 확인하세요. AI 규칙을 고쳐서는 해결되지 않습니다.'
  }
  if(context==='profile'&&reason==='AI_UNAVAILABLE'&&(stage==='generating'||stage==='repairing_full_trial')){
    info.title='AI 후보 처리 오류'
    info.description='AI 답을 받은 뒤 검사·적용하는 앱 내부 처리에서 예기치 않은 오류가 났습니다. AI 접속 문제가 아닙니다.'
    info.action='같은 표본으로 다시 생성해 반복되는지 확인하세요. 반복되면 오류 상세(예외 종류)와 디버그 로그를 전달하세요.'
  }
  if(context==='profile'&&error.code==='TOKEN_BUDGET_EXCEEDED'&&stage&&stage!=='preparing_input'){
    info.description='모델에 보낼 요청 한 번이 입력 한도(18,000토큰)를 넘었습니다. 한 줄이 매우 긴 로그 형식이 있거나 수정 요청이 길어졌을 수 있습니다.'
    info.action='한 줄이 비정상적으로 긴 파일을 표본에서 빼고 다시 생성하세요. 표본 파일 수를 줄이는 것만으로는 해결되지 않을 수 있습니다.'
  }
  const kind=error.details?.find(d=>d.field==='generation.log_type')?.reason
  if(kind&&Object.hasOwn(kinds,kind))info.logType=kinds[kind]
  const status=error.details?.find(d=>d.field==='ai.http_status')?.reason
  if(status&&/^[1-5][0-9]{2}$/.test(status))info.httpStatus=status
  const errorType=error.details?.find(d=>d.field==='ai.exception_type')?.reason
  if(errorType&&['ValueError','TypeError','KeyError','AttributeError','RuntimeError','OSError','PermissionError','ImportError','ModuleNotFoundError','MemoryError'].includes(errorType))info.exceptionType=errorType
  info.requestId=safeId(error.request_id)
  const summary=failureSummary(error.details)
  if(summary.length)info.summary=summary
  return info
}
export const diagnosticText=(info:AiDiagnostic)=>`${info.title} · ${info.description} ${info.action}${info.notes.length?' '+info.notes.join(' / '):''}${info.summary?.length?' '+info.summary.join(' / '):''}`
export function diagnosticCopy(info:AiDiagnostic,analysisId?:string){
  return [info.title,`단계: ${info.stage}`,info.description,`확인할 일: ${info.action}`,`오류 코드: ${info.code}`,
    info.logType&&`표본 종류: ${info.logType}`,info.httpStatus&&`HTTP 상태: ${info.httpStatus}`,
    info.exceptionType&&`예외 종류: ${info.exceptionType}`,info.requestId&&`요청 ID: ${info.requestId}`,safeId(analysisId)&&`분석 ID: ${analysisId}`,...info.notes,...(info.summary??[])].filter(Boolean).join('\n')
}
export class AiDiagnosticError extends Error {
  readonly diagnostic:AiDiagnostic
  constructor(info:AiDiagnostic){super(diagnosticText(info));this.diagnostic=info}
}

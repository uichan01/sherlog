import type { ApiErrorBody } from '../../../../shared/api-types.ts'

export interface ManualError { summary: string; hints: string[]; details: string[] }
const labels: Record<string, string> = { name:'프로파일 이름',version:'버전',log_types:'로그 종류',log_type:'로그 종류 이름',file_patterns:'파일 이름 규칙',process_file_patterns:'공정 파일 규칙',encodings:'문자 인코딩',header:'줄 머리 규칙',regex:'정규식',ts_format:'시각 형식',rules:'메시지 규칙',id:'규칙 이름',template:'메시지 템플릿',event_type:'이벤트 종류',param_name:'파라미터 이름',level_group:'레벨 그룹',level_map:'레벨 대응표' }

export function manualError(error: ApiErrorBody, rules: unknown = []): ManualError {
  const validation = error.code === 'VALIDATION_ERROR'
  const hints = (error.details || []).slice(0, 8).map(detail => {
    const path = (detail.field || '').replace(/^body\.profile\.?/, '').replace(/\.(\d+)(?=\.|$)/g, '[$1]')
    const match = path.match(/^log_types\[(\d+)\]/)
    const kind = match && Array.isArray(rules) ? rules[Number(match[1])]?.log_type : ''
    const group = match ? (new Map([['sequence','Sequence'],['submodule','Submodule'],['alarm','Alarm']]).get(kind) || `로그 종류 ${Number(match[1])+1}`) : ''
    const rule = path.match(/rules\[(\d+)\]/)
    const leaf = path.split('.').at(-1)?.replace(/\[\d+\]/g, '') || ''
    const label = Object.hasOwn(labels, leaf) ? labels[leaf] : '규칙 구성'
    const location = [group, rule ? `메시지 규칙 ${Number(rule[1])+1}` : '', label].filter(Boolean).join(' → ')
    return `${location}: ${detail.reason}`
  })
  return {
    summary: validation ? '입력한 규칙을 확인해 주세요.' : error.code === 'RESOURCE_IN_USE' ? '같은 이름과 버전이 이미 있어요. 버전을 바꿔 주세요.' : error.code === 'EDIT_CONFLICT' ? '다른 곳에서 규칙이 변경됐어요. 입력은 유지했어요. 최신 프로파일을 다시 조회해 주세요.' : error.code === 'BACKEND_NOT_READY' ? '분석 엔진에 연결한 뒤 다시 저장해 주세요.' : '저장 결과를 확인하지 못했어요. 프로파일 목록에서 저장 여부를 확인해 주세요.',
    hints: validation ? [...new Set(hints)].slice(0, 3) : [],
    details: [`오류 코드: ${error.code}`, ...(error.details || []).slice(0, 8).map(d => `${d.field || 'body'}: ${d.reason}`), ...(error.request_id ? [`요청 ID: ${error.request_id}`] : [])],
  }
}

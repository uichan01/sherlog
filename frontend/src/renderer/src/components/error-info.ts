import type { ApiErrorResponse } from '../../../shared/api-types.ts'

type ErrorBody = ApiErrorResponse['error']
export type ErrorInfo = { code: string; cause: string; message: string; action: string; reasons: string[]; requestId: string }

// -569: QUERY_BUDGET_EXCEEDED says which limit hit in details {field:'budget'}.
const causes: Record<string, string> = {
  size_limit: '결과가 한도보다 많음', query_timeout: '결과 조회 시간 초과', path_timeout: '로그 경로 조회 시간 초과',
  sample_timeout: '표본 파일 읽기 시간 초과', source_timeout: '원문 로그 읽기 시간 초과',
  validation_timeout: '프로파일 검증 시간 초과', trial_timeout: '전체 기간 시험 파싱 시간 초과',
}
// Machine reasons (snake_case codes) are for screens, not for people.
const readable = (reason: string) => !/^[a-z0-9_.:,-]+$/i.test(reason.trim())

// ponytail: models keep errors as strings, so the details are found again by the shown text (same text → latest
// details, last 50 kept). Upgrade path: carry ErrorInfo in each model's state instead of a string.
const recent = new Map<string, ErrorInfo>()

/**
 * The text to show for a backend error, remembering its details for ErrorNotice.
 * A screen's own reviewed wording for this code wins, else the server's message, else the screen's fallback —
 * never a bare code. The server's message and next step stay reachable under "자세히".
 */
export function explainError(error: ErrorBody, own: string | undefined, fallback: string): string {
  const text = own || error.message?.trim() || fallback
  const budget = error.details?.find(item => item.field === 'budget')?.reason ?? ''
  recent.delete(text)
  recent.set(text, {
    code: error.code, cause: causes[budget] ?? '', message: error.message?.trim() === text ? '' : error.message?.trim() ?? '',
    action: error.action?.trim() ?? '', requestId: error.request_id ?? '',
    reasons: [...new Set((error.details ?? []).filter(item => item.field !== 'budget' && readable(item.reason)).map(item => item.reason))].slice(0, 5),
  })
  if (recent.size > 50) recent.delete(recent.keys().next().value as string)
  return text
}

/** Details for a shown error text. Screens often prefix it ("센서 조회 실패 · …"), so a contained text also matches. */
export function errorInfo(text: string): ErrorInfo | null {
  if (!text) return null
  const exact = recent.get(text)
  if (exact) return exact
  for (const [key, info] of [...recent].reverse()) if (text.includes(key)) return info
  return null
}

/** One line to paste into a question: code, cause and request ID. */
export function errorReference(info: ErrorInfo): string {
  return [info.code, info.cause, info.requestId && `요청 ID ${info.requestId}`].filter(Boolean).join(' · ')
}

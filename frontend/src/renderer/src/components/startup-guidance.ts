const failures = {
  BACKEND_START_FAILED: ['분석 엔진 실행 실패', '보안 프로그램 차단 확인'],
  BACKEND_START_TIMEOUT: ['분석 엔진의 시작 시간이 초과됨', '잠시 후 다시 연결'],
  BACKEND_EXITED: ['분석 엔진이 종료됨', '다시 연결 · 반복 시 진단 코드 전달'],
  BACKEND_PROTOCOL_ERROR: ['분석 엔진의 시작 응답 읽기 실패', null],
  BACKEND_HEALTH_FAILED: ['분석 엔진의 준비 상태 확인 실패', '보안 프로그램 차단 확인 후 재연결'],
  BACKEND_STOP_FAILED: ['분석 엔진 종료 확인 실패', '앱 재실행'],
  BACKEND_UNAVAILABLE: ['분석 엔진의 연결 상태 가져오기 실패', '다시 연결'],
} as const

export function startupFailure(code: string | null) {
  const known = code !== null && Object.hasOwn(failures, code) ? code as keyof typeof failures : null
  const [title, action] = known ? failures[known] : ['분석 엔진에 연결되지 않음', '다시 연결 · 반복 시 담당자 문의']
  return { title, action, code: known ?? 'BACKEND_UNAVAILABLE' }
}

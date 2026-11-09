const failures = {
  BACKEND_START_FAILED: ['분석 엔진 실행 실패', '설치본의 실행 파일이 보안 프로그램에 차단되었는지 확인 필요 · 개발 실행에서는 Python 실행 경로도 확인 필요'],
  BACKEND_START_TIMEOUT: ['분석 엔진의 시작 시간이 초과됨', '잠시 기다린 뒤 다시 연결 필요 · 반복되면 보안 프로그램의 차단 기록 확인 필요'],
  BACKEND_EXITED: ['분석 엔진이 종료됨', '다시 연결 필요 · 반복되면 아래 진단 코드를 담당자에게 전달 필요 · 이 코드만으로 종료 원인을 확정할 수는 없음'],
  BACKEND_PROTOCOL_ERROR: ['분석 엔진의 시작 응답 읽기 실패', '앱과 분석 엔진이 같은 배포본인지 담당자에게 확인 필요'],
  BACKEND_HEALTH_FAILED: ['분석 엔진의 준비 상태 확인 실패', '로컬 연결이 보안 프로그램에 차단되었는지 확인한 뒤 다시 연결 필요'],
  BACKEND_STOP_FAILED: ['분석 엔진 종료 확인 실패', '앱을 종료한 뒤 다시 열기 · 반복되면 아래 진단 코드와 발생 시점을 담당자에게 전달 필요'],
  BACKEND_UNAVAILABLE: ['분석 엔진의 연결 상태 가져오기 실패', '다시 연결 필요 · 문제가 계속되면 앱을 종료한 뒤 다시 열기'],
} as const

export function startupFailure(code: string | null) {
  const known = code !== null && Object.hasOwn(failures, code) ? code as keyof typeof failures : null
  const [title, action] = known ? failures[known] : ['분석 엔진에 연결되지 않음', '다시 연결 필요 · 반복되면 앱을 종료한 뒤 다시 열고 담당자에게 문의 필요']
  return { title, action, code: known ?? 'BACKEND_UNAVAILABLE' }
}

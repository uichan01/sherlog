const failures = {
  BACKEND_START_FAILED: ['분석 엔진을 실행하지 못했어요', '설치본의 실행 파일이 보안 프로그램에 차단되었는지 확인해 주세요. 개발 실행에서는 Python 실행 경로도 확인해 주세요.'],
  BACKEND_START_TIMEOUT: ['분석 엔진의 시작 시간이 초과됐어요', '잠시 기다린 뒤 다시 연결해 주세요. 반복되면 보안 프로그램의 차단 기록을 확인해 주세요.'],
  BACKEND_EXITED: ['분석 엔진이 종료됐어요', '다시 연결해 주세요. 반복되면 아래 진단 코드를 담당자에게 전달해 주세요. 이 코드만으로 종료 원인을 확정할 수는 없어요.'],
  BACKEND_PROTOCOL_ERROR: ['분석 엔진의 시작 응답을 읽지 못했어요', '앱과 분석 엔진이 같은 배포본인지 담당자에게 확인해 주세요.'],
  BACKEND_HEALTH_FAILED: ['분석 엔진의 준비 상태를 확인하지 못했어요', '로컬 연결이 보안 프로그램에 차단되었는지 확인한 뒤 다시 연결해 주세요.'],
  BACKEND_UNAVAILABLE: ['분석 엔진의 연결 상태를 가져오지 못했어요', '다시 연결해 주세요. 문제가 계속되면 앱을 종료한 뒤 다시 열어 주세요.'],
} as const

export function startupFailure(code: string | null) {
  const known = code !== null && Object.hasOwn(failures, code) ? code as keyof typeof failures : null
  const [title, action] = known ? failures[known] : ['분석 엔진에 연결되지 않았어요', '다시 연결해 주세요. 반복되면 앱을 종료한 뒤 다시 열고 담당자에게 문의해 주세요.']
  return { title, action, code: known ?? 'BACKEND_UNAVAILABLE' }
}

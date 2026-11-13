import test from 'node:test'
import assert from 'node:assert/strict'
import { errorInfo, errorReference, explainError } from '../src/renderer/src/components/error-info.ts'

const body = (extra = {}) => ({ code: 'QUERY_BUDGET_EXCEEDED', message: '로그 경로 조회가 제한 시간 안에 끝나지 않았습니다.', request_id: 'r-1',
  details: [{ field: 'budget', reason: 'path_timeout' }], retryable: true, action: '공유 폴더라면 네트워크 연결을 확인하세요.', ...extra })

test('-570: the server message is shown when the screen has no wording, never a bare code', () => {
  assert.equal(explainError(body(), undefined, '설정 요청 실패'), '로그 경로 조회가 제한 시간 안에 끝나지 않았습니다.')
  assert.equal(explainError(body({ message: '' }), undefined, '설정 요청 실패'), '설정 요청 실패')
})

test('-570: a screen wording wins and the server message, next step, cause and request ID stay under 자세히', () => {
  const text = explainError(body(), '조회 한도 초과', '비교 요청 실패')
  assert.equal(text, '조회 한도 초과')
  const info = errorInfo(`센서 조회 실패 · ${text}`)  // screens may prefix the text
  assert.equal(info.message, '로그 경로 조회가 제한 시간 안에 끝나지 않았습니다.')
  assert.equal(info.action, '공유 폴더라면 네트워크 연결을 확인하세요.')
  assert.equal(errorReference(info), 'QUERY_BUDGET_EXCEEDED · 로그 경로 조회 시간 초과 · 요청 ID r-1')
})

test('-570: machine reasons are hidden, readable ones shown; unknown text has no details', () => {
  explainError(body({ code: 'BASELINE_SAMPLE_INVALID', details: [{ field: 'samples', reason: 'completed_full_required' }, { field: 'samples', reason: '공정이 끝나지 않음' }] }), '부적합 표본', '부적합 표본')
  assert.deepEqual(errorInfo('부적합 표본').reasons, ['공정이 끝나지 않음'])
  assert.equal(errorInfo('처음 보는 문구'), null)
})

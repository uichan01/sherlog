import type { ApiJobProgress } from '../../../../shared/api-types.ts'

const stages = [
  { id: 'catalog', label: '로그 파일 확인' },
  { id: 'parsing', label: '로그 읽기·파싱' },
  { id: 'analysis', label: '공정·특이사항 분석' },
  { id: 'saving', label: '결과 저장' },
] as const
export function progressView(job: Pick<ApiJobProgress, 'status' | 'stage'>) {
  const index = stages.findIndex(stage => stage.id === (job.stage === 'process_files' ? 'parsing' : job.stage))
  const terminal = ['completed', 'failed', 'cancelled'].includes(job.status)
  const waiting = job.status === 'queued'
  const label = job.status === 'completed' ? '분석 완료' : job.status === 'failed' ? '분석 실패' : job.status === 'cancelled' ? '분석 취소' : waiting ? job.stage === 'awaiting_executor' ? '실행기 연결 대기' : '분석 시작 대기' : index >= 0 ? stages[index].label : '서버에서 처리 중'
  return { label, waiting, terminal, steps: stages.map((stage, position) => ({ ...stage,
    state: job.status === 'completed' ? 'completed' : waiting || index < 0 ? 'pending' : position < index ? 'completed' : position > index ? 'pending' : terminal ? job.status === 'failed' ? 'failed' : 'cancelled' : 'current',
  })) }
}

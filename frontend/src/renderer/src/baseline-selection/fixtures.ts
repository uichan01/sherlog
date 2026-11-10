import type { BaselineOption } from './types.ts'

// 합성 UI 예시. 학습 실행이나 정상 범위를 계산한 결과가 아니다.
export const MOCK_BASELINES: BaselineOption[] = [
  { id: 'mock-baseline-1007', name: '정상기준_1007', version: 1, moduleId: 'module1', profileId: 'ETCH-A-v3', recipe: 'TEST_RCP_03', processType: 'PROC', trainingCount: 8, excludedCount: 3 },
  { id: 'mock-baseline-1020', name: '정상기준_1020', version: 2, moduleId: 'module1', profileId: 'ETCH-A-v3', recipe: 'TEST_RCP_03', processType: 'PROC', trainingCount: 12, excludedCount: 1 },
]

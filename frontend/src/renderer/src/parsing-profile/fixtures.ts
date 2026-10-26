import type { ProfileOption } from './types.ts'
export const MOCK_ALARM_FOLDER = 'D:\\SCAMS\\Alarm'
const aliases = { PM6: 'Module1', PM7: 'Module2' }
export const MOCK_PROFILES: ProfileOption[] = [
  { id: 'ETCH-A-v3', name: 'ETCH-A', version: 3, status: 'approved', recommended: true, description: 'Sequence · Submodule · Alarm 한 세트', sampleReadCounts: { Sequence: 200, Submodule: 199, Alarm: 198 }, moduleAliases: aliases },
  { id: 'ETCH-A-v2', name: 'ETCH-A', version: 2, status: 'approved', recommended: false, description: '이전 형식 · Submodule 규칙이 맞지 않는 예시', sampleReadCounts: { Sequence: 200, Submodule: 0, Alarm: 198 }, moduleAliases: aliases },
  { id: 'ETCH-A-v1', name: 'ETCH-A', version: 1, status: 'approved', recommended: false, description: 'Alarm 규칙이 맞지 않는 예시', sampleReadCounts: { Sequence: 200, Submodule: 200, Alarm: 0 }, moduleAliases: aliases },
  { id: 'ETCH-B-v1', name: 'ETCH-B', version: 1, status: 'draft', recommended: false, description: '미승인 후보 · 선택할 수 없어요', sampleReadCounts: { Sequence: 0, Submodule: 0, Alarm: 0 }, moduleAliases: {} }
]
export const MOCK_TOTAL_LINES = { Sequence: 48210, Submodule: 312880, Alarm: 1240 }

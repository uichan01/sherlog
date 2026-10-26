import type { ModuleInfo } from './types.ts'

export const MOCK_MONTH = '2026-10'
export const MOCK_MODULES: ModuleInfo[] = [
  { id: 'module1', name: 'Module1', pathTemplate: 'D:\\EQLog\\{날짜}\\PM1', location: 'local', access: 'available' },
  { id: 'module2', name: 'Module2', pathTemplate: '\\\\10.10.1.12\\d$\\EQLog\\{날짜}\\PM2', location: 'shared', access: 'available' },
  { id: 'module3', name: 'Module3', pathTemplate: '\\\\10.10.1.13\\d$\\EQLog\\{날짜}\\PM3', location: 'shared', access: 'denied' }
]
export const MOCK_LOG_DAYS: Record<string, string[]> = {
  module1: ['20260930', '20261002', '20261006', '20261007', '20261008', '20261013', '20261014', '20261015', '20261016', '20261020', '20261021', '20261022', '20261101'],
  module2: ['20261007', '20261014', '20261021'], module3: []
}
export const MOCK_ANALYZED_DAYS = ['20261007', '20261020']

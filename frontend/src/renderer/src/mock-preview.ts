import { requestKey, type AnalysisPreviewRequest } from './analysis-confirmation/types.ts'
import { STAGES, type ResultHandoff } from './analysis-progress/types.ts'
import type { ResultSection } from './components/navigation.ts'
import { LOG_TYPES, logKey } from './parsing-profile/types.ts'

export const DESIGN_PREVIEW_KEY = 'sherlog.design-preview.v1'

export interface DesignPreviewState {
  version: 1
  result: ResultHandoff
  section: ResultSection
  screen: 'home' | 'results'
}

type PreviewStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

export function createDesignPreview(): DesignPreviewState {
  const logs = {
    version: 1 as const,
    date: '20261014',
    moduleId: 'module1',
    resolvedPath: 'MOCK:/design-preview',
    dataSource: 'mock' as const,
    pathSource: 'browser-mock' as const,
    selectionRule: 'process-start-date' as const,
    summary: { date: '20261014', file_count: 15, first_ts: '2026-10-14 09:00:00.000', last_ts: '2026-10-14 10:30:00.000', recipes: ['TEST_RCP_03'] }
  }
  const request: AnalysisPreviewRequest = {
    version: 1,
    source: 'mock',
    rememberDefaults: false,
    aiRequested: false,
    selection: {
      version: 1,
      dataSource: 'mock',
      explicitErrorsOnly: true,
      reading: {
        version: 1,
        logs,
        dataSource: 'mock',
        profile: { id: 'ETCH-A-v3', name: 'ETCH-A', version: 3 },
        alarm: { folder: 'MOCK:/design-preview/Alarm', include: true, pathSource: 'fixture' },
        preview: {
          source: 'mock',
          logKey: logKey(logs),
          profileId: 'ETCH-A-v3',
          alarmFolder: 'MOCK:/design-preview/Alarm',
          rows: LOG_TYPES.map(kind => ({ kind, fileName: `${kind}.log`, totalLines: 500, sampledLines: 200, readLines: 200, failedLines: 0 }))
        }
      },
      choices: [{ recipe: 'TEST_RCP_03', processType: 'PROC', baseline: { id: 'baseline-design-v1', name: '정상 기준 목업', version: 1 } }]
    }
  }
  const key = requestKey(request), runId = 'mock-design-preview'
  return {
    version: 1,
    section: 'results',
    screen: 'home',
    result: {
      kind: 'mock-result-handoff',
      source: 'mock',
      runId,
      request,
      snapshot: {
        source: 'mock', runId, requestKey: key, revision: 1, status: 'completed', percent: 100, elapsedMs: 4200,
        stages: STAGES.map(id => ({ id, status: id === 'compare' ? 'skipped' : 'completed', elapsedMs: id === 'compare' ? 0 : 840 })),
        resultAvailable: true, failure: null
      }
    }
  }
}

function validSection(value: unknown): value is ResultSection {
  return value === 'results' || value === 'anomaly' || value === 'comparison' || value === 'patch' || value === 'heatmap'
}

export function validDesignPreview(value: unknown): value is DesignPreviewState {
  if (!value || typeof value !== 'object') return false
  const state = value as Partial<DesignPreviewState>, result = state.result
  if (state.version !== 1 || !validSection(state.section) || (state.screen !== 'home' && state.screen !== 'results') || !result) return false
  if (result.kind !== 'mock-result-handoff' || result.source !== 'mock' || !result.runId || result.request?.source !== 'mock' || result.request?.version !== 1) return false
  const key = requestKey(result.request)
  return result.snapshot?.source === 'mock' && result.snapshot.runId === result.runId && result.snapshot.requestKey === key && result.snapshot.resultAvailable === true && (result.snapshot.status === 'completed' || result.snapshot.status === 'partial')
}

export function restoreDesignPreview(storage: Pick<PreviewStorage, 'getItem'>): DesignPreviewState | null {
  try {
    const raw = storage.getItem(DESIGN_PREVIEW_KEY)
    if (!raw) return null
    const value: unknown = JSON.parse(raw)
    return validDesignPreview(value) ? value : null
  } catch { return null }
}

export function saveDesignPreview(storage: Pick<PreviewStorage, 'setItem'>, state: DesignPreviewState): void {
  storage.setItem(DESIGN_PREVIEW_KEY, JSON.stringify(state))
}

export function clearDesignPreview(storage: Pick<PreviewStorage, 'removeItem'>): void {
  storage.removeItem(DESIGN_PREVIEW_KEY)
}

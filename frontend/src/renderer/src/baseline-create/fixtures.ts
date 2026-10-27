import type { CreationScope, TrainingData } from './types.ts'
import { creationKey } from './types.ts'

export function makeTrainingData(scope: CreationScope): TrainingData {
  return { source: 'mock', scopeKey: creationKey(scope),
    items: [
      { id: 'step2', label: `${scope.processType} 2 수행 시간`, unit: 's', category: 'duration' },
      { id: 'step4', label: `${scope.processType} 4 수행 시간`, unit: 's', category: 'duration' },
      { id: 'voltage', label: 'Sensor Volt', unit: 'V', category: 'parameter' },
      { id: 'pressure', label: 'Chamber Pressure', unit: 'mTorr', category: 'parameter' },
      { id: 'retry', label: 'RetryCount', unit: '회', category: 'parameter' },
    ],
    runs: Array.from({ length: 8 }, (_, index) => ({
      id: `SYNTHETIC-RUN-${index + 1}`, moduleId: scope.reading.logs.moduleId, profileId: scope.reading.profile.id, recipe: scope.recipe, processType: scope.processType,
      start: `09:${String(8 + index * 4).padStart(2, '0')}:12`, duration: 820 + index * 10,
      status: index === 2 ? 'aborted' : index === 4 ? 'error' : 'completed',
      values: { step2: 12.1 + index / 10, step4: 21.8 + index / 10, voltage: 23.8 + index / 20, pressure: 1.192 + index / 1000, retry: 0 },
    })),
  }
}

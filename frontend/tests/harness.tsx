import { createRoot } from 'react-dom/client'
import App from '../src/renderer/src/App'
import '../src/renderer/src/shadcn.css'
import { createMockAdapter } from '../src/renderer/src/log-selection/mockAdapter.ts'
import { createMockProfileAdapter } from '../src/renderer/src/parsing-profile/mockAdapter.ts'
import { createMockBaselineAdapter } from '../src/renderer/src/baseline-selection/mockAdapter.ts'
import { createMockReviewAdapter } from '../src/renderer/src/profile-review/mockAdapter.ts'
import { createMockCreationAdapter } from '../src/renderer/src/baseline-create/mockAdapter.ts'
import { createMockConfirmationAdapter } from '../src/renderer/src/analysis-confirmation/mockAdapter.ts'
import { createMockProgressAdapter } from '../src/renderer/src/analysis-progress/mockAdapter.ts'
import { createMockSettingsAdapter } from '../src/renderer/src/analysis-settings/mockAdapter.ts'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import '../src/renderer/src/style.css'
const adapter = createMockAdapter()
const originalSummary = adapter.getSummary
const originalMonth = adapter.getMonth
const scenario = new URLSearchParams(location.search).get('scenario')
let failed = false
if (scenario === 'summary-failure' || scenario === 'calendar-failure') {
  if (scenario === 'summary-failure') adapter.getSummary = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return originalSummary(...args) }
  else adapter.getMonth = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return originalMonth(...args) }
}
const profileAdapter = createMockProfileAdapter()
const listProfiles = profileAdapter.listProfiles
const previewProfile = profileAdapter.preview
if (scenario === 'profile-list-failure') profileAdapter.listProfiles = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return listProfiles(...args) }
if (scenario === 'profile-preview-failure') profileAdapter.preview = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return previewProfile(...args) }
if (scenario === 'profiles-empty') profileAdapter.listProfiles = async () => ({ profiles: [], alarmFolder: '' })
const baselineAdapter = createMockBaselineAdapter()
const loadBaselines = baselineAdapter.load
if (scenario === 'baseline-failure') baselineAdapter.load = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return loadBaselines(...args) }
if (scenario === 'baselines-empty') baselineAdapter.load = async (...args) => ({ ...await loadBaselines(...args), recipes: [], baselines: [] })
const reviewAdapter = createMockReviewAdapter()
for (const method of ['propose', 'validate', 'approve'] as const) {
  if (scenario === `review-${method}-failure`) {
    if (method === 'propose') { const original = reviewAdapter.propose; reviewAdapter.propose = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return original(...args) } }
    if (method === 'validate') { const original = reviewAdapter.validate; reviewAdapter.validate = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return original(...args) } }
    if (method === 'approve') { const original = reviewAdapter.approve; reviewAdapter.approve = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return original(...args) } }
  }
}
const creationAdapter = createMockCreationAdapter()
if (scenario === 'creation-load-failure') { const original = creationAdapter.load; creationAdapter.load = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return original(...args) } }
if (scenario === 'creation-save-failure') { const original = creationAdapter.save; creationAdapter.save = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return original(...args) } }
const confirmationAdapter = createMockConfirmationAdapter()
if (scenario === 'confirmation-failure') { const original = confirmationAdapter.previewStart; confirmationAdapter.previewStart = async (...args) => { if (!failed) { failed = true; throw new Error('test-only') }; return original(...args) } }
if (scenario === 'confirmation-mismatch') { const original = confirmationAdapter.previewStart; confirmationAdapter.previewStart = async (...args) => ({ ...await original(...args), requestKey: 'mismatched-test-only' }) }
const progressAdapter = createMockProgressAdapter({ stageMs: 1000 })
for (const method of ['start', 'read', 'cancel'] as const) {
  if (scenario === `progress-${method}-failure`) {
    if (method === 'start') { const original = progressAdapter.start; progressAdapter.start = async (...args) => { if (!failed) { failed = true; throw Error('test-only') }; return original(...args) } }
    else { const original = progressAdapter[method]; progressAdapter[method] = async (...args) => { if (!failed) { failed = true; throw Error('test-only') }; return original(...args) } }
  }
}
if (scenario === 'progress-mismatch') { const original = progressAdapter.read; progressAdapter.read = async (...args) => ({ ...await original(...args), runId: 'mock-wrong' }) }
const settingsAdapter = createMockSettingsAdapter()
if (scenario === 'settings-save-failure') { const original = settingsAdapter.save; settingsAdapter.save = async (...args) => { if(!failed){failed=true;throw Error('test-only')};return original(...args) } }
if (scenario === 'settings-check-failure') { const original = settingsAdapter.check; settingsAdapter.check = async (...args) => { if(!failed){failed=true;throw Error('test-only')};return original(...args) } }
createRoot(document.getElementById('root')!).render(<App adapter={adapter} profileAdapter={profileAdapter} baselineAdapter={baselineAdapter} reviewAdapter={reviewAdapter} creationAdapter={creationAdapter} confirmationAdapter={confirmationAdapter} progressAdapter={progressAdapter} settingsAdapter={settingsAdapter} />)

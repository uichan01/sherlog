import { createRoot } from 'react-dom/client'
import App from '../src/renderer/src/App'
import '../src/renderer/src/shadcn.css'
import { createMockAdapter } from '../src/renderer/src/log-selection/mockAdapter.ts'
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
createRoot(document.getElementById('root')!).render(<App adapter={adapter} />)

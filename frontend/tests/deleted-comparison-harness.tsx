// Synthetic UI regression only; not an application route or a bundled API implementation.
import { useEffect, useState, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import type { BackendApi } from '../src/shared/backend'
import { BackendHistoryModel } from '../src/renderer/src/home/backendHistory'
import { ModuleComparisonScreen } from '../src/renderer/src/results/comparison-api/ModuleComparisonScreen'
import { BackendPatchComparisonScreen } from '../src/renderer/src/results/patch-comparison/BackendPatchComparisonScreen'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import '../src/renderer/src/style.css'

function Harness({ api }: { api: BackendApi }) {
  const [view, setView] = useState('modules'), [history] = useState(() => new BackendHistoryModel(api))
  const s = useSyncExternalStore(history.subscribe, history.snapshot)
  useEffect(() => { void history.refresh(); return () => history.dispose() }, [history])
  return <><nav aria-label="테스트 메뉴">{['home', 'modules', 'patch'].map(key => <button key={key} onClick={() => setView(key)}>{key}</button>)}</nav>
    {view === 'modules' ? <ModuleComparisonScreen api={api} /> : view === 'patch' ? <BackendPatchComparisonScreen api={api} /> : <main>
      <h1>합성 분석 이력</h1>{s.rows.map(row => <button key={row.id} disabled={!!s.deleting} onClick={() => void history.remove(row.id)}>{row.id} 삭제</button>)}
      <output aria-label="남은 분석 수">{s.rows.length}</output>
    </main>}</>
}
export function mount(api: BackendApi) {
  document.getElementById('root')?.remove()
  const node = document.createElement('div'); document.body.append(node)
  const root = createRoot(node); root.render(<Harness api={api} />)
  return () => { root.unmount(); node.remove() }
}

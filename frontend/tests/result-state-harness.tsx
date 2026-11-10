// Browser-only fault injection around the production result workspace.
import { createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { BackendResultWorkspace } from '../src/renderer/src/results/backend/BackendResultWorkspace'
import type { BackendApi } from '../src/shared/backend.ts'
import type { ApiJobProgress } from '../src/shared/api-types.ts'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import './harness.css'
import '../src/renderer/src/style.css'
export function mount(api: BackendApi, job: ApiJobProgress) {
  document.getElementById('root')?.remove()
  const node=document.createElement('div');document.body.append(node)
  const root=createRoot(node)
  const noop=()=>{}
  root.render(createElement(BackendResultWorkspace,{api,job,onHome:noop,onSettings:noop,onStatus:noop}))
  return ()=>{root.unmount();node.remove()}
}

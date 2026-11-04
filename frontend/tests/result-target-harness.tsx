// Browser-only UI fault injection. Not an application route or bundled demo API.
import { createElement, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ResultTargetSwitcher } from '../src/renderer/src/results/backend/ResultTargetSwitcher'
import type { BackendApi } from '../src/shared/backend'
import type { ApiJobProgress } from '../src/shared/api-types'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import '../src/renderer/src/style.css'
import './harness.css'
function Harness({api,initial}:{api:BackendApi;initial:ApiJobProgress}) {
  const [job,setJob]=useState(initial)
  return createElement('main',null,createElement('p',null,'모의 API 오류 검증 전용'),createElement('output',{'aria-label':'열린 작업'},job.job_id),createElement(ResultTargetSwitcher,{key:job.job_id,api,job,onOpen:setJob}))
}
export function mount(api:BackendApi,job:ApiJobProgress) {
  document.getElementById('root')?.remove()
  const node=document.createElement('div');document.body.append(node)
  const root=createRoot(node);root.render(createElement(Harness,{api,initial:job}))
  return ()=>{root.unmount();node.remove()}
}

// Browser-only harness for deferred connection replies; never imported by production.
import { createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { BackendConnectionNotice } from '../src/renderer/src/components/BackendConnectionNotice'
export function mountConnectionNotice(onRecovered: () => void) {
  const node = document.createElement('div')
  document.body.append(node)
  const root = createRoot(node)
  root.render(createElement(BackendConnectionNotice, { onRecovered, target: document.querySelector<HTMLElement>('.page-connection-slot') || undefined }))
  return { unmount() { root.unmount(); node.remove() } }
}

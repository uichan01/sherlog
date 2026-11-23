import type { ZoomPoint, ZoomRect } from './regionZoomGeometry'

export type LocalZoom = { content: HTMLElement; scale: number; zoom: string; width: string; height: string; scroll: ZoomPoint }
export function activeZoomViewport(): HTMLElement | null {
  const dialogs = [...document.querySelectorAll<HTMLElement>('[data-slot="dialog-content"]')].filter(node => node.getClientRects().length)
  const modal = dialogs.at(-1)
  if (modal) return modal.querySelector<HTMLElement>('[data-region-zoom-viewport]')
  const wizard = document.querySelector<HTMLElement>('.wizard-scrim:not([hidden]) .wizard-body')
  return wizard?.getClientRects().length ? wizard : null
}
export function zoomViewportBounds(view: HTMLElement): ZoomRect {
  const rect = view.getBoundingClientRect(), factor = rect.width / (view.offsetWidth || 1)
  return { x: rect.left + view.clientLeft * factor, y: rect.top + view.clientTop * factor, width: view.clientWidth * factor, height: view.clientHeight * factor }
}
export function contentZoom(view: HTMLElement, next: number, anchor: ZoomPoint, target: ZoomPoint, records: Map<HTMLElement, LocalZoom>): void {
  const content = view.querySelector<HTMLElement>('[data-region-zoom-content]')!
  const boundsBefore = zoomViewportBounds(view)
  let record = records.get(view)
  const factor = view.getBoundingClientRect().width / (view.offsetWidth || 1)
  if (!record) {
    record = { content, scale: 1, zoom: content.style.zoom, width: content.style.width, height: view.style.height, scroll: { x: view.scrollLeft, y: view.scrollTop } }
    records.set(view, record)
    if (!view.matches('.wizard-body')) view.style.height = `${view.getBoundingClientRect().height / factor}px`
    content.style.width = `${content.getBoundingClientRect().width / factor}px`
  }
  const element = document.elementsFromPoint(anchor.x, anchor.y).find(node => content.contains(node))
  const pointed = element?.closest('button,input,select,textarea,a') || element || content
  const before = pointed.getBoundingClientRect()
  content.style.zoom = String(next)
  const boundsAfter = zoomViewportBounds(view)
  if (Math.abs(target.x - (boundsBefore.x + boundsBefore.width / 2)) < .1 && Math.abs(target.y - (boundsBefore.y + boundsBefore.height / 2)) < .1) {
    target = { x: boundsAfter.x + boundsAfter.width / 2, y: boundsAfter.y + boundsAfter.height / 2 }
  }
  const after = pointed.getBoundingClientRect()
  const expected = { x: after.left + (anchor.x - before.left) * after.width / (before.width || 1), y: after.top + (anchor.y - before.top) * after.height / (before.height || 1) }
  view.scrollLeft += (expected.x - target.x) / factor
  view.scrollTop += (expected.y - target.y) / factor
  record.scale = next
}
export function restoreContentZoom(view: HTMLElement, records: Map<HTMLElement, LocalZoom>): void {
  const record = records.get(view)
  if (!record) return
  record.content.style.zoom = record.zoom; record.content.style.width = record.width
  view.style.height = record.height
  view.scrollLeft = record.scroll.x; view.scrollTop = record.scroll.y
  records.delete(view)
}

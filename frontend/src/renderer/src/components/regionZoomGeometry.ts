export type ZoomPoint = { x: number; y: number }
export type ZoomRect = ZoomPoint & { width: number; height: number }
export const MAX_REGION_ZOOM = 4
export function zoomRectangleWithin(start: ZoomPoint, end: ZoomPoint, bounds: ZoomRect): ZoomRect {
  const rect = zoomRectangle({ x: start.x - bounds.x, y: start.y - bounds.y }, { x: end.x - bounds.x, y: end.y - bounds.y }, bounds)
  return { ...rect, x: rect.x + bounds.x, y: rect.y + bounds.y }
}
export function zoomRectangle(start: ZoomPoint, end: ZoomPoint, viewport: { width: number; height: number }): ZoomRect {
  const clamp = (value: number, max: number) => Math.max(0, Math.min(max, value))
  const x1 = clamp(start.x, viewport.width), x2 = clamp(end.x, viewport.width)
  const y1 = clamp(start.y, viewport.height), y2 = clamp(end.y, viewport.height)
  return { x: Math.min(x1, x2), y: Math.min(y1, y2), width: Math.abs(x2 - x1), height: Math.abs(y2 - y1) }
}
export function fitRegionZoom(rect: ZoomRect, current: number, viewport: { width: number; height: number }): number | null {
  if (![rect.x, rect.y, rect.width, rect.height, current, viewport.width, viewport.height].every(Number.isFinite) || rect.width < 20 || rect.height < 20) return null
  const next = Math.min(MAX_REGION_ZOOM, current * Math.min((viewport.width - Math.min(48, viewport.width * .1)) / rect.width, (viewport.height - Math.min(128, viewport.height * .2)) / rect.height))
  return next > current + .01 || current === MAX_REGION_ZOOM ? Math.round(Math.max(current, next) * 100) / 100 : null
}
export function zoomScroll(anchor: ZoomPoint, scroll: ZoomPoint, previous: number, next: number, target: ZoomPoint): ZoomPoint {
  return { x: Math.max(0, (scroll.x + anchor.x) * next / previous - target.x), y: Math.max(0, (scroll.y + anchor.y) * next / previous - target.y) }
}

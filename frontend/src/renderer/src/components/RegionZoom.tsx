import { useEffect, useRef, type PointerEvent as ReactPointerEvent } from 'react'
import { createPortal } from 'react-dom'
import { Minus, Plus, ScanSearch } from 'lucide-react'
import { Button } from './ui/button'
import { MAX_REGION_ZOOM, zoomRectangleWithin, type ZoomPoint } from './regionZoomGeometry'
import { useRegionZoom } from './useRegionZoom'
import './region-zoom.css'
export { useRegionZoom } from './useRegionZoom'

export function RegionZoomControls({ zoom }: { zoom: ReturnType<typeof useRegionZoom> }) {
  const drag = useRef<{ id: number; start: ZoomPoint } | null>(null)
  useEffect(() => { if (!zoom.selecting) drag.current = null }, [zoom.selecting])
  if (!zoom.selecting && zoom.scale === 1) return null
  const bounds = zoom.bounds || { x: 0, y: 0, width: document.documentElement.clientWidth, height: innerHeight }
  function down(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || !event.isPrimary) return
    event.preventDefault(); event.stopPropagation()
    drag.current = { id: event.pointerId, start: { x: event.clientX, y: event.clientY } }
    event.currentTarget.setPointerCapture(event.pointerId); zoom.setRect(null)
  }
  function move(event: ReactPointerEvent<HTMLDivElement>) {
    if (drag.current?.id !== event.pointerId) return
    zoom.setRect(zoomRectangleWithin(drag.current.start, { x: event.clientX, y: event.clientY }, bounds))
  }
  function up(event: ReactPointerEvent<HTMLDivElement>) {
    const held = drag.current
    if (!held || held.id !== event.pointerId) return
    event.preventDefault(); event.stopPropagation(); drag.current = null
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
    zoom.select(zoomRectangleWithin(held.start, { x: event.clientX, y: event.clientY }, bounds))
  }
  return createPortal(<div className="region-zoom-layer" style={{ zoom: 1 / zoom.pageScale }}>
    {zoom.selecting && <div className="region-zoom-selection" style={{ inset: 'auto', left: bounds.x, top: bounds.y, width: bounds.width, height: bounds.height }} aria-label="확대 영역 선택" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null; zoom.setRect(null) }} onContextMenu={event => event.preventDefault()}>
      {zoom.rect && <div className="region-zoom-rectangle" style={{ left: zoom.rect.x - bounds.x, top: zoom.rect.y - bounds.y, width: zoom.rect.width, height: zoom.rect.height }} />}
    </div>}
    <div className="region-zoom-toolbar" role="toolbar" aria-label="화면 확대" onPointerDown={event => event.stopPropagation()} onMouseDown={event => event.preventDefault()}>
      {zoom.selecting ? <><span role="status">{zoom.notice || '확대할 영역 선택'}</span><Button variant="outline" size="sm" onClick={zoom.cancel}>취소</Button></> : <>
        <Button variant="ghost" size="icon-sm" aria-label="영역 다시 선택" title="영역 다시 선택 (Ctrl+Alt+Z)" onClick={zoom.start}><ScanSearch aria-hidden="true" /></Button>
        <Button variant="ghost" size="icon-sm" aria-label="화면 축소" disabled={zoom.scale <= 1} onClick={() => zoom.adjust(-.25)}><Minus aria-hidden="true" /></Button>
        <output aria-label="확대율">{Math.round(zoom.scale * 100)}%</output>
        <Button variant="ghost" size="icon-sm" aria-label="화면 확대" disabled={zoom.scale >= MAX_REGION_ZOOM} onClick={() => zoom.adjust(.25)}><Plus aria-hidden="true" /></Button>
        <Button variant="outline" size="sm" onClick={zoom.reset}>원래대로</Button>
      </>}
    </div>
  </div>, document.body)
}

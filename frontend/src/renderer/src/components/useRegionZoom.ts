import { useCallback, useEffect, useRef, useState } from 'react'
import { fitRegionZoom, MAX_REGION_ZOOM, zoomScroll, type ZoomPoint, type ZoomRect } from './regionZoomGeometry'
import { activeZoomViewport, contentZoom, restoreContentZoom, zoomViewportBounds, type LocalZoom } from './regionZoomViewport'

type Original = { zoom: string; minWidth: string; pageVariable: string; width: number; scroll: ZoomPoint }
export function useRegionZoom() {
  const [scale, setScale] = useState(1), [pageScale, setPageScale] = useState(1)
  const [selecting, setSelecting] = useState(false), [rect, setRect] = useState<ZoomRect | null>(null)
  const [bounds, setBounds] = useState<ZoomRect | null>(null), [notice, setNotice] = useState('')
  const original = useRef<Original | null>(null), local = useRef(new Map<HTMLElement, LocalZoom>())
  const scope = useRef<HTMLElement | null>(null), scaleRef = useRef(1), pageScaleRef = useRef(1)
  const focus = useRef<HTMLElement | null>(null)
  const sync = useCallback(() => {
    for (const view of local.current.keys()) if (!view.isConnected || !view.getClientRects().length) restoreContentZoom(view, local.current)
    const view = activeZoomViewport()
    if (view !== scope.current) {
      scope.current = view
      scaleRef.current = view ? local.current.get(view)?.scale || 1 : pageScaleRef.current
      setScale(scaleRef.current); setSelecting(false); setRect(null)
    }
    const next = view ? zoomViewportBounds(view) : null
    setBounds(old => old && next && old.x === next.x && old.y === next.y && old.width === next.width && old.height === next.height ? old : next)
    return view
  }, [])
  const reset = useCallback(() => {
    const view = sync()
    if (view) restoreContentZoom(view, local.current)
    else {
      const saved = original.current
      if (saved) {
        document.body.style.zoom = saved.zoom; document.body.style.minWidth = saved.minWidth
        if (saved.pageVariable) document.body.style.setProperty('--region-page-scale', saved.pageVariable)
        else document.body.style.removeProperty('--region-page-scale')
        window.scrollTo({ left: saved.scroll.x, top: saved.scroll.y, behavior: 'instant' })
        original.current = null
      }
      pageScaleRef.current = 1; setPageScale(1)
    }
    scaleRef.current = 1; setScale(1); setSelecting(false); setRect(null); setNotice(''); sync()
    if (focus.current?.isConnected) focus.current.focus({ preventScroll: true })
  }, [sync])
  const apply = useCallback((next: number, anchor: ZoomPoint, target: ZoomPoint) => {
    const view = sync(), previous = scaleRef.current
    next = Math.max(1, Math.min(MAX_REGION_ZOOM, next))
    if (next <= 1) { reset(); return }
    if (view) contentZoom(view, next, anchor, target, local.current)
    else {
      const scroll = { x: scrollX, y: scrollY }
      if (!original.current) original.current = { zoom: document.body.style.zoom, minWidth: document.body.style.minWidth, pageVariable: document.body.style.getPropertyValue('--region-page-scale'), width: document.body.getBoundingClientRect().width, scroll }
      document.body.style.minWidth = `${original.current.width}px`
      document.body.style.zoom = String(next)
      document.body.style.setProperty('--region-page-scale', String(next))
      const position = zoomScroll(anchor, scroll, previous, next, target)
      window.scrollTo({ left: position.x, top: position.y, behavior: 'instant' })
      pageScaleRef.current = next; setPageScale(next)
    }
    scaleRef.current = next; setScale(next); setSelecting(false); setRect(null); setNotice(''); sync()
  }, [reset, sync])
  const start = useCallback(() => {
    sync(); focus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setRect(null); setNotice(''); setSelecting(true)
  }, [sync])
  const cancel = useCallback(() => { setSelecting(false); setRect(null); setNotice('') }, [])
  const select = useCallback((selection: ZoomRect) => {
    const view = sync(), box = view ? zoomViewportBounds(view) : { x: 0, y: 0, width: document.documentElement.clientWidth, height: innerHeight }
    const next = fitRegionZoom(selection, scaleRef.current, box)
    if (next === null) { setRect(null); setNotice(scaleRef.current >= MAX_REGION_ZOOM ? '최대 400%입니다' : '더 작은 영역을 선택해 주세요'); return }
    apply(next, { x: selection.x + selection.width / 2, y: selection.y + selection.height / 2 }, { x: box.x + box.width / 2, y: box.y + box.height / 2 + (view ? 0 : 32) })
  }, [apply, sync])
  const adjust = (amount: number) => {
    const view = sync(), box = view ? zoomViewportBounds(view) : { x: 0, y: 0, width: document.documentElement.clientWidth, height: innerHeight }
    const center = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
    apply(Math.round((scaleRef.current + amount) * 100) / 100, center, center)
  }
  useEffect(() => {
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey || event.deltaY === 0) return
      event.preventDefault(); event.stopImmediatePropagation()
      if (selecting) return
      const view = sync(), box = view && zoomViewportBounds(view)
      if (box && (event.clientX < box.x || event.clientX > box.x + box.width || event.clientY < box.y || event.clientY > box.y + box.height)) return
      const next = Math.max(1, Math.min(MAX_REGION_ZOOM, Math.round((scaleRef.current + (event.deltaY < 0 ? .25 : -.25)) * 100) / 100))
      if (next === scaleRef.current) return
      focus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
      const cursor = { x: event.clientX, y: event.clientY }; apply(next, cursor, cursor)
    }
    window.addEventListener('wheel', wheel, { capture: true, passive: false })
    return () => window.removeEventListener('wheel', wheel, true)
  }, [apply, selecting, sync])
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.altKey && !event.shiftKey && event.code === 'KeyZ' && !event.repeat) {
        event.preventDefault(); event.stopImmediatePropagation(); selecting ? cancel() : start()
      } else if (event.key === 'Escape' && (selecting || scaleRef.current > 1)) {
        event.preventDefault(); event.stopImmediatePropagation(); selecting ? cancel() : reset()
      }
    }
    const resize = () => { setSelecting(false); setRect(null); sync() }
    window.addEventListener('keydown', key, true); window.addEventListener('resize', resize)
    return () => { window.removeEventListener('keydown', key, true); window.removeEventListener('resize', resize) }
  }, [selecting, cancel, reset, start, sync])
  useEffect(() => {
    const observer = new MutationObserver(() => sync())
    observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['hidden', 'data-state'] })
    return () => {
      observer.disconnect()
      for (const view of local.current.keys()) restoreContentZoom(view, local.current)
      const saved = original.current
      if (saved) {
        document.body.style.zoom = saved.zoom; document.body.style.minWidth = saved.minWidth
        if (saved.pageVariable) document.body.style.setProperty('--region-page-scale', saved.pageVariable)
        else document.body.style.removeProperty('--region-page-scale')
        window.scrollTo(saved.scroll.x, saved.scroll.y)
      }
    }
  }, [sync])
  return { scale, pageScale, selecting, rect, bounds, notice, start, cancel, reset, adjust, select, setRect }
}

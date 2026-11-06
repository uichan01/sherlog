import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { GripVertical, RotateCcw, X } from 'lucide-react'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../../components/ui/dialog'
import { Button } from '../../components/ui/button'
import './floating-evidence.css'

type Position = { x:number; y:number }
const margin = 12
const initialPosition = ():Position => ({ x:Math.max(margin, window.innerWidth - 760 - 24), y:Math.min(96, Math.max(margin, window.innerHeight / 5)) })

/** Non-modal: the timeline stays interactive while a single evidence window is open. */
function EvidenceWindow({ children, onClose }:{ children:ReactNode; onClose:()=>void }) {
  const [position,setPosition] = useState(initialPosition)
  const [panel,setPanel] = useState<HTMLDivElement|null>(null)
  const handle = useRef<HTMLButtonElement>(null)
  const returnFocus = useRef(document.activeElement instanceof HTMLElement ? document.activeElement : null)
  const drag = useRef<{ id:number; startX:number; startY:number; origin:Position }|null>(null)
  const fit = (value:Position):Position => {
    const bounds = panel?.getBoundingClientRect()
    return { x:Math.max(margin, Math.min(value.x, window.innerWidth - (bounds?.width ?? 760) - margin)),
      y:Math.max(margin, Math.min(value.y, window.innerHeight - (bounds?.height ?? 400) - margin)) }
  }
  useEffect(() => {
    if (!panel) return
    const keepVisible = () => setPosition(previous => {
      const next = fit(previous)
      return next.x===previous.x && next.y===previous.y ? previous : next
    })
    const observer = new ResizeObserver(keepVisible)
    observer.observe(panel); window.addEventListener('resize',keepVisible); keepVisible()
    return () => { observer.disconnect(); window.removeEventListener('resize',keepVisible) }
  },[panel])
  function start(event:PointerEvent<HTMLButtonElement>) {
    if (!event.isPrimary || event.button!==0) return
    event.preventDefault(); event.currentTarget.focus({preventScroll:true})
    drag.current={id:event.pointerId,startX:event.clientX,startY:event.clientY,origin:position}
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  function move(event:PointerEvent<HTMLButtonElement>) {
    const active=drag.current
    if (active?.id===event.pointerId) setPosition(fit({x:active.origin.x+event.clientX-active.startX,y:active.origin.y+event.clientY-active.startY}))
  }
  function stop(event:PointerEvent<HTMLButtonElement>) {
    if(drag.current?.id!==event.pointerId)return
    drag.current=null
    if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId)
  }
  function keyboard(event:KeyboardEvent<HTMLButtonElement>) {
    const steps:Record<string,Position>={ArrowLeft:{x:-1,y:0},ArrowRight:{x:1,y:0},ArrowUp:{x:0,y:-1},ArrowDown:{x:0,y:1}}
    if(event.key==='Home'){event.preventDefault();setPosition(fit(initialPosition()));return}
    const step=steps[event.key]
    if(!step)return
    event.preventDefault();event.stopPropagation()
    setPosition(previous=>fit({x:previous.x+step.x*(event.shiftKey?50:10),y:previous.y+step.y*(event.shiftKey?50:10)}))
  }
  return <Dialog open modal={false} onOpenChange={open=>{if(!open)onClose()}}>
    <DialogContent ref={setPanel} className="actual-evidence-popup" style={{left:position.x,top:position.y}} showCloseButton={false}
      onInteractOutside={event=>event.preventDefault()}
      onOpenAutoFocus={event=>{event.preventDefault();handle.current?.focus({preventScroll:true})}}
      onCloseAutoFocus={event=>{
        event.preventDefault()
        // Do not pull focus away from a background filter/navigation control.
        if(document.activeElement!==document.body && !panel?.contains(document.activeElement))return
        const selected=document.querySelector<HTMLElement>('.actual-timeline [aria-selected="true"] .actual-log-source')
        const target=selected || (returnFocus.current?.isConnected ? returnFocus.current : null)
        target?.focus({preventScroll:true})
      }}>
      <header className="actual-evidence-popup-heading">
        <button ref={handle} type="button" className="actual-evidence-move" aria-label="원문 근거 창 이동" onPointerDown={start} onPointerMove={move} onPointerUp={stop} onPointerCancel={stop} onLostPointerCapture={()=>{drag.current=null}} onKeyDown={keyboard}>
          <GripVertical aria-hidden="true"/><span><DialogTitle asChild><span>원문 근거</span></DialogTitle><DialogDescription asChild><span>드래그 또는 방향키로 창 이동</span></DialogDescription></span>
        </button>
        <Button variant="ghost" size="icon-sm" aria-label="원문 근거 위치 초기화" title="처음 위치로 이동" onClick={()=>setPosition(fit(initialPosition()))}><RotateCcw aria-hidden="true"/></Button>
        <Button variant="ghost" size="icon-sm" aria-label="원문 근거 닫기" onClick={onClose}><X aria-hidden="true"/></Button>
      </header>
      <div className="actual-evidence-popup-body">{children}</div>
    </DialogContent>
  </Dialog>
}

export function EvidencePresentation({ popup,children,onClose }:{ popup:boolean; children:ReactNode; onClose:()=>void }) {
  return popup ? <EvidenceWindow onClose={onClose}>{children}</EvidenceWindow> : <>{children}</>
}

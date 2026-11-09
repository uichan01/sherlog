import { createContext, useContext, useEffect, useRef, useState, type ComponentProps, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { XIcon } from 'lucide-react'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/dialog'
import { Tooltip, TooltipContent, TooltipTrigger } from './ui/tooltip'
import './analysis-wizard.css'

const FooterTarget = createContext<HTMLElement | null>(null)
const ActivePage = createContext(true)
export function WizardPage({ active, children, page }: { active: boolean; children: ReactNode; page: string }) {
  return <ActivePage.Provider value={active}><div data-analysis-page={page} hidden={!active}>{children}</div></ActivePage.Provider>
}
export function AnalysisFooter(props: ComponentProps<'footer'>) {
  const target = useContext(FooterTarget), active = useContext(ActivePage)
  if (!active) return null
  return target ? createPortal(<footer {...props} />, target) : <footer {...props} />
}
const baseLabels = ['로그 선택', '파싱 기준', '비교 기준']
const focusable = 'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], summary, [tabindex="0"]'
// Nested shadcn dialogs/popovers own their own focus scope and Escape handling.
function nestedLayer() {
  return [...document.querySelectorAll<HTMLElement>('[data-slot="dialog-content"], [role="listbox"], [data-radix-popper-content-wrapper]')].some(node => node.getClientRects().length > 0 && !node.matches('[data-slot="tooltip-content"]') && !node.querySelector('[data-slot="tooltip-content"]'))
}
export function AnalysisWizard({ open, current, canVisit, onVisit, onStore, onDiscard, blocked, children, closeRequest, pageKey, intent = 'new', connectionNoticeRef }: {
  open: boolean; current: number; canVisit: boolean[]; onVisit: (step: 1 | 2 | 3 | 4) => void
  onStore: () => void; onDiscard: () => void; blocked: boolean; children: ReactNode
  closeRequest: number; pageKey: string; intent?: 'new' | 'edit'
  connectionNoticeRef?: (node: HTMLDivElement | null) => void
}) {
  const panel = useRef<HTMLElement>(null), title = useRef<HTMLHeadingElement>(null)
  const closeFocus = useRef<HTMLElement | null>(null)
  const wasOpen = useRef(false)
  const [footer, setFooter] = useState<HTMLDivElement | null>(null), [closing, setClosing] = useState(false)
  const close = useRef(() => {})
  close.current = () => { if (!blocked) { closeFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null; setClosing(true) } }
  useEffect(() => { if (closeRequest > 0 && open) close.current() }, [closeRequest])
  useEffect(() => {
    if (!open) return
    const previous = document.activeElement as HTMLElement | null
    title.current?.focus()
    function key(event: KeyboardEvent) {
      if (event.defaultPrevented || nestedLayer()) return
      if (event.key === 'Escape') { event.preventDefault(); close.current(); return }
      if (event.key !== 'Tab') return
      const items = [...(panel.current?.querySelectorAll<HTMLElement>(focusable) || [])].filter(node => node.tabIndex >= 0 && node.getClientRects().length > 0)
      const first = items[0], last = items.at(-1)
      if (!items.includes(document.activeElement as HTMLElement) || (event.shiftKey && document.activeElement === first)) { event.preventDefault(); (event.shiftKey ? last : first)?.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }
    document.addEventListener('keydown', key)
    return () => { document.removeEventListener('keydown', key); if (previous?.isConnected && !previous.closest('[inert]')) previous.focus() }
  }, [open])
  useEffect(() => {
    if (open) {
      panel.current?.querySelector('.wizard-body')?.scrollTo(0, 0)
      const focusTarget = wasOpen.current
        ? panel.current?.querySelector<HTMLElement>('.wizard-steps [aria-current="step"]')
        : title.current
      focusTarget?.focus()
    }
    wasOpen.current = open
  }, [open, pageKey])
  const editing = intent === 'edit'
  const labels = [...baseLabels, editing ? '확인 · 다시 분석' : '확인 · 분석 시작']
  return <FooterTarget.Provider value={footer}>
    <div className="wizard-scrim" hidden={!open} onClick={event => { if (event.target === event.currentTarget) close.current() }}>
      <section className={`analysis-wizard${current === 4 ? ' is-confirmation' : ''}`} ref={panel} role="dialog" aria-modal="true" aria-labelledby="wizard-title" aria-describedby="wizard-description">
        <header className="wizard-header">
          <div><h2 id="wizard-title" ref={title} tabIndex={-1}>{editing ? '분석 설정 변경' : '새 분석'}</h2><p id="wizard-description" className="caption">{editing ? '현재 결과의 선택을 유지함 · 필요한 설정만 바꾼 뒤 다시 분석 가능' : '선택을 유지하며 단계를 오갈 수 있음 · 닫아도 앱을 종료하기 전까지 이어서 작성 가능'}</p></div>
          <Tooltip><TooltipTrigger asChild><Button variant="outline" size="icon" className="wizard-close" disabled={blocked} aria-label="분석 창 닫기" onClick={() => close.current()}><XIcon aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>분석 창 닫기</TooltipContent></Tooltip>
        </header>
        <nav className="wizard-steps" aria-label={editing ? '분석 설정 변경 단계' : '새 분석 진행 단계'}>{labels.map((label, index) => <Button key={label} variant={current === index + 1 ? 'secondary' : 'ghost'} aria-current={current === index + 1 ? 'step' : undefined} disabled={blocked || !canVisit[index]} onClick={() => onVisit(index + 1 as 1 | 2 | 3 | 4)}><span>{index + 1}</span>{label}</Button>)}</nav>
        <div className="wizard-connection-slot" ref={connectionNoticeRef} />
        {blocked && <p className="wizard-busy caption" role="status">요청 결과를 확인하는 동안 선택 변경과 닫기를 막음 · 응답을 확인하지 못했다면 반환된 작업 ID로 상태 확인 필요</p>}
        <div className="wizard-body">{children}</div><div className="wizard-actions" ref={setFooter} />
      </section>
    </div>
    <Dialog open={open && closing} onOpenChange={setClosing}><DialogContent className="wizard-close-confirmation" onCloseAutoFocus={event => {
      event.preventDefault()
      if (panel.current?.getClientRects().length) {
        const previous = closeFocus.current
        if (previous?.isConnected && panel.current.contains(previous) && !previous.matches(':disabled')) previous.focus()
        else (panel.current.querySelector<HTMLElement>('.wizard-steps [aria-current="step"]') || title.current)?.focus()
      }
      closeFocus.current = null
    }}><DialogHeader><DialogTitle>분석 작성 닫기</DialogTitle><DialogDescription>임시 저장은 앱 종료 전까지만 유지됨 · 저장하지 않으면 작성 내용만 삭제되며, 서버의 프로파일·설정은 유지됨</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={() => { setClosing(false); onDiscard() }}>저장 안 함</Button><Button onClick={() => { setClosing(false); onStore() }}>임시 저장</Button></DialogFooter></DialogContent></Dialog>
  </FooterTarget.Provider>
}

import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type FocusEvent, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { Menu } from 'lucide-react'
import { Button } from './ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from './ui/tooltip'

const PIN_KEY = 'sherlog.navPinned'
const insideMenu = (target: EventTarget | null) => target instanceof Element && Boolean(target.closest('[data-navigation-surface]'))
type MenuState = {
  open: boolean
  pinned: boolean
  toggle: () => void
  enter: (event: PointerEvent<HTMLElement>) => void
  leave: (event: PointerEvent<HTMLElement>) => void
  focus: () => void
  blur: (event: FocusEvent<HTMLElement>) => void
  keyDown: (event: KeyboardEvent<HTMLElement>) => void
  navigate: () => void
}
const MenuContext = createContext<MenuState | null>(null)
export const useNavigationMenu = () => useContext(MenuContext)

export function NavigationMenuProvider({ children }: { children: ReactNode }) {
  const [pinned, setPinned] = useState(() => { try { return localStorage.getItem(PIN_KEY) === '1' } catch { return false } })
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  const suppressHover = useRef(false)
  const closeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const open = pinned || hovered || focused
  const clearClose = () => { clearTimeout(closeTimer.current); closeTimer.current = undefined }
  useEffect(() => () => clearClose(), [])
  useEffect(() => { try { localStorage.setItem(PIN_KEY, pinned ? '1' : '0') } catch { /* keep the choice for this run */ } }, [pinned])
  useLayoutEffect(() => {
    const root = document.documentElement
    root.toggleAttribute('data-nav-collapsed', !open)
    root.toggleAttribute('data-nav-preview', open && !pinned)
    root.toggleAttribute('data-nav-pinned', pinned)
    return () => { for (const name of ['data-nav-collapsed', 'data-nav-preview', 'data-nav-pinned']) root.removeAttribute(name) }
  }, [open, pinned])
  const value: MenuState = {
    open, pinned,
    toggle() {
      clearClose()
      suppressHover.current = pinned
      setHovered(false); setFocused(false); setPinned(!pinned)
    },
    enter(event) {
      if (event.pointerType === 'touch') return
      clearClose()
      if (!suppressHover.current) setHovered(true)
    },
    leave(event) {
      if (event.pointerType === 'touch' || insideMenu(event.relatedTarget)) return
      suppressHover.current = false
      clearClose()
      // Bridge the app-bar border while moving from the trigger to the menu.
      closeTimer.current = setTimeout(() => setHovered(false), 100)
    },
    focus() { setFocused(true) },
    blur(event) { if (!insideMenu(event.relatedTarget)) setFocused(false) },
    keyDown(event) {
      if (event.key !== 'Escape' || pinned) return
      const toggle = document.querySelector<HTMLButtonElement>('.app-navigation-toggle')
      event.preventDefault(); clearClose()
      suppressHover.current = Boolean(toggle?.closest('[data-navigation-surface]')?.matches(':hover'))
      setHovered(false); setFocused(false)
      toggle?.focus()
    },
    navigate() { if (!pinned) { clearClose(); setHovered(false); setFocused(false) } },
  }
  return <MenuContext.Provider value={value}>{children}</MenuContext.Provider>
}

export function NavigationMenuToggle() {
  const menu = useNavigationMenu()
  if (!menu) return null
  const label = menu.pinned ? '메뉴 접기' : menu.open ? '메뉴 고정' : '메뉴 펼치기'
  return <span className="app-navigation-menu-trigger" data-navigation-surface onPointerEnter={menu.enter} onPointerLeave={menu.leave} onBlurCapture={menu.blur} onKeyDown={menu.keyDown}>
    <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" className="app-navigation-toggle" aria-label={label} aria-expanded={menu.open} aria-pressed={menu.pinned} onClick={menu.toggle}><Menu aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>{label}</TooltipContent></Tooltip>
  </span>
}

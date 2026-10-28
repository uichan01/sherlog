import type { Ref } from 'react'
import { HomeIcon, CircleIcon, TriangleAlertIcon, PanelsTopLeftIcon, ArrowDownUpIcon, ActivityIcon, SettingsIcon } from 'lucide-react'
import './side-navigation.css'

const items = [
  { label:'홈', Icon:HomeIcon, page:'home' },
  { label:'웨이퍼', Icon:CircleIcon, page:'results' },
  { label:'이상 분석', Icon:TriangleAlertIcon, page:'anomaly' },
  { label:'모듈 비교', Icon:PanelsTopLeftIcon, page:'comparison' },
  { label:'패치 비교', Icon:ArrowDownUpIcon },
  { label:'정상 기준', Icon:ActivityIcon, page:'heatmap' },
  { label:'분석 설정', Icon:SettingsIcon, page:'settings' },
] as const

export function SideNavigation({ current, onHome, onSettings, onResults, onAnomaly, onComparison, onHeatmap, busy = false, homeRef }: {
  current:'home'|'settings'|'results'|'anomaly'|'comparison'|'heatmap'; onHome?:()=>void; onSettings?:()=>void; onResults?:()=>void; onAnomaly?:()=>void; onComparison?:()=>void; onHeatmap?:()=>void; busy?:boolean; homeRef?:Ref<HTMLButtonElement>
}) {
  return <nav className="app-side-navigation" aria-label="분석 메뉴">{items.map(item => {
    const page = 'page' in item ? item.page : undefined
    const action = page === 'home' ? onHome : page === 'settings' ? onSettings : page === 'results' ? onResults : page === 'anomaly' ? onAnomaly : page === 'comparison' ? onComparison : page === 'heatmap' ? onHeatmap : undefined
    const active = page === current
    return <button key={item.label} type="button" ref={page==='home'?homeRef:undefined} aria-current={active?'page':undefined} disabled={busy||(!active&&!action)} title={!page?'준비 중':undefined} onClick={action}>
      <item.Icon aria-hidden="true" /><span>{item.label}</span>{!page&&<span className="app-side-navigation-soon">준비 중</span>}
    </button>
  })}</nav>
}

import type { Ref } from 'react'
import { HomeIcon, CircleIcon, TriangleAlertIcon, PanelsTopLeftIcon, ArrowDownUpIcon, ActivityIcon, SettingsIcon } from 'lucide-react'
import './side-navigation.css'
import type { ResultLinks } from './navigation'

const items = [
  { label:'홈', Icon:HomeIcon, page:'home' },
  { label:'웨이퍼', Icon:CircleIcon, page:'results' },
  { label:'이상 분석', Icon:TriangleAlertIcon, page:'anomaly' },
  { label:'모듈 비교', Icon:PanelsTopLeftIcon, page:'comparison' },
  { label:'패치 비교', Icon:ArrowDownUpIcon },
  { label:'정상 기준', Icon:ActivityIcon, page:'heatmap' },
  { label:'분석 설정', Icon:SettingsIcon, page:'settings' },
] as const

export function SideNavigation({ current, onHome, onSettings, onResults, onAnomaly, onComparison, onHeatmap, actual = false, busy = false, homeRef }: ResultLinks & {
  current:'home'|'settings'|'results'|'anomaly'|'comparison'|'heatmap'; onHome?:()=>void; onSettings?:()=>void; onResults?:()=>void; onAnomaly?:()=>void; onComparison?:()=>void; onHeatmap?:()=>void; busy?:boolean; homeRef?:Ref<HTMLButtonElement>
}) {
  return <nav className="app-side-navigation" aria-label="분석 메뉴">{items.map(item => {
    const page = 'page' in item ? item.page : undefined
    const action = page === 'home' ? onHome : page === 'settings' ? onSettings : page === 'results' ? onResults : page === 'anomaly' ? onAnomaly : page === 'comparison' ? onComparison : page === 'heatmap' ? onHeatmap : undefined
    const active = page === current
    const unavailable = !active && !action
    const reason = !page ? '패치 비교는 준비 중이에요.' : unavailable ? actual && (page==='comparison'||page==='heatmap') ? '실제 결과의 비교·정상 기준 화면은 아직 연결되지 않았어요.' : '분석 작업의 결과를 먼저 열어 주세요.' : ''
    return <button key={item.label} type="button" ref={page==='home'?homeRef:undefined} aria-label={item.label} aria-current={active?'page':undefined} disabled={busy||unavailable} title={busy?'설정 처리 중에는 이동할 수 없어요.':reason||undefined} onClick={action}>
      <item.Icon aria-hidden="true" /><span>{item.label}</span>{unavailable&&<span className="app-side-navigation-soon" aria-hidden="true">{!page?'준비 중':actual&&(page==='comparison'||page==='heatmap')?'미연결':'결과 필요'}</span>}
    </button>
  })}</nav>
}

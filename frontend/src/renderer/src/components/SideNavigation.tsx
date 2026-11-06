import type { Ref } from 'react'
import { HouseIcon, CircleDashedIcon, TriangleAlertIcon, Columns3Icon, GitCompareArrowsIcon, ChartNoAxesCombinedIcon, SettingsIcon } from 'lucide-react'
import './side-navigation.css'
import type { ResultLinks } from './navigation'

const groups = [
  { label:'', items:[{ label:'홈', Icon:HouseIcon, page:'home' }] },
  { label:'결과', items:[
    { label:'공정 분석', Icon:CircleDashedIcon, page:'results' },
    { label:'이상 분석', Icon:TriangleAlertIcon, page:'anomaly' },
  ] },
  { label:'비교', items:[
    { label:'모듈 비교', Icon:Columns3Icon, page:'comparison' },
    { label:'패치 비교', Icon:GitCompareArrowsIcon, page:'patch' },
  ] },
  { label:'관리', items:[
    { label:'정상 기준', Icon:ChartNoAxesCombinedIcon, page:'heatmap' },
    { label:'분석 설정', Icon:SettingsIcon, page:'settings' },
  ] },
] as const

export function SideNavigation({ current, onHome, onSettings, onResults, onAnomaly, onComparison, onPatch, onHeatmap, actual = false, busy = false, homeRef, anomalyScope }: ResultLinks & {
  current:'home'|'settings'|'results'|'anomaly'|'comparison'|'patch'|'heatmap'; onHome?:()=>void; onSettings?:()=>void; onResults?:()=>void; onAnomaly?:()=>void; onComparison?:()=>void; onPatch?:()=>void; onHeatmap?:()=>void; busy?:boolean; homeRef?:Ref<HTMLButtonElement>; anomalyScope?:'전체'|'특정 공정'
}) {
  return <nav className="app-side-navigation" aria-label="분석 메뉴">{groups.map(group => <section key={group.label || 'home'} className="app-side-navigation-group" aria-label={group.label || undefined}>
    {group.label && <h2>{group.label}</h2>}
    {group.items.map(item => {
      const page = 'page' in item ? item.page : undefined
      const action = page === 'home' ? onHome : page === 'settings' ? onSettings : page === 'results' ? onResults : page === 'anomaly' ? onAnomaly : page === 'comparison' ? onComparison : page === 'patch' ? onPatch : page === 'heatmap' ? onHeatmap : undefined
      const active = page === current
      const unavailable = !active && !action
      const reason = unavailable ? actual && (page==='comparison'||page==='patch'||page==='heatmap') ? '실제 결과의 비교 화면은 아직 연결되지 않음' : '분석 작업의 결과를 먼저 열기' : ''
      return <button key={item.label} type="button" ref={page==='home'?homeRef:undefined} aria-label={item.label} aria-current={active?'page':undefined} className={active&&page==='anomaly'?'has-anomaly-scope':undefined} disabled={busy||unavailable} title={busy?'설정 처리 중에는 이동 불가':reason||undefined} onClick={action}>
        <item.Icon aria-hidden="true" /><span>{item.label}</span>{active&&page==='anomaly'&&<small className="app-anomaly-scope">{anomalyScope??'전체'}</small>}
      </button>
    })}
  </section>)}</nav>
}

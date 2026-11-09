import type { ResultSection, SettingsDestination } from './navigation'
import type { SettingsModule } from '../analysis-settings/types'

export type GlobalSearchDestination = SettingsDestination | 'settings'
export interface GlobalSearchItem {
  id: string
  label: string
  description: string
  destination: GlobalSearchDestination
  keywords: string[]
  unavailable?: boolean
}

const pages: Array<Omit<GlobalSearchItem, 'unavailable'>> = [
  { id:'home', label:'홈', description:'분석 현황과 최근 작업', destination:'home', keywords:['메인','시작'] },
  { id:'analysis', label:'새 분석', description:'로그 날짜와 모듈 선택', destination:'analysis', keywords:['로그','실행','분석 시작'] },
  { id:'results', label:'공정 분석', description:'모듈·날짜별 공정 분석 결과', destination:'results', keywords:['결과','실행','웨이퍼','공정'] },
  { id:'anomaly', label:'이상 분석', description:'핵심 오류와 특이사항', destination:'anomaly', keywords:['오류','알람','이상'] },
  { id:'comparison', label:'모듈 비교', description:'고른 공정별 수행 시간 비교', destination:'comparison', keywords:['비교','모듈'] },
  { id:'patch', label:'패치 비교', description:'두 패치 버전의 로그와 수행 변화 비교', destination:'patch', keywords:['비교','패치','버전','업데이트'] },
  { id:'heatmap', label:'기준 비교', description:'정상 기준 대비 실행별 편차 히트맵', destination:'heatmap', keywords:['비교','기준','히트맵','정상'] },
  { id:'settings', label:'분석 설정', description:'모듈 경로와 분석 기본값 관리', destination:'settings', keywords:['관리','환경','설정'] },
]

function normalize(value: string) { return value.normalize('NFKC').toLocaleLowerCase('ko-KR').replace(/\s+/g,' ').trim() }

export function globalSearchItems(modules: SettingsModule[], availableResults: ReadonlySet<ResultSection>): GlobalSearchItem[] {
  const pageItems = pages.map(item => ({ ...item, unavailable:['results','anomaly','comparison','patch','heatmap'].includes(item.destination) && !availableResults.has(item.destination as ResultSection) }))
  const moduleItems = modules.map(module => ({
    id:`module:${module.id}`, label:module.name, description:module.equipmentId ? `설비: ${module.equipmentId}` : '등록 모듈 경로 설정', destination:'settings' as const,
    keywords:['모듈',module.id,module.pathTemplate,module.equipmentId || '',...(module.aliases || [])],
  }))
  return [...pageItems, ...moduleItems]
}

export function filterGlobalSearch(items: GlobalSearchItem[], query: string, limit = 8): GlobalSearchItem[] {
  const needle=normalize(query)
  if(!needle)return []
  return items.map(item => {
    const label=normalize(item.label), text=normalize([item.label,item.description,...item.keywords].join(' '))
    const score=label===needle?0:label.startsWith(needle)?1:text.includes(needle)?2:3
    return {item,score}
  }).filter(row=>row.score<3).sort((a,b)=>a.score-b.score||a.item.label.localeCompare(b.item.label,'ko')).slice(0,limit).map(row=>row.item)
}

import { CircleDashedIcon, TriangleAlertIcon, Columns3Icon, GitCompareArrowsIcon, ChartNoAxesCombinedIcon } from 'lucide-react'
import { SideNavigation } from '../components/SideNavigation'
import type { ResultLinks, ResultSection } from '../components/navigation'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import type { ReactNode } from 'react'

const copy = {
  results:{title:'공정 분석',description:'확인할 분석 결과 없음',Icon:CircleDashedIcon},
  anomaly:{title:'이상 분석',description:'확인할 핵심 오류나 특이사항 없음',Icon:TriangleAlertIcon},
  comparison:{title:'모듈 비교',description:'모듈 비교 전에 분석 결과 필요',Icon:Columns3Icon},
  patch:{title:'패치 비교',description:'패치 전후 비교 전에 분석 결과 필요',Icon:GitCompareArrowsIcon},
  heatmap:{title:'기준 비교',description:'확인할 정상 기준 분석 결과 없음',Icon:ChartNoAxesCombinedIcon},
} as const

export function ResultEmptyScreen({ section, links, onHome, onSettings, onNew, resultPicker }: { section:ResultSection; links:ResultLinks; onHome:()=>void; onSettings:()=>void; onNew:()=>void; resultPicker?:ReactNode }) {
  const item=copy[section]
  return <div className="app-with-navigation result-empty-shell">
    <SideNavigation current={section} onHome={onHome} onSettings={onSettings} {...links} />
    <main className="selection-main result-empty-main">
      <h1 className="title-1" tabIndex={-1}>{item.title}</h1>
      <Card className="result-empty-card">
        <item.Icon aria-hidden="true" />
        <h2>{resultPicker ? '확인할 분석 선택' : item.description}</h2>
        <p>{resultPicker ? '저장된 분석 결과를 고르면 이 메뉴에서 바로 표시' : '새 분석을 완료하면 이 메뉴에서 결과 표시'}</p>
        <div className="result-empty-actions">
          {resultPicker}
          <Button variant={resultPicker ? 'outline' : 'default'} onClick={onNew}>새 분석 시작</Button>
        </div>
      </Card>
    </main>
  </div>
}

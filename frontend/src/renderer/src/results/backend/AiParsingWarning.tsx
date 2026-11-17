import {Button} from '../../components/ui/button'
import type {ParsingWarning} from './parsingWarnings'

export function AiParsingWarning({warnings,onDetails}:{warnings:ParsingWarning[];onDetails?:()=>void}) {
  if(!warnings.length)return null
  return <section className="actual-ai-log-warnings" aria-label="분석 로그 경고" role="status">
    <h4>분석에 사용한 로그 경고</h4>
    <ul>{warnings.map(warning=><li key={warning.kind}>
      <strong>{warning.title}</strong><p>{warning.description}</p>
      {warning.sources.length>0&&<p className="caption">출처: {warning.sources.join(' · ')}</p>}
      <p className="caption">{warning.action}</p>
    </li>)}</ul>
    {onDetails&&<Button variant="outline" size="sm" onClick={onDetails}>파일 처리 내역 보기</Button>}
  </section>
}

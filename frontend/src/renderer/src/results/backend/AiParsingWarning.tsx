export function AiParsingWarning({incomplete}:{incomplete:boolean}) {
  return incomplete?<p className="actual-ai-baseline-warning" role="status">일부 로그를 읽지 못해 AI 분석 범위가 제한될 수 있습니다.</p>:null
}

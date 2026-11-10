export function AiParsingWarning({incomplete}:{incomplete:boolean}) {
  return incomplete?<p className="actual-ai-baseline-warning" role="status">일부 로그 읽기 실패</p>:null
}

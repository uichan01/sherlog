// -570: a warning, not a failure. The mentor PC showed it in red next to working results (blank lines and driver raw data).
export function AiParsingWarning({incomplete}:{incomplete:boolean}) {
  return incomplete?<details className="actual-ai-baseline-warning" role="status"><summary>규칙으로 읽지 못한 줄 있음</summary>
    <p>이 분석에서 일부 줄을 파싱 규칙으로 읽지 못했습니다. 장치 원시 데이터처럼 분석과 관계없는 줄일 수 있습니다. AI 해석은 읽은 줄만 근거로 쓰므로, 중요한 줄이 빠지지 않았는지 원문에서 확인하세요.</p>
  </details>:null
}

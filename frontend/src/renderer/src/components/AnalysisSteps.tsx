const steps = [['로그 선택', '날짜 · 모듈'], ['파싱 기준', '파싱 프로파일'], ['비교 기준', ''], ['확인 · 분석 시작', '설정 요약']]
export function AnalysisSteps({ current, logLabel, profileLabel, comparisonLabel, onLogs, onProfile, onComparison }: { current: 1 | 2 | 3 | 4 | 'complete'; logLabel?: string; profileLabel?: string; comparisonLabel?: string; onLogs?: () => void; onProfile?: () => void; onComparison?: () => void }) {
  return <ol className="selection-steps" aria-label="새 분석 진행 단계">
    {steps.map(([title, description], index) => {
      const caption = (index === 0 ? logLabel : index === 1 ? profileLabel : index === 2 ? comparisonLabel : undefined) || description
      return <li key={title} aria-current={index + 1 === current ? 'step' : undefined} className={current === 'complete' || index + 1 < current ? 'is-complete' : undefined}>
      <span className="design-step" aria-hidden="true">{current === 'complete' || index + 1 < current ? '✓' : index + 1}</span>
      <span>{index === 0 && onLogs ? <button className="analysis-step-link label-2" onClick={onLogs}>로그 선택으로 돌아가기</button> : index === 1 && onProfile ? <button className="analysis-step-link label-2" onClick={onProfile}>파싱 기준으로 돌아가기</button> : index === 2 && onComparison ? <button className="analysis-step-link label-2" onClick={onComparison}>비교 기준으로 돌아가기</button> : <strong className="label-2">{title}</strong>}
        {caption && <span className="caption">{caption}</span>}
      </span>
    </li>})}
  </ol>
}

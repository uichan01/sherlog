import { ParsingProfileScreen } from './parsing-profile/ParsingProfileScreen'
import { BaselineSelectionScreen } from './baseline-selection/BaselineSelectionScreen'
import { createMockBaselineAdapter } from './baseline-selection/mockAdapter.ts'
import { readingKey, type BaselineAdapter } from './baseline-selection/types.ts'
import type { ReadingSelection } from './parsing-profile/types.ts'
import { ProfileReviewScreen } from './profile-review/ProfileReviewScreen'
import { createMockReviewAdapter } from './profile-review/mockAdapter.ts'
import { createSessionProfileStore } from './profile-review/sessionProfiles.ts'
import type { ReviewAdapter, ReviewApproval, ReviewLaunch, SampleSetup } from './profile-review/types.ts'
import { launchKey } from './profile-review/types.ts'
import { createMockProfileAdapter } from './parsing-profile/mockAdapter.ts'
import { logKey, type ProfileAdapter, type ProfileOption } from './parsing-profile/types.ts'
import { Button } from './components/ui/button'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from './components/ui/tooltip'
import { useEffect, useState } from 'react'
import { LogSelectionScreen } from './log-selection/LogSelectionScreen'
import { createMockAdapter } from './log-selection/mockAdapter.ts'
import type { LogSelection, LogSelectionAdapter } from './log-selection/types.ts'
function initialTheme(): 'light' | 'dark' {
  try { const saved = localStorage.getItem('sherlog.theme'); if (saved === 'light' || saved === 'dark') return saved } catch { /* 시스템 테마로 대체 */ }
  return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}
export default function App({ adapter, profileAdapter, baselineAdapter, reviewAdapter }: { adapter?: LogSelectionAdapter; profileAdapter?: ProfileAdapter; baselineAdapter?: BaselineAdapter; reviewAdapter?: ReviewAdapter }) {
  const [source] = useState(() => adapter || createMockAdapter())
  const [profileStore] = useState(() => createSessionProfileStore(profileAdapter || createMockProfileAdapter()))
  const profileSource = profileStore.adapter
  const [reviewSource] = useState(() => reviewAdapter || createMockReviewAdapter())
  const [review, setReview] = useState<ReviewLaunch | null>(null)
  const [completedReview, setCompletedReview] = useState('')
  const [reviewed, setReviewed] = useState<{ logsKey: string; profile: ProfileOption } | null>(null)
  const [baselineSource] = useState(() => baselineAdapter || createMockBaselineAdapter())
  const [step, setStep] = useState<1 | 2 | 3 | 'review'>(1)
  const [reading, setReading] = useState<ReadingSelection | null>(null)
  const [logs, setLogs] = useState<LogSelection | null>(null)
  const [theme, setTheme] = useState(initialTheme)
  function startReview(setup: SampleSetup) {
    if (!logs) return
    setReview({ ...structuredClone(setup), id: crypto.randomUUID(), logs: structuredClone(logs) }); setStep('review')
  }
  function approveReview(approval: ReviewApproval) {
    if (!logs || !review || logKey(logs) !== logKey(review.logs) || approval.launchKey !== launchKey(review)) return
    profileStore.add(approval.profile); setReviewed({ logsKey: logKey(logs), profile: approval.profile }); setCompletedReview(review.id); setStep(2)
  }
  useEffect(() => { document.querySelector<HTMLElement>(`[data-analysis-page="${step}"] h1`)?.focus() }, [step])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.documentElement.style.colorScheme = theme
    try { localStorage.setItem('sherlog.theme', theme) } catch { /* 화면 전환은 유지 */ }
  }, [theme])
  return <TooltipProvider delayDuration={300}>
    <header className={`selection-appbar${step !== 1 ? ' is-profile' : ''}${step === 3 ? ' is-baseline' : ''}${step === 'review' ? ' is-review' : ''}`}>
      <span className="sl-logo">SHERLOG</span><span className="selection-breadcrumb">홈 › 새 분석{step === 2 ? ' › 읽는 방법' : step === 3 ? ' › 비교 기준' : step === 'review' ? ' › 읽는 방법 › 프로파일 검토' : ''}</span>
      <span className="selection-search caption" aria-disabled="true">전체 검색 · 준비 중</span>
      <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon" className="selection-theme" aria-label={theme === 'light' ? '다크 테마로 전환' : '라이트 테마로 전환'} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>
        <span className="design-theme" aria-hidden="true" /><span className="selection-sun" aria-hidden="true">☼</span>
      </Button></TooltipTrigger><TooltipContent>{theme === 'light' ? '다크 테마로 전환' : '라이트 테마로 전환'}</TooltipContent></Tooltip><span className="design-header-line" aria-hidden="true" />
    </header>
    <div data-analysis-page="1" hidden={step !== 1}><LogSelectionScreen adapter={source} onNext={value => { setLogs(value); setStep(2) }} /></div>
    {logs && <div data-analysis-page="2" hidden={step !== 2}><ParsingProfileScreen key={logKey(logs)} logs={logs} adapter={profileSource} onBack={() => setStep(1)} onNext={value => { setReading(value); setStep(3) }} onReview={startReview} onResumeReview={review && completedReview !== review.id && logKey(review.logs) === logKey(logs) ? () => setStep('review') : undefined} reviewedProfile={reviewed?.logsKey === logKey(logs) ? reviewed.profile : undefined} /></div>}
    {reading && <div data-analysis-page="3" hidden={step !== 3}><BaselineSelectionScreen key={readingKey(reading)} reading={reading} adapter={baselineSource} onBack={() => setStep(2)} onLogs={() => setStep(1)} /></div>}
    {review && <div data-analysis-page="review" hidden={step !== 'review'}><ProfileReviewScreen key={review.id} launch={review} adapter={reviewSource} onBack={() => setStep(2)} onApproved={approveReview} /></div>}
  </TooltipProvider>
}

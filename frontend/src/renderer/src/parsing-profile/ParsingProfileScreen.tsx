import { AnalysisFooter } from '../components/AnalysisWizard'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { InfoIcon } from 'lucide-react'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { formatDate } from '../log-selection/calendar.ts'
import type { LogSelection } from '../log-selection/types.ts'
import { isDesktop, selectFolder } from '../platform'
import { ProfilePicker } from './ProfilePicker'
import { ProfileModel } from './model.ts'
import type { ProfileAdapter, PreviewRow, ReadingSelection } from './types.ts'
import type { SampleSetup } from '../profile-review/types.ts'
import type { ProfileOption } from './types.ts'
import './style.css'
import './layout.css'

function resultLabel(row: PreviewRow): string {
  if (!row.sampledLines || !row.readLines) return '맞지 않음 · 0%'
  const rate = (row.readLines / row.sampledLines * 100).toFixed(1).replace(/\.0$/, '')
  return row.failedLines ? `일부 읽음 · ${rate}%` : '모두 읽음 · 100%'
}
export function ParsingProfileScreen({ logs, adapter, onBack, onNext, onReview, onResumeReview, reviewedProfile }: { logs: LogSelection; adapter: ProfileAdapter; onBack: () => void; onNext?: (value: ReadingSelection) => void; onReview?: (setup: SampleSetup) => void; onResumeReview?: () => void; reviewedProfile?: ProfileOption }) {
  const [model] = useState(() => new ProfileModel(adapter, logs))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const [picking, setPicking] = useState(false)
  const [notice, setNotice] = useState('')
  const [pickerError, setPickerError] = useState('')
  const [handoff, setHandoff] = useState<ReadingSelection | null>(null)
  useEffect(() => { void model.load(); return model.dispose }, [model])
  useEffect(() => { setHandoff(null) }, [state.preview, state.skipAlarmConfirmed])
  useEffect(() => { if (reviewedProfile) { void model.useReviewedProfile(reviewedProfile); setNotice('검토한 목업 프로파일을 선택했어요. 앱 세션만 보관하며 실제 DB에는 저장하지 않았어요.') } }, [model, reviewedProfile])
  const profile = state.profiles.find(item => item.id === state.profileId)
  const moduleName = logs.moduleId.replace(/^module/, 'Module')
  const blocked = picking ? '폴더 선택이 끝날 때까지 기다려 주세요.' : model.blockedReason()
  const summary = state.preview ? (state.preview.rows.every(row => row.readLines > 0) ? '세 종류 읽기 확인 · 목업' : '읽지 못한 종류 있음 · 목업') : '검사 전'
  async function browseAlarm() {
    if (picking) return
    setPicking(true); setPickerError(''); setNotice('')
    try {
      const result = await selectFolder()
      if (result.status === 'selected') {
        await model.setAlarmFolder(result.path, isDesktop ? 'electron' : 'browser-mock')
        setNotice('알람 폴더 선택을 반영했어요. 접근 권한과 파일 존재는 확인하지 않았어요.')
      } else if (result.status === 'cancelled') setNotice('선택을 취소했어요. 기존 알람 폴더를 유지해요.')
      else setPickerError(result.message)
    } catch { setPickerError('알람 폴더를 선택하지 못했어요. 다시 선택해 주세요.') }
    finally { setPicking(false) }
  }
  function next() { if (blocked) return; const selection = model.selection(); if (selection) { setHandoff(selection); onNext?.(selection) } }
  return <main className="selection-main profile-main reading-main">
    <h1 className="title-1" tabIndex={-1}>새 분석 · 읽는 방법</h1>
    <AnalysisSteps current={2} logLabel={`${formatDate(logs.date)} · ${moduleName}`} profileLabel={profile ? `${profile.name} v${profile.version}` : undefined} onLogs={onBack} />
    <Alert role="note" className="selection-preview"><InfoIcon aria-hidden="true" /><AlertTitle>읽기 결과는 목업이에요</AlertTitle><AlertDescription>프로파일·줄 수·성공률·모듈 대응표는 예시예요. 실제 파일을 읽거나 파싱·권한 확인·AI 호출을 하지 않아요.</AlertDescription></Alert>
    {onResumeReview && <Button variant="secondary" className="profile-resume" onClick={onResumeReview}>검토 중 후보 계속 보기</Button>}
    <Card role="region" className="selection-panel profile-panel" aria-labelledby="profile-title">
      <div className="reading-panel-heading"><h2 className="title-3" id="profile-title">파싱 프로파일</h2><p className="mono-2 profile-path">{logs.resolvedPath} · 로그 파일 {logs.summary.file_count}개 · 목업</p></div>
      <div className="reading-panel-body">
      <p className="caption">로그 줄을 시간·출처·함수·값으로 나누는 규칙이에요. 종류별 앞 200줄의 예시 결과를 확인해요.</p>
      <div className="profile-selection-row"><span className="caption">파싱 프로파일</span><strong>{profile ? `${profile.name} v${profile.version}` : '선택 전'}</strong><span className="caption">Sequence · Submodule · Alarm 한 세트</span><Badge variant="outline">{summary}</Badge><ProfilePicker profiles={state.profiles} selectedId={state.profileId} disabled={state.listing || Boolean(state.listError) || picking} onApply={id => void model.chooseProfile(id)} onReview={onReview} /></div>
      {state.listing && <p role="status">프로파일 목록을 불러오고 있어요…</p>}
      {state.listError && <Alert variant="destructive"><AlertTitle>목록 조회 실패</AlertTitle><AlertDescription>{state.listError}<Button variant="secondary" onClick={() => void model.load()}>프로파일 다시 조회</Button></AlertDescription></Alert>}
      {!state.listing && !state.listError && !state.profiles.some(item => item.status === 'approved') && <p role="status">선택할 수 있는 승인된 프로파일이 없어요.</p>}
      <div className="profile-table-scroll"><table className="sl-table profile-results" aria-label="종류별 목업 읽기 결과" aria-busy={state.checking}><thead><tr><th scope="col">종류</th><th scope="col">파일</th><th scope="col">전체 줄 수 · 예시</th><th scope="col">프로파일로 읽은 결과</th></tr></thead><tbody>
        {state.preview?.rows.map(row => <tr key={row.kind}><th scope="row">{row.kind}</th><td className="is-mono">{row.fileName}</td><td className="is-mono">{row.totalLines.toLocaleString('ko-KR')}</td><td><Badge variant="outline" className={row.readLines === 0 ? 'selection-denied' : 'selection-available'}>{resultLabel(row)}</Badge><span className="reading-sample-result caption">앞 200줄 검사 · {row.readLines}/{row.sampledLines}줄 · 실패 {row.failedLines}줄</span></td></tr>)}
        {!state.preview && <tr><td colSpan={4}>{state.checking ? '앞 200줄의 목업 읽기 결과를 확인하고 있어요…' : '확인된 읽기 결과가 없어요.'}</td></tr>}
      </tbody></table></div>
      {state.previewError && <Alert variant="destructive"><AlertTitle>읽기 검사 실패</AlertTitle><AlertDescription>{state.previewError}<Button variant="secondary" onClick={() => void model.check()}>읽기 다시 검사</Button></AlertDescription></Alert>}
      {state.preview && state.preview.rows.some(row => row.kind !== 'Alarm' && row.readLines === 0) && <Alert variant="destructive"><AlertTitle>필수 로그를 읽지 못해요</AlertTitle><AlertDescription>Sequence와 Submodule은 모두 읽을 수 있어야 해요. 프로파일을 바꾼 뒤 다시 확인해 주세요.</AlertDescription></Alert>}
      {model.needsAlarmWarning() && <Alert className="profile-alarm-warning"><AlertTitle>Alarm 없이 분석해요</AlertTitle><AlertDescription>알람 로그를 읽지 못했어요. 진행하면 알람 연결 결과는 포함하지 않아요.<label className="sl-check"><input type="checkbox" checked={state.skipAlarmConfirmed} onChange={event => model.confirmSkipAlarm(event.target.checked)} />Alarm 없이 분석하는 것을 확인했어요</label></AlertDescription></Alert>}
      <div className="profile-alarm-field sl-field"><label htmlFor="alarm-folder">알람 로그 폴더</label><div className="profile-folder-row"><div className="sl-input is-l"><input id="alarm-folder" value={state.alarmFolder} readOnly /></div><Button variant="secondary" size="lg" disabled={picking || state.listing || state.checking} onClick={browseAlarm}>{picking ? '폴더 선택 중…' : '알람 폴더 찾아보기'}</Button></div><p className="sl-help">{state.alarmPathSource === 'electron' ? '실제 선택 경로 · 접근 확인 전' : '목업 폴더'} · 선택 날짜의 알람 파일을 연결하는 예시예요.</p></div>
      {profile && <p className="caption">목업 모듈 대응표: {Object.entries(profile.moduleAliases).map(([from, to]) => `${from} → ${to}`).join(' · ') || '대응 정보 없음'}</p>}
      {notice && <p role="status" className="caption">{notice}</p>}{pickerError && <p role="alert">{pickerError}</p>}
      </div>
    </Card>
    <AnalysisFooter className="selection-footer profile-footer"><span className="profile-footer-rule" aria-hidden="true"><span /></span><Button variant="secondary" size="lg" onClick={onBack}>이전 · 로그 선택</Button><p id="profile-next-reason" className="caption" role="status">{blocked || `${moduleName} · ${profile?.name} v${profile?.version} 목업 읽기 확인을 마쳤어요.`}</p><Button size="lg" disabled={Boolean(blocked)} aria-describedby="profile-next-reason" onClick={next}>다음 · 비교 기준</Button></AnalysisFooter>
    {!onNext && handoff && <Card role="region" className="selection-panel" aria-label="비교 기준 전달 확인"><p role="status">③으로 보낼 선택을 준비했어요 · 목업</p><p>{formatDate(handoff.logs.date)} · {moduleName} · {handoff.profile.name} v{handoff.profile.version} · {handoff.alarm.include ? 'Alarm 포함' : 'Alarm 제외'}</p><p className="caption">③ 비교 기준 전달값이에요.</p><Button variant="secondary" onClick={() => setHandoff(null)}>읽는 방법 계속 확인</Button></Card>}
  </main>
}

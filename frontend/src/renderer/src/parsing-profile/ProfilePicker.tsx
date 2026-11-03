import { useState } from 'react'
import { InfoIcon, PlusIcon, UploadIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Badge } from '../components/ui/badge'
import { Dialog, DialogContent, DialogTitle, DialogDescription, DialogTrigger, DialogFooter } from '../components/ui/dialog'
import { RadioGroup, RadioGroupItem } from '../components/ui/radio-group'
import { LOG_TYPES, type LogType, type ProfileOption } from './types.ts'
import type { SampleSetup } from '../profile-review/types.ts'

export function ProfilePicker({ profiles, selectedId, disabled, onApply, onReview }: { profiles: ProfileOption[]; selectedId: string; disabled: boolean; onApply: (id: string) => void; onReview?: (setup: SampleSetup) => void }) {
  const [open, setOpen] = useState(false)
  const [mode, setMode] = useState<'select' | 'new'>('select')
  const [draftId, setDraftId] = useState(selectedId)
  const [name, setName] = useState('')
  const [samples, setSamples] = useState<Record<LogType, string[]>>({ Sequence: [], Submodule: [], Alarm: [] })
  const [notice, setNotice] = useState('')
  function changeOpen(value: boolean) {
    setOpen(value)
    if (value) { setDraftId(selectedId); setMode('select'); setName(''); setSamples({ Sequence: [], Submodule: [], Alarm: [] }); setNotice('') }
  }
  const ready = Boolean(name.trim()) && LOG_TYPES.every(kind => samples[kind].length > 0)
  function sampleSummary(kind: LogType) {
    const files = samples[kind]
    if (!files.length) return '선택 전'
    return files.length === 1 ? files[0] : `${files[0]} 외 ${files.length - 1}개`
  }
  return <Dialog open={open} onOpenChange={changeOpen}>
    <DialogTrigger asChild><Button variant="outline" disabled={disabled}>프로파일 선택</Button></DialogTrigger>
    <DialogContent className={`profile-dialog${mode === 'new' ? ' profile-create-dialog' : ''}`}>
      <DialogTitle>{mode === 'select' ? '파싱 프로파일 선택' : '새 프로파일 준비'}</DialogTitle>
      <DialogDescription>{mode === 'select' ? '종류별 목업 성공률을 비교해 승인된 프로파일 한 세트를 골라요. 실제 파일 검사 결과는 아니에요.' : '이름과 로그 종류별 샘플을 선택하세요.'}</DialogDescription>
      {mode === 'select' ? <>
        <RadioGroup aria-label="파싱 프로파일 한 세트 선택" value={draftId} onValueChange={setDraftId} orientation="vertical" className="profile-options">
          {profiles.map(profile => <label className="profile-option" htmlFor={`profile-${profile.id}`} key={profile.id}>
            <RadioGroupItem value={profile.id} id={`profile-${profile.id}`} aria-label={`${profile.name} v${profile.version}`} disabled={profile.status !== 'approved'} />
            <span><strong>{profile.name} v{profile.version}</strong> {profile.recommended && <Badge variant="secondary">목업 권장</Badge>} {profile.status !== 'approved' && <Badge variant="outline">미승인 · 선택 불가</Badge>}
              <span className="caption profile-option-description">{profile.description}</span>
              <span className="caption">{LOG_TYPES.map(kind => `${kind} ${profile.sampleReadCounts[kind] / 2}%`).join(' · ')}</span>
            </span>
          </label>)}
        </RadioGroup>
        <Button variant="outline" className="profile-new-action" onClick={() => setMode('new')}><PlusIcon aria-hidden="true" />새 프로파일 만들기</Button>
        <DialogFooter><Button variant="secondary" onClick={() => setOpen(false)}>취소</Button><Button disabled={!profiles.some(profile => profile.id === draftId && profile.status === 'approved')} onClick={() => { onApply(draftId); setOpen(false) }}>선택 완료</Button></DialogFooter>
      </> : <>
        <div className="profile-create-form"><div className="sl-field profile-name-field"><label htmlFor="new-profile-name">프로파일 이름</label><div className="sl-input"><input id="new-profile-name" maxLength={60} value={name} onChange={event => { setName(event.target.value); setNotice('') }} placeholder="예: ETCH-A 표준" /></div></div>
        <div className="profile-samples">{LOG_TYPES.map(kind => <div className="profile-sample-card" key={kind}><div className="profile-sample-title"><strong>{kind}</strong><span className="caption">1개 이상</span></div><input className="sr-only profile-sample-input" aria-label={`${kind} 샘플 · 1개 이상`} id={`sample-${kind}`} type="file" multiple accept=".log,.txt" onChange={event => { setSamples(previous => ({ ...previous, [kind]: Array.from(event.target.files || [], file => file.name) })); setNotice('') }} /><div className="profile-file-row"><label className="profile-file-trigger" htmlFor={`sample-${kind}`}><UploadIcon aria-hidden="true" />파일 선택</label><span className="caption profile-file-name" title={samples[kind].join(' · ')}>{sampleSummary(kind)}</span></div></div>)}</div></div>
        <p className="caption profile-create-status" id="sample-reason">{ready ? '샘플 준비가 완료됐어요.' : '이름과 세 종류 샘플을 모두 선택해 주세요.'}</p>
        {notice && <p role="status">{notice}</p>}
        <p className="caption profile-create-note"><InfoIcon aria-hidden="true" />파일은 이름만 확인하며 내용은 읽거나 전송하지 않아요.</p>
        <DialogFooter><Button variant="secondary" onClick={() => setMode('select')}>목록으로</Button><Button disabled={!ready} aria-describedby="sample-reason" onClick={() => { if (onReview) { setOpen(false); onReview({ name: name.trim(), samples: structuredClone(samples) }) } else setNotice('세 종류의 샘플 구성을 확인했어요. 검토 화면 연결 전이에요.') }}>샘플 확인</Button></DialogFooter>
      </>}
    </DialogContent>
  </Dialog>
}

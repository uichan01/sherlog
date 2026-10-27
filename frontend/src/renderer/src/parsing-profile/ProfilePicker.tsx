import { useState } from 'react'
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
  return <Dialog open={open} onOpenChange={changeOpen}>
    <DialogTrigger asChild><Button variant="outline" disabled={disabled}>프로파일 선택</Button></DialogTrigger>
    <DialogContent className="profile-dialog">
      <DialogTitle>{mode === 'select' ? '파싱 프로파일 선택' : '새 프로파일 샘플 준비'}</DialogTitle>
      <DialogDescription>{mode === 'select' ? '종류별 목업 성공률을 비교해 승인된 프로파일 한 세트를 골라요. 실제 파일 검사 결과는 아니에요.' : '이름과 세 종류 샘플 파일을 준비해요. 파일 이름만 화면에서 확인하며 내용은 읽거나 전송하지 않아요.'}</DialogDescription>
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
        <Button variant="ghost" className="profile-new-link" onClick={() => setMode('new')}>새 프로파일 만들기</Button>
        <DialogFooter><Button variant="secondary" onClick={() => setOpen(false)}>취소</Button><Button disabled={!profiles.some(profile => profile.id === draftId && profile.status === 'approved')} onClick={() => { onApply(draftId); setOpen(false) }}>선택 완료</Button></DialogFooter>
      </> : <>
        <div className="sl-field"><label htmlFor="new-profile-name">프로파일 이름</label><div className="sl-input"><input id="new-profile-name" maxLength={60} value={name} onChange={event => { setName(event.target.value); setNotice('') }} placeholder="설비와 로그 형식을 구분할 이름" /></div></div>
        <div className="profile-samples">{LOG_TYPES.map(kind => <div className="sl-field" key={kind}><label htmlFor={`sample-${kind}`}>{kind} 샘플 · 1개 이상</label><input id={`sample-${kind}`} type="file" multiple accept=".log,.txt" onChange={event => { setSamples(previous => ({ ...previous, [kind]: Array.from(event.target.files || [], file => file.name) })); setNotice('') }} /><span className="caption">{samples[kind].join(' · ') || '선택한 파일 없음'}</span></div>)}</div>
        <p className="caption" id="sample-reason">{ready ? '세 종류의 샘플 구성을 확인할 수 있어요.' : '이름과 Sequence·Submodule·Alarm 샘플을 각각 1개 이상 선택해 주세요.'}</p>
        {notice && <p role="status">{notice}</p>}
        <p className="caption">합성 원문으로 검토 화면을 미리 봐요. 선택 파일 내용과 AI는 사용하지 않고, 승인해도 앱 세션에만 보관해요.</p>
        <DialogFooter><Button variant="secondary" onClick={() => setMode('select')}>프로파일 목록으로</Button><Button disabled={!ready} aria-describedby="sample-reason" onClick={() => { if (onReview) { setOpen(false); onReview({ name: name.trim(), samples: structuredClone(samples) }) } else setNotice('세 종류의 샘플 구성을 확인했어요. 검토 화면 연결 전이에요.') }}>샘플 구성 확인</Button></DialogFooter>
      </>}
    </DialogContent>
  </Dialog>
}

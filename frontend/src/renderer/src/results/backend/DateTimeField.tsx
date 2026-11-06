import { useEffect, useId, useState } from 'react'
import { Popover } from 'radix-ui'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '../../components/ui/button'
import { SherlogSelect } from '../../components/ui/select'
import { monthCells, moveMonth } from '../../log-selection/calendar.ts'
import { displayTime, parseTime } from './model.ts'

const pad = (n: number) => String(n).padStart(2, '0')
const HOURS = Array.from({ length: 24 }, (_, n) => pad(n)), SIXTY = Array.from({ length: 60 }, (_, n) => pad(n))
const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토']

// -373: typing goes straight into the 24h text field; the icon inside it opens the app's own picker
// (month calendar + bounded hour/minute/second lists — the native picker's lists wrap around endlessly)
export function DateTimeField({ label, value, onChange, title, day }: { label: string; value?: string; onChange: (value?: string) => void; title?: string; day: string }) {
  const [draft, setDraft] = useState(displayTime(value)), [invalid, setInvalid] = useState(false), [open, setOpen] = useState(false)
  useEffect(() => { setDraft(displayTime(value)); setInvalid(false) }, [value])
  const commit = () => { const next = parseTime(draft); if (next === null) { setInvalid(true); return } setInvalid(false); if (next !== value) onChange(next) }
  return <label title={title}>{label}<span className="actual-time-field">
    <input type="text" inputMode="numeric" value={draft} placeholder="YYYY-MM-DD HH:MM:SS" aria-invalid={invalid || undefined}
      onChange={e => { setDraft(e.target.value); setInvalid(false) }} onBlur={commit} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); commit() } }}/>
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild><button type="button" className="actual-time-field-icon" aria-label={`${label} 시각 선택`} title={`${label} 시각 선택`}><CalendarDays aria-hidden="true"/></button></Popover.Trigger>
      <Popover.Portal><Popover.Content className="actual-time-picker" side="bottom" align="end" sideOffset={6} collisionPadding={16} aria-label={`${label} 시각 선택`}>
        <TimePicker initial={parseTime(draft) || value || `${day}T00:00:00`} onCancel={() => setOpen(false)} onPick={next => { onChange(next); setOpen(false) }}/>
      </Popover.Content></Popover.Portal>
    </Popover.Root>
  </span></label>
}

function TimePicker({ initial, onPick, onCancel }: { initial: string; onPick: (value: string) => void; onCancel: () => void }) {
  const [date, setDate] = useState(initial.slice(0, 10)), [month, setMonth] = useState(initial.slice(0, 7))
  const [time, setTime] = useState(() => { const [h = '00', m = '00', s = '00'] = initial.slice(11, 19).split(':'); return { h, m, s } })
  const titleId = useId()
  return <div className="actual-time-picker-body">
    <div className="actual-time-picker-month"><Button type="button" variant="ghost" size="icon-sm" aria-label="이전 달" onClick={() => setMonth(moveMonth(month, -1))}><ChevronLeft aria-hidden="true"/></Button>
      <strong id={titleId}>{month.replace('-', '년 ')}월</strong>
      <Button type="button" variant="ghost" size="icon-sm" aria-label="다음 달" onClick={() => setMonth(moveMonth(month, 1))}><ChevronRight aria-hidden="true"/></Button></div>
    <div className="actual-time-picker-days" role="grid" aria-labelledby={titleId}>
      {WEEKDAYS.map(name => <span key={name} className="actual-time-picker-weekday" aria-hidden="true">{name}</span>)}
      {monthCells(month).map((cell, index) => {
        if (!cell) return <span key={`empty-${index}`}/>
        const iso = `${cell.slice(0, 4)}-${cell.slice(4, 6)}-${cell.slice(6, 8)}`
        return <button type="button" key={cell} role="gridcell" aria-selected={iso === date} className={iso === date ? 'is-selected' : undefined} onClick={() => setDate(iso)}>{Number(cell.slice(6, 8))}</button>
      })}
    </div>
    <div className="actual-time-picker-time">
      <SherlogSelect aria-label="시" value={time.h} onChange={e => setTime({ ...time, h: e.target.value })}>{HOURS.map(v => <option key={v}>{v}</option>)}</SherlogSelect>:
      <SherlogSelect aria-label="분" value={time.m} onChange={e => setTime({ ...time, m: e.target.value })}>{SIXTY.map(v => <option key={v}>{v}</option>)}</SherlogSelect>:
      <SherlogSelect aria-label="초" value={time.s} onChange={e => setTime({ ...time, s: e.target.value })}>{SIXTY.map(v => <option key={v}>{v}</option>)}</SherlogSelect>
    </div>
    <div className="actual-time-picker-actions"><Button type="button" variant="outline" size="sm" onClick={onCancel}>취소</Button><Button type="button" size="sm" onClick={() => onPick(`${date}T${time.h}:${time.m}:${time.s}`)}>확인</Button></div>
  </div>
}

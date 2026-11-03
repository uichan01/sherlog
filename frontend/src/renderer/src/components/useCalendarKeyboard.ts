import { useId, useState, type KeyboardEvent } from 'react'
import { calendarFocusDate } from '../log-selection/calendar.ts'

export function useCalendarKeyboard(dates: string[], selected: string) {
  const [focused, setFocused] = useState(''), helpId = useId()
  const tabDate = [focused, selected, ...dates].find(date => dates.includes(date))
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const date = (event.target as HTMLElement).dataset.date
    if (!date || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const next = calendarFocusDate(dates, date, event.key)
    setFocused(next)
    event.currentTarget.querySelector<HTMLButtonElement>(`[data-date="${next}"]`)?.focus()
  }
  return {
    helpId,
    groupProps: { role: 'group', 'aria-describedby': helpId, onKeyDown },
    dateProps: (date: string) => ({ 'data-date': date, tabIndex: date === tabDate ? 0 : -1, onFocus: () => setFocused(date) }),
  }
}

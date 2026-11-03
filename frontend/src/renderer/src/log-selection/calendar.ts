export function dateKey(date: Date): string {
  return `${date.getFullYear()}${String(date.getMonth() + 1).padStart(2, '0')}${String(date.getDate()).padStart(2, '0')}`
}

// Only move focus; Enter/Space still explicitly selects a date. Stay in this month.
export function calendarFocusDate(dates: string[], current: string, key: string): string {
  const available = [...dates].sort(), index = available.indexOf(current)
  if (index < 0) return available[0] || current
  if (key === 'ArrowLeft') return available[Math.max(0, index - 1)]
  if (key === 'ArrowRight') return available[Math.min(available.length - 1, index + 1)]
  const day = Number(current.slice(6)), weekday = new Date(Number(current.slice(0, 4)), Number(current.slice(4, 6)) - 1, day).getDay()
  if (key === 'Home' || key === 'End') {
    const week = available.filter(date => Number(date.slice(6)) >= day - weekday && Number(date.slice(6)) <= day + 6 - weekday)
    return (key === 'Home' ? week[0] : week.at(-1)) || current
  }
  if (key === 'ArrowUp') return available.filter(date => Number(date.slice(6)) < day && (day - Number(date.slice(6))) % 7 === 0).at(-1) || current
  if (key === 'ArrowDown') return available.find(date => Number(date.slice(6)) > day && (Number(date.slice(6)) - day) % 7 === 0) || current
  return current
}
export function monthCells(month: string): (string | null)[] {
  const [year, index] = month.split('-').map(Number)
  const first = new Date(year, index - 1, 1)
  const count = new Date(year, index, 0).getDate()
  return [...Array(first.getDay()).fill(null), ...Array.from({ length: count }, (_, day) => dateKey(new Date(year, index - 1, day + 1)))]
}
export function moveMonth(month: string, delta: number): string {
  const [year, index] = month.split('-').map(Number)
  const date = new Date(year, index - 1 + delta, 1)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
}
export function formatDate(date: string): string {
  return `${date.slice(0, 4)}/${date.slice(4, 6)}/${date.slice(6, 8)}`
}

const weekdays = ['일', '월', '화', '수', '목', '금', '토']

export function formatDateLong(date: string): string {
  const year = Number(date.slice(0, 4))
  const month = Number(date.slice(4, 6))
  const day = Number(date.slice(6, 8))
  const weekday = weekdays[new Date(year, month - 1, day).getDay()]
  return `${year}년 ${month}월 ${day}일 ${weekday}요일`
}

export function calendarCoordinate(date: string): string {
  const year = Number(date.slice(0, 4))
  const month = Number(date.slice(4, 6))
  const day = Number(date.slice(6, 8))
  const weekdayIndex = new Date(year, month - 1, day).getDay()
  const firstWeekday = new Date(year, month - 1, 1).getDay()
  const week = Math.floor((firstWeekday + day - 1) / 7) + 1
  return `${week}주차 · ${weekdays[weekdayIndex]}요일 열`
}

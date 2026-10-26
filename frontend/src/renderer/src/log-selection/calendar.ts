export function dateKey(date: Date): string {
  return `${date.getFullYear()}${String(date.getMonth() + 1).padStart(2, '0')}${String(date.getDate()).padStart(2, '0')}`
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

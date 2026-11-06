import { ChevronLeftIcon, ChevronRightIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { historyPageItems } from './paginationRange'

export function HistoryPagination({ current, total, disabled = false, onPage }: {
  current: number
  total: number
  disabled?: boolean
  onPage: (page: number) => void
}) {
  const items = historyPageItems(current, total)
  return <nav aria-label="이력 페이지" className="home-pagination">
    <Button variant="ghost" size="icon" aria-label="이전 페이지" disabled={disabled || current <= 1} onClick={() => onPage(current - 1)}><ChevronLeftIcon aria-hidden="true" /></Button>
    {items.map((item, index) => item === 'ellipsis'
      ? <span className="home-page-ellipsis" aria-hidden="true" key={`ellipsis-${index}`}>…</span>
      : <Button key={item} variant="ghost" size="icon" className="home-page-number" aria-label={`${item} 페이지`} aria-current={item === current ? 'page' : undefined} disabled={disabled} onClick={() => onPage(item)}>{item}</Button>)}
    <Button variant="ghost" size="icon" aria-label="다음 페이지" disabled={disabled || current >= total} onClick={() => onPage(current + 1)}><ChevronRightIcon aria-hidden="true" /></Button>
  </nav>
}

import type { ComponentProps, MouseEvent } from 'react'
import { cn } from '../../lib/utils'

const interactiveSelector = 'button, a, input, select, textarea, label, [role="button"], [role="checkbox"], [role="radio"], [role="link"]'

type SelectableTableRowProps = Omit<ComponentProps<'tr'>, 'onClick'> & {
  disabled?: boolean
  onClick?: (event: MouseEvent<HTMLTableRowElement>) => void
  onSelect: () => void
}

export function SelectableTableRow({ className, disabled = false, onClick, onSelect, ...props }: SelectableTableRowProps) {
  return <tr {...props} className={cn('is-selectable-row', disabled && 'is-disabled', className)} onClick={event => {
    onClick?.(event)
    if (event.defaultPrevented || disabled) return
    const target = event.target
    if (target instanceof Element && target.closest(interactiveSelector)) return
    onSelect()
  }} />
}

import { useId } from 'react'
import { Popover } from 'radix-ui'
import { Info, X } from 'lucide-react'

export function ExecutionIdPopover({ id, ordinal }: { id: string; ordinal: number }) {
  const titleId = useId()
  return <Popover.Root modal>
    <Popover.Trigger asChild><button type="button" className="baseline-execution-id-trigger" aria-label={`공정 ${ordinal} 실행 ID 보기`}><Info aria-hidden="true"/>실행 ID 보기</button></Popover.Trigger>
    <Popover.Portal><Popover.Content className="baseline-execution-id-popover" side="bottom" align="start" sideOffset={8} collisionPadding={16} aria-labelledby={titleId}>
      <div className="baseline-execution-id-heading"><strong id={titleId}>공정 {ordinal} 실행 ID</strong><Popover.Close asChild><button type="button" aria-label="실행 ID 닫기"><X aria-hidden="true"/></button></Popover.Close></div>
      <code>{id}</code>
    </Popover.Content></Popover.Portal>
  </Popover.Root>
}

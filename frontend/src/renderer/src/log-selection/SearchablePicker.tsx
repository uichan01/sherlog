import { useId, useRef, useState } from 'react'
import { Popover } from 'radix-ui'
import { CheckIcon, ChevronsUpDownIcon } from 'lucide-react'
import { Button } from '../components/ui/button'

export interface PickerOption { value:string;label:string;detail?:string;disabled?:boolean }
export function SearchablePicker({label,value,options,disabled,onChange}:{label:string;value:string;options:PickerOption[];disabled?:boolean;onChange:(value:string)=>void}) {
  const [open,setOpen]=useState(false),[query,setQuery]=useState(''),[active,setActive]=useState('')
  const listId=useId(),list=useRef<HTMLDivElement>(null)
  const shown=options.filter(option=>option.label.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
  const enabled=shown.filter(option=>!option.disabled),highlight=enabled.find(option=>option.value===active)??enabled[0]
  const select=(next:string)=>{onChange(next);setOpen(false)}
  return <Popover.Root open={open} onOpenChange={next=>{setOpen(next);setQuery('');setActive(value)}}>
    <Popover.Trigger asChild><Button variant="outline" role="combobox" aria-label={label} aria-expanded={open} aria-controls={open?listId:undefined} data-value={value} disabled={disabled} className="log-picker-trigger"><span>{options.find(option=>option.value===value)?.label??`${label} 선택`}</span><ChevronsUpDownIcon aria-hidden="true"/></Button></Popover.Trigger>
    <Popover.Portal><Popover.Content className="log-picker-popup" align="start" sideOffset={4} collisionPadding={12}>
      <input type="search" role="combobox" aria-label={`${label} 검색`} aria-expanded="true" aria-controls={listId} aria-autocomplete="list" aria-activedescendant={highlight?`${listId}-${shown.indexOf(highlight)}`:undefined} value={query} placeholder={`${label} 검색`} onChange={event=>{setQuery(event.target.value);setActive('')}} onKeyDown={event=>{
        if(event.key==='Enter'){event.preventDefault();if(highlight)select(highlight.value);return}
        if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key)||!enabled.length)return
        event.preventDefault();const index=enabled.indexOf(highlight),next=event.key==='Home'?0:event.key==='End'?enabled.length-1:(index+(event.key==='ArrowDown'?1:-1)+enabled.length)%enabled.length
        setActive(enabled[next].value);list.current?.querySelectorAll<HTMLElement>('[role="option"]')[shown.indexOf(enabled[next])]?.scrollIntoView({block:'nearest'})
      }}/>
      <div role="listbox" aria-label={`${label} 목록`} id={listId} ref={list} className="log-picker-options">{shown.map((option,index)=><button type="button" role="option" key={option.value} id={`${listId}-${index}`} aria-selected={option.value===value} aria-disabled={option.disabled||undefined} disabled={option.disabled} tabIndex={-1} data-active={option.value===highlight?.value||undefined} onClick={()=>select(option.value)}><span>{option.label}{option.detail&&<small>{option.detail}</small>}</span>{option.value===value&&<CheckIcon aria-hidden="true"/>}</button>)}</div>
      {!shown.length&&<p role="status">검색 결과 없음</p>}
    </Popover.Content></Popover.Portal>
  </Popover.Root>
}

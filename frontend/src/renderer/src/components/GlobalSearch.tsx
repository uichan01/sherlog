import { SearchIcon } from 'lucide-react'
import { useId, useMemo, useRef, useState } from 'react'
import type { ResultSection } from './navigation'
import type { SettingsModule } from '../analysis-settings/types'
import { filterGlobalSearch, globalSearchItems, type GlobalSearchDestination } from './global-search'

export function GlobalSearch({ modules, availableResults, onNavigate }: { modules:SettingsModule[]; availableResults:ReadonlySet<ResultSection>; onNavigate:(destination:GlobalSearchDestination)=>void }) {
  const [query,setQuery]=useState(''),[open,setOpen]=useState(false),[active,setActive]=useState(0)
  const root=useRef<HTMLDivElement>(null), listId=useId()
  const items=useMemo(()=>globalSearchItems(modules,availableResults),[modules,availableResults])
  const results=useMemo(()=>filterGlobalSearch(items,query),[items,query])
  const selected=results[active]
  // -329: leaving the search clears the typed text so it does not linger in the app bar
  function close(){setQuery('');setOpen(false);setActive(0)}
  function choose(index:number){const item=results[index];if(!item||item.unavailable)return;onNavigate(item.destination);close()}
  return <div className="global-search" ref={root} onBlur={event=>{if(!root.current?.contains(event.relatedTarget as Node))close()}}>
    <SearchIcon aria-hidden="true" />
    <input type="search" role="combobox" aria-label="화면 및 모듈 검색" aria-autocomplete="list" aria-expanded={open&&Boolean(query)} aria-controls={open&&query?listId:undefined} aria-activedescendant={open&&query&&selected?`${listId}-${active}`:undefined} autoComplete="off" placeholder="화면·모듈 검색" value={query}
      onFocus={()=>setOpen(true)} onChange={event=>{setQuery(event.target.value);setOpen(true);setActive(0)}} onKeyDown={event=>{
        if(event.key==='Escape'){event.preventDefault();if(open){setOpen(false);event.currentTarget.select()}else close();return}  // first Escape closes the list, the next one clears
        if(!results.length)return
        if(event.key==='ArrowDown'){event.preventDefault();setOpen(true);setActive(value=>(value+1)%results.length)}
        else if(event.key==='ArrowUp'){event.preventDefault();setOpen(true);setActive(value=>(value+results.length-1)%results.length)}
        else if(event.key==='Enter'&&open&&query){event.preventDefault();choose(active)}
      }} />
    {open&&query&&<div className="global-search-results" id={listId} role="listbox" aria-label="검색 결과">
      {results.map((item,index)=><button type="button" role="option" tabIndex={-1} id={`${listId}-${index}`} aria-selected={index===active} disabled={item.unavailable} key={item.id} onMouseDown={event=>event.preventDefault()} onClick={()=>choose(index)} onMouseEnter={()=>setActive(index)}>
        <span title={item.description?`${item.label} — ${item.description}`:item.label}><strong>{item.label}</strong>{item.description&&<small>{item.description}</small>}</span>{item.unavailable&&<em>결과 필요</em>}
      </button>)}
      {!results.length&&<p role="status">일치하는 화면이나 모듈이 없음</p>}
    </div>}
  </div>
}

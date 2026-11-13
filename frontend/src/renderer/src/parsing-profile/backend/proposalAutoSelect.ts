import type { ApiLogFile, ApiSampleFile } from '../../../../shared/api-types.ts'

export const PROPOSAL_FILE_BYTES=4*1024*1024
export const PROPOSAL_ALARM_FILE_BYTES=16*1024*1024
export const PROPOSAL_TOTAL_BYTES=32*1024*1024
type Kind=ApiSampleFile['log_type']
export const proposalFileByteLimit=(kind:Kind)=>kind==='alarm'?PROPOSAL_ALARM_FILE_BYTES:PROPOSAL_FILE_BYTES
export type AutoFile=ApiLogFile & {source:'module'|'alarm'}
const kinds:Kind[]=['sequence','submodule','alarm']
const key=(file:Pick<ApiSampleFile,'source_root'|'source_file'>)=>JSON.stringify([file.source_root,file.source_file])

// Suggestions only. A known catalog type wins; filename conventions are a
// fallback for a new profile. Unknown filenames are never guessed as Submodule.
export function suggestedKind(file:AutoFile, separateAlarm:boolean):Kind|null{
  if(file.source==='alarm')return 'alarm'
  if(kinds.includes(file.log_type as Kind))return file.log_type==='alarm'&&separateAlarm?null:file.log_type as Kind
  const name=file.source_file.split('/').at(-1)??''
  if(!/\.(?:log|txt)$/i.test(name))return null
  if(/^(?:sequence|seq)(?:[_\-.]|$)/i.test(name))return 'sequence'
  if(/^(?:(?:submodule|submod)\d*(?:[_\-.]|$)|(?:func|fnc)(?:[_\-.]|$))/i.test(name))return 'submodule'
  if(!separateAlarm&&/^alarms?(?:[_\-.]|$)/i.test(name))return 'alarm'
  return null
}

export function chooseSamples(files:AutoFile[], existing:ApiSampleFile[], separateAlarm:boolean, maxFiles:number){
  const known=new Map(files.map(f=>[key(f),f]))
  if(existing.some(f=>!known.has(key(f))))throw Error('파일 재확인 실패')
  const selected=[...existing], keys=new Set(existing.map(key)), candidates=new Map<Kind,AutoFile[]>(kinds.map(k=>[k,[]]))
  let bytes=existing.reduce((n,f)=>n+known.get(key(f))!.size,0),unknown=0,oversize=0,omitted=0
  for(const file of files){
    if(keys.has(key(file)))continue
    const kind=suggestedKind(file,separateAlarm)
    if(!kind){unknown++;continue}
    if(!Number.isSafeInteger(file.size)||file.size<0||file.size>proposalFileByteLimit(kind)){oversize++;continue}
    candidates.get(kind)!.push(file)
  }
  // Interleave kinds and filename families so large families cannot consume
  // the whole budget before another kind or a distinct function is considered.
  const queues=kinds.map(kind=>{
    const groups=new Map<string,AutoFile[]>()
    for(const file of candidates.get(kind)!){
      const family=file.source_file.split('/').at(-1)!.replace(/\d+/g,'#')
      const group=groups.get(family)??[];group.push(file);groups.set(family,group)
    }
    const queue:AutoFile[]=[], groupsArray=[...groups.values()]
    while(groupsArray.some(g=>g.length))for(const group of groupsArray){const file=group.shift();if(file)queue.push(file)}
    return {kind,queue}
  })
  while(queues.some(q=>q.queue.length))for(const {kind,queue} of queues){
    const file=queue.shift();if(!file)continue
    if(selected.length>=maxFiles||bytes+file.size>PROPOSAL_TOTAL_BYTES){omitted++;continue}
    selected.push({source_root:file.source_root,source_file:file.source_file,log_type:kind});keys.add(key(file));bytes+=file.size
  }
  return {selected,added:selected.length-existing.length,unknown,oversize,omitted,bytes}
}

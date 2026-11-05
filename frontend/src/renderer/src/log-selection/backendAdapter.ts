import type { BackendApi, BackendResult } from '../../../shared/backend.ts'
import type { ApiSettings } from '../../../shared/api-types.ts'
import { monthCells } from './calendar.ts'
import type { DaySummary, LogSelectionAdapter, ModuleInfo } from './types.ts'

type CatalogApi = Pick<BackendApi,'getConnectionStatus'|'getSettings'|'checkModule'|'listLogDates'|'listCatalogFiles'>
const active = (signal: AbortSignal) => { if(signal.aborted)throw new DOMException('Aborted','AbortError') }
function unwrap<T>(response: BackendResult<T>): T {
  if(response.ok)return response.data
  const messages: Record<string,string> = { CURSOR_STALE:'조회 중 목록이나 설정이 바뀌었어요. 처음부터 다시 조회해 주세요.',ROOT_ACCESS_DENIED:'경로 접근 권한이 없어요.',ROOT_NOT_FOUND:'로그 기준 경로가 없어요.',ROOT_UNAVAILABLE:'로그 경로를 읽을 수 없어요.',RESOURCE_NOT_FOUND:'등록된 모듈이 바뀌었어요. 설정·접근 상태를 새로 조회해 주세요.',QUERY_BUDGET_EXCEEDED:'경로 조회 시간이 길거나 결과가 너무 커요. 다시 조회해 주세요.',BUSY:'경로 조회가 진행 중이에요. 잠시 후 다시 조회해 주세요.',BACKEND_NOT_READY:'백엔드가 준비되지 않았어요. 연결 상태를 확인해 주세요.' }
  throw Error(messages[response.error.code] || `로그 목록 조회에 실패했어요 (${response.error.code}).`)
}
export function createBackendCatalogAdapter(api: CatalogApi, now = () => new Date()): LogSelectionAdapter {
  let settings: ApiSettings | null=null,etag=''
  // Aborting renderer work does not stop an IPC filesystem worker. Let it settle
  // before sending the latest selection, and never start queued cancelled reads.
  let workerTail: Promise<void> = Promise.resolve()
  function catalogRead<T>(signal: AbortSignal, request: () => Promise<T>): Promise<T> {
    const result=workerTail.then(()=>{active(signal);return request()})
    workerTail=result.then(()=>undefined,()=>undefined)
    return result.then(value=>{active(signal);return value})
  }
  const moduleFor = (id: string) => {const row=settings?.modules.find(item=>item.module_id===id);if(!row)throw Error('저장된 모듈을 먼저 불러와 주세요.');return row}
  async function unchanged(signal: AbortSignal) {
    active(signal);const result=await api.getSettings({});active(signal);unwrap(result)
    if(!result.ok||!etag||result.etag!==etag)throw Error('서버 설정이 변경됐어요. 설정·접근 상태를 새로 조회해 주세요.')
  }
  return { source:'backend',async registerPath(){throw Error('모듈 등록은 분석 설정에서 경로·출처·마스킹 범위를 입력해 저장해 주세요.')},
    async loadRegistered(signal) {
      const deadline=Date.now()+21000
      while(true){active(signal);const status=await api.getConnectionStatus();active(signal);if(status.state==='ready')break;if(status.state==='failed'||status.state==='stopped'||Date.now()>deadline)throw Error('백엔드 연결을 확인하고 설정·접근 상태를 새로 조회해 주세요.');await new Promise<void>(resolve=>setTimeout(resolve,200))}
      const response=await api.getSettings({});active(signal);const initial=unwrap(response);if(!response.ok||!response.etag)throw Error('설정 조회 토큰이 없어요.')
      const modules: ModuleInfo[]=initial.modules.map(row=>({id:row.module_id!,name:`${row.equipment_id} · ${row.pm}`,pathTemplate:row.root.path_template,location:row.root.path_template.startsWith('\\\\')?'shared':'local',access:'unknown'}))
      for(const row of modules){try{active(signal);const access=unwrap(await catalogRead(signal,()=>api.checkModule({query:{module_id:row.id}})));active(signal);if(access.module_id!==row.id)throw Error('다른 모듈 접근 결과예요.');row.access=access.state}catch(error){active(signal);row.access='error'}}
      const after=await api.getSettings({});active(signal);unwrap(after);if(!after.ok||after.etag!==response.etag)throw Error('조회 중 설정이 바뀌었어요. 설정·접근 상태를 다시 조회해 주세요.')
      settings=structuredClone(initial);etag=response.etag
      const today=now();return {modules,defaultModuleId:initial.default_module_id || undefined,initialMonth:`${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}`}
    },
    async getMonth(id,month,signal) {
      moduleFor(id);await unchanged(signal)
      const days: {date:string;hasLogs:boolean;analyzed:boolean}[]=[],seen=new Set<string>(),valid=new Set(monthCells(month).filter(Boolean));let cursor: string | undefined
      do {active(signal);const page=unwrap(await catalogRead(signal,()=>api.listLogDates({query:{module_id:id,month:month.replace('-',''),limit:100,...(cursor?{cursor}:{})}})));active(signal)
        for(const item of page.items){if(!valid.has(item.date)||days.some(day=>day.date===item.date))throw Error('중복되거나 요청 월과 다른 날짜 목록이에요. 다시 조회해 주세요.');days.push({date:item.date,hasLogs:true,analyzed:item.analyzed})}
        if(page.page.provisional)throw Error('아직 확정되지 않은 날짜 목록이에요. 다시 조회해 주세요.')
        const next=page.page.next_cursor;if(next&&seen.has(next))throw Error('날짜 페이지가 반복됐어요. 다시 조회해 주세요.');if(next)seen.add(next);cursor=next || undefined
      }while(cursor)
      await unchanged(signal);return days.sort((a,b)=>a.date.localeCompare(b.date))
    },
    async getSummary(id,date,signal) {
      moduleFor(id);await unchanged(signal)
      const files: NonNullable<DaySummary['files']>=[],seenFiles=new Set<string>(),seenCursors=new Set<string>();let cursor: string | undefined,total: number | undefined
      do {active(signal);const page=unwrap(await catalogRead(signal,()=>api.listCatalogFiles({query:{module_id:id,target_date:date,limit:100,...(cursor?{cursor}:{})}})));active(signal)
        if(page.page.provisional||!Number.isSafeInteger(page.total_files)||page.total_files<page.items.length||page.items.some(file=>file.date!==date||!Number.isSafeInteger(file.size)||file.size<0||(!Number.isFinite(file.mtime)||Math.abs(file.mtime)>8640000000000)))throw Error('파일 목록 응답이 현재 날짜와 맞지 않아요. 처음부터 다시 조회해 주세요.')
        if(total===undefined)total=page.total_files
        if(total!==page.total_files)throw Error('조회 중 전체 파일 수가 바뀌었어요. 처음부터 다시 조회해 주세요.')
        for(const file of page.items){const key=JSON.stringify([file.source_root,file.source_file]);if(seenFiles.has(key))throw Error('파일 목록 응답에 중복된 파일이 있어요. 처음부터 다시 조회해 주세요.');seenFiles.add(key);files.push(structuredClone(file))}
        const next=page.page.next_cursor;if(next&&seenCursors.has(next))throw Error('파일 페이지가 반복됐어요. 처음부터 다시 조회해 주세요.');if(next)seenCursors.add(next);cursor=next||undefined
      }while(cursor)
      if(total!==files.length)throw Error('전체 파일 수와 조회된 파일 수가 달라요. 처음부터 다시 조회해 주세요.')
      await unchanged(signal)
      return {date,file_count:total,first_ts:null,last_ts:null,recipes:[],files,nextCursor:null,previousCursor:null}
    }
  }
}

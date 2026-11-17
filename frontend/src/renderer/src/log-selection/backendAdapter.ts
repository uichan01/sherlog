import type { BackendApi, BackendResult } from '../../../shared/backend.ts'
import type { ApiSettings } from '../../../shared/api-types.ts'
import { monthCells } from './calendar.ts'
import { BUSY_RETRY_MS, retryBusy } from '../lib/catalogBusy.ts'
import type { LogSelectionAdapter, ModuleInfo } from './types.ts'
import { explainError } from '../components/error-info.ts'

type CatalogApi = Pick<BackendApi,'getConnectionStatus'|'getSettings'|'checkModule'|'listLogDates'|'listCatalogFiles'>
const active = (signal: AbortSignal) => { if(signal.aborted)throw new DOMException('Aborted','AbortError') }
function unwrap<T>(response: BackendResult<T>): T {
  if(response.ok)return response.data
  const messages: Record<string,string> = { CURSOR_STALE:'목록 변경됨 · 다시 조회',ROOT_ACCESS_DENIED:'경로 접근 권한 없음',ROOT_NOT_FOUND:'로그 기준 경로 없음',ROOT_UNAVAILABLE:'로그 경로를 읽을 수 없음',RESOURCE_NOT_FOUND:'모듈 변경됨 · 다시 조회',QUERY_BUDGET_EXCEEDED:'조회 한도 초과',BUSY:'조회 중 · 잠시 후 재시도',BACKEND_NOT_READY:'연결 상태 확인' }
  throw Error(explainError(response.error,messages[response.error.code],'로그 목록 조회 실패'))
}
export function createBackendCatalogAdapter(api: CatalogApi, now = () => new Date(), busyRetryMs = BUSY_RETRY_MS): LogSelectionAdapter {
  let settings: ApiSettings | null=null,etag=''
  // Aborting renderer work does not stop an IPC filesystem worker. Let it settle
  // before sending the latest selection, and never start queued cancelled reads.
  // -341: a read that overlaps the settings checks after a save may get BUSY; it is asked once more.
  let workerTail: Promise<void> = Promise.resolve()
  function catalogRead<T>(signal: AbortSignal, request: () => Promise<BackendResult<T>>): Promise<BackendResult<T>> {
    const result=workerTail.then(()=>{active(signal);return retryBusy(request,signal,busyRetryMs)})
    workerTail=result.then(()=>undefined,()=>undefined)
    return result.then(value=>{active(signal);return value})
  }
  const moduleFor = (id: string) => {const row=settings?.modules.find(item=>item.module_id===id);if(!row)throw Error('모듈 조회 필요');return row}
  async function unchanged(signal: AbortSignal) {
    active(signal);const result=await api.getSettings({});active(signal);unwrap(result)
    if(!result.ok||!etag||result.etag!==etag)throw Error('설정 변경됨 · 다시 조회')
  }
  return { source:'backend',async registerPath(){throw Error('모듈 등록은 분석 설정에서')},
    async loadRegistered(signal) {
      const deadline=Date.now()+21000
      while(true){active(signal);const status=await api.getConnectionStatus();active(signal);if(status.state==='ready')break;if(status.state==='failed'||status.state==='stopped'||Date.now()>deadline)throw Error('연결 확인 후 재조회');await new Promise<void>(resolve=>setTimeout(resolve,200))}
      const response=await api.getSettings({});active(signal);const initial=unwrap(response);if(!response.ok||!response.etag)throw Error('설정 조회 토큰 없음')
      const modules: ModuleInfo[]=initial.modules.map(row=>({id:row.module_id!,equipmentId:row.equipment_id,pm:row.pm,alarmRegistered:Boolean(row.alarm_root?.path_template||initial.alarm_roots?.[row.equipment_id]?.path_template),name:`${row.equipment_id} · ${row.pm}`,pathTemplate:row.root.path_template,location:row.root.path_template.startsWith('\\\\')?'shared':'local',access:'unknown'}))
      for(const row of modules){try{active(signal);const response=await catalogRead(signal,()=>api.checkModule({query:{module_id:row.id}}));active(signal)
        if(!response.ok&&response.error.code==='BUSY'){row.access='busy';continue}  // still busy after the retry: not a path problem
        const access=unwrap(response);if(access.module_id!==row.id)throw Error('다른 모듈 접근 결과');row.access=access.state}catch(error){active(signal);row.access='error'}}
      const after=await api.getSettings({});active(signal);unwrap(after);if(!after.ok||after.etag!==response.etag)throw Error('설정 변경됨 · 다시 조회')
      settings=structuredClone(initial);etag=response.etag
      const today=now();return {modules,defaultModuleId:initial.default_module_id || undefined,initialMonth:`${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}`}
    },
    async getMonth(id,month,signal) {
      moduleFor(id);await unchanged(signal)
      const days: {date:string;hasLogs:boolean;analyzed:boolean}[]=[],seen=new Set<string>(),valid=new Set(monthCells(month).filter(Boolean));let cursor: string | undefined
      do {active(signal);const page=unwrap(await catalogRead(signal,()=>api.listLogDates({query:{module_id:id,month:month.replace('-',''),limit:100,...(cursor?{cursor}:{})}})));active(signal)
        for(const item of page.items){if(!valid.has(item.date)||days.some(day=>day.date===item.date))throw Error('날짜 목록 오류');days.push({date:item.date,hasLogs:true,analyzed:item.analyzed})}
        if(page.page.provisional)throw Error('날짜 목록 오류')
        const next=page.page.next_cursor;if(next&&seen.has(next))throw Error('날짜 목록 오류');if(next)seen.add(next);cursor=next || undefined
      }while(cursor)
      await unchanged(signal);return days.sort((a,b)=>a.date.localeCompare(b.date))
    },
    // Step 1 shows only how many files each date has (-316), so one item and the final total are enough.
    async getSummary(id,date,signal) {
      moduleFor(id);await unchanged(signal)
      active(signal);const page=unwrap(await catalogRead(signal,()=>api.listCatalogFiles({query:{module_id:id,target_date:date,limit:1}})));active(signal)
      if(page.page.provisional||!Number.isSafeInteger(page.total_files)||page.total_files<0||page.items.length!==Math.min(1,page.total_files)||page.items.some(file=>file.date!==date))throw Error('파일 목록 불일치')
      await unchanged(signal)
      return {date,file_count:page.total_files,first_ts:null,last_ts:null,recipes:[]}
    }
  }
}

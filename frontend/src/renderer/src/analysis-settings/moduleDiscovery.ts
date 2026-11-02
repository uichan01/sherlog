import type { BackendResult } from '../../../shared/backend.ts'
import type { ApiModuleDiscoveryRequest, ApiModuleDiscoveryResult, ApiDiscoveredModule, ApiPmCandidate } from '../../../shared/api-types.ts'
export type DiscoveryRequest = ApiModuleDiscoveryRequest
export type DiscoveryResult = ApiModuleDiscoveryResult
export type DiscoveryModule = ApiDiscoveredModule
export type DiscoveryName = ApiPmCandidate
export interface DiscoveryApi { discoverModules?:(input:{body:DiscoveryRequest})=>Promise<BackendResult<DiscoveryResult>> }
export type DiscoverModules=(input:DiscoveryRequest,signal:AbortSignal)=>Promise<DiscoveryResult>
export interface DiscoveryChoice { candidate:DiscoveryModule;selected:boolean;pm:string }
const day=(value:string)=>/^\d{8}$/.test(value)&&Number(value.slice(0,4))>0&&new Date(Date.UTC(Number(value.slice(0,4)),Number(value.slice(4,6))-1,Number(value.slice(6)))).toISOString().slice(0,10).replaceAll('-','')===value
export const discoveryDate=(value:string)=>value.replaceAll('-','')
export function displayModuleName(module:{name:string;pathTemplate:string}) {
 const leaf=module.pathTemplate.replace(/[\\/]+$/,'').split(/[\\/]/).at(-1)
 return leaf&&leaf!=='{날짜}'?leaf:module.name
}
export function candidateLabel(value:DiscoveryModule){return value.folder||value.log_names[0]?.pm||'PM 이름 직접 입력'}
export function validateDiscovery(value:DiscoveryResult):DiscoveryResult {
 if(!value||!['found','no_modules','date_missing','no_dates'].includes(value.state)||typeof value.root!=='string'||!Array.isArray(value.modules)||!Array.isArray(value.scanned_dates)||value.scanned_dates.some(date=>!day(date))||!Number.isSafeInteger(value.date_count)||value.date_count<0||![value.sampled_files,value.sampled_lines].every(n=>Number.isSafeInteger(n)&&n>=0)||![value.oldest_date,value.newest_date].every(d=>d===null||day(d)))throw Error('모듈 탐색 응답 형식을 확인해 주세요.')
 if((value.state==='found')!==Boolean(value.modules.length))throw Error('탐색 상태와 후보 목록이 일치하지 않아요.')
 const paths=new Set<string>()
 for(const row of value.modules){
  if(!row||!(row.folder===null||typeof row.folder==='string')||typeof row.path_template!=='string'||!row.path_template||paths.has(row.path_template)||!day(row.first_date)||!day(row.last_date)||row.first_date>row.last_date||!Number.isSafeInteger(row.date_count)||row.date_count<1||!Array.isArray(row.log_names))throw Error('모듈 후보 응답을 확인해 주세요.')
  paths.add(row.path_template)
  const names=new Set<string>()
  for(const name of row.log_names){if(typeof name.pm!=='string'||!name.pm.trim()||names.has(name.pm)||!Number.isSafeInteger(name.line_count)||name.line_count<1||!Array.isArray(name.evidence)||name.evidence.some(e=>typeof e.source_file!=='string'||!e.source_file||!Number.isSafeInteger(e.line_no)||e.line_no<1))throw Error('PM 이름 근거를 확인해 주세요.');names.add(name.pm)}
 }
 return structuredClone(value)
}
export class ModuleDiscoveryModel {
 private state:{path:string;date:string;loading:boolean;error:string;result:DiscoveryResult|null;choices:DiscoveryChoice[]}={path:'',date:'',loading:false,error:'',result:null,choices:[]}
 private listeners=new Set<()=>void>();private serial=0;private abort?:AbortController
 private discover:DiscoverModules
 constructor(discover:DiscoverModules){this.discover=discover}
 snapshot=()=>this.state
 subscribe=(listener:()=>void)=>{this.listeners.add(listener);return()=>{this.listeners.delete(listener)}}
 private patch(change:Partial<typeof this.state>){this.state={...this.state,...change};this.listeners.forEach(listener=>listener())}
 invalidate(){this.serial++;this.abort?.abort();this.patch({loading:false,result:null,choices:[],error:''})}
 setPath(path:string){this.invalidate();this.patch({path,date:''})}
 setDate(date:string){this.invalidate();this.patch({date})}
 toggle(index:number,selected:boolean){if(!this.state.loading)this.patch({choices:this.state.choices.map((row,i)=>i===index?{...row,selected}:row)})}
 name(index:number,pm:string){if(!this.state.loading)this.patch({choices:this.state.choices.map((row,i)=>i===index?{...row,pm}:row)})}
 async load(useDate=false){
  this.invalidate()
  const {path,date}=this.state,target=discoveryDate(date)
  if(!path.trim()){this.patch({error:'먼저 로그 루트 폴더를 선택해 주세요.'});return}
  if(useDate&&!day(target)){this.patch({error:'찾을 날짜를 선택해 주세요.'});return}
  const serial=this.serial,signal=(this.abort=new AbortController()).signal
  this.patch({loading:true})
  try{const result=validateDiscovery(await this.discover({selected_path:path,...(useDate?{target_date:target}:{recent:30})},signal));if(serial!==this.serial)return;this.patch({loading:false,result,choices:result.modules.map(candidate=>({candidate,selected:false,pm:candidate.log_names[0]?.pm||''}))})}
  catch(error){if(serial===this.serial)this.patch({loading:false,error:error instanceof Error?error.message:'모듈 후보를 찾지 못했어요.'})}
 }
 dispose=()=>{this.serial++;this.abort?.abort()}
}

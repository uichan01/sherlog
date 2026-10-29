import type { IpcMain, IpcMainInvokeEvent } from 'electron'
import type { TimelineExportResult } from '../shared/timeline-export.ts'
import { EXPORT_TIMELINE_CHANNEL, CANCEL_EXPORT_CHANNEL } from '../shared/timeline-export.ts'
import { exportPath } from './timeline-export.ts'

export function registerTimelineExportIpc(ipc:Pick<IpcMain,'handle'>,backend:{exportTimeline:(input:unknown,path:string,signal:AbortSignal)=>Promise<TimelineExportResult>},authorized:(event:IpcMainInvokeEvent)=>boolean,choose:()=>Promise<string|null>){
  let exporting:AbortController|null=null
  ipc.handle(EXPORT_TIMELINE_CHANNEL,async(event,...args):Promise<TimelineExportResult>=>{
    if(!authorized(event))return {status:'error',code:'CALLER_NOT_ALLOWED'}
    if(args.length!==1)return {status:'error',code:'VALIDATION_ERROR'}
    try{exportPath(args[0])}catch{return {status:'error',code:'VALIDATION_ERROR'}}
    if(exporting)return {status:'error',code:'EXPORT_BUSY'}
    const input=structuredClone(args[0]),controller=new AbortController();exporting=controller
    try{const destination=await choose();if(!destination||controller.signal.aborted)return {status:'cancelled'};return await backend.exportTimeline(input,destination,controller.signal)}
    catch{return {status:'error',code:'EXPORT_FAILED'}}finally{exporting=null}
  })
  ipc.handle(CANCEL_EXPORT_CHANNEL,(event,...args)=>{if(authorized(event)&&!args.length)exporting?.abort()})
  return ()=>exporting?.abort()
}

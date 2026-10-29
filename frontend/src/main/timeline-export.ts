import { request, type ClientRequest } from 'node:http'
import { open, rename, rm } from 'node:fs/promises'
import { pipeline } from 'node:stream/promises'
import { randomUUID } from 'node:crypto'
import { prepareOperation } from './backend-protocol.ts'
import type { TimelineExportResult } from '../shared/timeline-export.ts'

export function exportPath(input:unknown){return prepareOperation('getTimelineOverview',input).path.replace('/timeline/overview?', '/timeline?')}
const header=Buffer.from('\uFEFFjob_id,event_id,source_root,source_file,line_no,ts,event_type,level,message\r\n')
// Fixed loopback session and validated timeline filters; never accept a URL, header or destination from renderer.
export async function saveTimelineCsv(options:{port:number;token:string;input:unknown;destination:string;signal:AbortSignal;requests:Set<ClientRequest>;maxBytes?:number}):Promise<TimelineExportResult>{
  let path:string;try{path=exportPath(options.input)}catch{return {status:'error',code:'VALIDATION_ERROR'}}
  const temporary=options.destination+'.sherlog-'+randomUUID()+'.part'
  let req:ClientRequest|undefined,created=false,timeout:ReturnType<typeof setTimeout>|undefined,handle:Awaited<ReturnType<typeof open>>|undefined
  const controller=new AbortController(),abort=()=>controller.abort()
  options.signal.addEventListener('abort',abort,{once:true});if(options.signal.aborted)controller.abort()
  try{
    timeout=setTimeout(abort,125_000)
    const response=await new Promise<import('node:http').IncomingMessage>((resolve,reject)=>{
      req=request({hostname:'127.0.0.1',port:options.port,path,method:'GET',agent:false,signal:controller.signal,headers:{'X-Sherlog-Session':options.token,Accept:'text/csv'}},resolve)
      options.requests.add(req);req.once('error',reject);req.end()
    })
    if(response.statusCode!==200){let size=0;const chunks:Buffer[]=[];for await(const chunk of response){size+=chunk.length;if(size>1024*1024)throw Error('BACKEND_RESPONSE_TOO_LARGE');chunks.push(chunk)}let code='EXPORT_FAILED';try{const data=JSON.parse(Buffer.concat(chunks).toString('utf8'));if(typeof data.error?.code==='string'&&/^[A-Z_]{1,80}$/.test(data.error.code))code=data.error.code}catch{}return {status:'error',code}}
    if(!/^text\/csv(?:;|$)/i.test(String(response.headers['content-type']||''))) {response.destroy();throw Error('EXPORT_PROTOCOL_ERROR')}
    handle=await open(temporary,'wx');created=true;let bytes=0,prefix=Buffer.alloc(0),checked=false
    async function* bounded(){for await(const chunk of response){const buffer=Buffer.from(chunk);bytes+=buffer.length;if(bytes>(options.maxBytes??256*1024*1024))throw Error('EXPORT_BYTE_LIMIT');if(!checked){prefix=Buffer.concat([prefix,buffer]);if(prefix.length<header.length)continue;if(!prefix.subarray(0,header.length).equals(header))throw Error('EXPORT_PROTOCOL_ERROR');checked=true;yield prefix;prefix=Buffer.alloc(0)}else yield buffer}if(!checked)throw Error('EXPORT_PROTOCOL_ERROR')}
    await pipeline(bounded(),handle.createWriteStream(),{signal:controller.signal});await handle.close();handle=undefined
    if(controller.signal.aborted)throw Error('EXPORT_CANCELLED')
    await rename(temporary,options.destination);created=false
    return {status:'saved',path:options.destination,bytes}
  }catch(error){return options.signal.aborted?{status:'cancelled'}:{status:'error',code:controller.signal.aborted?'EXPORT_TIMEOUT':error instanceof Error&&/^EXPORT_[A-Z_]+$/.test(error.message)?error.message:'EXPORT_FAILED'}}
  finally{clearTimeout(timeout);options.signal.removeEventListener('abort',abort);req?.destroy();if(req)options.requests.delete(req);await handle?.close().catch(()=>{});if(created)await rm(temporary,{force:true}).catch(()=>{})}
}

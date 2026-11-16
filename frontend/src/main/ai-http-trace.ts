import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import { DEBUG_LOG_ENV } from './debug-log.ts'

function folder():string|null { const root=process.env[DEBUG_LOG_ENV]; return root?join(root,'ai-http'):null }
function write(name:string,suffix:string,body:Buffer):void {
  const dir=folder();if(!dir)return
  try{mkdirSync(dir,{recursive:true});writeFileSync(join(dir,`${name}.${suffix}`),body,{flag:'wx',mode:0o600})}catch{/* tracing must not affect AI calls */}
}
function headerLines(headers:Headers|Record<string,string>):string {
  const entries=headers instanceof Headers?[...headers.entries()]:Object.entries(headers)
  return entries.map(([key,value])=>`${key}: ${/^(authorization|proxy-authorization|cookie|set-cookie|x-api-key)$/i.test(key)?'[REDACTED]':value}\r\n`).join('')
}
export function beginAiHttpTrace(url:string,headers:Record<string,string>,body:string):string|null {
  if(!folder())return null
  const name=`${new Date().toISOString().replace(/[-:.]/g,'')}-${randomUUID()}`
  const target=new URL(url),wire=Buffer.from(body,'utf8')
  const head=`POST ${target.pathname}${target.search} HTTP/1.1\r\nHost: ${target.host}\r\n${headerLines({...headers,'Content-Length':String(wire.length)})}\r\n`
  write(name,'request.http',Buffer.concat([Buffer.from(head),wire]))
  return name
}
export function finishAiHttpTrace(name:string|null,response:Response,body:Buffer):void {
  if(!name)return
  const head=`HTTP/1.1 ${response.status} ${response.statusText}\r\n${headerLines(response.headers)}\r\n`
  write(name,'response.http',Buffer.concat([Buffer.from(head),body]))
}
export function failAiHttpTrace(name:string|null,reason:string):void {
  if(name)write(name,'error.txt',Buffer.from(reason,'ascii'))
}

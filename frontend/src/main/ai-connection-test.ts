import type { AiConnection } from './ai-connection.ts'
import { request as requestHttp } from 'node:http'
import { request as requestHttps } from 'node:https'
import { validateConnection, ConnectionError } from './ai-connection-storage.ts'
import type { AiConnectionTestResult, AiConnectionTestCode } from '../shared/ai-connection.ts'
import { debugLog, errorFields } from './debug-log.ts'

const MAX_RESPONSE_BYTES = 65_536

async function readProbeResponse(response: Response): Promise<Buffer | null> {
  if (!response.ok) {
    void response.body?.cancel().catch(() => {})
    return null
  }
  const reader = response.body?.getReader()
  if (!reader) return null
  const chunks: Uint8Array[] = []
  let size = 0
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) return Buffer.concat(chunks)
      size += value.byteLength
      if (size > MAX_RESPONSE_BYTES) {
        void reader.cancel().catch(() => {})
        return null
      }
      chunks.push(value)
    }
  } finally {
    reader.releaseLock()
  }
}

// Electron 22 main runs on Node 16, where fetch is not enabled by default.
async function legacyProbe(url: string, headers: Record<string, string>, input: string, signal: AbortSignal) {
  const target = new URL(url)
  const request = target.protocol === 'https:' ? requestHttps : requestHttp
  return new Promise<{ status: number; body: Buffer | null }>((resolve, reject) => {
    const outgoing = request(target, {
      method: 'POST', signal, headers: { ...headers, 'Content-Length': String(Buffer.byteLength(input)) }
    }, incoming => {
      const status = incoming.statusCode ?? 0
      incoming.on('error', reject)
      if (status < 200 || status >= 300) {
        resolve({ status, body: null })
        incoming.destroy()
        return
      }
      const chunks: Buffer[] = []
      let size = 0
      incoming.on('data', (chunk: Buffer) => {
        size += chunk.byteLength
        if (size > MAX_RESPONSE_BYTES) {
          resolve({ status, body: null })
          incoming.destroy()
        } else {
          chunks.push(chunk)
        }
      })
      incoming.on('end', () => resolve({ status, body: Buffer.concat(chunks) }))
    })
    outgoing.on('error', reject)
    outgoing.end(input)
  })
}

// Fixed chat probe only. Never return/log provider bodies, prompts or credentials.
export async function testAiConnection(value:AiConnection, options:{timeoutMs?:number;fetcher?:typeof fetch}={}):Promise<AiConnectionTestResult>{
  try{validateConnection(value)}catch(error){return {ok:false,code:error instanceof ConnectionError?error.code:'VALIDATION_ERROR'}}
  const controller=new AbortController(),start=Date.now()
  const timer=setTimeout(()=>controller.abort(),options.timeoutMs??30_000)
  try{
    const headers={'Content-Type':'application/json',Accept:'application/json',...(value.api_key?{Authorization:`Bearer ${value.api_key}`}:{})}
    const input=JSON.stringify({model:value.model,messages:[{role:'user',content:'Reply with OK.'}],max_tokens:128,stream:false})
    const fetcher=options.fetcher??globalThis.fetch
    const response=fetcher?await fetcher(value.base_url,{method:'POST',redirect:'manual',signal:controller.signal,headers,body:input}):null
    const {status,body}=response?{status:response.status,body:await readProbeResponse(response)}:
      await legacyProbe(value.base_url,headers,input,controller.signal)
    if(status<200||status>=300){
      const code:AiConnectionTestCode=status===401?'AI_AUTH_FAILED':status===403?'AI_ACCESS_DENIED':status===404?'AI_NOT_FOUND':status===429?'AI_RATE_LIMITED':status>=300&&status<400?'AI_REDIRECT_BLOCKED':status>=500?'AI_SERVER_ERROR':'AI_REQUEST_REJECTED'
      return {ok:false,code,httpStatus:status}
    }
    if(!body)return {ok:false,code:'AI_RESPONSE_INVALID'}
    let data:any
    try{data=JSON.parse(body.toString('utf8'))}catch{return {ok:false,code:'AI_RESPONSE_INVALID'}}
    const choice=Array.isArray(data?.choices)?data.choices[0]:null
    if(typeof choice?.message?.content!=='string'||!choice.message.content.trim())return {ok:false,code:choice?.finish_reason==='length'?'AI_OUTPUT_LIMIT':'AI_RESPONSE_INVALID'}
    return {ok:true,elapsedMs:Math.max(0,Date.now()-start)}
  }catch(error){debugLog('ai_test_error',errorFields(error));return {ok:false,code:controller.signal.aborted?'AI_TIMEOUT':'AI_CONNECTION_FAILED'}}
  finally{clearTimeout(timer)}
}

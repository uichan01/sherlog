import type { AiConnection } from './ai-connection.ts'
import { validateConnection, ConnectionError } from './ai-connection-storage.ts'
import type { AiConnectionTestResult, AiConnectionTestCode } from '../shared/ai-connection.ts'
import { debugLog, errorFields } from './debug-log.ts'
import { beginAiHttpTrace, finishAiHttpTrace, failAiHttpTrace } from './ai-http-trace.ts'

// Fixed chat probe only. Provider bodies are kept in the local HTTP trace, never returned to the renderer.
export async function testAiConnection(value:AiConnection, options:{timeoutMs?:number;fetcher?:typeof fetch}={}):Promise<AiConnectionTestResult>{
  try{validateConnection(value)}catch(error){return {ok:false,code:error instanceof ConnectionError?error.code:'VALIDATION_ERROR'}}
  const controller=new AbortController(),start=Date.now()
  const timer=setTimeout(()=>controller.abort(),options.timeoutMs??30_000)
  const headers={'Content-Type':'application/json',Accept:'application/json',...(value.api_key?{Authorization:`Bearer ${value.api_key}`}:{})}
  const body=JSON.stringify({model:value.model,messages:[{role:'user',content:'Reply with OK.'}],max_tokens:128,stream:false})
  const trace=beginAiHttpTrace(value.base_url,headers,body)
  try{
    const response=await (options.fetcher??fetch)(value.base_url,{
      method:'POST',redirect:'manual',signal:controller.signal,
      headers,body
    })
    // Keep the existing 64 KiB response limit, including for rejected requests.
    const chunks:Uint8Array[]=[];let size=0,truncated=false
    const reader=response.body?.getReader()
    if(reader){try{
      while(true){const {done,value:chunk}=await reader.read();if(done)break
        size+=chunk.byteLength
        if(size>65_536){chunks.push(chunk.subarray(0,Math.max(0,65_537-(size-chunk.byteLength))));truncated=true;void reader.cancel().catch(()=>{});break}
        chunks.push(chunk)
      }
    }finally{reader.releaseLock()}}
    const raw=Buffer.concat(chunks)
    finishAiHttpTrace(trace,response,raw)
    if(truncated)failAiHttpTrace(trace,'response_truncated')
    if(!response.ok){
      const status=response.status
      const code:AiConnectionTestCode=status===401?'AI_AUTH_FAILED':status===403?'AI_ACCESS_DENIED':status===404?'AI_NOT_FOUND':status===429?'AI_RATE_LIMITED':status>=300&&status<400?'AI_REDIRECT_BLOCKED':status>=500?'AI_SERVER_ERROR':'AI_REQUEST_REJECTED'
      return {ok:false,code,httpStatus:status}
    }
    if(!reader)return {ok:false,code:'AI_RESPONSE_INVALID'}
    if(truncated)return {ok:false,code:'AI_RESPONSE_INVALID'}
    let data:any
    try{data=JSON.parse(raw.toString('utf8'))}catch{return {ok:false,code:'AI_RESPONSE_INVALID'}}
    const choice=Array.isArray(data?.choices)?data.choices[0]:null
    if(typeof choice?.message?.content!=='string'||!choice.message.content.trim())return {ok:false,code:choice?.finish_reason==='length'?'AI_OUTPUT_LIMIT':'AI_RESPONSE_INVALID'}
    return {ok:true,elapsedMs:Math.max(0,Date.now()-start)}
  }catch(error){failAiHttpTrace(trace,error instanceof Error?error.name:'UnknownError');debugLog('ai_test_error',errorFields(error));return {ok:false,code:controller.signal.aborted?'AI_TIMEOUT':'AI_CONNECTION_FAILED'}}
  finally{clearTimeout(timer)}
}

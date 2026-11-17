import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, readFileSync, writeFileSync, existsSync, readdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'node:http'
import { AiConnectionStore } from '../src/main/ai-connection-storage.ts'
import { registerAiConnectionIpc } from '../src/main/ai-connection-ipc.ts'
import { registerBackendIpc, trustedFrame } from '../src/main/backend-ipc.ts'
import { AI_CONNECTION_READ as read, AI_CONNECTION_SAVE as save, AI_CONNECTION_DELETE as remove, AI_CONNECTION_TEST as probe } from '../src/shared/ai-connection.ts'
import { testAiConnection } from '../src/main/ai-connection-test.ts'
import { operationChannel } from '../src/shared/backend.ts'
const secret='synthetic-test-secret',input={baseUrl:'https://example.invalid/v1',model:'gpt-4o',keyAction:'replace',apiKey:secret}
function fixture(t){
  const dir=mkdtempSync(join(tmpdir(),'sherlog-ai-settings-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  // Unit cipher exercises the storage boundary; actual OS encryption is tested in Electron.
  const cipher={isEncryptionAvailable:()=>true,encryptString:s=>Buffer.from([...Buffer.from(s)].map(b=>b^197)),decryptString:b=>Buffer.from([...b].map(v=>v^197)).toString()}
  return {dir,cipher,store:new AiConnectionStore(dir,cipher)}
}
test('private atomic store keeps key out of read summaries and retains/removes it only explicitly',t=>{
  const {store,dir}=fixture(t)
  assert.equal(store.summary().saved,false)
  const status=store.save(input)
  assert.equal(status.hasKey,true);assert.equal(JSON.stringify(status).includes(secret),false)
  assert.equal(readFileSync(store.file).includes(Buffer.from(secret)),false)
  assert.equal(readFileSync(store.file).includes(Buffer.from('base_url')),false)
  assert.deepEqual(readdirSync(dir),['ai-connection.bin'])
  store.save({...input,apiKey:undefined,keyAction:'keep',model:'gpt-4o-mini'})
  assert.equal(store.privateValue().api_key,secret)
  assert.throws(()=>store.save({baseUrl:'http://10.1.1.1/v1',model:'gpt-4o',keyAction:'keep'}),e=>e.code==='INSECURE_KEY')
  assert.equal(store.privateValue().base_url,input.baseUrl)
  store.save({baseUrl:'http://10.1.1.1/v1',model:'gpt-4o',keyAction:'remove'})
  assert.equal(store.privateValue().api_key,undefined)
  store.remove();assert.equal(existsSync(store.file),false);store.remove()
})
test('encryption failure and unsupported encryption never write plaintext or replace prior data',t=>{
  const {store,cipher}=fixture(t);store.save(input);const before=readFileSync(store.file)
  cipher.isEncryptionAvailable=()=>false
  assert.throws(()=>store.save(input),e=>e.code==='ENCRYPTION_UNAVAILABLE')
  assert.deepEqual(readFileSync(store.file),before);assert.equal(store.summary().readable,false)
  cipher.isEncryptionAvailable=()=>true;cipher.encryptString=()=>{throw Error(secret)}
  assert.throws(()=>store.save(input),e=>e.code==='SAVE_FAILED'&&!e.message.includes(secret))
  assert.deepEqual(readFileSync(store.file),before)
})
test('malformed input, remote HTTP keys and unreadable saved key are rejected without destructive writes',t=>{
  const {store}=fixture(t)
  for(const value of [null,[],{}, {...input,extra:'x'}, {...input,keyAction:'unknown'}, {...input,baseUrl:'https://user:pass@example.invalid'}, {...input,baseUrl:'https://example.invalid?key=x'}, {...input,apiKey:'two words'}, {...input,model:' leading'}, {...input,model:'trailing '}, {...input,model:'bad\nmodel'}])assert.throws(()=>store.save(value),e=>e.code==='VALIDATION_ERROR')
  assert.equal(store.save({...input,model:'private model 120b'}).model,'private model 120b')
  assert.throws(()=>store.save({...input,baseUrl:'http://example.invalid/v1'}),e=>e.code==='INSECURE_KEY')
  store.save({...input,baseUrl:'http://127.0.0.1/v1'})
  writeFileSync(store.file,'corrupt')
  assert.equal(store.summary().readable,false)
  assert.throws(()=>store.save({baseUrl:input.baseUrl,model:input.model,keyAction:'keep'}),e=>e.code==='STORED_UNREADABLE')
  store.save({baseUrl:input.baseUrl,model:input.model,keyAction:'remove'});assert.equal(store.summary().readable,true)
})
function ipcFixture(t,check){
 const f=fixture(t),handlers={},trusted={},backend={getStatus:()=>({state:'ready',code:null}),hasPendingRequests:()=>false,invoke:async()=>({ok:true,data:{items:[]}}),restart:async()=>({state:'ready',code:null})}
 const locked=registerAiConnectionIpc({handle:(k,v)=>handlers[k]=v},f.store,backend,e=>e===trusted,check)
 registerBackendIpc({handle:(k,v)=>handlers[k]=v},backend,e=>e===trusted,locked)
 return {...f,handlers,trusted,backend,locked}
}
test('fixed IPC rejects foreign frames, extra arguments and invalid payloads without key echo',async t=>{
 const f=ipcFixture(t)
 assert.equal((await f.handlers[read]({})).code,'CALLER_NOT_ALLOWED')
 assert.equal((await f.handlers[save]({},input)).code,'CALLER_NOT_ALLOWED')
 assert.equal((await f.handlers[remove]({},input)).code,'CALLER_NOT_ALLOWED')
 assert.equal((await f.handlers[save](f.trusted,input,'extra')).code,'VALIDATION_ERROR')
 assert.equal((await f.handlers[remove](f.trusted,input)).code,'VALIDATION_ERROR')
 assert.equal((await f.handlers[read](f.trusted,'extra')).code,'VALIDATION_ERROR')
 const invalid=await f.handlers[save](f.trusted,{...input,baseUrl:'http://example.invalid'})
 assert.equal(invalid.code,'INSECURE_KEY');assert.equal(JSON.stringify(invalid).includes(secret),false)
 const win={isDestroyed:()=>false,webContents:{mainFrame:{url:'file:///renderer.html'}}},event={sender:win.webContents,senderFrame:win.webContents.mainFrame}
 assert.equal(trustedFrame(event,win,'file:///renderer.html'),true)
 for(const e of [{...event,sender:{}},{...event,senderFrame:{url:'file:///renderer.html'}},{...event,senderFrame:{url:'https://evil.invalid'}}])assert.equal(trustedFrame(e,win,'file:///renderer.html'),false)
 win.webContents.mainFrame.url='https://evil.invalid';assert.equal(trustedFrame(event,win,'file:///renderer.html'),false)
})
test('active jobs/requests and failed preflight prevent writes and restart; concurrent mutations are blocked',async t=>{
 const f=ipcFixture(t);let restarts=0;f.backend.restart=async()=>{restarts++;return {state:'ready',code:null}}
 f.backend.hasPendingRequests=()=>true
 assert.equal((await f.handlers[save](f.trusted,input)).code,'ACTIVE_REQUESTS')
 f.backend.hasPendingRequests=()=>false;f.backend.invoke=async()=>({ok:true,data:{items:[{}]}})
 assert.equal((await f.handlers[save](f.trusted,input)).code,'ACTIVE_JOBS')
 f.backend.invoke=async()=>({ok:false})
 assert.equal((await f.handlers[save](f.trusted,input)).code,'BACKEND_CHECK_FAILED')
 assert.equal(existsSync(f.store.file),false);assert.equal(restarts,0)
 let release;f.backend.invoke=()=>new Promise(resolve=>{release=resolve})
 const pending=f.handlers[save](f.trusted,input)
 assert.equal(f.locked(),true)
 assert.equal((await f.handlers[remove](f.trusted)).code,'AI_CONFIGURATION_BUSY')
 assert.equal((await f.handlers[operationChannel('createJob')](f.trusted,{})).error.code,'AI_CONFIGURATION_BUSY')
 f.backend.invoke=async()=>({ok:true,data:{items:[]}});release({ok:true,data:{items:[]}})
 const result=await pending;assert.equal(result.ok,true);assert.equal(result.backend.state,'ready');assert.equal(restarts,1);assert.equal(f.locked(),false)
})
test('stored config survives failed restart and deletion works without encryption',async t=>{
 const f=ipcFixture(t);f.backend.restart=async()=>{throw Error(secret)}
 const result=await f.handlers[save](f.trusted,input)
 assert.equal(result.ok,true);assert.equal(result.settings.saved,true);assert.equal(result.backend.state,'failed');assert.equal(JSON.stringify(result).includes(secret),false)
 f.cipher.isEncryptionAvailable=()=>false
 const removed=await f.handlers[remove](f.trusted)
 assert.equal(removed.ok,true);assert.equal(removed.settings.saved,false)
})

async function serverFor(t,handler){
 const server=createServer(handler)
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
 t.after(()=>{server.closeAllConnections();server.close()})
 return `http://127.0.0.1:${server.address().port}/v1`
}
test('connection check makes a bounded chat request with current values and a private stored key, without saving or restarting',async t=>{
 const traceRoot=mkdtempSync(join(tmpdir(),'sherlog-ai-http-trace-'))
 const priorTraceRoot=process.env.SHERLOG_DEBUG_LOG_DIR
 process.env.SHERLOG_DEBUG_LOG_DIR=traceRoot
 t.after(()=>{if(priorTraceRoot===undefined)delete process.env.SHERLOG_DEBUG_LOG_DIR;else process.env.SHERLOG_DEBUG_LOG_DIR=priorTraceRoot;rmSync(traceRoot,{recursive:true,force:true})})
 let received,called=0
 const url=await serverFor(t,async(req,res)=>{let raw='';for await(const chunk of req)raw+=chunk;received={path:req.url,key:req.headers.authorization,body:JSON.parse(raw)};res.setHeader('Content-Type','application/json');res.end(JSON.stringify({choices:[{message:{content:'OK'},finish_reason:'stop'}]}))})
 const f=ipcFixture(t);f.store.save(input);const before=readFileSync(f.store.file)
 f.backend.restart=async()=>{called++;throw Error('must not restart')};f.backend.invoke=async()=>{called++;throw Error('must not use analysis APIs')}
 const result=await f.handlers[probe](f.trusted,{baseUrl:url+'/chat/completions',model:'private model 120b',keyAction:'keep'})
 assert.equal(result.ok,true);assert.equal(typeof result.elapsedMs,'number');assert.equal(JSON.stringify(result).includes(secret),false)
 assert.deepEqual(received,{path:'/v1/chat/completions',key:`Bearer ${secret}`,body:{model:'private model 120b',messages:[{role:'user',content:'Reply with OK.'}],max_tokens:128,stream:false}})
 assert.deepEqual(readFileSync(f.store.file),before);assert.equal(called,0)
 const names=readdirSync(join(traceRoot,'ai-http'))
 assert.equal(names.filter(name=>name.endsWith('.request.http')).length,1)
 assert.equal(names.filter(name=>name.endsWith('.response.http')).length,1)
 const request=readFileSync(join(traceRoot,'ai-http',names.find(name=>name.endsWith('.request.http'))))
 const response=readFileSync(join(traceRoot,'ai-http',names.find(name=>name.endsWith('.response.http'))))
 assert.deepEqual(JSON.parse(request.subarray(request.indexOf('\r\n\r\n')+4).toString()),received.body)
 assert.equal(request.includes(Buffer.from(secret)),false)
 assert.deepEqual(JSON.parse(response.subarray(response.indexOf('\r\n\r\n')+4).toString()).choices[0].message.content,'OK')
})
test('probe sends the configured full or custom endpoint unchanged',async()=>{
 for(const endpoint of ['https://gms.ssafy.io/gmsapi/api.openai.com/v1/chat/completions','https://example.invalid/custom/completion/','https://example.invalid/v1']){
   let sent=0
   const result=await testAiConnection({base_url:endpoint,model:'m'},{fetcher:async(url)=>{
     sent++;assert.equal(url,endpoint)
     return Response.json({choices:[{message:{content:'OK'},finish_reason:'stop'}]})
   }})
   assert.equal(result.ok,true);assert.equal(sent,1)
 }
})

test('connection check is trusted-frame only and serializes probes and config mutations without locking normal analysis',async t=>{
 let finish,seen=0
 const f=ipcFixture(t,()=>{seen++;return new Promise(resolve=>finish=resolve)})
 assert.equal((await f.handlers[probe]({},input)).code,'CALLER_NOT_ALLOWED')
 assert.equal((await f.handlers[probe](f.trusted,input,'extra')).code,'VALIDATION_ERROR')
 assert.equal((await f.handlers[probe](f.trusted,{...input,extra:'bad'})).code,'VALIDATION_ERROR')
 const running=f.handlers[probe](f.trusted,input)
 assert.equal((await f.handlers[probe](f.trusted,input)).code,'AI_TEST_BUSY')
 assert.equal((await f.handlers[save](f.trusted,input)).code,'AI_TEST_BUSY')
 assert.equal((await f.handlers[remove](f.trusted)).code,'AI_TEST_BUSY')
 assert.equal(f.locked(),false);assert.equal(seen,1);assert.equal(existsSync(f.store.file),false)
 finish({ok:true,elapsedMs:12});assert.equal((await running).ok,true)
 assert.equal((await f.handlers[save](f.trusted,input)).ok,true)
})
test('probe reports safe HTTP categories without forwarding server bodies or following redirects',async()=>{
 const value={base_url:'https://example.invalid/v1',model:'m',api_key:secret}
 for(const [status,code] of [[401,'AI_AUTH_FAILED'],[403,'AI_ACCESS_DENIED'],[404,'AI_NOT_FOUND'],[429,'AI_RATE_LIMITED'],[503,'AI_SERVER_ERROR'],[400,'AI_REQUEST_REJECTED'],[302,'AI_REDIRECT_BLOCKED']]){
   const result=await testAiConnection(value,{fetcher:async(_url,options)=>{assert.equal(options.redirect,'manual');return new Response(secret,{status})}})
   assert.deepEqual(result,{ok:false,code,httpStatus:status});assert.equal(JSON.stringify(result).includes(secret),false)
 }
 let sent=0
 assert.equal((await testAiConnection({...value,base_url:'http://example.invalid/v1'},{fetcher:async()=>{sent++}})).code,'INSECURE_KEY');assert.equal(sent,0)
 assert.deepEqual(await testAiConnection(value,{fetcher:async()=>{throw Error(secret)}}),{ok:false,code:'AI_CONNECTION_FAILED'})
})
test('probe rejects malformed, empty and oversized responses, and distinguishes output limit',async()=>{
 const value={base_url:'https://example.invalid/v1',model:'m'}
 for(const raw of ['<html>proxy</html>','{}','null',JSON.stringify({choices:[{message:{content:''}}]}),JSON.stringify({choices:{0:{message:{content:'OK'}}}}),'x'.repeat(65_537)]){
   assert.equal((await testAiConnection(value,{fetcher:async()=>new Response(raw)})).code,'AI_RESPONSE_INVALID')
 }
 assert.equal((await testAiConnection(value,{fetcher:async()=>Response.json({choices:[{message:{content:null},finish_reason:'length'}]})})).code,'AI_OUTPUT_LIMIT')
})
test('probe times out while waiting for a response body and does not follow real redirects',async t=>{
 let redirected=0
 const target=await serverFor(t,(_req,res)=>{redirected++;res.end('{}')})
 const redirect=await serverFor(t,(_req,res)=>{res.writeHead(302,{Location:target});res.end()})
 assert.equal((await testAiConnection({base_url:redirect,model:'m',api_key:secret})).code,'AI_REDIRECT_BLOCKED');assert.equal(redirected,0)
 const stalled=await serverFor(t,(_req,res)=>{res.writeHead(200,{'Content-Type':'application/json'});res.write('{')})
 assert.equal((await testAiConnection({base_url:stalled,model:'m'},{timeoutMs:80})).code,'AI_TIMEOUT')
})

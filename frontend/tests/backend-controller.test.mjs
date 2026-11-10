import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { resolve, join } from 'node:path'
import { BackendController } from '../src/main/backend-controller.ts'

const fixture=resolve('tests/backend-fixture.cjs')
function setup(mode='normal',extra={}) {
  const directory=mkdtempSync(join(process.env.SHERLOG_TEST_TMP || tmpdir(),'sherlog-bridge-'))
  const capture=join(directory,'capture.json')
  const controller=new BackendController({command:process.execPath,args:[fixture,mode,capture],cwd:process.cwd(),resultDirectory:directory,startupMs:5000,shutdownMs:300,...extra})
  return {controller,capture,async close(){await controller.stop();rmSync(directory,{recursive:true,force:true})}}
}
test('real owned child: stdin session, actual ephemeral port, health, restart and graceful shutdown', async()=>{
  const ctx=setup()
  try {
    assert.equal((await ctx.controller.start()).state,'ready')
    assert.equal((await ctx.controller.invoke('getHealth',{})).ok,true)
    const first=JSON.parse(readFileSync(ctx.capture,'utf8'))
    assert.equal(first.sessionHash,first.headerHash)
    assert.equal(first.argv.length,4)
    assert.deepEqual(Object.keys(ctx.controller.getStatus()).sort(),['code','state'])
    assert.equal((await ctx.controller.invoke('getHealth',{url:'http://evil'})).error.code,'VALIDATION_ERROR')
    const rejected=await ctx.controller.invoke('createProfile',{body:{profile:{name:'synthetic',version:1,status:'draft',source:'manual',log_types:[{log_type:'sequence'}]}}})
    assert.equal(rejected.error.retryable,false)
    assert.ok(rejected.error.details.some(d=>d.field==='body.profile.log_types[0].file_patterns'))
    assert.equal((await ctx.controller.restart()).state,'ready')
    const second=JSON.parse(readFileSync(ctx.capture,'utf8'))
    assert.notEqual(first.sessionHash,second.sessionHash)
    assert.notEqual(first.pid,second.pid)
    assert.equal((await ctx.controller.stop()).state,'stopped')
    assert.equal((await ctx.controller.invoke('getHealth',{})).error.code,'BACKEND_NOT_READY')
  } finally {await ctx.close()}
})

test('AI connection rides the private bootstrap only when present and is re-read on restart',async()=>{
  let ai=null
  const ctx=setup('normal',{aiConnection:()=>ai})
  try {
    assert.equal((await ctx.controller.start()).state,'ready')
    await ctx.controller.invoke('getHealth',{})
    assert.equal(JSON.parse(readFileSync(ctx.capture,'utf8')).ai,null)
    ai={base_url:'https://host/v1',model:'m',api_key:'synthetic-key'}
    assert.equal((await ctx.controller.restart()).state,'ready')
    await ctx.controller.invoke('getHealth',{})
    const captured=JSON.parse(readFileSync(ctx.capture,'utf8'))
    assert.deepEqual(captured.ai,ai)
    assert.ok(!captured.argv.join(' ').includes('synthetic-key'))
  } finally {await ctx.close()}
})
test('only declared empty 204 responses succeed and return typed null',async()=>{
  const ctx=setup('unexpected-no-content')
  try {
    assert.equal((await ctx.controller.start()).state,'ready')
    const deleted=await ctx.controller.invoke('deleteJob',{path:{job_id:'synthetic'}})
    assert.equal(deleted.ok,true)
    assert.equal(deleted.status,204)
    assert.equal(deleted.data,null)
    const invalid=await ctx.controller.invoke('getSettings',{})
    assert.equal(invalid.ok,false)
    assert.equal(invalid.error.code,'BACKEND_PROTOCOL_ERROR')
  } finally {await ctx.close()}
})
test('-528: cancelling a running AI proposal closes only that request and reports REQUEST_CANCELLED',async()=>{
  const ctx=setup()
  try {
    assert.equal((await ctx.controller.start()).state,'ready')
    const progress_id='3f2c5a8e-1b7d-4c2e-9a6f-0d1e2f3a4b5c'
    const body={name:'synthetic-ai-proposal',version:1,progress_id,samples:{module_id:'mod-demo-1',target_date:'20261006',files:['sequence','submodule','alarm'].map(log_type=>({source_root:'Module1',source_file:`20261006/${log_type}.log`,log_type}))}}
    const pending=ctx.controller.invoke('proposeProfile',{body})
    await new Promise(resolve=>setTimeout(resolve,200))
    assert.equal(ctx.controller.cancelProposal('00000000-0000-0000-0000-000000000000'),false)
    assert.equal(ctx.controller.cancelProposal(progress_id),true)
    const result=await pending
    assert.equal(result.ok,false);assert.equal(result.error.code,'REQUEST_CANCELLED')
    assert.equal(ctx.controller.hasPendingRequests(),false)
    assert.equal(ctx.controller.cancelProposal(progress_id),false)
    await new Promise(resolve=>setTimeout(resolve,200))
    assert.equal(readFileSync(ctx.capture+'.closed','utf8'),'proposal')
    assert.equal((await ctx.controller.invoke('getHealth',{})).ok,true)
  } finally {await ctx.close()}
})
for (const [mode,code] of [['malformed','BACKEND_PROTOCOL_ERROR'],['no-ready','BACKEND_START_TIMEOUT'],['health-failed','BACKEND_HEALTH_FAILED'],['exit','BACKEND_EXITED']]) {
  test('startup failure is explicit and sanitized: '+mode,async()=>{
    const ctx=setup(mode,{startupMs:mode==='no-ready'?300:5000})
    try {
      const status=await ctx.controller.start()
      assert.equal(status.state,'failed');assert.equal(status.code,code)
      assert.ok(!JSON.stringify(status).includes('PRIVATE_RAW'))
    } finally {await ctx.close()}
  })
}
test('shutdown deadline terminates only the owned child and cancels pending HTTP',async()=>{
  const ctx=setup('hung-stop')
  try {
    assert.equal((await ctx.controller.start()).state,'ready')
    const pending=ctx.controller.invoke('getSettings',{})
    const began=Date.now()
    assert.equal((await ctx.controller.stop()).state,'stopped')
    assert.ok(Date.now()-began<2000)
    assert.equal((await pending).ok,false)
  } finally {await ctx.close()}
})
test('stop during startup cannot publish a late ready or leave an owned child',async()=>{
  const ctx=setup('no-ready')
  try {
    const starting=ctx.controller.start()
    const stopping=ctx.controller.stop()
    await Promise.all([starting,stopping])
    assert.equal(ctx.controller.getStatus().state,'stopped')
  } finally {await ctx.close()}
})
test('external child crash invalidates the connection and allows a fresh session',async()=>{
  const ctx=setup()
  try {
    await ctx.controller.start()
    const {pid}=JSON.parse(readFileSync(ctx.capture,'utf8'))
    process.kill(pid,'SIGKILL')
    for(let i=0;i<100 && ctx.controller.getStatus().state==='ready';i++) await new Promise(resolve=>setTimeout(resolve,10))
    assert.equal(ctx.controller.getStatus().state,'failed')
    assert.equal((await ctx.controller.restart()).state,'ready')
  } finally {await ctx.close()}
})
test('concurrent start/restart owns just one generation',async()=>{
  const ctx=setup()
  try {
    const first=ctx.controller.start();assert.equal(ctx.controller.start(),first)
    await first
    const [a,b]=await Promise.all([ctx.controller.restart(),ctx.controller.restart()])
    assert.equal(a.state,'ready');assert.equal(b.state,'ready')
    assert.equal((await ctx.controller.invoke('getHealth',{})).ok,true)
  } finally {await ctx.close()}
})

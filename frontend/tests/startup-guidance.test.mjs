import { test } from 'node:test'
import assert from 'node:assert/strict'
import { startupFailure } from '../src/renderer/src/components/startup-guidance.ts'

test('startup diagnostics give distinct recovery actions without claiming a database cause', () => {
  const codes=['BACKEND_START_FAILED','BACKEND_START_TIMEOUT','BACKEND_EXITED','BACKEND_PROTOCOL_ERROR','BACKEND_HEALTH_FAILED','BACKEND_STOP_FAILED','BACKEND_UNAVAILABLE']
  assert.equal(new Set(codes.map(code=>startupFailure(code).title)).size,codes.length)
  for(const code of codes){ const result=startupFailure(code);assert.equal(result.code,code);assert.ok(code==='BACKEND_PROTOCOL_ERROR'?result.action===null:result.action.length>0) }
  assert.match(startupFailure('BACKEND_EXITED').action,/진단 코드 전달/)
})
test('unknown diagnostics never reflect arbitrary paths, secrets or inherited keys', () => {
  for(const code of [null,'C:\\private\\secret','constructor','__proto__','toString']){
    const result=startupFailure(code)
    assert.equal(result.code,'BACKEND_UNAVAILABLE')
    assert.ok(!JSON.stringify(result).includes('secret'))
  }
})

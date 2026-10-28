import { test } from 'node:test'
import assert from 'node:assert/strict'
import { join } from 'node:path'
import { backendLaunch } from '../src/main/backend-launch.ts'

test('packaged backend uses only bundled Python and app resources, ignoring development override', () => {
  const launch = backendLaunch({isPackaged:true,resourcesPath:join('설치 경로','resources'),appPath:'app.asar',platform:'win32',pythonExecutable:'untrusted-python'})
  assert.equal(launch.command,join('설치 경로','resources','backend','python','python.exe'))
  assert.equal(launch.cwd,join('설치 경로','resources','backend','app'))
  assert.deepEqual(launch.args,['-B','-X','utf8','-m','api'])
})

test('development backend keeps its explicit interpreter and source location', () => {
  const launch = backendLaunch({isPackaged:false,resourcesPath:'unused',appPath:join('repo','frontend'),platform:'win32',pythonExecutable:'dev-python'})
  assert.equal(launch.command,'dev-python')
  assert.equal(launch.cwd,join('repo','backend'))
})

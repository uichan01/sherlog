// Run the actual Windows package with no Python/Node directories in its PATH.
const { _electron: electron, expect } = require('@playwright/test')
const { mkdtempSync, mkdirSync, writeFileSync, rmSync, cpSync } = require('node:fs')
const { join, resolve, dirname } = require('node:path')
const { spawnSync } = require('node:child_process')
const assert = require('node:assert/strict')
let executable = resolve(process.env.SHERLOG_PACKAGED_EXECUTABLE || 'release/win-unpacked/SHERLOG.exe')
const testRoot=resolve('../.build/tests');mkdirSync(testRoot,{recursive:true})
const directory = mkdtempSync(join(testRoot, '설치 앱 검증 '))
if (process.env.SHERLOG_TEST_COPY_PACKAGE === '1') {
  const copied=join(directory,'한글 설치 폴더')
  cpSync(dirname(executable),copied,{recursive:true})
  executable=join(copied,'SHERLOG.exe')
}
const userData = join(directory, '사용자 데이터')
const poison = join(directory, 'external-python'); mkdirSync(poison)
writeFileSync(join(poison, 'fastapi.py'), 'raise RuntimeError("external Python was imported")\n')
const env = {...process.env, PATH:join(process.env.SystemRoot, 'System32'), PYTHONPATH:poison, PYTHONHOME:poison,
  SHERLOG_PYTHON_EXECUTABLE:join(poison,'missing-python.exe'), ELECTRON_RENDERER_URL:'http://127.0.0.1:1'}
delete env.ELECTRON_RUN_AS_NODE
let desktop
;(async()=>{
  desktop=await electron.launch({executablePath:executable,args:['--user-data-dir='+userData],env})
  assert.equal(await desktop.evaluate(({app})=>app.isPackaged),true)
  const page=await desktop.firstWindow()
  await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
  assert.equal((await page.evaluate(()=>window.sherlog.backend.getHealth({}))).ok,true)
  const day=join(directory,'더미 로그','20261006');mkdirSync(day,{recursive:true})
  for (const kind of ['sequence','submodule']) writeFileSync(join(day,kind+'.log'),'ts=2026-10-06 18:00:00|OK A\n')
  const initial=await page.evaluate(()=>window.sherlog.backend.getSettings({}))
  const body={...initial.data,retention_count:29,modules:[{pm:'Module1',root:{path_template:join(directory,'더미 로그','{날짜}'),source_type:'SYNTHETIC',masking_scope:'synthetic'},default_profile_version:null,default_baselines:[]}],default_pm:'Module1'}
  const saved=await page.evaluate(input=>window.sherlog.backend.replaceSettings(input),{body,if_match:initial.etag})
  assert.equal(saved.ok,true,JSON.stringify(saved))
  const files=await page.evaluate(()=>window.sherlog.backend.listCatalogFiles({query:{pm:'Module1',target_date:'20261006'}}))
  assert.equal(files.data.total_files,2)
  const profile={name:'packaged-synthetic',version:1,status:'draft',source:'manual',log_types:['sequence','submodule','alarm'].map(log_type=>({log_type,file_patterns:['^'+log_type+'[.]log$'],header:{regex:'^ts=(?P<ts>[^|]+)[|]',ts_format:'%Y-%m-%d %H:%M:%S'},rules:[{id:'ok',regex:'^OK (?P<value>[A-Za-z0-9]+)$',template:'OK <*>',event_type:'info'}]}))}
  const created=await page.evaluate(profile=>window.sherlog.backend.createProfile({body:{profile}}),profile)
  assert.equal(created.ok,true,JSON.stringify(created))
  const validation=await page.evaluate(input=>window.sherlog.backend.validateProfile(input),{query:{profile_version:created.data.profile_version},if_match:created.etag,body:{selection:{pm:'Module1',target_date:'20261006'},allow_alarm_unavailable:true}})
  assert.ok(validation.ok && validation.data.report.can_proceed,JSON.stringify(validation))
  assert.equal((await page.evaluate(()=>window.sherlog.backend.restart())).state,'ready')
  assert.equal((await page.evaluate(()=>window.sherlog.backend.getSettings({}))).data.retention_count,29)
  await desktop.close();desktop=null
  const python=join(dirname(executable),'resources','backend','python','python.exe')
  const lock=spawnSync(python,['-B','-X','utf8','-c','from pathlib import Path; from storage import Database,DatabaseSettings; import sys; db=Database(DatabaseSettings(Path(sys.argv[1]))); db.open(); db.close()',join(userData,'results')],{env,encoding:'utf8',windowsHide:true})
  assert.equal(lock.status,0,lock.stderr)
  desktop=await electron.launch({executablePath:executable,args:['--user-data-dir='+userData],env})
  const reopened=await desktop.firstWindow()
  await expect.poll(()=>reopened.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
  assert.equal((await reopened.evaluate(()=>window.sherlog.backend.getSettings({}))).data.retention_count,29)
  console.log('PASS: packaged Electron + bundled Python, isolated PATH/PYTHONHOME/PYTHONPATH, Korean data paths, catalog, DATA spawn, restart, shutdown lock release and persistence')
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{
  await desktop?.close()
  rmSync(directory,{recursive:true,force:true})
})

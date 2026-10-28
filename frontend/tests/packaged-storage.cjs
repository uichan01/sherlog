// Windows package storage boundaries. Only generated .build/tests paths are changed.
const {_electron:electron,expect}=require('@playwright/test')
const {mkdtempSync,mkdirSync,writeFileSync,readFileSync,rmSync,cpSync,openSync,closeSync}=require('node:fs')
const {join,resolve,dirname}=require('node:path')
const {execFileSync,spawnSync}=require('node:child_process')
const {createHash}=require('node:crypto')
const assert=require('node:assert/strict')
if(process.platform!=='win32') throw new Error('This test requires actual Windows ACL and NSIS.')
const root=resolve('../.build/tests');mkdirSync(root,{recursive:true})
const directory=mkdtempSync(join(root,'storage 경계 '))
const original=resolve('release/win-unpacked/SHERLOG.exe')
const setup=resolve('release/SHERLOG-0.1.0-win-x64-setup.exe')
const previousSetup=process.env.SHERLOG_PREVIOUS_INSTALLER ? resolve(process.env.SHERLOG_PREVIOUS_INSTALLER) : setup
const expectedRuntime=require('../../deploy/windows/python-runtime.json').version
const env={...process.env,PATH:join(process.env.SystemRoot,'System32')};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
const hash=path=>createHash('sha256').update(readFileSync(path)).digest('hex')
const ps=join(process.env.SystemRoot,'System32','WindowsPowerShell','v1.0','powershell.exe')
const installed=join(directory,'설치 경로')
const userData=join(directory,'사용자 결과')
let desktop,aclPath,sid,installationOwned=false
function installer(action,path=setup){execFileSync(ps,['-NoProfile','-ExecutionPolicy','Bypass','-File',resolve('tests/installer-action.ps1'),'-Action',action,'-Target',installed,'-Installer',path],{stdio:'inherit',windowsHide:true,timeout:90000})}
function installedVersion(){return execFileSync(join(installed,'resources','backend','python','python.exe'),['-B','-c','import platform;print(platform.python_version())'],{encoding:'utf8',windowsHide:true}).trim()}
async function launch(executable=original,data=userData){
  desktop=await electron.launch({executablePath:executable,args:['--user-data-dir='+data],env})
  return desktop.firstWindow()
}
async function ready(page){await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})}
async function close(){await desktop?.close();desktop=null}
function fixture(code,folder){
  const python=join(dirname(original),'resources','backend','python','python.exe')
  const result=spawnSync(python,['-B','-X','utf8','-c',code,folder],{encoding:'utf8',windowsHide:true,env})
  assert.equal(result.status,0,result.stderr)
}
;(async()=>{
  // Deny writes, additions and deletion to a private copy, retaining read/execute.
  aclPath=join(directory,'읽기 전용 설치');cpSync(dirname(original),aclPath,{recursive:true})
  sid=execFileSync('whoami.exe',['/user','/fo','csv','/nh'],{encoding:'utf8',windowsHide:true}).match(/S-1-5-21-[0-9-]+/)[0]
  execFileSync('icacls.exe',[aclPath,'/deny',`*${sid}:(OI)(CI)(WD,AD,WEA,WA,DE,DC)`],{stdio:'pipe',windowsHide:true})
  const denied=error=>['EACCES','EPERM'].includes(error.code)
  assert.throws(()=>writeFileSync(join(aclPath,'must-not-write.txt'),'blocked'),denied)
  assert.throws(()=>{const fd=openSync(join(aclPath,'resources','backend','manifest.json'),'r+');closeSync(fd)},denied)
  execFileSync(process.execPath,[resolve('tests/packaged-backend.cjs')],{env:{...process.env,SHERLOG_PACKAGED_EXECUTABLE:join(aclPath,'SHERLOG.exe'),SHERLOG_TEST_COPY_PACKAGE:'0'},stdio:'inherit',windowsHide:true,timeout:90000})
  execFileSync('icacls.exe',[aclPath,'/remove:d',`*${sid}`,'/t','/c'],{stdio:'pipe',windowsHide:true});aclPath=null
  console.log('PASS: actual deny-write installation ACL, API/settings/catalog/DATA workers remain usable')

  // Reinstall the same PoC package: real NSIS replacement and retained schema.
  installer('install',previousSetup);installationOwned=true
  const previousRuntime=installedVersion()
  let page=await launch(join(installed,'SHERLOG.exe'));await ready(page)
  const initial=await page.evaluate(()=>window.sherlog.backend.getSettings({}))
  const saved=await page.evaluate(value=>window.sherlog.backend.replaceSettings({body:{...value.data,retention_count:37},if_match:value.etag}),initial)
  assert.equal(saved.ok,true,JSON.stringify(saved));await close()
  page=await launch(join(installed,'SHERLOG.exe'));await ready(page)
  const profile={name:'upgrade-synthetic',version:1,status:'draft',source:'manual',log_types:['sequence','submodule','alarm'].map(log_type=>({log_type,file_patterns:['^'+log_type+'[.]log$'],header:{regex:'^ts=(?P<ts>[^|]+)[|]',ts_format:'%Y-%m-%d %H:%M:%S'},rules:[{id:'ok',regex:'^OK (?P<value>[A-Za-z0-9]+)$',template:'OK <*>',event_type:'info'}]}))}
  const created=await page.evaluate(profile=>window.sherlog.backend.createProfile({body:{profile}}),profile)
  assert.equal(created.ok,true,JSON.stringify(created));await close()
  const resultDir=join(userData,'results')
  const database=join(resultDir,'sherlog.db'),settings=join(resultDir,'sherlog-settings.json')
  fixture('from pathlib import Path; import sys; from storage import Database,DatabaseSettings; db=Database(DatabaseSettings(Path(sys.argv[1]))); db.open(); db.close()',resultDir)
  const before={db:hash(database),settings:hash(settings)}
  installer('update')
  assert.equal(installedVersion(),expectedRuntime)
  assert.equal(hash(database),before.db);assert.equal(hash(settings),before.settings)
  page=await launch(join(installed,'SHERLOG.exe'));await ready(page)
  assert.equal((await page.evaluate(()=>window.sherlog.backend.getSettings({}))).data.retention_count,37)
  assert.equal((await page.evaluate(()=>window.sherlog.backend.getHealth({}))).ok,true);await close()
  page=await launch(join(installed,'SHERLOG.exe'));await ready(page)
  const restored=await page.evaluate(profile_version=>window.sherlog.backend.getProfile({query:{profile_version}}),created.data.profile_version)
  assert.equal(restored.ok,true,JSON.stringify(restored));assert.deepEqual(restored.data.profile,created.data.profile);await close()
  const terminal={db:hash(database),settings:hash(settings)}
  installer('uninstall');installationOwned=false
  assert.equal(hash(database),terminal.db);assert.equal(hash(settings),terminal.settings)
  console.log(`PASS: NSIS runtime ${previousRuntime} -> ${expectedRuntime} and uninstall preserve selected DB/settings/profile; reopened retention=37`)

  // Unsupported versions and corrupt databases must remain byte-for-byte intact.
  for(const [name,prepare] of [
    ['unsupported',"import sqlite3,sys; from pathlib import Path; p=Path(sys.argv[1]);p.mkdir(parents=True); db=sqlite3.connect(p/'sherlog.db');db.execute('PRAGMA user_version=999');db.close()"],
    ['corrupt',"import sys; from pathlib import Path; p=Path(sys.argv[1]);p.mkdir(parents=True);(p/'sherlog.db').write_bytes(b'synthetic invalid database')"]]){
    const data=join(directory,name),results=join(data,'results');fixture(prepare,results)
    const db=join(results,'sherlog.db'),digest=hash(db)
    page=await launch(original,data)
    await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'failed'})
    await expect(page.getByRole('alert')).toContainText('백엔드 연결에 실패했어요')
    assert.equal((await page.evaluate(()=>window.sherlog.backend.getHealth({}))).error.code,'BACKEND_NOT_READY')
    await close();assert.equal(hash(db),digest)
  }
  console.log('PASS: unsupported/corrupt DBs fail visibly without reinitializing stored bytes')
  const deniedData=join(directory,'쓰기 금지 결과'),deniedResults=join(deniedData,'results')
  fixture('from pathlib import Path; import sys; from storage import Database,DatabaseSettings; db=Database(DatabaseSettings(Path(sys.argv[1]))); db.open(); db.close()',deniedResults)
  const deniedDatabase=join(deniedResults,'sherlog.db'),beforeDenied=hash(deniedDatabase)
  aclPath=deniedResults
  execFileSync('icacls.exe',[aclPath,'/deny',`*${sid}:(OI)(CI)(WD,AD,WEA,WA,DE,DC)`],{stdio:'pipe',windowsHide:true})
  assert.throws(()=>writeFileSync(join(aclPath,'must-not-write.txt'),'blocked'),denied)
  page=await launch(original,deniedData)
  await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'failed'})
  await expect(page.getByRole('alert')).toContainText('백엔드 연결에 실패했어요')
  await close();assert.equal(hash(deniedDatabase),beforeDenied)
  execFileSync('icacls.exe',[aclPath,'/remove:d',`*${sid}`,'/t','/c'],{stdio:'pipe',windowsHide:true});aclPath=null
  console.log('PASS: actual deny-write result ACL fails visibly and preserves the existing DB')
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{
  await close()
  if(aclPath) execFileSync('icacls.exe',[aclPath,'/remove:d',`*${sid}`,'/t','/c'],{stdio:'pipe',windowsHide:true})
  if(installationOwned) installer('uninstall')
  rmSync(directory,{recursive:true,force:true})
})

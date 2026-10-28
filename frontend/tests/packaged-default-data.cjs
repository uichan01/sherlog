// Exercise the real default userData on the current, non-elevated Windows account.
// Refuse existing app data/installations; remove only paths created by this run.
const {_electron:electron,expect}=require('@playwright/test')
const {existsSync,mkdirSync,mkdtempSync,rmSync,readFileSync}=require('node:fs')
const {join,resolve,dirname}=require('node:path')
const {execFileSync}=require('node:child_process')
const {createHash}=require('node:crypto')
const assert=require('node:assert/strict')
if(process.platform!=='win32') throw new Error('Actual Windows is required.')
const ps=join(process.env.SystemRoot,'System32','WindowsPowerShell','v1.0','powershell.exe')
const elevated=execFileSync(ps,['-NoProfile','-Command','([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)'],{encoding:'utf8',windowsHide:true}).trim()
assert.equal(elevated,'False','Run with a non-elevated user token.')
const roaming=execFileSync(ps,['-NoProfile','-Command',"[Environment]::GetFolderPath('ApplicationData')"],{encoding:'utf8',windowsHide:true}).trim()
assert.ok(roaming)
const names=[require('../package.json').name,require('../package.json').build.productName]
const candidates=[...new Set(names.map(name=>resolve(roaming,name)))]
for(const candidate of candidates) assert.equal(existsSync(candidate),false,'Preserve existing user data: '+candidate)
const root=resolve('../.build/tests');mkdirSync(root,{recursive:true})
const directory=mkdtempSync(join(root,'default-data ')),target=join(directory,'app')
const setup=resolve('release/SHERLOG-0.1.0-win-x64-setup.exe')
const hash=path=>createHash('sha256').update(readFileSync(path)).digest('hex')
const env={...process.env,PATH:join(process.env.SystemRoot,'System32')}
delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let desktop,ownedData,installed=false
function installer(action){execFileSync(ps,['-NoProfile','-ExecutionPolicy','Bypass','-File',resolve('tests/installer-action.ps1'),'-Action',action,'-Target',target,'-Installer',setup],{stdio:'inherit',windowsHide:true,timeout:90000})}
async function close(){await desktop?.close();desktop=null}
async function launch(){
  desktop=await electron.launch({executablePath:join(target,'SHERLOG.exe'),args:[],env})
  const paths=await desktop.evaluate(({app})=>({packaged:app.isPackaged,name:app.getName(),appData:app.getPath('appData'),userData:app.getPath('userData')}))
  assert.ok(candidates.includes(resolve(paths.userData)),'Unexpected default userData: '+paths.userData)
  ownedData=resolve(paths.userData)
  assert.equal(paths.packaged,true)
  assert.equal(ownedData,resolve(paths.appData,paths.name))
  const page=await desktop.firstWindow()
  await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
  return page
}
;(async()=>{
  installer('install');installed=true
  let page=await launch()
  assert.equal(existsSync(join(ownedData,'results','sherlog.db')),true)
  const value=await page.evaluate(()=>window.sherlog.backend.getSettings({}))
  const saved=await page.evaluate(value=>window.sherlog.backend.replaceSettings({body:{...value.data,retention_count:43},if_match:value.etag}),value)
  assert.equal(saved.ok,true,JSON.stringify(saved))
  assert.equal((await page.evaluate(()=>window.sherlog.backend.restart())).state,'ready')
  await close()
  page=await launch()
  assert.equal((await page.evaluate(()=>window.sherlog.backend.getSettings({}))).data.retention_count,43)
  assert.equal((await page.evaluate(()=>window.sherlog.backend.getHealth({}))).ok,true)
  await close()
  const python=join(target,'resources','backend','python','python.exe')
  execFileSync(python,['-B','-X','utf8','-c','import sys;from pathlib import Path;from storage import Database,DatabaseSettings;db=Database(DatabaseSettings(Path(sys.argv[1])));db.open();db.close()',join(ownedData,'results')],{env,windowsHide:true})
  const db=join(ownedData,'results','sherlog.db'),settings=join(ownedData,'results','sherlog-settings.json')
  const before=[hash(db),hash(settings)]
  installer('uninstall');installed=false
  assert.deepEqual([hash(db),hash(settings)],before)
  console.log('PASS: non-elevated current user, actual default userData without path override, NSIS install/health/restart/persistence/uninstall preservation')
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{
  await close()
  if(installed) installer('uninstall')
  if(ownedData){
    assert.ok(candidates.includes(ownedData) && dirname(ownedData).toLowerCase()===resolve(roaming).toLowerCase())
    rmSync(ownedData,{recursive:true,force:true})
  }
  assert.ok(resolve(directory).startsWith(root+'\\'))
  rmSync(directory,{recursive:true,force:true})
})

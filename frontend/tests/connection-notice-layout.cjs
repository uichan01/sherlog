// Real Electron and only its owned Python process; isolated synthetic logs/userData, no AI.
const {_electron:electron,expect}=require('@playwright/test')
const {analysisMenu}=require('./menu-helper.cjs')
const {resolve,join}=require('node:path')
const {mkdirSync,mkdtempSync,writeFileSync}=require('node:fs')
const {execFileSync}=require('node:child_process')
const root=resolve(__dirname,'..'),out=join(root,'test-results'),directory=mkdtempSync(join(out,'connection-notice-')),userData=join(directory,'userData'),logs=join(directory,'logs'),date='20261109'
mkdirSync(join(logs,date),{recursive:true})
writeFileSync(join(logs,date,'sequence_09.log'),'[2026/11/09 10:00:00.000][Module1] [FUNC_FNC_PROC] ===> Run PROCESS TEST_RCP_01 mode.\n')
writeFileSync(join(logs,date,'Submodule1_09.log'),'[2026/11/09 10:00:00.000][Module1] [Submodule1] ===> Run FUNCTION1 mode.\n')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:resolve(root,'../.build/windows/dev-python/python.exe')};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app,page
const notice=()=>page.getByRole('alert',{name:'분석 엔진 연결',exact:true})
async function stopOwnedBackend(){
 const owner=await app.evaluate(()=>process.pid)
 const ids=JSON.parse(execFileSync('powershell.exe',['-NoProfile','-Command',"@(Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq "+owner+" -and $_.Name -like 'python*.exe' } | Select-Object -ExpandProperty ProcessId) | ConvertTo-Json -Compress"],{encoding:'utf8'}))
 const children=Array.isArray(ids)?ids:[ids];expect(children.length).toBeGreaterThan(0)
 for(const id of children)process.kill(id)
 await expect(notice()).toBeVisible({timeout:15000})
}
async function retry(){await notice().getByRole('button',{name:'다시 연결',exact:true}).click();await expect(page.locator('.backend-connection-notice')).toHaveCount(0,{timeout:25000});await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus())).toMatchObject({state:'ready'})}
async function navigate(label){await (await analysisMenu(page)).getByRole('button',{name:label,exact:true}).click()}
;(async()=>{
 app=await electron.launch({args:[root,'--user-data-dir='+userData],env});page=await app.firstWindow();page.setDefaultTimeout(15000);await page.setViewportSize({width:1366,height:768})
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 const saved=await page.evaluate(async rootPath=>{const api=window.sherlog.backend,s=await api.getSettings({});if(!s.ok)throw Error('Settings unavailable');return api.replaceSettings({if_match:s.etag,body:{...s.data,modules:[{module_id:null,equipment_id:'NOTICE-TEST',pm:'Module1',aliases:[],root:{path_template:rootPath,source_type:'SYNTHETIC',masking_scope:'synthetic only'},default_profile_version:null,default_baselines:[]}]}})},join(logs,'{날짜}'))
 expect(saved.ok).toBe(true);await page.reload();await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus())).toMatchObject({state:'ready'})
 await navigate('분석 설정');const settings=page.locator('.settings-main');await settings.getByRole('tab',{name:'분석 기본값',exact:true}).click()
 const count=settings.getByRole('spinbutton',{name:'보관할 분석 결과 수',exact:true});await count.fill('77')
 const save=settings.getByRole('button',{name:'설정 저장',exact:true});await expect(save).toBeEnabled()
 await stopOwnedBackend();await expect(page.locator('.page-connection-slot .backend-connection-notice')).toBeVisible();await save.click({trial:true})
 const bounds=await notice().boundingBox(),bar=await save.boundingBox();expect(bounds.y+bounds.height).toBeLessThan(bar.y)
 await notice().getByText('해결 방법과 진단 코드',{exact:true}).click();await save.click({trial:true})
 for(const theme of ['light','dark']){await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);await page.screenshot({path:join(directory,'settings-'+theme+'.png')})}
 await retry();await expect(count).toHaveValue('77')
 await settings.getByRole('button',{name:'되돌리기',exact:true}).click()
 await navigate('모듈 비교');await stopOwnedBackend();await expect(page.locator('.page-connection-slot .backend-connection-notice')).toBeVisible();expect(await notice().evaluate(n=>getComputedStyle(n).position)).toBe('static');await page.screenshot({path:join(directory,'module-comparison.png')});await retry()
 await navigate('홈');await page.getByRole('button',{name:'새 분석 시작',exact:true}).click();const wizard=page.getByRole('dialog',{name:'새 분석',exact:true})
 const day=wizard.getByRole('button',{name:/2026\/11\/09 날짜 폴더 있음/});await day.click();await wizard.getByRole('button',{name:'다음 · 파싱 기준',exact:true}).click();await expect(wizard.locator('.backend-profile-main')).toBeVisible()
 await stopOwnedBackend();await expect(wizard.locator('.wizard-connection-slot .backend-connection-notice')).toBeVisible();await expect(page.locator('.page-connection-slot .backend-connection-notice')).toHaveCount(0)
 await notice().getByRole('button',{name:'다시 연결',exact:true}).click({trial:true});await expect(wizard.locator('.wizard-body')).toBeVisible()
 for(const size of [{width:1366,height:768},{width:1920,height:1080}]){await page.setViewportSize(size);const layout=await wizard.evaluate(n=>{const notice=n.querySelector('.backend-connection-notice').getBoundingClientRect(),steps=n.querySelector('.wizard-steps').getBoundingClientRect(),body=n.querySelector('.wizard-body').getBoundingClientRect(),footer=n.querySelector('.wizard-actions').getBoundingClientRect();return {stepsBottom:steps.bottom,top:notice.top,bottom:notice.bottom,bodyTop:body.top,bodyHeight:body.height,footerTop:footer.top}});expect(layout.top).toBeGreaterThanOrEqual(layout.stepsBottom);expect(layout.bottom).toBeLessThanOrEqual(layout.bodyTop);expect(layout.bodyHeight).toBeGreaterThan(120);expect(layout.bottom).toBeLessThan(layout.footerTop)}
 await page.setViewportSize({width:1366,height:768});for(const theme of ['light','dark']){await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);await page.screenshot({path:join(directory,'wizard-'+theme+'.png')})}
 await wizard.getByRole('button',{name:'분석 창 닫기',exact:true}).click();await page.getByRole('dialog',{name:'분석 작성 닫기',exact:true}).getByRole('button',{name:'임시 저장',exact:true}).click()
 await expect(page.locator('.page-connection-slot .backend-connection-notice')).toBeVisible();await expect(page.locator('.backend-connection-notice')).toHaveCount(1)
 await page.getByRole('button',{name:/^임시 보관함/}).click();await page.getByRole('button',{name:'이어 작성',exact:true}).click()
 await expect(wizard.locator('.wizard-connection-slot .backend-connection-notice')).toBeVisible();await expect(page.locator('.backend-connection-notice')).toHaveCount(1);await expect(wizard.locator('.backend-profile-main')).toBeVisible()
 const reconnect=notice().getByRole('button',{name:'다시 연결',exact:true});await reconnect.focus();await page.keyboard.press('Tab');expect(await page.evaluate(()=>Boolean(document.activeElement.closest('.analysis-wizard')))).toBe(true)
 await reconnect.focus();await page.keyboard.press('Enter');await expect(page.locator('.backend-connection-notice')).toHaveCount(0,{timeout:25000});await expect(wizard.locator('.wizard-steps [aria-current="step"]')).toBeFocused();await expect(wizard.locator('.backend-profile-main')).toBeVisible()
 console.log('PASS: real owned backend exit/restart; settings controls unobscured; module comparison; parsing-step inline notice; keyboard retry/focus; 1366/1920 light/dark');console.log(directory)
})().catch(async e=>{console.error(e);console.log(directory);if(page)await page.screenshot({path:join(directory,'failure.png')}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close()})

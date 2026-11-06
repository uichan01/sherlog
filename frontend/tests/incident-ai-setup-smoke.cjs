// Real encrypted settings/backend/result fixture. Only createAnalysis is stubbed
// at the Electron IPC boundary to prove handoff without calling an external model.
const {_electron,expect}=require('@playwright/test')
const {resolve,join}=require('node:path'),{mkdtempSync,mkdirSync,writeFileSync}=require('node:fs'),{spawnSync}=require('node:child_process')
const root=resolve(__dirname,'..'),out=join(root,'test-results');mkdirSync(out,{recursive:true})
const directory=mkdtempSync(join(out,'incident-ai-setup-')),userData=join(directory,'userData'),python=process.env.SHERLOG_PYTHON_EXECUTABLE
const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app,page
async function launch(){app=await _electron.launch({args:[root,'--user-data-dir='+userData],env});page=await app.firstWindow();page.setDefaultTimeout(25000);await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})}
;(async()=>{
 await launch();const settings=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(settings.ok).toBe(true);await app.close();app=null
 const seed=spawnSync(python,['-B','-X','utf8',join(__dirname,'seed-result-followup.py')],{input:JSON.stringify({results:settings.data.result_directory,logs:join(directory,'logs')}),encoding:'utf8',windowsHide:true});if(seed.status!==0)throw Error(seed.stderr)
 await launch()
 await app.evaluate(({ipcMain})=>{globalThis.inlineAnalysisCalls=[];ipcMain.removeHandler('sherlog:backend:createAnalysis');ipcMain.handle('sherlog:backend:createAnalysis',(_event,input)=>{globalThis.inlineAnalysisCalls.push(input);return {ok:false,status:503,error:{code:'AI_UNAVAILABLE',message:'Synthetic failure; no provider request',request_id:'inline-setup-test',details:[],retryable:true}}})})
 // Visit settings before saving elsewhere, keeping its blank form mounted.
 await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click();await page.getByRole('tab',{name:'AI 접속',exact:true}).click();await expect(page.getByRole('region',{name:'AI 사용',exact:true})).toHaveCount(0)
 const settingsPage=page.locator('[data-analysis-page="settings"]');await settingsPage.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'홈',exact:true}).click()
 await page.getByRole('button',{name:'synthetic-result-job 결과 보기',exact:true}).click();await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'이상 분석',exact:true}).click()
 const incidents=page.getByRole('region',{name:'실제 이상 분석',exact:true}),request=incidents.getByRole('button',{name:'AI 해석 요청',exact:true})
 await expect(request).toBeEnabled();const selected=await incidents.locator('.actual-incident-list button[aria-pressed="true"]').textContent();await request.click()
 const setup=page.getByRole('dialog',{name:'AI 접속 설정',exact:true}),next=setup.getByRole('button',{name:'AI 해석 요청 계속',exact:true})
 await expect(setup).toBeVisible();await expect(setup.getByRole('checkbox')).toHaveCount(0);await expect(next).toBeDisabled();expect(await app.evaluate(()=>globalThis.inlineAnalysisCalls.length)).toBe(0)
 await setup.getByRole('button',{name:'닫기',exact:true}).last().click();await expect(incidents.locator('.actual-incident-list button[aria-pressed="true"]')).toHaveText(selected);await expect(request).toBeFocused()
 await request.click();await setup.getByRole('textbox',{name:'AI 접속 주소',exact:true}).fill('http://127.0.0.1:9/v1');await setup.getByRole('textbox',{name:'AI 모델 이름',exact:true}).fill('gpt-4o-mini');await setup.getByRole('button',{name:'저장하고 엔진 재시작',exact:true}).click();await page.getByRole('dialog',{name:'AI 접속 설정 저장',exact:true}).getByRole('button',{name:'저장하고 재시작',exact:true}).click();await expect(next).toBeEnabled({timeout:30000});expect(await app.evaluate(()=>globalThis.inlineAnalysisCalls.length)).toBe(0)
 await next.click();await expect(setup).not.toBeVisible();await expect(incidents.getByRole('alert')).toContainText('AI 서버 응답을 받지 못함');expect(await app.evaluate(()=>globalThis.inlineAnalysisCalls.length)).toBe(1);await expect(incidents.locator('.actual-incident-list button[aria-pressed="true"]')).toHaveText(selected)
 await request.click();await expect.poll(()=>app.evaluate(()=>globalThis.inlineAnalysisCalls.length)).toBe(2);await expect(setup).not.toBeVisible()
 await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click();await expect(settingsPage.getByRole('textbox',{name:'AI 접속 주소',exact:true})).toHaveValue('http://127.0.0.1:9/v1');await expect(settingsPage.getByRole('textbox',{name:'AI 모델 이름',exact:true})).toHaveValue('gpt-4o-mini')
 writeFileSync(join(out,'incident-ai-setup-smoke.json'),JSON.stringify({directory,passed:['missing connection opens setup without submitting analysis','cancel keeps selected incident and restores focus','encrypted save/restart then explicit continue submits once','configured connection submits directly','already-mounted settings form refreshed; no AI switch'],limits:['createAnalysis IPC response simulated; actual provider behavior tested in BE tests','synthetic logs/settings only; no external model call']},null,2));console.log('PASS incident inline setup, encrypted save, selection/focus and request handoff; no model call.')
})().catch(async error=>{console.error(error);await page?.screenshot({path:join(out,'incident-ai-setup-error.png')}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close()})

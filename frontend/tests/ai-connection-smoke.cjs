// Real Electron / OS safeStorage / owned Python. Synthetic connection values only; never calls an LLM.
const { _electron:electron,expect }=require('@playwright/test')
const { selectOption }=require('./select-helper.cjs')
const { resolve,join }=require('node:path')
const { mkdirSync,mkdtempSync,readFileSync,writeFileSync }=require('node:fs')
const root=resolve(__dirname,'..'),out=join(root,'test-results');mkdirSync(out,{recursive:true})
const directory=mkdtempSync(join(out,'ai-connection-')),userData=join(directory,'userData'),file=join(userData,'ai-connection.bin')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/dev-python/python.exe')};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
const secret='synthetic-test-secret-278'
let app,page
async function launch(){app=await electron.launch({args:[root,`--user-data-dir=${userData}`],env});page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000});await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})}
async function card(){await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click();await page.getByRole('tab',{name:'AI 접속',exact:true}).click();const panel=page.getByRole('region',{name:'AI 접속 설정',exact:true});await expect(panel.getByRole('button',{name:'저장하고 엔진 재시작',exact:true})).toBeEnabled();return panel}
async function save(panel){await panel.getByRole('button',{name:'저장하고 엔진 재시작',exact:true}).click();const dialog=page.getByRole('dialog',{name:'AI 접속 설정 저장',exact:true});await dialog.getByRole('button',{name:'저장하고 재시작',exact:true}).click()}
;(async()=>{
 await launch();let panel=await card()
 await panel.getByRole('textbox',{name:'AI 접속 주소',exact:true}).fill('https://example.invalid/v1')
 await panel.getByRole('textbox',{name:'AI 모델 이름',exact:true}).fill('gpt-4o')
 await selectOption(panel.getByRole('combobox',{name:'AI 인증 방식',exact:true}),'replace')
 await panel.getByLabel('새 AI API 키',{exact:true}).fill(secret)
 await panel.getByRole('button',{name:'저장하고 엔진 재시작',exact:true}).click()
 await page.getByRole('dialog',{name:'AI 접속 설정 저장',exact:true}).getByRole('button',{name:'취소',exact:true}).click()
 await expect(panel.getByRole('button',{name:'저장하고 엔진 재시작',exact:true})).toBeFocused()
 await expect(panel.getByLabel('새 AI API 키',{exact:true})).toHaveValue(secret)
 await save(panel)
 await expect(panel).toContainText('AI 접속 설정 저장 · 엔진 재시작됨',{timeout:30000})
 await expect(panel.getByLabel('새 AI API 키',{exact:true})).toHaveCount(0)
 const summary=await page.evaluate(()=>window.sherlog.aiConnection.read());expect(summary.ok).toBe(true);expect(summary.settings.hasKey).toBe(true);expect(JSON.stringify(summary)).not.toContain(secret)
 expect(readFileSync(file).includes(Buffer.from(secret))).toBe(false)
 const privateCheck=await app.evaluate(async({safeStorage,app})=>{const fs=process.getBuiltinModule('fs'),path=process.getBuiltinModule('path');const data=JSON.parse(safeStorage.decryptString(fs.readFileSync(path.join(app.getPath('userData'),'ai-connection.bin'))));return {keys:Object.keys(data).sort(),model:data.model,hasKey:Boolean(data.api_key)}})
 expect(privateCheck).toEqual({keys:['api_key','base_url','model'],model:'gpt-4o',hasKey:true})
 await page.screenshot({path:join(out,'AI_CONNECTION_SAVED.png'),fullPage:true})
 // Repeat launches read only redacted metadata, never populate the saved key in the renderer.
 await app.close();app=null;await launch();panel=await card()
 await expect(panel.getByRole('textbox',{name:'AI 접속 주소',exact:true})).toHaveValue('https://example.invalid/v1')
 await expect(panel).toContainText('API 키 저장됨')
 expect(await page.evaluate(()=>JSON.stringify(localStorage))).not.toContain(secret)
 const foreign=await app.evaluate(async({BrowserWindow,app})=>{const path=process.getBuiltinModule('path');const child=new BrowserWindow({show:false,webPreferences:{preload:path.join(app.getAppPath(),'out/preload/index.js'),contextIsolation:true,nodeIntegration:false,sandbox:true}});try{await child.loadFile(path.join(app.getAppPath(),'out/renderer/index.html'));return await child.webContents.executeJavaScript('window.sherlog.aiConnection.read()')}finally{child.destroy()}})
 expect(foreign).toEqual({ok:false,code:'CALLER_NOT_ALLOWED'})
 // Keeping a saved key while moving to remote HTTP is refused; existing encrypted settings remain.
 await panel.getByRole('textbox',{name:'AI 접속 주소',exact:true}).fill('http://10.1.1.1:8000/v1')
 await save(panel);await expect(panel.getByRole('alert')).toContainText('원격 HTTP 주소에는 API 키를 보내지 않음')
 expect((await page.evaluate(()=>window.sherlog.aiConnection.read())).settings.baseUrl).toBe('https://example.invalid/v1')
 await selectOption(panel.getByRole('combobox',{name:'AI 인증 방식',exact:true}),'remove')
 await save(panel);await expect(panel).toContainText('AI 접속 설정 저장 · 엔진 재시작됨',{timeout:30000})
 expect((await page.evaluate(()=>window.sherlog.aiConnection.read())).settings.hasKey).toBe(false)
 // Existing backend rule remains authoritative: invalid startup settings disable AI, not ordinary APIs.
 await app.evaluate(async({safeStorage,app})=>{const fs=process.getBuiltinModule('fs'),path=process.getBuiltinModule('path');fs.writeFileSync(path.join(app.getPath('userData'),'ai-connection.bin'),safeStorage.encryptString(JSON.stringify({base_url:'http://example.invalid/v1',model:'gpt-4o',api_key:'synthetic-test-invalid-key'})))})
 expect((await page.evaluate(()=>window.sherlog.backend.restart())).state).toBe('ready')
 expect((await page.evaluate(()=>window.sherlog.backend.getSettings({}))).ok).toBe(true)
 await page.getByRole('tab',{name:'분석 기본값',exact:true}).click();await page.getByRole('tab',{name:'AI 접속',exact:true}).click();await expect(panel).toContainText('저장된 접속값을 읽을 수 없음')
 await panel.getByRole('button',{name:'접속 설정 삭제',exact:true}).click();await page.getByRole('dialog',{name:'AI 접속 설정 삭제',exact:true}).getByRole('button',{name:'삭제하고 재시작',exact:true}).click()
 await expect(panel).toContainText('AI 접속 설정 삭제 · 엔진 재시작됨',{timeout:30000})
 // OS encryption unavailable is a refusal, not a plaintext fallback.
 await app.evaluate(({safeStorage})=>{globalThis.aiOriginalEncryption=safeStorage.isEncryptionAvailable;safeStorage.isEncryptionAvailable=()=>false})
 await page.getByRole('tab',{name:'분석 기본값',exact:true}).click();await page.getByRole('tab',{name:'AI 접속',exact:true}).click();await expect(panel).toContainText('암호화 저장 불가')
 await expect(panel.getByRole('button',{name:'저장하고 엔진 재시작',exact:true})).toBeDisabled()
 expect(await page.evaluate(()=>window.sherlog.aiConnection.save({baseUrl:'https://example.invalid',model:'gpt-4o',keyAction:'remove'}))).toEqual({ok:false,code:'ENCRYPTION_UNAVAILABLE'})
 await app.evaluate(({safeStorage})=>{safeStorage.isEncryptionAvailable=globalThis.aiOriginalEncryption})
 await page.getByRole('tab',{name:'분석 기본값',exact:true}).click();await page.getByRole('tab',{name:'AI 접속',exact:true}).click()
 await expect(panel.getByRole('button',{name:'저장하고 엔진 재시작',exact:true})).toBeEnabled()
 // Existing parent settings keyboard navigation and themes still work.
 await panel.getByRole('textbox',{name:'AI 접속 주소',exact:true}).focus();await page.keyboard.press('Tab');await expect(panel.getByRole('textbox',{name:'AI 모델 이름',exact:true})).toBeFocused()
 await page.evaluate(()=>{document.documentElement.dataset.theme='dark';localStorage.setItem('sherlog.theme','dark')})
 await page.screenshot({path:join(out,'AI_CONNECTION_DARK.png'),fullPage:true})
 writeFileSync(join(out,'ai-connection-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),directory,passed:['actual OS encrypted storage and redacted metadata','relaunch restoration with no returned key','foreign Electron window IPC rejection','saved key kept vs HTTP refusal; keyless HTTP success','invalid BE startup AI config leaves normal APIs ready','delete/restart','encryption unavailable refusal','keyboard and dark rendering'],limits:['synthetic connection values; no live LLM call','pending jobs/concurrency and file faults verified with unit doubles']},null,2))
 console.log('PASS: AI settings UI, OS encryption, restart/relaunch, redaction, foreign caller, HTTP rules and deletion')
})().catch(async error=>{console.error(error);await page?.screenshot({path:join(out,'AI_CONNECTION_FAILURE.png'),fullPage:true}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close()})

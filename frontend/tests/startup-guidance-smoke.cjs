const {_electron:electron,chromium,expect}=require('@playwright/test')
const {resolve,join}=require('node:path')
const {mkdtempSync,mkdirSync,writeFileSync}=require('node:fs')
const {spawn}=require('node:child_process')
const root=resolve(__dirname,'..'),output=join(root,'test-results');mkdirSync(output,{recursive:true})
const directory=mkdtempSync(join(output,'startup-guidance-'))
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/dev-python/python.exe')}
delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app,browser,server,page
async function launch(name,extra={}){app=await electron.launch({args:[root,`--user-data-dir=${join(directory,name)}`],env:{...env,...extra}});page=await app.firstWindow();await page.setViewportSize({width:1360,height:860});return page}
;(async()=>{
 await launch('fresh')
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 await expect(page.locator('.startup-guide')).toHaveCount(0)
 await expect(page.getByRole('button',{name:'사용 안내',exact:true})).toHaveText('?')
 await expect(page.locator('.backend-connection-notice')).toHaveCount(0)
 await page.getByRole('button',{name:'사용 안내',exact:true}).click()
 const help=page.getByRole('dialog',{name:'SHERLOG 시작하기',exact:true})
 await expect(help).toContainText('설비와 로그 경로 등록');await expect(help).not.toContainText('시연용 목업')
 await page.keyboard.press('Escape');await expect(help).not.toBeVisible();await expect(page.getByRole('button',{name:'사용 안내',exact:true})).toBeFocused()
 await page.getByRole('button',{name:'다크 테마로 전환',exact:true}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','dark')
 await page.screenshot({path:join(output,'startup-first-run-dark.png'),fullPage:true})
 await page.getByRole('button',{name:'라이트 테마로 전환',exact:true}).click()
 await page.screenshot({path:join(output,'startup-first-run-light.png'),fullPage:true})
 await page.getByRole('button',{name:'사용 안내',exact:true}).click();await page.getByRole('button',{name:'설비·로그 경로 등록',exact:true}).click();await expect(page.locator('.settings-main')).toBeVisible()
 // Save a synthetic module through the real settings API; no user data touched.
 const saved=await page.evaluate(async()=>{const api=window.sherlog.backend,initial=await api.getSettings({});return api.replaceSettings({if_match:initial.etag,body:{...initial.data,modules:[{module_id:null,equipment_id:'DEMO-EQ',pm:'PM1',aliases:[],root:{path_template:'C:\\Synthetic\\{날짜}\\PM1',source_type:'SYNTHETIC',masking_scope:'synthetic only'},default_profile_version:null,default_baselines:[]}]}})})
 expect(saved.ok).toBe(true)
 await page.reload();await expect(page.locator('.backend-connection-notice')).toHaveCount(0);await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus())).toMatchObject({state:'ready'})
 await expect(page.getByRole('heading',{name:'SHERLOG를 처음 사용하시나요?',exact:true})).toHaveCount(0)
 await page.getByRole('button',{name:'사용 안내',exact:true}).click();await expect(help).toBeVisible();await page.keyboard.press('Escape')
 await app.close();app=null
 await launch('failed',{SHERLOG_PYTHON_EXECUTABLE:join(directory,'missing-python.exe')})
 const notice=page.getByRole('alert',{name:'분석 엔진 연결',exact:true})
 await expect(notice).toContainText('분석 엔진 실행 실패',{timeout:25000})
 await notice.getByText('해결 방법과 진단 코드',{exact:true}).click();await expect(notice).toContainText('BACKEND_START_FAILED');await expect(notice).toContainText('보안 프로그램 차단 확인')
 await page.screenshot({path:join(output,'startup-failure.png'),fullPage:true})
 await notice.getByRole('button',{name:'다시 연결',exact:true}).click();await expect(notice).toContainText('분석 엔진 실행 실패')
 await app.close();app=null
 // Browser-only component harness: deferred replies exercise races without stopping a real backend.
 server=spawn(process.execPath,[join(root,'node_modules/vite/bin/vite.js'),'--config','vite.web.config.ts','--port','5199','--strictPort'],{cwd:root,env,stdio:'pipe'})
 let ready=false;for(let i=0;i<80;i++){try{if((await fetch('http://127.0.0.1:5199/')).ok){ready=true;break}}catch{}await new Promise(r=>setTimeout(r,100))}expect(ready).toBe(true)
 browser=await chromium.launch({channel:'chrome',headless:true});page=await browser.newPage();await page.goto('http://127.0.0.1:5199/')
 await page.getByRole('button',{name:'사용 안내',exact:true}).click();await expect(page.getByRole('dialog',{name:'SHERLOG 시작하기',exact:true})).toContainText('설비와 로그 경로 등록');await page.keyboard.press('Escape')
 await expect(page.locator('.backend-connection-notice')).toHaveCount(0)
 // Component-state injection verifies every diagnostic; actual process failures
 // and packaged-runtime recovery are separate checks, not inferred here.
 const failures=[['BACKEND_START_FAILED','분석 엔진 실행 실패'],['BACKEND_START_TIMEOUT','분석 엔진의 시작 시간이 초과됨'],['BACKEND_EXITED','분석 엔진이 종료됨'],['BACKEND_PROTOCOL_ERROR','분석 엔진의 시작 응답 읽기 실패'],['BACKEND_HEALTH_FAILED','분석 엔진의 준비 상태 확인 실패'],['BACKEND_STOP_FAILED','분석 엔진 종료 확인 실패'],['BACKEND_UNAVAILABLE','분석 엔진의 연결 상태 가져오기 실패']]
 for(const [state,code,title] of [['starting',null,''],['stopping',null,''],...failures.map(([code,title])=>['failed',code,title])]){
  await page.evaluate(async({root,state,code})=>{
   const {mountConnectionNotice}=await import('/@fs/'+root.replaceAll('\\','/')+'/tests/startup-harness.tsx')
   window.sherlog={backend:{getConnectionStatus:()=>Promise.resolve({state,code}),restart:()=>Promise.resolve({state:'ready',code:null})}}
   window.testRoot=mountConnectionNotice(()=>{})
  },{root,state,code})
  if(state!=='failed'){
   await expect(page.locator('.backend-connection-notice')).toHaveCount(0)
   await page.evaluate(()=>window.testRoot.unmount())
   continue
  }
  const diagnostic=page.getByRole('alert',{name:'분석 엔진 연결',exact:true})
  await expect(diagnostic).toContainText(title)
  const details=diagnostic.getByText('해결 방법과 진단 코드',{exact:true});await details.focus();await page.keyboard.press('Enter')
  await expect(diagnostic).toContainText('진단 코드: '+code);await expect(diagnostic.getByRole('button',{name:'다시 연결',exact:true})).toBeEnabled()
  for(const size of [{width:1366,height:768},{width:1920,height:1080}]){
   await page.setViewportSize(size)
   for(const theme of ['light','dark']){
    await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme)
    const layout=await diagnostic.evaluate(n=>({width:n.clientWidth,scroll:n.scrollWidth,left:n.getBoundingClientRect().left,right:n.getBoundingClientRect().right,top:n.getBoundingClientRect().top,bottom:n.getBoundingClientRect().bottom,viewport:innerWidth,height:innerHeight}))
    expect(layout.scroll).toBeLessThanOrEqual(layout.width+1);expect(layout.left).toBeGreaterThanOrEqual(0);expect(layout.right).toBeLessThanOrEqual(layout.viewport)
    expect(layout.top).toBeGreaterThanOrEqual(0);expect(layout.bottom).toBeLessThanOrEqual(layout.height)
    await page.screenshot({path:join(directory,`${code||state}-${size.width}-${theme}.png`)})
   }
  }
  await page.evaluate(()=>window.testRoot.unmount())
 }
 await page.evaluate(async(root)=>{
   const {mountConnectionNotice}=await import('/@fs/'+root.replaceAll('\\','/')+'/tests/startup-harness.tsx')
   window.calls=0;window.polls=0;window.recovered=0
   window.sherlog={backend:{getConnectionStatus:()=>{window.polls++;if(window.polls===1)return Promise.resolve({state:'failed',code:'BACKEND_EXITED'});return new Promise(resolve=>window.resolvePoll=resolve)},restart:()=>{window.calls++;return new Promise(resolve=>window.resolveRestart=resolve)}}}
   window.testRoot=mountConnectionNotice(()=>window.recovered++)
 },root)
 await expect(page.getByRole('alert',{name:'분석 엔진 연결'})).toContainText('분석 엔진이 종료됨')
 await expect.poll(()=>page.evaluate(()=>window.polls)).toBe(2)
 await page.getByRole('button',{name:'다시 연결',exact:true}).click()
 await page.evaluate(()=>{document.querySelector('.backend-connection-notice button').click();window.resolvePoll({state:'failed',code:'BACKEND_EXITED'})})
 await expect(page.locator('.backend-connection-notice[hidden]')).toHaveCount(1);expect(await page.locator('.backend-connection-notice button').isDisabled()).toBe(true);expect(await page.evaluate(()=>window.calls)).toBe(1)
 await page.evaluate(()=>window.resolveRestart({state:'ready',code:null}));await expect(page.locator('.backend-connection-notice')).toHaveCount(0);expect(await page.evaluate(()=>window.recovered)).toBe(1)
 await page.evaluate(()=>window.testRoot.unmount())
 await page.evaluate(async(root)=>{
   const {mountConnectionNotice}=await import('/@fs/'+root.replaceAll('\\','/')+'/tests/startup-harness.tsx')
   window.sherlog={backend:{getConnectionStatus:()=>Promise.reject(Error('private path')),restart:()=>Promise.reject(Error('private token'))}}
   window.testRoot=mountConnectionNotice(()=>window.recovered++)
 },root)
 await expect(page.getByRole('alert',{name:'분석 엔진 연결'})).toContainText('연결 상태 가져오기 실패')
 await page.getByRole('button',{name:'다시 연결',exact:true}).click();await expect(page.getByRole('alert',{name:'분석 엔진 연결'})).toContainText('연결 상태 가져오기 실패')
 await expect(page.locator('.backend-connection-notice')).not.toContainText('private')
 await page.evaluate(()=>window.testRoot.unmount())
 writeFileSync(join(output,'startup-guidance-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),directory,passed:['real Electron icon-only help; no inline guide','guide keyboard dismissal/focus and light/dark','real settings save and reload hide transient connection status','missing Python diagnostic and retry','browser mock disclosure and no false startup error','starting/stopping hidden; all seven failure diagnostics, keyboard details, 1366/1920 light/dark unclipped inline notice','deferred poll cannot overwrite retry; duplicate retry prevented']},null,2))
 console.log('PASS: startup guide, real Electron startup failure, themes, browser help and retry race guards')
})().catch(async error=>{console.error(error);if(page)await page.screenshot({path:join(output,'startup-guidance-error.png')}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close();await browser?.close();server?.kill()})

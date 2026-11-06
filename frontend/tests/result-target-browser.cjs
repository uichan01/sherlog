// Browser UI fault injection: fake replies are intentionally separate from real IPC smoke.
const {chromium,expect}=require('@playwright/test')
const {resolve,join}=require('node:path'),{spawn}=require('node:child_process'),{writeFileSync}=require('node:fs')
const root=resolve(__dirname,'..'),out=join(root,'test-results'),url='http://127.0.0.1:5214/'
let server,browser,page
;(async()=>{
  server=spawn(process.execPath,[join(root,'node_modules/vite/bin/vite.js'),'--config','vite.web.config.ts','--port','5214','--strictPort'],{cwd:root,stdio:'pipe',windowsHide:true})
  let ready=false;for(let i=0;i<80;i++){if(server.exitCode!==null)throw Error('Test server exited');try{if((await fetch(url)).ok){ready=true;break}}catch{}await new Promise(resolve=>setTimeout(resolve,100))}expect(ready).toBe(true)
  browser=await chromium.launch({channel:'chrome',headless:true});page=await browser.newPage({viewport:{width:1280,height:900}});await page.goto(url)
  await page.evaluate(async root=>{
    const {mount}=await import('/@fs/'+root.replaceAll('\\','/')+'/tests/result-target-harness.tsx')
    const current={job_id:'current',module_id:'m-a',equipment_id:'EQ-A',pm:'PM1',profile_version:'p-v1',target_date:'20261101',created_at:'2026-11-01T00:00:00Z',status:'completed',mode:'full',progress:100}
    const next={...current,job_id:'next',module_id:'m-b',equipment_id:'EQ-B',target_date:'20261102'}
    const ok=data=>({ok:true,status:200,data,etag:null}),bad=status=>({ok:false,status,error:{code:'SIMULATED',message:'simulated error'}})
    window.faults={list:1,get:404,delay:false,getCalls:0}
    window.unmountTarget=mount({getSettings:async()=>bad(503),listJobs:async()=>window.faults.list-- >0?bad(503):ok({items:[current,next],page:{next_cursor:null,previous_cursor:null,provisional:false}}),getJob:async()=>{window.faults.getCalls++;if(window.faults.delay)await new Promise(resolve=>window.finishTargetRead=resolve);return window.faults.get?bad(window.faults.get):ok(next)}},current)
  },root)
  const trigger=page.getByRole('button',{name:'다른 분석 보기',exact:true})
  await trigger.focus();await page.keyboard.press('Enter')
  let dialog=page.getByRole('dialog',{name:'다른 분석 결과 선택',exact:true})
  await expect(dialog.getByRole('heading',{name:'다른 분석 결과 선택',exact:true})).toBeFocused()
  await expect(dialog.getByRole('alert')).toContainText('분석 목록 불러오기 실패')
  await expect(dialog).toContainText('등록 모듈 불러오기 실패')
  await dialog.getByRole('button',{name:'다시 조회',exact:true}).click()
  await expect(dialog.locator('tbody tr')).toHaveCount(2)
  await dialog.getByRole('button',{name:/EQ-B.*결과 열기$/}).click()
  await expect(dialog.getByRole('alert')).toContainText('삭제')
  await expect(page.getByLabel('열린 작업',{exact:true})).toHaveText('current')
  await page.screenshot({path:join(out,'RESULT_TARGET_BROWSER_ERROR.png'),fullPage:true})
  await page.evaluate(()=>Object.assign(window.faults,{get:0,delay:true}))
  await dialog.getByRole('button',{name:/EQ-B.*결과 열기$/}).click()
  await expect(dialog.getByRole('status')).toContainText('선택한 분석 상태')
  await expect(dialog.getByRole('button',{name:/EQ-B.*결과 열기$/})).toBeDisabled()
  await page.keyboard.press('Escape');await expect(dialog).not.toBeVisible();await expect(trigger).toBeFocused()
  await page.evaluate(()=>window.finishTargetRead());await expect(page.getByLabel('열린 작업',{exact:true})).toHaveText('current')
  await page.evaluate(()=>window.faults.delay=false)
  await trigger.click();await expect(dialog.locator('tbody tr')).toHaveCount(2)
  for(let i=0;i<20;i++){await page.keyboard.press('Tab');expect(await dialog.evaluate(el=>el.contains(document.activeElement))).toBe(true)}
  await dialog.getByRole('button',{name:/EQ-B.*결과 열기$/}).focus();await page.keyboard.press('Enter')
  await expect(dialog).not.toBeVisible();await expect(page.getByLabel('열린 작업',{exact:true})).toHaveText('next')
  writeFileSync(join(out,'result-target-browser.json'),JSON.stringify({timestamp:new Date().toISOString(),passed:['browser rendering with injected API; no native Electron dependency','list error and retry; settings fallback','deleted result keeps current','pending selection disables duplicate and Escape ignores late success','keyboard Enter open/select and modal Tab containment'],limits:['all API responses simulated; actual IPC covered separately']},null,2))
  console.log('PASS: browser result target UI with simulated failures and delayed selection')
})().catch(async error=>{console.error(error);await page?.screenshot({path:join(out,'RESULT_TARGET_BROWSER_FAILURE.png'),fullPage:true}).catch(()=>{});process.exitCode=1}).finally(async()=>{await browser?.close();server?.kill()})

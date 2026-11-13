// Render the production React components with synthetic records; no model request.
const {chromium,expect}=require('@playwright/test')
const {spawn}=require('node:child_process')
const {mkdirSync,writeFileSync}=require('node:fs')
const {resolve,join}=require('node:path')
const root=resolve(__dirname,'..'),out=join(root,'test-results')
mkdirSync(out,{recursive:true})
const server=spawn(process.execPath,[join(root,'node_modules/vite/bin/vite.js'),'--config','vite.test.config.ts','--port','5210'],{cwd:root,windowsHide:true,stdio:'ignore'})
let browser
const watchdog=setTimeout(()=>{console.error('UI check timed out');server.kill();process.exit(1)},60000)
;(async()=>{
 await expect.poll(async()=>{try{return (await fetch('http://127.0.0.1:5210/ai-parsing-warning.html')).status}catch{return 0}},{timeout:20000}).toBe(200)
 browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,timeout:30000})
 const page=await browser.newPage({viewport:{width:1000,height:1100}})
 const errors=[];page.on('pageerror',error=>errors.push(error.message))
 await page.goto('http://127.0.0.1:5210/ai-parsing-warning.html')
 const notices=page.getByRole('status',{name:'분석 로그 경고'})
 await expect(notices).toHaveCount(2)
 for(let i=0;i<2;i++){
  await expect(notices.nth(i)).toContainText('로그 파일 처리 미완료')
  await expect(notices.nth(i)).toContainText('로그 줄 해석 미완료')
  await expect(notices.nth(i)).toContainText('부분 파싱 2줄 · 미파싱 1줄')
 }
 await expect(page.getByRole('alert')).toHaveCount(1)
 await expect(page.getByRole('alert')).toContainText('시간 초과')
 await expect(page.getByRole('region',{name:'정상 로그'}).locator('*')).toHaveCount(0)
 await notices.first().getByRole('button',{name:'파일 처리 내역 보기'}).click()
 await expect(page.getByText('파일 처리 내역 이동 요청됨')).toBeVisible()
 for(const theme of ['light','dark']){
  await page.evaluate(value=>document.documentElement.dataset.theme=value,theme)
  for(const width of [1000,420]){
   await page.setViewportSize({width,height:1100})
   expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
   await page.screenshot({path:join(out,`AI_PARSING_WARNINGS_${theme}_${width}.png`),fullPage:true})
  }
 }
 expect(errors).toEqual([])
 writeFileSync(join(out,'ai-parsing-warning-smoke.json'),JSON.stringify({passed:true,checks:['separate file/row notices before and after AI','separate AI error','normal logs without warning','details callback','1000/420px light/dark without overflow'],limits:['synthetic records','browser components, not installed Electron app','no live LLM']},null,2))
 console.log('PASS: file/row warnings before and after AI, details action, separate connection error, responsive UI')
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{server.kill();await browser?.close();clearTimeout(watchdog)})

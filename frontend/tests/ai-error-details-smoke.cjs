// Actual shared React UI with synthetic errors; no LLM, user settings or clipboard changes.
const {chromium,expect}=require('@playwright/test')
const {spawn}=require('node:child_process')
const {mkdirSync,writeFileSync}=require('node:fs')
const {resolve,join}=require('node:path')
const root=resolve(__dirname,'..'),out=join(root,'test-results')
mkdirSync(out,{recursive:true})
const server=spawn(process.execPath,[join(root,'node_modules/vite/bin/vite.js'),'--config','vite.test.config.ts','--port','5209'],{cwd:root,windowsHide:true,stdio:'ignore'})
let browser
let completed=false
const watchdog=setTimeout(()=>{console.error('UI check timed out; no visual pass recorded');server.kill();process.exit(1)},60000)
process.on('exit',()=>{if(!completed)process.exitCode=1})
;(async()=>{
 await expect.poll(async()=>{try{return (await fetch('http://127.0.0.1:5209/ai-error-details.html')).status}catch{return 0}},{timeout:20000}).toBe(200)
 browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,timeout:30000})
 const page=await browser.newPage({viewport:{width:900,height:1100}})
 const errors=[];page.on('pageerror',e=>errors.push(e.message))
 await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.__copiedAiError=text}}}))
 await page.goto('http://127.0.0.1:5209/ai-error-details.html')
 const cards=page.getByRole('alert');await expect(cards).toHaveCount(3)
 await expect(cards.nth(0)).toContainText('22,000');await expect(cards.nth(1)).toContainText('IP 허용');await expect(cards.nth(2)).toContainText('캐시')
 for(let i=0;i<3;i++)await cards.nth(i).locator('summary').click()
 await expect(cards.nth(0).locator('pre')).toContainText('Submodule')
 await expect(cards.nth(1).locator('pre')).toContainText('HTTP 상태: 403')
 await cards.nth(0).getByRole('button',{name:'오류 상세 복사'}).click()
 await expect(cards.nth(0)).toContainText('복사했습니다')
 expect(await page.evaluate(()=>window.__copiedAiError)).toContain('a'.repeat(32))
 expect(await page.locator('body').innerText()).not.toContain('PRIVATE')
 for(const theme of ['light','dark']){
  await page.evaluate(value=>document.documentElement.dataset.theme=value,theme)
  for(const width of [900,420]){
   await page.setViewportSize({width,height:1100})
   expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
   await page.screenshot({path:join(out,`AI_ERROR_DETAILS_${theme}_${width}.png`),fullPage:true})
  }
 }
 expect(errors).toEqual([])
 writeFileSync(join(out,'ai-error-details-smoke.json'),JSON.stringify({passed:true,checks:['three failure contexts','budget/access/cache guidance','safe metadata','copy','900/420px light/dark without overflow'],limits:['synthetic errors','browser UI; installed Electron app not covered','no production LLM']},null,2))
 console.log('PASS: AI error details, safe copy and responsive light/dark UI')
 completed=true
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{server.kill();await browser?.close();clearTimeout(watchdog)})

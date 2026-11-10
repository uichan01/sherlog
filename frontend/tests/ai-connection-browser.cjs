const { chromium,expect }=require('@playwright/test')
const {analysisMenu}=require('./menu-helper.cjs')
const { spawn }=require('node:child_process')
const { resolve,join }=require('node:path')
const root=resolve(__dirname,'..'),port=5202
let browser
const server=spawn(process.execPath,[join(root,'node_modules/vite/bin/vite.js'),'preview','--config','vite.web.config.ts','--port',String(port),'--strictPort'],{cwd:root,stdio:'pipe',windowsHide:true})
;(async()=>{
 for(let i=0;i<80;i++){try{if((await fetch(`http://127.0.0.1:${port}`)).ok)break}catch{}if(i===79)throw Error('preview unavailable');await new Promise(resolve=>setTimeout(resolve,100))}
 browser=await chromium.launch({channel:'chrome',headless:true});const page=await browser.newPage({viewport:{width:1440,height:1000}})
 await page.goto(`http://127.0.0.1:${port}`)
 await (await analysisMenu(page)).getByRole('button',{name:'분석 설정',exact:true}).click()
 await page.getByRole('tab',{name:'AI 접속',exact:true}).click()
 const card=page.getByRole('region',{name:'AI 접속 설정',exact:true})
 await expect(card).toContainText('설치한 앱에서만 입력·저장')
 await expect(card.locator('input')).toHaveCount(0)
 await expect(card.getByRole('button')).toHaveCount(0)
 await card.scrollIntoViewIfNeeded();await page.screenshot({path:join(root,'test-results/AI_CONNECTION_BROWSER.png')})
 await page.getByRole('tab',{name:'모듈 · 로그 경로',exact:true}).focus();await page.keyboard.press('End');await expect(page.getByRole('tab',{name:'AI 접속',exact:true})).toBeFocused()
 console.log('PASS: browser explicitly offers no desktop credentials or fake storage; existing tab navigation preserved')
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()})

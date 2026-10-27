const { chromium, _electron: electron, expect } = require('@playwright/test')
const { spawn } = require('node:child_process')
const { resolve, join } = require('node:path')
const { mkdtempSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const root=resolve(__dirname,'..'), output=resolve(root,'test-results'), passed=[]
const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
async function flow(page,label,register){
 await expect(page.getByRole('heading',{name:'분석',exact:true})).toBeFocused()
 await expect(page.getByRole('region',{name:'처음 사용 안내',exact:true})).toBeVisible()
 await expect(page.getByRole('region',{name:'최근 분석 이력',exact:true})).toContainText('아직 목업 분석 이력이 없어요')
 await page.getByRole('button',{name:'이력 달력 이전 달',exact:true}).click();await expect(page.getByRole('region',{name:'분석 이력 달력',exact:true})).toContainText('2026년 09월')
 await page.getByRole('button',{name:'이력 달력 다음 달',exact:true}).click()
 await page.screenshot({path:resolve(output,`${label}-home-empty.png`),fullPage:true})
 async function start(date,module='Module1'){
  await page.getByRole('button',{name:'새 분석 시작',exact:true}).click();await register()
  if(module!=='Module1')await page.getByRole('radio',{name:module,exact:true}).check()
  await page.getByRole('button',{name:`${date} 로그 있음`,exact:true}).click()
  for(const name of ['다음 · 읽는 방법','다음 · 비교 기준','다음 · 확인','분석 시작 · 목업'])await page.getByRole('button',{name,exact:true}).click()
  await expect(page.locator('.progress-main')).toBeVisible()
 }
 await start('2026/10/14')
 await page.getByRole('button',{name:'홈에서 기다리기',exact:true}).click()
 const active=page.getByRole('region',{name:'진행 중인 목업 분석',exact:true})
 await expect(active).toBeVisible();await expect(page.getByRole('button',{name:'새 분석 시작',exact:true})).toBeDisabled()
 const before=Number(await active.getByRole('progressbar').getAttribute('aria-valuenow'))
 await expect.poll(async()=>Number(await active.getByRole('progressbar').getAttribute('aria-valuenow'))).toBeGreaterThan(before)
 await active.getByRole('button',{name:'진행 상태 보기',exact:true}).click()
 await expect(page.locator('.progress-main')).toBeVisible()
 await expect.poll(async()=>Number(await page.locator('.progress-main').getByRole('progressbar').getAttribute('aria-valuenow'))).toBeGreaterThanOrEqual(before)
 await page.getByRole('button',{name:'홈에서 기다리기',exact:true}).click()
 await expect(active).toHaveCount(0,{timeout:15000})
 await expect(page.getByRole('region',{name:'최근 분석 이력',exact:true})).toContainText('완료 · 목업')
 await page.getByRole('button',{name:'2026/10/14 Module1 상태 열기',exact:true}).click()
 await expect(page.locator('.progress-main').getByRole('progressbar')).toHaveAttribute('aria-valuenow','100')
 await page.getByRole('button',{name:'결과 연결 확인 · 목업',exact:true}).click()
 await expect(page.getByRole('region',{name:'결과 화면 전달값',exact:true})).toBeVisible()
 await page.getByRole('button',{name:'홈에서 기다리기',exact:true}).click()
 await start('2026/10/21','Module2')
 await page.getByRole('button',{name:'분석 취소',exact:true}).click();await page.getByRole('button',{name:'취소 확인',exact:true}).click()
 await expect(page.locator('.progress-main')).toContainText('목업 진행을 취소했어요')
 await page.getByRole('button',{name:'홈에서 기다리기',exact:true}).click()
 const history=page.getByRole('region',{name:'최근 분석 이력',exact:true})
 await expect(history.locator('tbody tr')).toHaveCount(2)
 await page.getByLabel('이력 모듈',{exact:true}).selectOption('module2');await expect(history.locator('tbody tr')).toHaveCount(1)
 await page.getByLabel('이력 상태',{exact:true}).selectOption('completed');await expect(history).toContainText('조건에 맞는 목업 이력이 없어요')
 await page.getByRole('button',{name:'조건 초기화',exact:true}).click()
 await page.getByRole('button',{name:'2026/10/14 목업 이력 있음',exact:true}).click();await expect(history.locator('tbody tr')).toHaveCount(1)
 await page.getByRole('button',{name:'2026/10/14 목업 이력 있음',exact:true}).click();await expect(history.locator('tbody tr')).toHaveCount(2)
 await page.getByLabel('이력 시작 날짜',{exact:true}).fill('2026-10-15');await page.getByLabel('이력 끝 날짜',{exact:true}).fill('2026-10-14')
 await expect(page.getByRole('alert')).toContainText('시작 날짜가 끝 날짜보다 늦어요')
 await page.getByRole('button',{name:'조건 초기화',exact:true}).click()
 // Reopen an older terminal entry after replacing the live progress component.
 await page.getByRole('button',{name:'2026/10/14 Module1 상태 열기',exact:true}).click()
 await expect(page.locator('.progress-main').getByRole('progressbar')).toHaveAttribute('aria-valuenow','100')
  await page.getByLabel('다음 실행 시나리오 · 화면 테스트 전용',{exact:true}).selectOption('failure')
  await page.getByRole('button',{name:'목업 다시 실행',exact:true}).click()
  await expect(page.locator('.progress-main').getByRole('alert')).toContainText('분석 실패 · 목업',{timeout:10000})
 await page.getByRole('button',{name:'홈에서 기다리기',exact:true}).click()
  await page.getByRole('button',{name:'2026/10/14 Module1 다시 설정',exact:true}).click()
  await expect(page.getByRole('heading',{name:'새 분석 · 읽는 방법',exact:true})).toBeFocused()
  await page.getByRole('button',{name:'홈',exact:true}).click()
 await page.evaluate(()=>scrollTo(0,0))
  await history.locator('.home-table-wrap').evaluate(node=>node.scrollLeft=0)
  const assets=await page.evaluate(()=>[
   ['.design-header-line',null,1440,1],['.design-theme',null,36,36],['.home-history-dot',null,4,4],['.home-filter-calendar',null,14,14],['.home-filter-chevron',null,12,10],['.home-retention','::after',41,1],['.home-prev-icon',null,16,16],['.home-next-icon',null,16,16]
  ].map(([selector,pseudo,width,height])=>{const el=document.querySelector(selector),css=getComputedStyle(el,pseudo);return {selector,width:parseFloat(css.width),height:parseFloat(css.height),expected:[width,height],mask:css.maskImage}}))
  for(const a of assets){expect([a.width,a.height]).toEqual(a.expected);expect(a.mask.startsWith('url(')).toBe(true)}
  for(const selector of ['.home-history-heading','.home-filters','.home-history thead','.home-history tbody tr']) {
   const line=await page.locator(selector).first().evaluate(node=>{const style=getComputedStyle(node,'::after');return {height:style.height,size:style.maskSize,mask:style.maskImage}})
   expect(line.height).toBe('1px');expect(line.size).toBe('808px 1px');expect(line.mask.startsWith('url(')).toBe(true)
  }
  for(const cell of await history.locator('tbody td:nth-child(4)').all()){await expect(cell).toHaveCSS('white-space','normal');expect(await cell.evaluate(node=>node.scrollWidth>node.clientWidth)).toBe(false)}
 await page.screenshot({path:resolve(output,`${label}-home-history.png`),fullPage:true})
 await page.getByRole('button',{name:'다크 테마로 전환',exact:true}).click()
 await expect(history).toHaveCSS('background-color','rgb(20, 21, 24)')
  await expect(history.locator('.home-status.is-failed')).toHaveCSS('color','rgb(255, 107, 102)')
 await page.screenshot({path:resolve(output,`${label}-home-history-dark.png`),fullPage:true})
 for(const width of [1440,1000]){await page.setViewportSize({width,height:1000});expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)}
 await expect(history).toHaveCSS('box-shadow','none')
 passed.push(`${label}: first use, home navigation, background progress, duplicate gate, session history, older terminal restore, filters/calendar, themes/layout`)
}
;(async()=>{
 const server=spawn(process.execPath,[resolve(root,'node_modules/vite/bin/vite.js'),'--config','vite.web.config.ts','--port','5196','--strictPort'],{cwd:root,env,stdio:'pipe'})
 let browser,app
 try{
  for(let i=0;i<60;i++){try{if((await fetch('http://127.0.0.1:5196/')).ok)break}catch{}await new Promise(r=>setTimeout(r,100))}
  browser=await chromium.launch({channel:'chrome',headless:true});let page=await browser.newPage({viewport:{width:1440,height:1000}});await page.goto('http://127.0.0.1:5196/')
  await flow(page,'browser',async()=>page.getByRole('button',{name:'목업 폴더 등록',exact:true}).click())
  await page.reload();await expect(page.getByRole('region',{name:'처음 사용 안내',exact:true})).toBeVisible();passed.push('browser: reload clears mock history')
  app=await electron.launch({args:[root,`--user-data-dir=${mkdtempSync(join(tmpdir(),'sherlog-home-'))}`],env});page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000})
  await app.evaluate(({dialog})=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:['C:\\SHERLOG home test\\20261014\\mock-only']})})
  await flow(page,'built',async()=>page.getByRole('button',{name:'로그 폴더 등록',exact:true}).click())
  await app.close();app=null
  writeFileSync(resolve(output,'home-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),passed},null,2));console.log(passed.map(s=>'PASS '+s).join('\n'))
 }finally{await browser?.close();await app?.close();server.kill()}
})().catch(error=>{console.error(error);process.exitCode=1})

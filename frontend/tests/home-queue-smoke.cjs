// Controlled IPC responses exercise queue UI; real executor coverage is live-executor-smoke.cjs.
const {_electron:electron,expect}=require('@playwright/test')
const {join,resolve}=require('node:path'),{mkdtempSync,mkdirSync,writeFileSync}=require('node:fs')
const root=resolve(__dirname,'..'),out=join(root,'test-results');mkdirSync(out,{recursive:true})
const directory=mkdtempSync(join(out,'home-queue-')),env={...process.env};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
const base={module_id:'queue-module',equipment_id:'EQ-TEST',pm:'Module1',target_date:'20261006',profile_version:'queue-profile-v1',mode:'full',started_at:null,finished_at:null,files_done:0,files_total:4,lines_read:0,config:{},issues:[]}
const jobs=[{...base,job_id:'run',status:'parsing',stage:'parsing',progress:45,created_at:'2026-11-05T01:00:00Z'},{...base,job_id:'q1',status:'queued',stage:'waiting_turn',progress:0,created_at:'2026-11-05T01:00:01Z'},{...base,job_id:'q2',status:'queued',stage:'waiting_turn',progress:0,created_at:'2026-11-05T01:00:02Z'}]
const packaged=process.argv.includes('--packaged')
let app,page
async function capture(name){
 for(const width of [1366,1920])for(const theme of ['light','dark']){
  await page.setViewportSize({width,height:width===1366?768:1080});await page.evaluate(t=>document.documentElement.dataset.theme=t,theme)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
  await page.screenshot({path:join(directory,`${name}-${width}-${theme}.png`),animations:'disabled'})
 }
}
;(async()=>{
 app=await electron.launch(packaged?{executablePath:join(root,'release/win-unpacked/SHERLOG.exe'),args:[`--user-data-dir=${join(directory,'userData')}`],env}:{args:[root,`--user-data-dir=${join(directory,'userData')}`],env});page=await app.firstWindow();await page.setViewportSize({width:1349,height:900})
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 await expect(page.getByRole('region',{name:'진행·대기 중인 분석',exact:true})).toHaveCount(0)
 await app.evaluate(({ipcMain},jobs)=>{
  globalThis.__homeQueue={jobs,bad:false,cancelBad:false,cancelPending:false,cancelCalls:0}
  for(const method of ['listJobs','getJob','cancelJob'])ipcMain.removeHandler(`sherlog:backend:${method}`)
  ipcMain.handle('sherlog:backend:listJobs',(_event,input)=>{
   const state=globalThis.__homeQueue;if(state.bad)return {ok:false,status:503,error:{code:'ROOT_UNAVAILABLE'}}
   const q=input.query||{};let items=state.jobs.filter(j=>(!q.mode||q.mode===j.mode)&&(!q.status||q.status===j.status)&&(!q.module_id||q.module_id===j.module_id))
   items.sort((a,b)=>b.created_at.localeCompare(a.created_at));return {ok:true,status:200,data:{items,page:{next_cursor:null,previous_cursor:null,provisional:items.some(j=>['queued','parsing','analyzing'].includes(j.status))}}}
  })
  ipcMain.handle('sherlog:backend:cancelJob',(_event,input)=>{const s=globalThis.__homeQueue;s.cancelCalls++;if(s.cancelBad)return {ok:false,status:503,error:{code:'BACKEND_UNAVAILABLE'}};const job=s.jobs.find(j=>j.job_id===input.path.job_id);if(!s.cancelPending){job.status='cancelled';job.stage='cancelled'}return {ok:true,status:200,data:{...job}}})
  ipcMain.handle('sherlog:backend:getJob',(_event,input)=>({ok:true,status:200,data:globalThis.__homeQueue.jobs.find(j=>j.job_id===input.path.job_id)}))
 },jobs)
 await page.reload();const queue=page.getByRole('region',{name:'진행·대기 중인 분석',exact:true})
 await expect(queue.locator('li')).toHaveCount(3);await expect(queue.locator('li.is-waiting')).toHaveCount(2);await expect(queue).not.toContainText('번째')
 await expect(queue.getByRole('progressbar')).toHaveAttribute('aria-valuenow','45')
 await app.evaluate(()=>{globalThis.__homeQueue.jobs.find(j=>j.job_id==='q2').stage='awaiting_executor'})
 await expect(queue.locator('[data-queue-job-id="q2"]')).toHaveClass(/is-waiting/,{timeout:8000});await expect(queue).not.toContainText('실행기 연결 대기')
 await app.evaluate(()=>{globalThis.__homeQueue.jobs.find(j=>j.job_id==='q2').stage='waiting_turn'})
 await queue.getByRole('button',{name:'run 상태 보기',exact:true}).click();const fullStatus=page.locator('.backend-job-main');await expect(fullStatus).toBeVisible();const fullStatusBox=await fullStatus.boundingBox();expect(fullStatusBox.width).toBeGreaterThanOrEqual(1200);await page.screenshot({path:join(out,'JOB_STATUS_FULL_WIDTH_153.png'),fullPage:true});await fullStatus.getByRole('button',{name:'돌아가기: 홈',exact:true}).click();await expect(queue).toBeVisible()
 const start=page.getByRole('button',{name:'새 분석 시작',exact:true});await expect(start).toBeEnabled();await start.click();await expect(page.getByRole('dialog',{name:'새 분석',exact:true})).toBeVisible()
 await page.reload();await expect(queue.locator('li')).toHaveCount(3)
 await queue.getByRole('button',{name:'q1 취소',exact:true}).click();const cancel=page.getByRole('dialog',{name:'분석 취소',exact:true});await page.keyboard.press('Escape');await expect(cancel).not.toBeVisible();await expect(queue.getByRole('button',{name:'q1 취소',exact:true})).toBeFocused()
 await app.evaluate(()=>{globalThis.__homeQueue.cancelBad=true})
 await queue.getByRole('button',{name:'q1 취소',exact:true}).click();await cancel.getByRole('button',{name:'분석 취소',exact:true}).click()
 await expect(cancel.getByRole('alert')).toContainText('취소 결과 확인 실패')
 await cancel.getByRole('button',{name:'계속 유지',exact:true}).focus();await page.keyboard.press('Tab');await expect(cancel.getByRole('button',{name:'분석 취소',exact:true})).toBeFocused()
 await capture('cancel-failed')
 await page.waitForTimeout(3500);await expect(cancel.getByRole('alert')).toContainText('취소 결과 확인 실패');await expect(page.locator('.home-queue-list > li')).toHaveCount(3)
 expect(await app.evaluate(()=>globalThis.__homeQueue.cancelCalls)).toBe(1)
 await app.evaluate(()=>{globalThis.__homeQueue.cancelBad=false});await cancel.getByRole('button',{name:'분석 취소',exact:true}).click();await expect(cancel).not.toBeVisible();await expect(queue.locator('li')).toHaveCount(2)
 await expect(queue.locator('[data-queue-job-id="q2"]')).toHaveClass(/is-waiting/);expect(await app.evaluate(()=>globalThis.__homeQueue.cancelCalls)).toBe(2)
 await app.evaluate(()=>{globalThis.__homeQueue.cancelPending=true})
 await queue.getByRole('button',{name:'run 취소',exact:true}).click();await cancel.getByRole('button',{name:'분석 취소',exact:true}).focus();await page.keyboard.press('Enter')
 await expect(cancel).not.toBeVisible();await expect(queue).toContainText('취소 요청됨');await expect(queue.getByRole('button',{name:'run 취소',exact:true})).toBeDisabled()
 await capture('cancel-pending');await page.waitForTimeout(3500);expect(await app.evaluate(()=>globalThis.__homeQueue.cancelCalls)).toBe(3)
 await app.evaluate(()=>{const s=globalThis.__homeQueue;s.jobs.find(j=>j.job_id==='run').status='completed';Object.assign(s.jobs.find(j=>j.job_id==='q2'),{status:'analyzing',stage:'analysis',progress:75})})
 await expect(queue.locator('[data-queue-job-id="run"]')).toHaveClass(/is-completed/,{timeout:8000});await expect(queue.locator('[data-queue-job-id="run"]')).toContainText('완료');await expect(queue.locator('li')).toHaveCount(2);await expect(queue.getByRole('progressbar')).toHaveAttribute('aria-valuenow','75')
 await expect(queue.getByRole('button',{name:'run 결과 보기',exact:true})).toBeVisible();await capture('finished-row')
 await queue.getByRole('button',{name:'run 목록에서 지우기',exact:true}).click();await expect(queue.locator('li')).toHaveCount(1);await expect(queue.getByRole('heading',{name:'로그 분석',exact:true})).toBeFocused()
 const history=page.getByRole('table',{name:'실제 분석 작업 이력',exact:true});await expect(history.locator('.home-status').filter({hasText:/^완료$/})).toHaveCount(1);await expect(history).toContainText('NEW')
 const statusHead=await history.locator('thead th').nth(4).boundingBox(),statusBadge=await history.locator('tbody tr').filter({hasText:'NEW'}).locator('.home-status').boundingBox();expect(statusHead&&statusBadge&&Math.abs(statusHead.x+statusHead.width/2-statusBadge.x-statusBadge.width/2)).toBeLessThanOrEqual(1)
 const actionHead=await history.locator('thead th').nth(5).boundingBox(),resultControl=history.getByRole('button',{name:'run 결과 보기',exact:true}),actionGroup=await resultControl.locator('..').boundingBox(),resultButton=await resultControl.boundingBox(),deleteButton=await history.getByRole('button',{name:'run 삭제',exact:true}).boundingBox();expect(actionHead&&actionGroup&&Math.abs(actionHead.x+actionHead.width/2-actionGroup.x-actionGroup.width/2)).toBeLessThanOrEqual(1);expect(resultButton&&resultButton.height).toBeLessThanOrEqual(30);expect(resultButton&&deleteButton&&deleteButton.x-(resultButton.x+resultButton.width)).toBeGreaterThanOrEqual(6);expect(resultButton&&deleteButton&&deleteButton.x-(resultButton.x+resultButton.width)).toBeLessThanOrEqual(10)
 const pagination=page.getByRole('navigation',{name:'이력 페이지',exact:true});await expect(pagination).toBeVisible();await expect(pagination.getByRole('button',{name:'1 페이지',exact:true})).toHaveAttribute('aria-current','page');await expect(pagination.getByRole('button',{name:'이전 페이지',exact:true})).toBeDisabled();await expect(pagination.getByRole('button',{name:'다음 페이지',exact:true})).toBeDisabled()
 await app.evaluate(()=>{globalThis.__homeQueue.bad=true});await expect(queue.getByRole('alert')).toBeVisible({timeout:8000});await expect(queue.getByRole('progressbar')).toHaveAttribute('aria-valuenow','75')
 await app.evaluate(()=>{globalThis.__homeQueue.bad=false});await expect(queue.getByRole('alert')).toHaveCount(0,{timeout:8000})
 await app.evaluate(()=>{const s=globalThis.__homeQueue;for(let n=0;n<9;n++)s.jobs.push({...s.jobs.find(j=>j.job_id==='q2'),job_id:`large-${n}`,status:'queued',stage:'waiting_turn',progress:0,equipment_id:'S02-긴-설비-이름-'.repeat(7),pm:'Module-긴-출처-'.repeat(8),created_at:`2026-11-05T01:00:${String(n+10).padStart(2,'0')}Z`})})
 await expect(queue.locator('li')).toHaveCount(10,{timeout:8000});await capture('ten-active-long-names')
 await app.evaluate(()=>{for(const j of globalThis.__homeQueue.jobs)if(j.job_id.startsWith('large-'))Object.assign(j,{status:'cancelled',stage:'cancelled'})})
 await expect(queue.locator('li')).toHaveCount(1,{timeout:8000})
 for(const theme of ['light','dark']){await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);for(const width of [1349,1000,640]){await page.setViewportSize({width,height:900});expect(await queue.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true)}}
 await page.setViewportSize({width:1349,height:900});await page.evaluate(()=>document.documentElement.dataset.theme='light');await queue.scrollIntoViewIfNeeded();await page.screenshot({path:join(out,'HOME_QUEUE_297.png')})
 await app.evaluate(()=>{const job=globalThis.__homeQueue.jobs.find(j=>j.job_id==='q2');job.status='completed';job.stage='completed';job.progress=100});await expect(queue.locator('[data-queue-job-id="q2"]')).toHaveClass(/is-completed/,{timeout:8000});await queue.getByRole('button',{name:'q2 목록에서 지우기',exact:true}).click();await expect(queue).toHaveCount(0);await page.screenshot({path:join(out,'HOME_QUEUE_HIDDEN_153.png')})
 writeFileSync(join(directory,'verification.json'),JSON.stringify({packaged,checks:['empty active queue','queue order and awaiting executor','progress 45/75','status and home navigation','cancel Escape focus','cancel failure visible in modal across poll; manual retry only','accepted cancel remains pending until server terminal','10 active rows and long names; two themes and 1366/1920','queue failure preserves last state; automatic read recovery','completed tasks stay as finished rows until dismissed and enter history at once'],cancelCalls:3},null,2))
 console.log('PASS controlled queue IPC QA '+directory)
})().catch(async error=>{console.error(error);await page?.screenshot({path:join(directory,'failure.png')}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close()})

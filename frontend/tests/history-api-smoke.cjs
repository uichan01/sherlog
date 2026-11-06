// Actual Electron -> preload/main -> Python/SQLite; isolated synthetic stored jobs only.
const {_electron:electron,expect}=require('@playwright/test')
const {selectOption}=require('./select-helper.cjs')
const {resolve,join}=require('node:path'),{mkdirSync,mkdtempSync,writeFileSync,existsSync}=require('node:fs'),{spawnSync}=require('node:child_process')
const root=resolve(__dirname,'..'),out=join(root,'test-results');mkdirSync(out,{recursive:true})
const directory=mkdtempSync(join(out,'history-api-')),userData=join(directory,'userData')
const python=process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/dev-python/python.exe')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:python};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app,page,source
const panel=()=>page.getByRole('region',{name:'최근 분석 이력',exact:true})
const table=()=>panel().getByRole('table',{name:'실제 분석 작업 이력',exact:true})
async function ready(){await expect(panel().locator('.home-history-title .caption')).toHaveText(/\d+건 · 1\/\d+ 페이지/)}
async function launch(){app=await electron.launch({args:[root,`--user-data-dir=${userData}`],env});page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000});await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'});await ready()}
;(async()=>{
 await launch();const settings=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(settings.ok).toBe(true);await app.close();app=null
 const seeded=spawnSync(python,['-B','-X','utf8',join(__dirname,'seed-history-api.py')],{input:JSON.stringify({results:settings.data.result_directory,logs:join(directory,'logs')}),encoding:'utf8',windowsHide:true});if(seeded.status!==0)throw Error(seeded.stderr);source=JSON.parse(seeded.stdout).source
 await launch();expect(await page.evaluate(()=>localStorage.getItem('sherlog.real-job-ids'))).toBe(null);await expect(table().locator('tbody tr')).toHaveCount(10);await expect(table()).toContainText('EQ-A')
 await panel().getByRole('button',{name:'다음 페이지',exact:true}).click();await expect(panel()).toContainText('2/2 페이지');await expect(table().locator('tbody tr')).toHaveCount(4)
 await panel().getByRole('button',{name:'이전 페이지',exact:true}).click();await expect(panel()).toContainText('1/2 페이지')
 await page.getByLabel('실제 이력 시작 날짜',{exact:true}).fill('2026-10-06');await page.getByLabel('실제 이력 끝 날짜',{exact:true}).fill('2026-10-06');await ready();await expect(table().locator('tbody tr')).toHaveCount(2)
 await table().getByRole('button',{name:'synthetic-result-job 결과 보기',exact:true}).click();await expect(page.locator('.actual-result-main')).toBeVisible();await page.getByRole('banner').getByRole('button',{name:'홈',exact:true}).click();await ready()
 await table().getByRole('button',{name:'synthetic-result-job 삭제',exact:true}).click();const confirmation=()=>panel().getByRole('region',{name:'분석 삭제 확인',exact:true});await confirmation().getByRole('button',{name:'분석 결과 삭제',exact:true}).click();await expect(panel().getByRole('alert')).toContainText('정상 기준 학습 표본');await expect(table().locator('tr[data-job-id="synthetic-result-job"]')).toHaveCount(1);await confirmation().getByRole('button',{name:'삭제 취소',exact:true}).click()
 await table().getByRole('button',{name:'empty-result-job 결과 보기',exact:true}).click();await expect(page.locator('.actual-result-main')).toBeVisible();await page.getByRole('banner').getByRole('button',{name:'홈',exact:true}).click();await ready()
 await table().getByRole('button',{name:'empty-result-job 삭제',exact:true}).click();await confirmation().getByRole('button',{name:'삭제 취소',exact:true}).click();await expect(table().locator('tbody tr')).toHaveCount(2)
 await table().getByRole('button',{name:'empty-result-job 삭제',exact:true}).click();await confirmation().getByRole('button',{name:'분석 결과 삭제',exact:true}).click();await ready();await expect(table().locator('tbody tr')).toHaveCount(1);expect(existsSync(source)).toBe(true)
 await panel().getByRole('button',{name:'조건 초기화',exact:true}).click();await ready();await panel().getByRole('button',{name:'다음 페이지',exact:true}).click();await selectOption(page.getByLabel('실제 이력 모듈',{exact:true}),'other-module');await expect(table().locator('tbody tr')).toHaveCount(1);await expect(table()).toContainText('EQ-B')
 await panel().getByRole('button',{name:'조건 초기화',exact:true}).click();await ready();await selectOption(page.getByLabel('실제 이력 상태',{exact:true}),'failed');await ready();await expect(table().locator('tbody tr')).toHaveCount(0);await expect(panel()).toContainText('조건에 맞는 저장된 분석이 없어요.')
 await selectOption(page.getByLabel('실제 이력 분석 종류',{exact:true}),'process_index');await selectOption(page.getByLabel('실제 이력 상태',{exact:true}),'');await ready();await expect(table()).toContainText('취소됨');await expect(table().locator('tbody tr')).toHaveCount(1)
 await panel().getByRole('button',{name:'조건 초기화',exact:true}).click();await ready();await page.screenshot({path:join(out,'history-api-light.png')});await page.getByRole('button',{name:'다크 테마로 전환',exact:true}).click();await page.screenshot({path:join(out,'history-api-dark.png')});for(const width of [1440,1000]){await page.setViewportSize({width,height:1000});expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)}
 await app.close();app=null;await launch();const deleted=await page.evaluate(()=>window.sherlog.backend.getJob({path:{job_id:'empty-result-job'}}));expect(deleted.ok).toBe(false);expect(deleted.status).toBe(404);await expect(table().locator('tbody tr')).toHaveCount(10)
 writeFileSync(join(out,'history-api-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),passed:['server-only history without local IDs; pagination; dates/equipment/status/mode filters','completed and cancelled partial-result reopen','confirmation cancel; 204 delete; baseline reference 409; original logs preserved','app relaunch persistence; light/dark; 1440/1000px'],limits:['synthetic stored jobs; real executor/provider not exercised','transport races/cursor expiry/active deletion are model tests']},null,2));console.log('PASS real history API/Electron synthetic integration')
})().catch(async error=>{console.error(error);await page?.screenshot({path:join(out,'history-api-error.png')}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close()})

// Draft inputs are session-only. Browser is a mock; Electron below uses real metadata APIs.
const {chromium,_electron:electron,expect}=require('@playwright/test')
const {startMockRenderer}=require('./mock-desktop.cjs')
const {resolve,join}=require('node:path')
const {mkdirSync,mkdtempSync,writeFileSync}=require('node:fs')
const root=resolve(__dirname,'..'),out=join(root,'test-results'),checks=[]
mkdirSync(out,{recursive:true})
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:resolve(root,'../.build/windows/dev-python/python.exe')}
delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let server,browser,app,page
const button=name=>page.getByRole('button',{name,exact:true})
async function store(){await button('분석 창 닫기').click();await button('임시 저장').click();await expect(page.getByRole('dialog',{name:'새 분석',exact:true})).not.toBeVisible()}
async function resume(text,expected){await page.getByRole('button',{name:/임시 보관함/}).click();const row=page.getByRole('dialog',{name:'임시 보관함',exact:true}).getByRole('listitem').filter({hasText:text});if(expected)await expect(row).toContainText(expected);await row.getByRole('button',{name:'이어 작성',exact:true}).click()}
async function mockFlow(){
 await button('새 분석 시작').click();await button('목업 폴더 등록').click();await button('2026/10/14 로그 있음').click();await page.getByRole('radio',{name:'Module2',exact:true}).check();await expect(button('다음 · 파싱 기준')).toBeEnabled();await store()
 await button('새 분석 시작').click();await expect(page.getByRole('radio')).toHaveCount(0);await button('목업 폴더 등록').click();await button('2026/10/15 로그 있음').click();await button('다음 · 파싱 기준').click();await button('다음 · 비교 기준').click();await store()
 await resume('Module2');await expect(page.getByRole('radio',{name:'Module2',exact:true})).toBeChecked();await expect(button('2026/10/14 로그 있음')).toHaveAttribute('aria-pressed','true');await expect(button('다음 · 파싱 기준')).toBeEnabled();await expect(page.getByRole('region',{name:'찾은 로그',exact:true})).toContainText('파일 8개');await store()
 await resume('Module1');await expect(page.locator('.wizard-steps [aria-current="step"]')).toContainText('비교 기준');await page.locator('.wizard-steps').getByRole('button',{name:'1 로그 선택',exact:true}).click();await expect(page.getByRole('radio',{name:'Module1',exact:true})).toBeChecked();await expect(button('2026/10/15 로그 있음')).toHaveAttribute('aria-pressed','true');await expect(button('다음 · 파싱 기준')).toBeEnabled()
 await button('2026/10/14 로그 있음').click();await expect(button('다음 · 파싱 기준')).toBeEnabled();await store();await resume('Module1','2026.10.14');await expect(button('2026/10/14 로그 있음')).toHaveAttribute('aria-pressed','true');await expect(button('다음 · 파싱 기준')).toBeEnabled()
 await page.screenshot({path:join(out,'draft-restore-mock.png')});await button('분석 창 닫기').click();await button('저장 안 함').click();await button('새 분석 시작').click();await expect(page.getByRole('radio')).toHaveCount(0);await button('분석 창 닫기').click();await button('저장 안 함').click()
 checks.push('browser mock: step-1 and step-3 drafts keep independent modules/dates; back to logs, discard and fresh start')
}
async function actualFlow(){
 const directory=mkdtempSync(join(out,'draft-restore-api-')),userData=join(directory,'userData'),logs=join(directory,'logs')
 const previous=new Date();previous.setDate(1);previous.setMonth(previous.getMonth()-1);const month=`${previous.getFullYear()}-${String(previous.getMonth()+1).padStart(2,'0')}`,date=month.replace('-','')+'15'
 for(const pm of ['PM1','PM2']){const folder=join(logs,date,pm);mkdirSync(folder,{recursive:true});writeFileSync(join(folder,'metadata-only.log'),'Synthetic metadata-only file. No parsing or AI request.\n')}
 app=await electron.launch({args:[root,`--user-data-dir=${userData}`],env});page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000});await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:30000}).toMatchObject({state:'ready'})
 const saved=await page.evaluate(async({roots})=>{const api=window.sherlog.backend,r=await api.getSettings({});if(!r.ok)throw Error(r.error.code);const w=await api.replaceSettings({if_match:r.etag,body:{...r.data,modules:['PM1','PM2'].map(pm=>({module_id:null,equipment_id:'DRAFT_TEST',pm,aliases:[],root:{path_template:roots[pm],source_type:'SYNTHETIC',masking_scope:'Synthetic draft metadata test'},default_profile_version:null,default_baselines:[]})),alarm_roots:{},default_module_id:null}});if(!w.ok)throw Error(w.error.code);return w.data},{roots:Object.fromEntries(['PM1','PM2'].map(pm=>[pm,join(logs,'{날짜}',pm)]))})
 for(const module of saved.modules){const access=await page.evaluate(id=>window.sherlog.backend.checkModule({query:{module_id:id}}),module.module_id);expect(access.ok,JSON.stringify(access)).toBe(true);expect(access.data.state,JSON.stringify(access)).toBe('available')}
 await page.reload();await button('새 분석 시작').click();await page.getByRole('checkbox',{name:'DRAFT_TEST · PM2',exact:true}).check();await page.getByRole('checkbox',{name:'DRAFT_TEST · PM1',exact:true}).uncheck();await expect(page.getByRole('region',{name:'날짜',exact:true})).toContainText(`${previous.getFullYear()}년 ${previous.getMonth()+1}월`);const day=page.locator(`[data-date="${date}"]`);await day.click();await expect(button('다음 · 파싱 기준')).toBeEnabled();await expect(page.getByRole('region',{name:'찾은 로그',exact:true})).toContainText('파일 1개');await button('다음 · 파싱 기준').click();await store()
 writeFileSync(join(logs,date,'PM2','added-after-draft.log'),'Synthetic new metadata file.\n')
 await resume('PM2');await page.locator('.wizard-steps').getByRole('button',{name:'1 로그 선택',exact:true}).click();await expect(page.getByRole('checkbox',{name:'DRAFT_TEST · PM2',exact:true})).toBeChecked();await expect(day).toHaveAttribute('aria-pressed','true');await expect(page.getByRole('region',{name:'날짜',exact:true})).toContainText(`${previous.getFullYear()}년 ${previous.getMonth()+1}월`);await expect(button('다음 · 파싱 기준')).toBeEnabled();await expect(page.getByRole('region',{name:'찾은 로그',exact:true})).toContainText('파일 2개')
 await page.screenshot({path:join(out,'draft-restore-actual.png')});await store()
 const changed=await page.evaluate(async({id,path})=>{const api=window.sherlog.backend,r=await api.getSettings({});if(!r.ok)return r;return api.replaceSettings({if_match:r.etag,body:{...r.data,modules:r.data.modules.map(m=>m.module_id===id?{...m,root:{...m.root,path_template:path}}:m)}})},{id:saved.modules[1].module_id,path:join(logs,'{날짜}','PM1')});expect(changed.ok).toBe(true)
 await resume('PM2');await expect(page.locator('.log-selection-main')).toContainText('보관한 모듈의 경로나 접근 상태 변경됨');await expect(page.locator('.selection-day[aria-pressed="true"]')).toHaveCount(0);await expect(button('다음 · 파싱 기준')).toBeDisabled();await page.screenshot({path:join(out,'draft-restore-path-changed.png')})
 checks.push('actual Electron metadata APIs: non-default module and previous month restored, newly added file fetched, external path change blocks old date')
 return directory
}
;(async()=>{
 server=await startMockRenderer(root,env,5208);browser=await chromium.launch({channel:'chrome',headless:true});page=await browser.newPage({viewport:{width:1440,height:1000}});await page.goto(server.url);await mockFlow();await browser.close();browser=null;server.close();server=null
 const directory=await actualFlow();writeFileSync(join(out,'draft-restore-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),directory,checks,limits:['browser mock data is simulated','Electron checks metadata only; no parsing, AI or real equipment logs','session drafts do not survive restart']},null,2));console.log('PASS:',checks.join('; '))
})().catch(async e=>{console.error(e);await page?.screenshot({path:join(out,'draft-restore-error.png'),fullPage:true}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close();await browser?.close();server?.close()})

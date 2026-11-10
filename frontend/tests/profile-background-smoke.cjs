// -528: AI profile generation in the background, on the actual Electron app and backend.
// The AI reply, its progress and the full-period trial are simulated over IPC (no AI provider or real LLM call);
// the wizard, drafts, home queue, job panel, toast and the cancel IPC channel are the real ones.
const {_electron:electron,expect}=require('@playwright/test')
const {analysisMenu}=require('./menu-helper.cjs')
const {resolve,join}=require('node:path'),{mkdtempSync,mkdirSync,writeFileSync}=require('node:fs')
const root=resolve(__dirname,'..'),out=join(root,'test-results');mkdirSync(out,{recursive:true})
const directory=mkdtempSync(join(out,'profile-background-')),logs=join(directory,'logs'),now=new Date(),year=now.getFullYear(),month=String(now.getMonth()+1).padStart(2,'0'),date=`${year}${month}15`,day=join(logs,date);mkdirSync(day,{recursive:true})
for(const kind of ['sequence','submodule','alarm'])writeFileSync(join(day,kind+'.log'),Array.from({length:4},()=>`ts=${year}-${month}-15 18:00:00|OK A\n`).join(''))
const python=process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/dev-python/python.exe'),env={...process.env,SHERLOG_PYTHON_EXECUTABLE:python};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app,page
const shot=async name=>{for(const theme of ['light','dark']){await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);await page.screenshot({path:join(directory,`${name}-${theme}.png`),animations:'disabled'})}}
async function chooseSamples(dialog){for(const [kind,label] of [['sequence','Sequence'],['submodule','Submodule'],['alarm','Alarm']]){await dialog.getByRole('checkbox',{name:`모듈 경로 ${date}/${kind}.log 파일 선택`,exact:true}).check();await dialog.getByRole('button',{name:`${label}에 추가`,exact:true}).click()}}
async function startProposal(name){
 const main=page.locator('.backend-profile-main');await main.getByRole('button',{name:'프로파일 선택',exact:true}).click()
 const picker=page.getByRole('dialog',{name:'프로파일 선택',exact:true});await picker.getByRole('button',{name:'프로파일 목록 다시 조회',exact:true}).click();await picker.getByRole('button',{name:'AI로 새 프로파일 만들기',exact:true}).click()
 const dialog=page.getByRole('dialog',{name:'AI 프로파일 생성',exact:true});await dialog.getByRole('textbox',{name:'AI 프로파일 이름',exact:true}).fill(name);await chooseSamples(dialog)
 await dialog.getByRole('button',{name:'AI 후보 생성',exact:true}).click();return dialog
}
;(async()=>{
 app=await electron.launch({args:[root,`--user-data-dir=${join(directory,'userData')}`],env});page=await app.firstWindow();await page.setViewportSize({width:1440,height:900});await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 await page.evaluate(async path=>{const api=window.sherlog.backend,r=await api.getSettings({});if(!r.ok)throw Error(r.error.code);const s=await api.replaceSettings({if_match:r.etag,body:{...r.data,modules:[{module_id:null,equipment_id:'BG_TEST',pm:'Module1',aliases:[],root:{path_template:path,source_type:'SYNTHETIC',masking_scope:'background UI synthetic only'},default_profile_version:null,default_baselines:[]}],default_module_id:null}});if(!s.ok)throw Error(s.error.code)},join(logs,'{날짜}'))
 await app.evaluate(({ipcMain},date)=>{
  const s=globalThis.__bg={sent:[],cancelled:[],hold:null}
  for(const channel of ['sherlog:ai-connection:read','sherlog:backend:proposeProfile','sherlog:backend:getProfileProposalProgress','sherlog:backend:validateProfile','sherlog:backend-cancel-proposal'])ipcMain.removeHandler(channel)
  ipcMain.handle('sherlog:ai-connection:read',()=>({ok:true,settings:{saved:true,readable:true,encryptionAvailable:true,baseUrl:'http://127.0.0.1:9/v1',model:'gpt-4o-mini',hasKey:false}}))
  ipcMain.handle('sherlog:backend:proposeProfile',(_event,input)=>new Promise(resolve=>{s.sent.push(input.body.progress_id);s.hold={id:input.body.progress_id,done:()=>resolve({ok:true,status:201,etag:'"1"',data:{profile_version:input.body.name+'-v1',profile:{name:input.body.name,version:input.body.version,source:'llm',status:'draft',log_types:[]},validation:null,generation:{}}}),stop:()=>resolve({ok:false,status:0,error:{code:'REQUEST_CANCELLED',message:'',retryable:true,request_id:'x',details:[]}})}}))
  ipcMain.handle('sherlog:backend:getProfileProposalProgress',(_event,input)=>({ok:true,status:200,etag:null,data:{progress_id:input.query.progress_id,status:'running',stage:'generating',percent:40,completed_kinds:2,total_kinds:3,repair_attempt:0,max_repair_attempts:5}}))
  ipcMain.handle('sherlog:backend:validateProfile',(_event,input)=>({ok:true,status:200,etag:'"2"',data:{selection:{...input.body.selection},full_trial:{can_approve:true}}}))
  ipcMain.handle('sherlog:backend-cancel-proposal',(_event,id)=>{s.cancelled.push(id);if(s.hold?.id===id)s.hold.stop()})
 },date)
 await page.getByRole('button',{name:'새 분석 시작',exact:true}).click();await page.locator('.log-selection-main').getByRole('button',{name:`${year}/${month}/15 날짜 폴더 있음`,exact:true}).click();await page.getByRole('button',{name:'다음 · 파싱 기준',exact:true}).click()

 const queue=page.getByRole('region',{name:'진행·대기 중인 분석',exact:true}),runs=queue.getByRole('region',{name:'프로파일 생성',exact:true}),toast=page.locator('.job-toast')
 // 1. '다른 작업 하기' closes the generation and the new-analysis window; the analysis waits in the drafts.
 //    A run is stopped from the home queue: the request is closed, the row goes away and no toast follows
 let dialog=await startProposal('bg-stop');const background=dialog.getByRole('button',{name:'다른 작업 하기',exact:true});await expect(background).toBeVisible();await background.click()
 await expect(dialog).not.toBeVisible();await expect(page.getByRole('dialog',{name:'새 분석',exact:true})).toHaveCount(0);await expect(page.getByRole('dialog',{name:'분석 작성 닫기',exact:true})).toHaveCount(0)
 await expect(runs).toContainText('bg-stop');await runs.getByRole('button',{name:'bg-stop 생성 취소',exact:true}).click()
 const confirm=page.getByRole('dialog',{name:'생성을 멈출까요?',exact:true});await expect(confirm).toContainText('지금까지 만든 내용은 저장되지 않아요');await shot('cancel-confirm')
 await confirm.getByRole('button',{name:'멈추기',exact:true}).click();await expect(confirm).not.toBeVisible();await expect(queue).toHaveCount(0)
 const ids=await app.evaluate(()=>({sent:globalThis.__bg.sent,cancelled:globalThis.__bg.cancelled}));expect(ids.cancelled).toEqual([ids.sent[0]])
 await page.waitForTimeout(500);await expect(toast).toHaveCount(0)

 // 2. the same draft again: a run shows on home under 프로파일 생성 with its progress
 await page.getByRole('button',{name:/임시 보관함/}).click();await page.getByRole('dialog',{name:'임시 보관함',exact:true}).getByRole('button',{name:'이어 작성',exact:true}).first().click()
 await expect(page.locator('.backend-profile-main')).toBeVisible()
 dialog=await startProposal('bg-ai');await dialog.getByRole('button',{name:'다른 작업 하기',exact:true}).click()
 await expect(queue.getByRole('region',{name:'로그 분석',exact:true})).toHaveCount(0);await expect(runs).toContainText('bg-ai');await expect(runs).toContainText('BG_TEST');await expect(runs).toContainText('36%',{timeout:5000})
 await expect(runs.getByRole('button',{name:'bg-ai 상태 보기',exact:true})).toBeVisible();await expect(runs.getByRole('button',{name:'bg-ai 생성 취소',exact:true})).toBeVisible()
 await expect(page.getByRole('status',{name:'작업 1건 진행 중',exact:true})).toBeAttached();await shot('home-running')

 // 3. another screen: the job panel lists it under 프로파일 생성
 await (await analysisMenu(page)).getByRole('button',{name:'분석 설정',exact:true}).click()
 const panel=page.getByRole('region',{name:'작업',exact:true});await expect(panel).toContainText('작업 1건 진행 중');if(await panel.getByRole('button',{name:'작업 패널 펼치기',exact:true}).count())await panel.getByRole('button',{name:'작업 패널 펼치기',exact:true}).click();await expect(panel).toContainText('프로파일 생성');await expect(panel).toContainText('bg-ai')
 await shot('panel-running')

 // 4. it ends: toast → 검토 opens that analysis at ②
 await app.evaluate(()=>globalThis.__bg.hold.done())
 await expect(toast).toContainText('bg-ai 프로파일이 준비됐어요');await shot('toast-ready')
 await toast.getByRole('button',{name:'검토',exact:true}).click()
 await expect(page.getByRole('dialog',{name:'새 분석',exact:true})).toBeVisible();await expect(page.locator('.backend-profile-main')).toBeVisible();await expect(page.locator('.backend-profile-main')).toContainText('AI 프로파일 준비됨')
 await shot('review-step2')
 for(const width of [1440,1280,1000]){await page.setViewportSize({width,height:900});expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)}
 writeFileSync(join(out,'profile-background-smoke.json'),JSON.stringify({directory,actual:['wizard, drafts, home queue groups, job panel, toast and 검토 navigation','cancel IPC channel from renderer to main'],simulated:['AI reply, its progress and the full-period trial over IPC; no AI provider or real LLM call']},null,2))
 console.log('PASS: background AI profile generation — queue, panel, toast, review and cancel; screenshots in '+directory)
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{await app?.close()})

// Synthetic logs + real Electron IPC/FastAPI/default executor. No AI calls or seeded result rows.
const {_electron:electron,expect}=require('@playwright/test')
const fs=require('node:fs'),{join,resolve}=require('node:path'),{spawnSync}=require('node:child_process')
const root=resolve(__dirname,'..'),out=join(root,'test-results');fs.mkdirSync(out,{recursive:true})
const directory=fs.mkdtempSync(join(out,'batch-admission-'))
const python=process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/dev-python/python.exe')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:python};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app,page
async function call(method,input){const result=await page.evaluate(({method,input})=>window.sherlog.backend[method](input),{method,input});if(!result.ok)throw Error(JSON.stringify(result));return result}
function copyDate(source,destination,from,to){
 fs.mkdirSync(destination,{recursive:true})
 const iso=value=>`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`
 for(const entry of fs.readdirSync(source,{withFileTypes:true})){
  const target=join(destination,entry.name.replaceAll(from,to)),original=join(source,entry.name)
  if(entry.isDirectory())copyDate(original,target,from,to)
  else fs.writeFileSync(target,fs.readFileSync(original,'utf8').replaceAll(iso(from),iso(to)).replaceAll(iso(from).replaceAll('-','/'),iso(to).replaceAll('-','/')).replaceAll(from,to))
 }
}
;(async()=>{
 const generated=spawnSync(python,['-B','-X','utf8',join(__dirname,'generate-live-executor.py')],{input:JSON.stringify({output:join(directory,'logs')}),encoding:'utf8',windowsHide:true})
 if(generated.status!==0)throw Error(generated.stderr)
 const fixture=JSON.parse(generated.stdout),dates=[fixture.date,fixture.date.slice(0,6)+'07',fixture.date.slice(0,6)+'08']
 for(const date of dates.slice(1)){
  copyDate(fixture.root.replace('{날짜}',fixture.date),fixture.root.replace('{날짜}',date),fixture.date,date)
  const alarm=fs.readFileSync(fixture.alarm.replace('{날짜}',fixture.date),'utf8')
  const slash=value=>`${value.slice(0,4)}/${value.slice(4,6)}/${value.slice(6)}`
  fs.writeFileSync(fixture.alarm.replace('{날짜}',date),alarm.replaceAll(fixture.date,date).replaceAll(slash(fixture.date),slash(date)))
 }
 app=await electron.launch({args:[root,`--user-data-dir=${join(directory,'userData')}`],env});page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000})
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 const config=await call('getSettings',{}),source={source_type:'SYNTHETIC',masking_scope:'FE batch test synthetic fixture'}
 const saved=await call('replaceSettings',{if_match:config.etag,body:{...config.data,modules:[{module_id:null,equipment_id:'FE_BATCH',pm:'Module1',aliases:[],root:{...source,path_template:fixture.root},default_profile_version:null,default_baselines:[]}],alarm_roots:{FE_BATCH:{...source,path_template:fixture.alarm}},default_module_id:null}})
 const module=saved.data.modules[0],profile=await call('createProfile',{body:{profile:fixture.profile}})
 const validated=await call('validateProfile',{query:{profile_version:profile.data.profile_version},if_match:profile.etag,body:{selection:{module_id:module.module_id,target_date:fixture.date},allow_alarm_unavailable:false}})
 await call('approveProfile',{query:{profile_version:profile.data.profile_version},if_match:validated.etag})
 const current=await call('getSettings',{});await call('replaceSettings',{if_match:current.etag,body:{...current.data,modules:current.data.modules.map(row=>({...row,default_profile_version:profile.data.profile_version})),default_module_id:module.module_id}})
 await page.reload();await page.getByRole('button',{name:'새 분석 시작',exact:true}).click()
 for(const date of dates){await page.locator(`.selection-calendar button[data-date="${date}"]`).click();await expect(page.getByRole('button',{name:'다음 · 읽는 방법',exact:true})).toBeEnabled()}
 const selected=page.getByRole('group',{name:'분석할 날짜',exact:true});await expect(selected).toContainText('선택한 날짜 3/10')
 // Same keyboard calendar contract: moving focus does not alter the selected set.
 const last=page.locator(`.selection-calendar button[data-date="${dates[2]}"]`);await last.focus();await last.press('ArrowLeft');await expect(page.locator(`.selection-calendar button[data-date="${dates[1]}"]`)).toBeFocused();await expect(selected).toContainText('선택한 날짜 3/10')
 await page.getByRole('button',{name:'분석 창 닫기',exact:true}).click();await page.getByRole('button',{name:'임시 저장',exact:true}).click()
 await page.getByRole('button',{name:/^임시 보관함/}).click();await page.getByRole('button',{name:'이어 작성',exact:true}).click();await expect(selected).toContainText('선택한 날짜 3/10')
 for(const date of dates)await expect(page.locator(`.selection-calendar button[data-date="${date}"]`)).toHaveAttribute('aria-pressed','true')
 await page.getByRole('button',{name:'다음 · 읽는 방법',exact:true}).click()
 const reading=page.locator('.backend-profile-main');await reading.getByRole('button',{name:'현재 파일 표본 검증',exact:true}).click()
 await expect(reading.getByRole('region',{name:'실제 표본 검증 리포트',exact:true})).toBeVisible({timeout:30000})
 const warning=reading.getByRole('checkbox',{name:'반환된 검증 경고를 확인했어요',exact:true});if(await warning.count())await warning.check()
 await page.getByRole('button',{name:'다음 · 비교 기준',exact:true}).click();await page.getByRole('button',{name:'다음',exact:true}).click()
 const status=page.locator('.backend-job-main');await expect(status).toContainText('3개 날짜를 같은 모듈')
 await page.getByRole('button',{name:'3개 날짜 분석 시작',exact:true}).click()
 // -317: 접수 결과는 새 분석 창 안에서 잠시 보인 뒤 홈으로 간다(홈에는 작업 목록 하나)
 const receipt=page.getByRole('region',{name:'접수 결과',exact:true});await expect(receipt).toContainText('3/3개 접수됨',{timeout:60000});await expect(receipt.locator('li')).toHaveCount(3)
 await expect(page.getByRole('dialog',{name:'새 분석',exact:true})).not.toBeVisible({timeout:10000});await expect(receipt).toHaveCount(0)
 const jobs=(await call('listJobs',{query:{mode:'full',limit:100}})).data.items
 expect(jobs).toHaveLength(3);expect(jobs.map(job=>job.target_date).sort()).toEqual(dates)
 for(const job of jobs)await expect.poll(async()=>(await call('getJob',{path:{job_id:job.job_id}})).data.status,{timeout:120000,intervals:[300,1000]}).toBe('completed')
 await expect(page.getByRole('table',{name:'실제 분석 작업 이력',exact:true}).locator('tbody tr[data-job-id]')).toHaveCount(3,{timeout:12000})
 // A new batch using the same scope gets the real server's duplicate response if one is active;
 // deterministic 409/503/partial/unknown scenarios are covered in job-api.test.mjs.
 for(const theme of ['light','dark']){await page.evaluate(value=>document.documentElement.dataset.theme=value,theme);for(const width of [1440,1000,640]){await page.setViewportSize({width,height:1000});expect(await page.getByRole('region',{name:'진행·대기 중인 분석',exact:true}).evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true)}}
 await page.setViewportSize({width:1440,height:1000});await page.evaluate(()=>document.documentElement.dataset.theme='light');await page.screenshot({path:join(out,'BATCH_ADMISSION_296.png'),fullPage:true})
 console.log('PASS actual batch: three-date selection and draft restoration, keyboard focus, three real admissions and completions, home receipts/history, themes/layout; no AI')
})().catch(async error=>{console.error(error);await page?.screenshot({path:join(out,'batch-admission-error.png'),fullPage:true}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close()})

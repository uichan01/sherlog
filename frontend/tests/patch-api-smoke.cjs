// Generate two synthetic days, analyze through the owned real executor, then compare through the actual UI.
const {_electron:electron,expect}=require('@playwright/test'),{selectOption}=require('./select-helper.cjs')
const {resolve,join}=require('node:path'),{mkdirSync,mkdtempSync,writeFileSync}=require('node:fs'),{spawnSync}=require('node:child_process')
const root=resolve(__dirname,'..'),out=join(root,'test-results');mkdirSync(out,{recursive:true});const directory=mkdtempSync(join(out,'patch-api-')),userData=join(directory,'userData'),python=process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/dev-python/python.exe')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:python};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
const ab=process.argv.includes('--ab'),artifact=ab?'patch-ab':'patch-api'
const changes={added:'새로 생김',removed:'사라짐',increased:'증가',decreased:'감소',same:'변화 없음'}
let app,page
async function call(method,input){return page.evaluate(async({method,input})=>{const r=await window.sherlog.backend[method](input);if(!r.ok)throw Error(JSON.stringify(r));return r.data},{method,input})}

async function bulkPicks(panel,picked){
 const group=name=>panel.getByRole('group',{name:`${name} 비교 공정`,exact:true}),boxes=name=>group(name).getByRole('checkbox')
 const action=(name,verb)=>group(name).getByRole('button',{name:`${name} 공정 전체 ${verb}`,exact:true})
 for(const [i,name] of ['A','B'].entries()){
  await expect(boxes(name)).toHaveCount(picked[i].length);await expect(action(name,'해제')).toBeDisabled()
  await action(name,'선택').focus();await page.keyboard.press('Enter')
  for(const box of await boxes(name).all())await expect(box).toBeChecked()
  await expect(action(name,'선택')).toBeDisabled();await expect(group(name)).toContainText(`${name} 공정 ${picked[i].length}개 선택`)
 }
 for(const [name,other] of [['A','B'],['B','A']]){
  await action(name,'해제').click();await expect(action(name,'해제')).toBeDisabled()
  for(const box of await boxes(name).all())await expect(box).not.toBeChecked()
  for(const box of await boxes(other).all())await expect(box).toBeChecked()
  await expect(panel.getByRole('button',{name:'패치 비교 실행',exact:true})).toBeDisabled()
  await boxes(name).first().check();if(await boxes(name).count()>1)await expect(action(name,'선택')).toBeEnabled()
  if(await action(name,'선택').isEnabled())await action(name,'선택').click()
 }
 for(const width of [1366,1920]){
  await page.setViewportSize({width,height:width===1366?768:1080})
  for(const theme of ['light','dark']){
   await page.evaluate(t=>document.documentElement.dataset.theme=t,theme)
   for(const name of ['A','B']){const header=group(name).locator('.backend-patch-runs-header');await header.scrollIntoViewIfNeeded();const size=await header.evaluate(n=>({width:n.clientWidth,scroll:n.scrollWidth}));expect(size.scroll).toBeLessThanOrEqual(size.width+1)}
   await page.screenshot({path:join(out,`${artifact}-bulk-${width}-${theme}.png`)})
  }
 }
 await page.setViewportSize({width:1440,height:1000})
}

const rank={added:0,removed:1,increased:2,decreased:2,same:3},byChange=rows=>rows.map((row,i)=>({row,i})).sort((a,b)=>rank[a.row.change]-rank[b.row.change]||a.i-b.i).map(x=>x.row)
async function cells(row,texts,counts){const all=row.locator('td,th');for(const [i,text] of texts.entries())await expect(all.nth(i)).toHaveText(text);for(const [i,n] of counts.entries())await expect(all.nth(texts.length+i)).toContainText(new RegExp(`공정${n.toLocaleString('ko-KR')}회 · 공정당`))}
async function checkEvents(panel,rows){
 rows=byChange(rows);await expect(panel).toBeVisible();await expect(panel.locator('tbody tr')).toHaveCount(rows.length)
 for(const [i,row] of rows.entries())await cells(panel.locator('tbody tr').nth(i),[changes[row.change],row.level,`${row.pm??'미기록'} / ${row.submodule??'미기록'}`,row.template],[row.before,row.after])
 if(!rows.length)await expect(panel.getByRole('status')).toContainText('해당 없음')
}
function checkTruth(raw,truth){
 const changed=new Set();for(const d of truth){
  if(d.item==='event_count'){const row=raw.events.filter(x=>x.submodule===d.submodule&&x.level===d.level&&x.template===d.message);expect(row).toHaveLength(1);expect([row[0].before,row[0].after]).toEqual([d.a,d.b]);changed.add(`events:${row[0].submodule}:${row[0].level}:${row[0].template}`)}
  else if(d.item==='alarm_count'){const row=raw.alarms.filter(x=>x.alarm_id===d.alarm_id.replace(/^0+/,''));expect(row).toHaveLength(1);expect(row[0].after-row[0].before).toBe(d.b-d.a);changed.add(`alarms:${row[0].alarm_id}`)}
  else {const key=d.item==='process_time'?'process':`step:${d.step_no}:${d.step_name}`;const rows=raw.steps.filter(x=>x.recipe===d.recipe&&x.process_type===d.process_type&&x.key===key);expect(rows).toHaveLength(1);expect(rows[0].delta_ms).toBeCloseTo(d.delta_ms,6);expect([rows[0].before_count,rows[0].after_count]).toEqual([d.runs,d.runs]);changed.add(`steps:${d.recipe}:${d.process_type}:${key}`)}
 }
 expect(raw.incidents.every(x=>x.change==='same')).toBe(true)
 expect(raw.events.filter(x=>!changed.has(`events:${x.submodule}:${x.level}:${x.template}`)).every(x=>x.change==='same')).toBe(true)
 expect(raw.alarms.filter(x=>!changed.has(`alarms:${x.alarm_id}`)).every(x=>x.change==='same')).toBe(true)
 const steady=raw.steps.filter(x=>!changed.has(`steps:${x.recipe}:${x.process_type}:${x.key}`));expect(steady.length).toBeGreaterThan(0);expect(steady.every(x=>x.delta_ms===0)).toBe(true)
}
async function checkTruthScreen(panel,truth,raw){
 for(const d of truth){
  if(d.item==='event_count'){const row=panel.getByRole('region',{name:'실제 패치 로그 변화',exact:true}).locator('tbody tr').filter({hasText:d.message});await cells(row,['새로 생김',d.level,`${d.pm} / ${d.submodule}`,d.message],[d.a,d.b])}
  else if(d.item==='alarm_count'){const row=panel.getByRole('region',{name:'실제 패치 알람 변화',exact:true}).locator('tbody tr').filter({hasText:d.alarm_id.replace(/^0+/, '')});const expected=raw.alarms.find(x=>x.alarm_id===d.alarm_id.replace(/^0+/,''));await cells(row,[changes[expected.change],`${expected.pm} / ${expected.alarm_id}`],[expected.before,expected.after])}
  else {const key=d.item==='process_time'?'process':`step:${d.step_no}:${d.step_name}`;const name=d.item==='process_time'?'공정 전체':`Step ${d.step_no} · ${d.step_name}`;const row=panel.getByRole('region',{name:'실제 패치 수행 시간',exact:true}).locator('tbody tr').filter({hasText:d.recipe}).filter({has:page.getByRole('rowheader',{name:new RegExp(`^${name}`)})});await expect(row).toHaveCount(1);await expect(row).toContainText('+60초')}
 }
}

;(async()=>{
 const generated=spawnSync(python,['-B','-X','utf8',join(__dirname,ab?'generate-patch-ab.py':'generate-patch-api.py')],{input:JSON.stringify({output:join(directory,'logs')}),encoding:'utf8',windowsHide:true});if(generated.status!==0)throw Error(generated.stderr);const fixture=JSON.parse(generated.stdout);expect(fixture.dates.length).toBeGreaterThanOrEqual(2)
 app=await electron.launch({args:[root,`--user-data-dir=${userData}`],env});page=await app.firstWindow();page.setDefaultTimeout(20000);await page.setViewportSize({width:1440,height:1000});await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 const settings=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(settings.ok).toBe(true);const saved=await call('replaceSettings',{if_match:settings.etag,body:{...settings.data,modules:[{module_id:null,equipment_id:'FE_PATCH_SYNTHETIC',pm:'Module1',aliases:fixture.aliases??[],root:{path_template:fixture.root,source_type:'SYNTHETIC',masking_scope:'FE patch comparison synthetic logs'},default_profile_version:null,default_baselines:[]}],alarm_roots:{FE_PATCH_SYNTHETIC:{path_template:fixture.alarm,source_type:'SYNTHETIC',masking_scope:'FE synthetic alarm'}},default_module_id:null}});const module=saved.modules[0]
 const profile=await page.evaluate(body=>window.sherlog.backend.createProfile({body:{profile:body}}),fixture.profile);expect(profile.ok).toBe(true);const validated=await page.evaluate(async input=>window.sherlog.backend.validateProfile(input),{query:{profile_version:profile.data.profile_version},if_match:profile.etag,body:{selection:{module_id:module.module_id,target_date:fixture.dates[0]},allow_alarm_unavailable:true}});expect(validated.ok).toBe(true);await call('approveProfile',{query:{profile_version:profile.data.profile_version},if_match:validated.etag})
 const jobs=[];const sides=fixture.sides??fixture.dates.slice(0,2).map(date=>({date,root:fixture.root,alarm:fixture.alarm}));for(const [index,side] of sides.entries()){const date=side.date;if(index&&ab){const current=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(current.ok).toBe(true);await call('replaceSettings',{if_match:current.etag,body:{...current.data,modules:current.data.modules.map(m=>({...m,root:{...m.root,path_template:side.root}})),alarm_roots:{FE_PATCH_SYNTHETIC:{...current.data.alarm_roots.FE_PATCH_SYNTHETIC,path_template:side.alarm}}}})}const created=await call('createJob',{body:{module_id:module.module_id,target_date:date,profile_version:profile.data.profile_version,mode:'full',baselines:[],allow_alarm_unavailable:true}});await expect.poll(async()=>(await call('getJob',{path:{job_id:created.job_id}})).status,{timeout:180000,intervals:[250,500,1000]}).toBe('completed');jobs.push(created.job_id)}
 // -307: 화면처럼 레시피·공정 하나를 정하고 그 공정(paired, 중단 포함)을 양쪽 모두 고른다. 두 세트 모두 TEST_RCP_02를 돌린다(S5는 이 공정이 중단)
 const usable=x=>x.pairing_status==='paired'&&x.process_type&&x.attributes.recipe.state==='confirmed'&&x.attributes.recipe.value,scopeOf=x=>`${x.attributes.recipe.value} · ${x.process_type}`
 const runs=[];for(const job of jobs)runs.push((await call('listExecutions',{path:{job_id:job},query:{execution_type:'process',limit:500}})).items.filter(usable))
 const scope='TEST_RCP_02 · PROC',picked=runs.map((r,i)=>r.filter(x=>scopeOf(x)===scope).map(x=>({job_id:jobs[i],execution_id:x.execution_id})));expect(picked[0].length).toBeGreaterThan(0);expect(picked[1].length).toBeGreaterThan(0)
 const raw=await call('comparePatches',{body:{before:{executions:picked[0]},after:{executions:picked[1]}}});if(!ab)expect(raw.incidents.some(x=>x.change==='added')).toBe(true);expect(raw.steps.some(x=>x.delta_ms!==null&&x.delta_ms!==0)).toBe(true)
 if(ab)checkTruth(raw,fixture.truth);
 await page.reload();await page.getByRole('table',{name:'실제 분석 작업 이력',exact:true}).getByRole('button',{name:`${jobs[0]} 결과 보기`,exact:true}).click();await expect(page.locator('.actual-result-main')).toBeVisible();let container=page.locator('[data-analysis-page="backend-results"]');await container.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'패치 비교',exact:true}).click();const panel=page.getByRole('region',{name:'실제 패치 버전 비교',exact:true});await expect(panel).toBeVisible();await expect(panel.getByRole('combobox',{name:'패치 버전 2 (B)',exact:true})).toBeEnabled()
 await expect(panel).toContainText('패치 버전 1(A)·2(B) 분석 선택 필요');await selectOption(panel.getByRole('combobox',{name:'패치 버전 2 (B)',exact:true}),jobs[1]);await expect(panel.getByRole('button',{name:'패치 비교 실행',exact:true})).toBeDisabled();await selectOption(panel.getByRole('combobox',{name:'레시피 · 공정 (A·B 공통)',exact:true}),scope);await expect(panel).toContainText('A 공정 1개 이상 선택 필요');await bulkPicks(panel,picked);await panel.getByRole('button',{name:'패치 비교 실행',exact:true}).focus();await page.keyboard.press('Enter')
 const incidents=panel.getByRole('region',{name:'실제 패치 사건 변화',exact:true}),alarms=panel.getByRole('region',{name:'실제 패치 알람 변화',exact:true}),steps=panel.getByRole('region',{name:'실제 패치 수행 시간',exact:true}),events=panel.getByRole('region',{name:'실제 패치 로그 변화',exact:true});await expect(incidents).toBeVisible();await expect(panel.getByRole('heading',{name:'비교 결과',exact:true})).toBeFocused();await expect(panel.getByRole('button',{name:'실행 결과로',exact:true})).toHaveCount(0);for(const side of ['before','after'])await expect(panel.getByRole('img',{name:'패치 버전별 수행 시간 평균 비교',exact:true}).locator(`g.${side} path`)).toHaveAttribute('d',/^M[0-9.]+,[0-9.]+ L/);await expect(incidents.locator('tbody tr')).toHaveCount(raw.incidents.length);await expect(alarms.locator('tbody tr')).toHaveCount(raw.alarms.length);await expect(steps.locator('tbody tr')).toHaveCount(raw.steps.length);const labels=await steps.locator('tbody tr th').allTextContents();expect(labels[0]).toContain('공정 전체');const stepOrder=labels.slice(1).map(label=>{const match=/Step (\d+).*?(?:\(#(\d+)\))?[^#]*$/.exec(label);expect(match).not.toBeNull();return [Number(match[1]),Number(/\(#(\d+)\)/.exec(label)?.[1]??1)]});for(let i=1;i<stepOrder.length;i++)expect(stepOrder[i][0]>stepOrder[i-1][0]||(stepOrder[i][0]===stepOrder[i-1][0]&&stepOrder[i][1]>=stepOrder[i-1][1])).toBe(true);if(!ab)await expect(incidents).toContainText('새로 생김');await checkEvents(events,raw.events);if(ab)await checkTruthScreen(panel,fixture.truth,raw);if(raw.steps.some(x=>x.reason==='not_in_before'))await expect(steps).toContainText('A에 없음')
 await expect(panel).not.toContainText('파라미터 겹쳐 보기');await expect(panel).not.toContainText('실행당 오류 관측')
 for(const theme of ['light','dark']){await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);expect(await incidents.locator('header').evaluate(h=>getComputedStyle(h).backgroundColor===getComputedStyle(h.parentElement).backgroundColor)).toBe(true);expect(await events.locator('header').evaluate(h=>getComputedStyle(h).backgroundColor===getComputedStyle(h.parentElement).backgroundColor)).toBe(true);await page.screenshot({path:join(out,`${artifact}-${theme}.png`),fullPage:true})}
 await panel.getByRole('button',{name:'A 공정 전체 해제',exact:true}).click();await expect(incidents).toHaveCount(0);await expect(panel.getByRole('button',{name:'패치 비교 실행',exact:true})).toBeDisabled();for(const box of await panel.getByRole('group',{name:'B 비교 공정',exact:true}).getByRole('checkbox').all())await expect(box).toBeChecked();await panel.getByRole('button',{name:'A 공정 전체 선택',exact:true}).click();await panel.getByRole('button',{name:'패치 비교 실행',exact:true}).click();await expect(incidents).toBeVisible()
 await panel.getByRole('button',{name:'A/B 바꾸기',exact:true}).click();await expect(incidents).toHaveCount(0);await expect(events).toHaveCount(0);await panel.getByRole('button',{name:'패치 비교 실행',exact:true}).click();await expect(incidents).toBeVisible();if(ab)await expect(events).toContainText('사라짐');else await expect(incidents).toContainText('사라짐');const reversed=await call('comparePatches',{body:{before:{executions:picked[1]},after:{executions:picked[0]}}});await checkEvents(events,reversed.events);await expect(panel).not.toContainText('원본 분석 보기');container=page.locator('[data-analysis-page="backend-results"]');await container.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'이상 분석',exact:true}).click();await expect(panel).toHaveCount(0);await container.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'패치 비교',exact:true}).click();await expect(panel).toBeVisible();await checkEvents(events,reversed.events);for(const width of [1440,1000]){await page.setViewportSize({width,height:1000});expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)}await expect(panel.getByRole('button',{name:'실행 결과로',exact:true})).toHaveCount(0)
 writeFileSync(join(out,`${artifact}-smoke.json`),JSON.stringify({directory,jobs,response:raw,truth:fixture.truth??null,passed:[ab?'DATA site A/B truth: WARN 0→31, alarm +3, process and Step +60000ms':'real generated S3/S5 logs, owned executor completed both analyses','actual comparePatches events row cells, counts, alarms, Step deltas and null reasons in renderer','one recipe·type, every completed process picked on both sides, keyboard Enter, A/B swap invalidates then reverses changes','result kept after another menu, token themes, 1440/1000 width'],limits:[ab?'synthetic site A/B, not field equipment data':'synthetic S3/S5, not field equipment data','no per-row event reference, parameter chart, ordering diff or per-run rate from comparison API','profile_changed/truncation/error/late response verified by model tests, not injected real server failures']},null,2));console.log('PASS actual patch comparison',JSON.stringify({ab,jobs,events:raw.events.length,incidents:raw.incidents.length,alarms:raw.alarms.length,steps:raw.steps.length}))
})().catch(async e=>{console.error(e);await page?.screenshot({path:join(out,`${artifact}-error.png`),fullPage:true}).catch(()=>{});process.exitCode=1}).finally(async()=>await app?.close())

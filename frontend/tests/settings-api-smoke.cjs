// Actual renderer -> preload -> main -> owned Python -> settings file. Isolated userData only.
const { _electron: electron, expect } = require('@playwright/test')
const { resolve, join } = require('node:path')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')
const root=resolve(__dirname,'..'),output=resolve(root,'test-results');mkdirSync(output,{recursive:true})
const directory=mkdtempSync(join(output,'settings-api-')),logs=join(directory,'logs'),python=process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../backend/.venv/Scripts/python.exe')
mkdirSync(join(logs,'20261028'),{recursive:true});writeFileSync(join(logs,'20261028','Submodule1_18.log'),'[2026/10/28 18:00:00.000][Module1] [Submodule4] ===> Run FUNCTION3 mode.\n')
writeFileSync(join(logs,'20261028','Submodule2_18.log'),'[2026/10/28 18:00:01.000][Module2] [Submodule4] ===> Run FUNCTION3 mode.\n')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:python};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app, debugPage
const launch=async(extra={})=>{app=await electron.launch({args:[root,`--user-data-dir=${join(directory,'userData')}`],env:{...env,...extra}});const page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000});debugPage=page;return page}
const settings=async page=>{await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click();return page.locator('.settings-main')}
;(async()=>{
 let page=await launch();let main=await settings(page)
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 await expect(main.getByRole('button',{name:'모듈 추가',exact:true})).toBeEnabled()
 await expect(main).not.toContainText('서버에서 저장된 설정을 불러왔어요.')
 await expect(main).not.toContainText('실제 백엔드 설정이에요')
 await expect(main).not.toContainText('서버 설정 조회·저장 차수')
 await expect(main.getByRole('tab',{name:'파싱 프로파일',exact:true})).toHaveCount(0)
 await expect(main.locator('tbody tr')).toHaveCount(0)
 await expect(main.getByLabel('로그 날짜 조회 월',{exact:true})).toHaveCount(0)
 for(const equipment of ['EQ-01','EQ-02']){
  await main.getByRole('button',{name:'모듈 추가',exact:true}).click();const dialog=page.getByRole('dialog',{name:'모듈 추가',exact:true})
  await dialog.getByLabel('설비 식별번호',{exact:true}).fill(equipment)
  await app.evaluate(({dialog},path)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[path]})},logs);await dialog.getByRole('button',{name:'로그 루트 폴더 선택',exact:true}).click();await dialog.getByRole('checkbox').first().check()
  await dialog.getByRole('button',{name:'선택한 모듈 등록',exact:true}).click();await expect(dialog).not.toBeVisible()
 }
 await expect(main.locator('tbody tr')).toHaveCount(2)
 // Every module editor uses equipment logs and allows clearing optional masking.
 for(const scope of ['설비명 가명 처리','']){
  await main.getByRole('button',{name:'모듈 1 수정',exact:true}).click();const editor=page.getByRole('dialog',{name:'모듈 경로 수정',exact:true})
  await expect(editor.getByLabel('데이터 출처',{exact:true})).toHaveCount(0)
  await editor.getByLabel('마스킹 범위',{exact:true}).fill(scope);await editor.getByRole('button',{name:'목록에 적용',exact:true}).click()
  await main.getByRole('button',{name:'설정 저장',exact:true}).click();await expect(main).toContainText('서버에 설정을 저장했어요.')
  const saved=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(saved.data.modules[0].root).toMatchObject({source_type:'REAL',masking_scope:scope})
 }
 // Keep equipment-specific alarm paths and default identity across a normal settings save.
 for(const id of ['EQ-01','EQ-02'])await main.getByLabel(`${id} 알람 경로`,{exact:true}).fill(join(directory,id,'{날짜}.log'))
 await main.getByRole('button',{name:'설정 저장',exact:true}).click();await expect(main).toContainText('서버에 설정을 저장했어요.')
 const registered=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(registered.ok).toBe(true);expect(new Set(registered.data.modules.map(row=>row.module_id)).size).toBe(2);expect(Object.keys(registered.data.alarm_roots)).toEqual(['EQ-01','EQ-02']);for(const value of Object.values(registered.data.alarm_roots))expect(value).toMatchObject({source_type:'REAL',masking_scope:''});await expect(main.getByLabel('데이터 출처',{exact:true})).toHaveCount(0)
 await main.getByRole('tab',{name:'분석 기본값',exact:true}).click()
 const deviation=main.getByRole('spinbutton',{name:'기준 초과 (%)',exact:true})
 await deviation.fill('9');await main.getByRole('button',{name:'설정 저장',exact:true}).click();await expect(main).toContainText('서버에 설정을 저장했어요.')
 const saved=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(saved.data.defaults.deviation_percent).toBe(9);expect(saved.data.modules[0].root.source_type).toBe('REAL')
 await deviation.fill('11')
 await page.evaluate(async()=>{const value=await window.sherlog.backend.getSettings({});const next=await window.sherlog.backend.replaceSettings({if_match:value.etag,body:{...value.data,retention_count:60}});if(!next.ok)throw Error(next.error.code)})
 await main.getByRole('button',{name:'설정 저장',exact:true}).click();await expect(main.getByRole('alert')).toContainText('다른 곳에서 설정이 변경')
 await expect(deviation).toHaveValue('11');await expect(main.getByRole('button',{name:'설정 저장',exact:true})).toBeDisabled()
 await main.getByRole('button',{name:'최신 설정 불러오기',exact:true}).click();let reload=page.getByRole('dialog',{name:'최신 설정 다시 불러오기',exact:true})
 await reload.getByRole('button',{name:'계속 편집',exact:true}).click();await expect(deviation).toHaveValue('11')
 await main.getByRole('button',{name:'최신 설정 불러오기',exact:true}).click();await reload.getByRole('button',{name:'변경 버리고 불러오기',exact:true}).click()
 await expect(deviation).toHaveValue('9');await expect(main.getByRole('spinbutton',{name:'결과 보관 건수',exact:true})).toHaveValue('60')
 await page.screenshot({path:join(output,'settings-api-light.png'),fullPage:true});await page.getByRole('button',{name:'다크 테마로 전환',exact:true}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','dark');await page.screenshot({path:join(output,'settings-api-dark.png'),fullPage:true})
 await app.close();app=null
 page=await launch();main=await settings(page);await expect(main.getByRole('button',{name:'모듈 추가',exact:true})).toBeEnabled({timeout:25000});await expect(main.locator('tbody tr')).toHaveCount(2)
 await main.getByRole('tab',{name:'분석 기본값',exact:true}).click();await expect(main.getByRole('spinbutton',{name:'기준 초과 (%)',exact:true})).toHaveValue('9');await expect(main.getByRole('spinbutton',{name:'결과 보관 건수',exact:true})).toHaveValue('60')
 await app.close();app=null
 page=await launch({SHERLOG_PYTHON_EXECUTABLE:join(directory,'missing.exe')});main=await settings(page);await expect(main.getByRole('alert')).toContainText('설정 요청 실패',{timeout:25000});await expect(main.getByRole('button',{name:'모듈 추가',exact:true})).toBeDisabled();await expect(main.locator('tbody tr')).toHaveCount(0)
 writeFileSync(join(output,'settings-api-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),passed:['folder-based module registration with server IDs on two equipment','equipment alarm roots, policy save and relaunch persistence','ETag conflict keeps draft, cancel reload, explicit latest settings','light/dark screen and missing Python locks editor without mock fallback'],directory},null,2));console.log('PASS: real settings UI, metadata, persistence/relaunch, ETag conflict and startup failure')
})().catch(async error=>{console.error(error);if(debugPage){writeFileSync(join(output,'settings-identity-failure.txt'),await debugPage.locator('.settings-alarm-panel').ariaSnapshot().catch(()=>''));await debugPage.screenshot({path:join(output,'settings-identity-failure.png')}).catch(()=>{})}process.exitCode=1}).finally(async()=>{await app?.close()})

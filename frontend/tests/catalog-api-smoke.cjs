// Production built renderer -> preload -> main -> real owned Python catalog worker.
const { _electron: electron, expect } = require('@playwright/test')
const { resolve, join } = require('node:path')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')
const root=resolve(__dirname,'..'),output=join(root,'test-results');mkdirSync(output,{recursive:true})
const directory=mkdtempSync(join(output,'catalog-api-')),logs=join(directory,'logs'),today=new Date(),year=today.getFullYear(),month=String(today.getMonth()+1).padStart(2,'0'),date=`${year}${month}15`,empty=`${year}${month}16`
const day=join(logs,date);mkdirSync(day,{recursive:true});mkdirSync(join(logs,empty),{recursive:true})
for(let index=0;index<105;index++)writeFileSync(join(day,`synthetic-${String(index).padStart(3,'0')}.log`),'Synthetic metadata-only test file\n')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/backend/python/python.exe')};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app
;(async()=>{
 app=await electron.launch({args:[root,`--user-data-dir=${join(directory,'userData')}`],env});const page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000})
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 await page.getByRole('button',{name:'새 분석 시작',exact:true}).click();const main=page.locator('.log-selection-main')
 await expect(main.getByRole('heading',{name:'등록된 모듈이 없어요',exact:true})).toBeVisible()
 await main.getByRole('button',{name:'모듈·경로 설정',exact:true}).click()
 const settings=page.locator('.settings-main');await expect(settings).toContainText('서버에서 저장된 설정을 불러왔어요.')
 for(const [name,path] of [['Module1',join(logs,'{날짜}')],['Module2',join(directory,'missing','{날짜}')]]){
   await settings.getByRole('button',{name:'모듈 추가',exact:true}).click();const dialog=page.getByRole('dialog',{name:'모듈 추가',exact:true})
   await dialog.getByRole('textbox',{name:'모듈 이름',exact:true}).fill(name);await dialog.getByRole('textbox',{name:'로그 경로 틀',exact:true}).fill(path);await dialog.getByRole('combobox',{name:'데이터 출처',exact:true}).selectOption('SYNTHETIC');await dialog.getByRole('textbox',{name:'마스킹 범위',exact:true}).fill('synthetic catalog metadata test');await dialog.getByRole('button',{name:'목록에 적용',exact:true}).click()
 }
 await settings.getByRole('button',{name:'설정 저장',exact:true}).click();await expect(settings).toContainText('서버에 설정을 저장했어요.')
 await settings.getByRole('button',{name:'새 분석 시작',exact:true}).click()
 await expect(main.getByRole('radio',{name:'Module1',exact:true})).toBeEnabled();await expect(main.getByRole('radio',{name:'Module2',exact:true})).toBeDisabled();await expect(main).toContainText('경로 없음')
 const dayButton=main.getByRole('button',{name:`${year}/${month}/15 날짜 폴더 있음`,exact:true})
 await dayButton.click();await expect(main).toContainText('발견한 파일 105개')
 const files=main.getByRole('region',{name:'실제 파일 메타데이터 목록',exact:true})
 await expect(files.locator('tbody tr')).toHaveCount(100);await expect(files).toContainText('분류 미요청');await expect(main).toContainText('본문 파싱 후 확인 · 현재 미조회')
 await files.getByRole('button',{name:'다음 파일 페이지',exact:true}).click();await expect(files.locator('tbody tr')).toHaveCount(5)
 await files.getByRole('button',{name:'이전 파일 페이지',exact:true}).click();await expect(files.locator('tbody tr')).toHaveCount(100)
 await main.getByRole('button',{name:'다음 · 읽는 방법',exact:true}).click();await expect(page.locator('.backend-profile-main')).toContainText('실제 프로파일과 표본 검증이에요');await expect(page.locator('.backend-profile-main')).not.toContainText('읽기 결과는 목업이에요');await page.locator('.backend-profile-main').getByRole('button',{name:'이전 · 로그 선택',exact:true}).click()
 await main.getByRole('button',{name:`${year}/${month}/16 날짜 폴더 있음`,exact:true}).click();await expect(main).toContainText('발견한 파일 0개');await expect(main.getByRole('button',{name:'다음 · 읽는 방법',exact:true})).toBeDisabled()
 await main.getByRole('button',{name:'다음 달',exact:true}).click();await expect(main).toContainText('이 달에는 날짜 폴더가 없어요.');await expect(files).not.toBeVisible()
 await main.getByRole('button',{name:'이전 달',exact:true}).click();await dayButton.click();await expect(files.locator('tbody tr')).toHaveCount(100)
 writeFileSync(join(day,'added-after-snapshot.log'),'synthetic new file')
 await files.getByRole('button',{name:'다음 파일 페이지',exact:true}).click();await expect(main.getByRole('alert')).toContainText('처음부터 다시 조회');await expect(main.getByRole('button',{name:'다음 · 읽는 방법',exact:true})).toBeDisabled()
 await main.getByRole('button',{name:'요약 다시 조회',exact:true}).click();await expect(main).toContainText('발견한 파일 106개')
 await page.evaluate(async()=>{const value=await window.sherlog.backend.getSettings({});const saved=await window.sherlog.backend.replaceSettings({if_match:value.etag,body:{...value.data,retention_count:31}});if(!saved.ok)throw Error(saved.error.code)})
 await files.getByRole('button',{name:'다음 파일 페이지',exact:true}).click();await expect(main.getByRole('alert')).toContainText('서버 설정이 변경')
 await main.getByRole('button',{name:'설정·접근 상태 새로 조회',exact:true}).click();await dayButton.click();await expect(main).toContainText('발견한 파일 106개')
 await page.screenshot({path:join(output,'catalog-api-light.png'),fullPage:true});await page.getByRole('button',{name:'다크 테마로 전환',exact:true}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','dark');await page.screenshot({path:join(output,'catalog-api-dark.png'),fullPage:true})
 for(const width of [1440,1280,1000]){await page.setViewportSize({width,height:1000});expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)}
 writeFileSync(join(output,'catalog-api-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),directory,passed:['actual settings registration -> catalog modules/default/access and missing path','calendar and empty dates, metadata-only unclassified 105 files with 100/5 pagination','real file-change CURSOR_STALE and settings ETag invalidation/recovery','backend selection enters actual profile UI, never mock parsing, light/dark and responsive layout']},null,2));console.log('PASS: real catalog UI/settings/calendar/access/files/pagination/empty/stale/selection boundary/themes/layout')
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{await app?.close()})

// Production built renderer -> preload -> main -> real owned Python catalog worker.
const { _electron: electron, expect } = require('@playwright/test')
const { resolve, join } = require('node:path')
const { mkdtempSync, mkdirSync, writeFileSync } = require('node:fs')
const root=resolve(__dirname,'..'),output=join(root,'test-results');mkdirSync(output,{recursive:true})
const directory=mkdtempSync(join(output,'catalog-api-')),logs=join(directory,'logs'),today=new Date(),year=today.getFullYear(),month=String(today.getMonth()+1).padStart(2,'0'),date=`${year}${month}15`,empty=`${year}${month}16`
const day=join(logs,date);mkdirSync(day,{recursive:true});mkdirSync(join(logs,empty),{recursive:true})
for(let index=0;index<105;index++)writeFileSync(join(day,`synthetic-${String(index).padStart(3,'0')}.log`),'Synthetic metadata-only test file\n')
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:process.env.SHERLOG_PYTHON_EXECUTABLE||resolve(root,'../.build/windows/dev-python/python.exe')};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
let app
async function selectDate(button){if(await button.getAttribute('aria-pressed')==='true')await button.click();await button.click()}
;(async()=>{
 app=await electron.launch({args:[root,`--user-data-dir=${join(directory,'userData')}`],env});const page=await app.firstWindow();await page.setViewportSize({width:1440,height:1000})
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
 await page.getByRole('button',{name:'새 분석 시작',exact:true}).click();const main=page.locator('.log-selection-main')
 await expect(main.getByRole('heading',{name:'등록된 모듈 없음',exact:true})).toBeVisible()
 await main.getByRole('button',{name:'모듈·경로 관리',exact:true}).click()
 const pathsDialog=page.getByRole('dialog',{name:'모듈·경로 관리',exact:true});await expect(pathsDialog).toBeVisible();const settings=pathsDialog.locator('.settings-main');await expect(settings.getByRole('button',{name:'모듈 추가',exact:true})).toBeEnabled()
 for(const name of ['Module1','Module2']){
   await settings.getByRole('button',{name:'모듈 추가',exact:true}).click();const dialog=page.getByRole('dialog',{name:'모듈 추가',exact:true})
   await dialog.getByLabel('설비 식별번호',{exact:true}).fill('CATALOG-EQ')
   await app.evaluate(({dialog},path)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[path]})},logs)
   await dialog.getByRole('button',{name:'로그 루트 폴더 선택',exact:true}).click();await dialog.getByRole('checkbox').first().check()
   await dialog.getByLabel('PM 이름 직접 입력 PM 이름',{exact:true}).fill(name)
   await dialog.getByRole('button',{name:'선택한 모듈 등록',exact:true}).click();await expect(dialog).not.toBeVisible()
 }
 // Register from a real folder, then exercise an unavailable saved path through the existing editor.
 await settings.getByRole('button',{name:'모듈 2 수정',exact:true}).click();const missingEditor=page.getByRole('dialog',{name:'모듈 경로 수정',exact:true})
 await missingEditor.getByRole('textbox',{name:'로그 경로 틀',exact:true}).fill(join(directory,'missing','{날짜}'));await missingEditor.getByRole('button',{name:'목록에 적용',exact:true}).click()
 await settings.getByRole('button',{name:'설정 저장',exact:true}).click();await expect(settings).toContainText('서버에 설정을 저장했어요.')
 await expect(settings.locator('tbody tr')).toHaveCount(2)
 await pathsDialog.getByRole('button',{name:'로그 선택으로 돌아가기',exact:true}).click();await expect(pathsDialog).not.toBeVisible();await expect(page.getByRole('dialog',{name:'새 분석',exact:true})).toBeVisible()
 await expect(main.getByRole('radio',{name:'CATALOG-EQ · Module1',exact:true})).toBeEnabled();await expect(main.getByRole('radio',{name:'CATALOG-EQ · Module2',exact:true})).toBeDisabled();await expect(main).toContainText('경로 없음')
 const dayButton=main.getByRole('button',{name:`${year}/${month}/15 날짜 폴더 있음`,exact:true})
 await selectDate(dayButton);await expect(main).toContainText('파일 105개')
 await main.getByRole('button',{name:'모듈·경로 관리',exact:true}).click();await expect(settings.getByRole('button',{name:'모듈 추가',exact:true})).toBeEnabled()
 await settings.getByRole('button',{name:'모듈 1 수정',exact:true}).click();const inlineEditor=page.getByRole('dialog',{name:'모듈 경로 수정',exact:true});await expect(inlineEditor).toBeVisible();await inlineEditor.getByRole('button',{name:'편집 취소',exact:true}).click();await expect(inlineEditor).not.toBeVisible();await expect(pathsDialog).toBeVisible()
 await settings.getByRole('button',{name:'모듈 1 수정',exact:true}).click();await inlineEditor.getByRole('textbox',{name:'마스킹 범위',exact:true}).fill('unsaved inline edit');await inlineEditor.getByRole('button',{name:'목록에 적용',exact:true}).click();await pathsDialog.getByRole('button',{name:'로그 선택으로 돌아가기',exact:true}).click()
 const unsaved=page.getByRole('dialog',{name:'저장하지 않은 변경',exact:true});await expect(unsaved).toBeVisible();await unsaved.getByRole('button',{name:'계속 편집',exact:true}).click();await expect(pathsDialog).toBeVisible();await pathsDialog.getByRole('button',{name:'로그 선택으로 돌아가기',exact:true}).click();await unsaved.getByRole('button',{name:'변경 버리고 계속',exact:true}).click();await expect(pathsDialog).not.toBeVisible();await expect(dayButton).toHaveAttribute('aria-pressed','true');await expect(main).toContainText('파일 105개')

 // -316: step 1 shows a file count per selected date; the unclassified file table is gone
 const counts=main.getByRole('list',{name:'날짜별 파일 수',exact:true});await expect(counts.getByRole('listitem')).toHaveCount(1);await expect(counts).toContainText('파일 105개');await expect(main.getByRole('region',{name:'실제 파일 메타데이터 목록'})).toHaveCount(0);await expect(main).not.toContainText('분류 미요청')
 await page.getByRole('button',{name:'다음 · 읽는 방법',exact:true}).click();await expect(page.locator('.backend-profile-main').getByRole('table',{name:'로그 종류별 표본 검증 요약',exact:true})).toBeVisible();await expect(page.locator('.backend-profile-main')).not.toContainText('읽기 결과는 목업이에요');await page.getByRole('button',{name:'이전 · 로그 선택',exact:true}).click()
 await main.getByRole('button',{name:`${year}/${month}/16 날짜 폴더 있음`,exact:true}).click();await expect(counts.getByRole('listitem')).toHaveCount(2);await expect(counts).toContainText('파일 0개');await expect(page.locator('#next-reason')).toHaveText(`${year}/${month}/16: 분석할 로그 파일 없음`);await expect(page.getByRole('button',{name:'다음 · 읽는 방법',exact:true})).toBeDisabled()
 await main.getByRole('button',{name:`${year}/${month}/16 선택 해제`,exact:true}).click();await expect(counts.getByRole('listitem')).toHaveCount(1)
 await main.getByRole('button',{name:'다음 달',exact:true}).click();await expect(main).toContainText('이 달에 날짜 폴더 없음')
 await main.getByRole('button',{name:'이전 달',exact:true}).click();await selectDate(dayButton);await expect(counts).toContainText('파일 105개')
 writeFileSync(join(day,'added-after-snapshot.log'),'synthetic new file')
 await selectDate(dayButton);await expect(main).toContainText('파일 106개')
 await page.evaluate(async()=>{const value=await window.sherlog.backend.getSettings({});const saved=await window.sherlog.backend.replaceSettings({if_match:value.etag,body:{...value.data,retention_count:31}});if(!saved.ok)throw Error(saved.error.code)})
 await selectDate(dayButton);await expect(main.getByRole('alert')).toContainText('서버 설정 변경')
 await main.getByRole('button',{name:'목록 새로고침',exact:true}).click();await selectDate(dayButton);await expect(main).toContainText('파일 106개')
 await main.getByRole('region',{name:'분석할 모듈',exact:true}).screenshot({path:join(output,'catalog-module-controls.png')});await page.screenshot({path:join(output,'catalog-api-light.png'),fullPage:true})
 // The header is intentionally inert behind the wizard. Use the real user flow.
 await page.getByRole('button',{name:'분석 창 닫기',exact:true}).click();await page.getByRole('button',{name:'임시 저장',exact:true}).click();await page.getByRole('button',{name:'다크 테마로 전환',exact:true}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','dark');await page.getByRole('button',{name:/임시 보관함/}).click();await page.getByRole('button',{name:'이어 작성',exact:true}).click();await expect(main).toContainText('파일 106개');await expect(dayButton).toHaveAttribute('aria-pressed','true');await page.screenshot({path:join(output,'catalog-api-dark.png'),fullPage:true})
 for(const width of [1440,1280,1000]){await page.setViewportSize({width,height:1000});expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)}
 writeFileSync(join(output,'catalog-api-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),directory,passed:['actual settings registration -> catalog modules/default/access and missing path','calendar and empty dates, per-date file counts (105, 0) without an unclassified file table','real file refresh and settings ETag invalidation/recovery','backend selection enters actual profile UI, never mock parsing, light/dark and responsive layout']},null,2));console.log('PASS: real catalog UI/settings/calendar/access/files/scroll/empty/stale/selection boundary/themes/layout')
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{await app?.close()})

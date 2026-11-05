const {chromium,_electron:electron,expect}=require('@playwright/test')
const {spawn}=require('node:child_process'),{resolve,join}=require('node:path'),{mkdtempSync,writeFileSync}=require('node:fs'),{tmpdir}=require('node:os')
const root=resolve(__dirname,'..'),output=resolve(root,'test-results'),passed=[]
const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL
async function server(port,config){const child=spawn(process.execPath,[resolve(root,'node_modules/vite/bin/vite.js'),'--config',config,'--port',String(port),'--strictPort'],{cwd:root,env,stdio:'pipe'});for(let i=0;i<60;i++){try{if((await fetch(`http://127.0.0.1:${port}/${config==='vite.test.config.ts'?'harness.html':''}`)).ok)return child}catch{}await new Promise(r=>setTimeout(r,100))}child.kill();throw Error('server unavailable')}
async function flow(page,label,app){
 page.setDefaultTimeout(10000)
 const main=page.locator('.settings-main'),save=main.locator('.settings-savebar button').last()
 await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click();await expect(page.getByRole('heading',{name:'분석 설정',exact:true})).toBeFocused()
 await expect(main.locator('.settings-savebar')).toHaveCount(0);await expect(main.getByRole('note')).toContainText('실제')
 await expect(page.getByRole('navigation',{name:'분석 메뉴',exact:true})).toBeVisible()
 let row=main.locator('tbody tr').first()
 await row.getByRole('button',{name:'모듈 1 연결 확인 · 목업',exact:true}).click();await expect(row).toContainText('이 PC');await expect(row).toContainText('09/30–11/01')
 const original=await row.locator('td').nth(1).innerText(),edit=row.getByRole('button',{name:'모듈 1 수정',exact:true})
 await edit.click();let editor=page.getByRole('dialog',{name:'모듈 경로 수정',exact:true}),path=editor.getByRole('textbox',{name:'로그 경로 틀',exact:true})
 await path.fill('relative');await expect(editor.getByRole('button',{name:'저장',exact:true})).toBeDisabled();await editor.getByRole('button',{name:'취소',exact:true}).click();await expect(row).toContainText(original);await expect(row).toContainText('이 PC');await expect(edit).toBeFocused()
 await edit.click();const pick=editor.getByRole('button',{name:app?'날짜 폴더로 경로 지정':'목업 날짜 폴더로 경로 지정',exact:true})
 if(app){
  await app.evaluate(({dialog})=>{dialog.showOpenDialog=async()=>({canceled:true,filePaths:[]})});await pick.click();await expect(path).toHaveValue(original)
  await app.evaluate(({dialog})=>{dialog.showOpenDialog=async()=>{throw Error('test-only')}});await pick.click();await expect(editor.getByRole('alert')).toContainText('폴더 선택창');await expect(path).toHaveValue(original)
  await app.evaluate(({dialog})=>{dialog.showOpenDialog=async(_win,options)=>{globalThis.pickerOptions=options;return {canceled:false,filePaths:['C:\\SHERLOG settings\\20261014\\Module1']}}})
 }
 await pick.click();await expect(path).toHaveValue(app?'C:\\SHERLOG settings\\{날짜}\\Module1':'C:\\SHERLOG_DEMO\\{날짜}\\Module1')
 await expect(row.locator('td').nth(1)).toHaveText(original)
 if(app)expect(await app.evaluate(()=>globalThis.pickerOptions.properties)).toEqual(['openDirectory'])
 // -315: the editor saves at once and the row is checked again on its own
 await editor.getByRole('button',{name:'저장',exact:true}).click();await expect(main).toContainText('모듈 수정 · 저장됨');await expect(row).toContainText(app?'C:\\SHERLOG settings\\{날짜}\\Module1':'C:\\SHERLOG_DEMO\\{날짜}\\Module1');await expect(row).toContainText('이 PC');await expect(main.locator('.settings-savebar')).toHaveCount(0)
 await edit.click();await path.fill(original);await editor.getByRole('button',{name:'저장',exact:true}).click();await expect(editor).not.toBeVisible();await expect(row).toContainText(original)
 const alarm=page.getByRole('textbox',{name:'알람 로그 파일',exact:true}),alarmOriginal=await alarm.inputValue(),browse=page.getByRole('button',{name:app?'찾아보기':'찾아보기 · 목업',exact:true})
 if(app){
  await app.evaluate(({dialog})=>{dialog.showOpenDialog=async()=>({canceled:true,filePaths:[]})});await browse.click();await expect(alarm).toHaveValue(alarmOriginal)
  await app.evaluate(({dialog})=>{dialog.showOpenDialog=async()=>{throw Error('test-only')}});await browse.click();await expect(main.getByRole('alert')).toContainText('알람 파일 선택창');await expect(alarm).toHaveValue(alarmOriginal)
  await app.evaluate(({dialog})=>{dialog.showOpenDialog=async(_win,options)=>{globalThis.pickerOptions=options;return {canceled:false,filePaths:['C:\\SHERLOG settings\\Alarm\\20261014.log']}}})
 }
 await browse.click();await expect(alarm).toHaveValue(app?'C:\\SHERLOG settings\\Alarm\\{날짜}.log':'D:\\SCAMS\\Alarm\\{날짜}.log')
 if(app){
  expect(await app.evaluate(()=>globalThis.pickerOptions.properties)).toEqual(['openFile']);expect(await app.evaluate(()=>globalThis.pickerOptions.filters[0].extensions)).toEqual(['log','txt'])
  await app.evaluate(({dialog})=>{globalThis.pickerCalls=0;dialog.showOpenDialog=async()=>{globalThis.pickerCalls++;await new Promise(r=>setTimeout(r,150));return {canceled:false,filePaths:['C:\\SHERLOG settings\\Alarm\\20261014.log']}}})
  expect(await page.evaluate(async()=>Promise.all([window.sherlog.selectAlarmFile(),window.sherlog.selectFolder()]).then(rows=>rows.map(r=>r.status).sort()))).toEqual(['cancelled','selected']);expect(await app.evaluate(()=>globalThis.pickerCalls)).toBe(1)
  expect(await app.evaluate(async({BrowserWindow,app})=>{const other=new BrowserWindow({show:false,webPreferences:{preload:app.getAppPath()+'/out/preload/index.js',contextIsolation:true,sandbox:true,nodeIntegration:false}});try{await other.loadURL('about:blank');return await other.webContents.executeJavaScript('window.sherlog.selectAlarmFile().then(()=>"allowed",()=>"rejected")')}finally{other.destroy()}})).toBe('rejected')
 }
 await alarm.fill('C:\\Alarm\\{날짜}');await expect(save).toBeDisabled();await alarm.fill(alarmOriginal)
 if(await page.getByRole('button',{name:'되돌리기',exact:true}).isVisible())await page.getByRole('button',{name:'되돌리기',exact:true}).click()
 await page.getByRole('button',{name:'모듈 추가',exact:true}).click();const add=page.getByRole('dialog',{name:'모듈 추가',exact:true});await expect(add.getByRole('button',{name:'저장',exact:true})).toBeDisabled();await add.getByRole('textbox',{name:'모듈 이름',exact:true}).fill('Module4');await add.getByRole('textbox',{name:'로그 경로 틀',exact:true}).fill('C:\\Logs\\{날짜}\\PM4');await add.getByRole('button',{name:'저장',exact:true}).click();await expect(main.locator('tbody tr')).toHaveCount(4);await expect(main.locator('.settings-savebar')).toHaveCount(0)
 const del=page.getByRole('button',{name:'모듈 4 삭제',exact:true});await del.click();await page.keyboard.press('Escape');await expect(del).toBeFocused();await del.click();await page.getByRole('dialog',{name:'모듈 삭제',exact:true}).getByRole('button',{name:'삭제',exact:true}).click();await expect(main.locator('tbody tr')).toHaveCount(3);await expect(main).toContainText('모듈 삭제 · 저장됨');await expect(page.getByRole('button',{name:'모듈 추가',exact:true})).toBeEnabled()
 await row.getByRole('button',{name:'모듈 1 연결 확인 · 목업',exact:true}).click();await main.locator('tbody tr').nth(1).getByRole('button',{name:'모듈 2 연결 확인 · 목업',exact:true}).click();await main.locator('tbody tr').nth(2).getByRole('button',{name:'모듈 3 연결 확인 · 목업',exact:true}).click();await expect(main).toContainText('권한 없음')
 await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:resolve(output,`${label}-settings-paths.png`),fullPage:true})
 await expect(main.getByRole('tab',{name:'파싱 프로파일',exact:true})).toHaveCount(0);await expect(main.getByRole('tab',{name:'정상 기준',exact:true})).toHaveCount(0);await expect(main).not.toContainText('준비 중')
 const first=page.getByRole('tab',{name:'모듈 · 로그 경로',exact:true});await first.focus();await page.keyboard.press('End');await expect(page.getByRole('tab',{name:'AI 접속',exact:true})).toBeFocused();await page.keyboard.press('ArrowLeft');await expect(page.getByRole('tab',{name:'분석 기본값',exact:true})).toBeFocused()
 await page.getByRole('spinbutton',{name:'정상 기준 허용 편차 (%)',exact:true}).fill('101');await expect(save).toBeDisabled();await expect(main.getByRole('alert')).toContainText('0~100%')
 await page.getByRole('spinbutton',{name:'정상 기준 허용 편차 (%)',exact:true}).fill('8');await page.getByRole('spinbutton',{name:'끝 기록 없음 판정 공백 (분)',exact:true}).fill('12');await page.getByRole('spinbutton',{name:'AI에 보낼 최대 근거 줄 수',exact:true}).fill('200')
  await save.click();await expect(main).toContainText('목업 설정 저장됨');await expect(main.locator('.settings-savebar')).toHaveCount(0)
 // -328: AI 사용은 AI 접속 탭에서 켜면 바로 저장
 await page.getByRole('tab',{name:'AI 접속',exact:true}).click();await page.getByRole('checkbox',{name:'AI 사용',exact:true}).check();await expect(main).toContainText('AI 사용 켬 · 저장됨');await expect(page.getByRole('checkbox',{name:'AI 사용',exact:true})).toBeChecked();await expect(main.locator('.settings-savebar')).toHaveCount(0);await page.getByRole('tab',{name:'분석 기본값',exact:true}).click()
 await page.getByRole('spinbutton',{name:'정상 기준 허용 편차 (%)',exact:true}).fill('20')
 await expect(main.getByRole('button',{name:'새 분석 시작',exact:true})).toHaveCount(0)
 await page.locator('.selection-appbar').getByRole('button',{name:'홈',exact:true}).click();let dialog=page.getByRole('dialog',{name:'저장하지 않은 변경',exact:true});await expect(dialog).toBeVisible();await page.getByRole('button',{name:'계속 편집',exact:true}).click();await expect(page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'홈',exact:true})).toBeFocused()
 await page.locator('.selection-appbar').getByRole('button',{name:'홈',exact:true}).click();await page.getByRole('button',{name:'변경 버리고 계속',exact:true}).click()
 await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click();await expect(page.getByRole('spinbutton',{name:'정상 기준 허용 편차 (%)',exact:true})).toHaveValue('8')
 await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:resolve(output,`${label}-settings-defaults.png`),fullPage:true})
 await page.getByRole('button',{name:'다크 테마로 전환',exact:true}).click();await expect(main.locator('.settings-panel')).toHaveCSS('background-color','rgb(20, 21, 24)');await expect(page.locator('.selection-theme')).toHaveCSS('color','rgb(250, 250, 250)');await page.screenshot({path:resolve(output,`${label}-settings-defaults-dark.png`),fullPage:true});await page.getByRole('button',{name:'라이트 테마로 전환',exact:true}).click()
 await expect(main.locator('.settings-panel')).toHaveCSS('box-shadow','none');for(const width of [1440,1000]){await page.setViewportSize({width,height:1000});expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false)}
 await page.locator('.selection-appbar').getByRole('button',{name:'홈',exact:true}).click()
 await page.getByRole('button',{name:'새 분석 시작',exact:true}).click()
 if(app)await app.evaluate(({dialog})=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:['C:\\SHERLOG settings\\20261014\\Module1']})})
 await page.getByRole('button',{name:app?'로그 폴더 등록':'목업 폴더 등록',exact:true}).click();await page.getByRole('button',{name:'2026/10/14 로그 있음',exact:true}).click()
 for(const name of ['다음 · 파싱 기준','다음 · 비교 기준','다음'])await page.getByRole('button',{name,exact:true}).click()
 await expect(page.getByRole('region',{name:'분석 설정 스냅샷',exact:true})).toContainText('기준 초과 8%')
 await page.getByRole('button',{name:'분석 시작 · 목업',exact:true}).click();await page.getByRole('button',{name:'홈으로',exact:true}).click();await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click()
 await page.getByRole('spinbutton',{name:'정상 기준 허용 편차 (%)',exact:true}).fill('9');await save.click();await expect(main.locator('.settings-savebar')).toHaveCount(0);await page.locator('.selection-appbar').getByRole('button',{name:'홈',exact:true}).click()
 const active=page.getByRole('region',{name:'진행 중인 분석',exact:true});await expect(active).toHaveCount(0,{timeout:15000});await page.getByRole('button',{name:'2026/10/14 Module1 열기',exact:true}).click();await page.getByRole('button',{name:'결과 확인',exact:true}).click()
 await expect(page.locator('.result-main')).toBeVisible()
 await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'홈',exact:true}).click();await page.getByRole('button',{name:'새 분석 시작',exact:true}).click();await page.getByRole('button',{name:app?'로그 폴더 등록':'목업 폴더 등록',exact:true}).click();await page.getByRole('button',{name:'2026/10/14 로그 있음',exact:true}).click();for(const name of ['다음 · 파싱 기준','다음 · 비교 기준','다음'])await page.getByRole('button',{name,exact:true}).click();await expect(page.getByRole('region',{name:'분석 설정 스냅샷',exact:true})).toContainText('기준 초과 9%')
 await page.getByRole('button',{name:'분석 창 닫기',exact:true}).click();await page.getByRole('button',{name:'임시 저장',exact:true}).click();await page.locator('.selection-appbar').getByRole('button',{name:'홈',exact:true}).click();await page.getByRole('button',{name:'2026/10/14 Module1 열기',exact:true}).click();await page.getByRole('button',{name:'설정으로',exact:true}).click();await expect(page.getByRole('region',{name:'분석 설정 스냅샷',exact:true})).toContainText('기준 초과 8%')
 passed.push(`${label}: settings edit/path validation/picker/add/delete, keyboard/discard/save, themes, next-request snapshot and old-run isolation`)
}
;(async()=>{
 const web=await server(5195,'vite.web.config.ts'),harness=await server(5194,'vite.test.config.ts');let browser,app
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});let page=await browser.newPage({viewport:{width:1440,height:1000}});await page.goto('http://127.0.0.1:5195/');await flow(page,'browser')
  await page.reload();await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click();await page.getByRole('tab',{name:'분석 기본값',exact:true}).click();await expect(page.getByRole('spinbutton',{name:'정상 기준 허용 편차 (%)',exact:true})).toHaveValue('5');passed.push('browser: reload resets mock settings')
  for(const scenario of ['settings-save-failure','settings-check-failure']){
   await page.goto(`http://127.0.0.1:5194/harness.html?scenario=${scenario}`);await page.getByRole('navigation',{name:'분석 메뉴',exact:true}).getByRole('button',{name:'분석 설정',exact:true}).click()
   if(scenario==='settings-save-failure'){await page.getByRole('tab',{name:'분석 기본값',exact:true}).click();await page.getByRole('spinbutton',{name:'정상 기준 허용 편차 (%)',exact:true}).fill('8');await page.getByRole('button',{name:'목업 설정 저장',exact:true}).click();await expect(page.getByRole('alert')).toContainText('설정 요청 실패');await page.getByRole('button',{name:'목업 설정 저장',exact:true}).click();await expect(page.locator('.settings-main')).toContainText('목업 설정 저장됨');await expect(page.locator('.settings-savebar')).toHaveCount(0)}
   else{const row=page.locator('.settings-main tbody tr').first();await row.getByRole('button',{name:'모듈 1 연결 확인 · 목업',exact:true}).click();await expect(row.getByRole('alert')).toContainText('실패');await row.getByRole('button',{name:'모듈 1 연결 확인 · 목업',exact:true}).click();await expect(row).toContainText('이 PC')}
   passed.push(`browser: injected ${scenario} and retry`)
  }
  // Desktop now uses the real backend; it is covered by settings-api-smoke.cjs.
  writeFileSync(resolve(output,'settings-smoke.json'),JSON.stringify({timestamp:new Date().toISOString(),passed},null,2));console.log(passed.map(s=>'PASS '+s).join('\n'))
 }finally{await browser?.close();await app?.close();web.kill();harness.kill()}
})().catch(error=>{console.error(error);process.exitCode=1})

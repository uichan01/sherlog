// Real Electron -> typed IPC -> FastAPI -> SQLite. Isolated synthetic data; never calls an AI provider.
const {_electron,expect}=require('@playwright/test')
const {analysisMenu}=require('./menu-helper.cjs')
const {selectOption}=require('./select-helper.cjs')
const {resolve,join}=require('node:path')
const {mkdirSync,mkdtempSync,writeFileSync}=require('node:fs')
const {spawnSync}=require('node:child_process')
const root=resolve(__dirname,'..'),out=join(root,'test-results');mkdirSync(out,{recursive:true})
const directory=mkdtempSync(join(out,'incident-distribution-')),userData=join(directory,'userData')
const python=process.env.SHERLOG_PYTHON_EXECUTABLE||'python'
const env={...process.env,SHERLOG_PYTHON_EXECUTABLE:python}
delete env.ELECTRON_RUN_AS_NODE;delete env.ELECTRON_RENDERER_URL;delete env.GMS_API_KEY;delete env.OPENAI_API_KEY
let app,page
async function launch(){
 app=await _electron.launch({args:[root,'--user-data-dir='+userData],env})
 page=await app.firstWindow();page.setDefaultTimeout(15000)
 await app.evaluate(({BrowserWindow})=>BrowserWindow.getAllWindows().forEach(window=>window.hide()))
 await page.setViewportSize({width:1440,height:1000})
 await expect.poll(()=>page.evaluate(()=>window.sherlog.backend.getConnectionStatus()),{timeout:25000}).toMatchObject({state:'ready'})
}
;(async()=>{
 await launch();const settings=await page.evaluate(()=>window.sherlog.backend.getSettings({}));expect(settings.ok).toBe(true)
 await app.close();app=null
 const seeded=spawnSync(python,['-B','-X','utf8',join(__dirname,'seed-incident-distribution.py')],{input:JSON.stringify({results:settings.data.result_directory,logs:join(directory,'logs')}),encoding:'utf8',windowsHide:true})
 if(seeded.status!==0)throw Error(seeded.stderr)
 await launch()
 await app.evaluate(({ipcMain})=>{globalThis.analysisCreates=0;ipcMain.removeHandler('sherlog:backend:createAnalysis');ipcMain.handle('sherlog:backend:createAnalysis',()=>{globalThis.analysisCreates++;throw Error('Unexpected AI request')})})
 const pageErrors=[];page.on('pageerror',error=>pageErrors.push(error.message))
 await page.getByRole('button',{name:'synthetic-result-job 결과 보기',exact:true}).click()
 await (await analysisMenu(page)).getByRole('button',{name:'이상 분석',exact:true}).click()
 const incidents=page.getByRole('region',{name:'실제 이상 분석',exact:true}),graph=incidents.getByRole('region',{name:'후보 시간 분포',exact:true})
 const filter=incidents.getByRole('combobox',{name:'후보 종류',exact:true})
 await expect(graph.getByRole('heading')).toHaveText('후보 127건')
 await expect(incidents.locator('.actual-anomaly-filters')).toContainText('표시 100/127개')
 await expect(graph).toContainText('시각 미상 1건')
 await incidents.locator('.actual-incident-pages').getByRole('button',{name:'다음',exact:true}).click()
 await expect(incidents.locator('.actual-anomaly-filters')).toContainText('표시 27/127개')
 await expect(graph.getByRole('heading')).toHaveText('후보 127건')
 await incidents.locator('.actual-incident-pages').getByRole('button',{name:'이전',exact:true}).click()
 await expect(incidents.locator('.actual-anomaly-filters')).toContainText('표시 100/127개')
 await graph.getByRole('button',{name:'10/06 21:00 후보 1건',exact:true}).click()
 await expect(incidents.locator('.actual-incident-list')).toContainText('needle late error')
 await expect(incidents.locator('.actual-anomaly-filters')).toContainText('표시 1/1개')
 await expect(graph.getByRole('heading')).toHaveText('후보 127건')
 await graph.getByRole('button',{name:'구간 선택 해제',exact:true}).click()
 const kinds=[['alarm','알람 관련 후보 2건'],['error','오류 관련 후보 122건'],['structure','구조 이상 후보 1건'],['duration','시간 이상 후보 1건'],['parameter','값 이상 후보 1건']]
 for(const [kind,title]of kinds){await selectOption(filter,kind);await expect(graph.getByRole('heading')).toHaveText(title);await expect(graph.getByRole('button',{name:'구간 선택 해제',exact:true})).toHaveCount(0)}
 await selectOption(filter,'')
 const search=incidents.getByRole('searchbox',{name:'이상 후보 검색',exact:true})
 await search.fill('needle');await expect(graph.getByRole('heading')).toHaveText('후보 1건');await expect(search).toBeFocused()
 await search.fill('알람 관련 후보');await expect(graph.getByRole('heading')).toHaveText('후보 2건');await expect(incidents.locator('.actual-anomaly-filters')).toContainText('표시 2/2개')
 await search.fill('does-not-exist');await expect(graph.getByRole('heading')).toHaveText('후보 0건');await expect(graph).toContainText('조건에 맞는 후보 없음');await expect(search).toBeFocused()
 await search.fill('');await expect(graph.getByRole('heading')).toHaveText('후보 127건')
 await selectOption(filter,'error');await selectOption(filter,'alarm');await expect(graph.getByRole('heading')).toHaveText('알람 관련 후보 2건')
 for(const [kind,name]of [['','all'],['error','error'],['alarm','alarm']]){
  await selectOption(filter,kind);await expect(graph.getByRole('heading')).toHaveText(kind==='error'?'오류 관련 후보 122건':kind==='alarm'?'알람 관련 후보 2건':'후보 127건')
  await page.screenshot({path:join(directory,`${name}.png`),fullPage:true})
 }
 expect(await app.evaluate(()=>globalThis.analysisCreates)).toBe(0);expect(pageErrors).toEqual([])
 writeFileSync(join(directory,'result.json'),JSON.stringify({passed:true,directory,checks:['127 candidates across two pages','five candidate types','bar selects candidate from later page','half-open time range and reset','untimed count','global search and zero results','input focus and rapid filter changes','no AI requests'],limits:['synthetic stored test data','user database unchanged']},null,2))
 console.log('PASS incident distribution screen: '+directory)
})().catch(async error=>{console.error(error);await page?.screenshot({path:join(directory,'failure.png'),fullPage:true}).catch(()=>{});process.exitCode=1}).finally(async()=>{await app?.close()})

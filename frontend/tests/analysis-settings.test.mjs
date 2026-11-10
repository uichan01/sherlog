import { test } from 'node:test'
import assert from 'node:assert/strict'
import { SettingsModel, settingsProblems, pathProblem, inferTemplate, inferAlarmTemplate, alarmFileProblem, alarmFileRule, ANALYSIS_DEFAULTS } from '../src/renderer/src/analysis-settings/model.ts'
test('-315: the alarm rule shows the dated file name, or the whole template when the date is a folder', () => {
 assert.equal(alarmFileRule('D:\\SCAMS\\PM1_alarm\\{날짜}.log'), '{날짜}.log')
 assert.equal(alarmFileRule('D:\\SCAMS\\alarm_{날짜}.txt'), 'alarm_{날짜}.txt')
 assert.equal(alarmFileRule('D:\\SCAMS\\{날짜}\\alarm.log'), 'D:\\SCAMS\\{날짜}\\alarm.log')
})
import { initialSettings } from '../src/renderer/src/analysis-settings/mockAdapter.ts'
import { folderSuggestions } from '../src/renderer/src/analysis-settings/moduleSuggestions.ts'
const adapter=()=>({source:'mock',save:async(data,revision)=>({version:1,source:'mock',revision:revision+1,data:structuredClone(data)}),check:async row=>({source:'mock',moduleId:row.id,pathTemplate:row.pathTemplate,status:'available',days:['20261014']})})
function deferred(){let resolve;const promise=new Promise(r=>resolve=r);return {resolve,promise}}

test('restore analysis defaults edits only the tab fields, supports discard and saves explicitly',async()=>{
 let calls=0;const a=adapter(),save=a.save;a.save=async(...args)=>{calls++;return save(...args)}
 const initial={...initialSettings(),missingEndMinutes:35,deviationPercent:12,maxEvidenceLines:200,retentionCount:40,rememberLast:false,resultDirectory:'C:\\results'}
 const m=new SettingsModel(a,initial)
 m.editModule('module1',{name:'ChangedPM'});m.restoreAnalysisDefaults()
 const expected={...initial,modules:m.snapshot().draft.modules,...ANALYSIS_DEFAULTS}
 assert.deepEqual(m.snapshot().draft,expected);assert.deepEqual(m.capture().data,initial);assert.equal(calls,0);assert.equal(m.dirty(),true)
 m.discard();assert.deepEqual(m.snapshot().draft,initial)
 m.restoreAnalysisDefaults();await m.save();assert.equal(calls,1);assert.deepEqual(m.capture().data,{...initial,...ANALYSIS_DEFAULTS});assert.equal(m.dirty(),false)
 m.restoreAnalysisDefaults();assert.equal(m.dirty(),false);assert.equal(calls,1)
})

test('restore defaults is ignored while loading or saving',async()=>{
 const loading=deferred(),saving=deferred(),a={...adapter(),load:()=>loading.promise,save:()=>saving.promise}
 const m=new SettingsModel(a,{...initialSettings(),deviationPercent:15}),before=m.snapshot().draft
 m.restoreAnalysisDefaults();assert.equal(m.snapshot().draft,before)
 const load=m.load();m.restoreAnalysisDefaults();assert.equal(m.snapshot().draft,before)
 loading.resolve({version:1,source:'mock',revision:1,data:initialSettings()});await load
 m.edit('deviationPercent',9);const save=m.save(),pending=m.snapshot().draft
 m.restoreAnalysisDefaults();assert.equal(m.snapshot().draft,pending)
 saving.resolve({version:1,source:'mock',revision:2,data:structuredClone(pending)});await save
})

test('folder suggestions only use explicit module names and a unique valid date', () => {
 assert.deepEqual(folderSuggestions('D:\\EQLog\\20261014\\PM1'), {name:'PM1',date:'2026-10-14'})
 assert.deepEqual(folderSuggestions('\\\\server\\share\\Module2\\20261014'), {name:'Module2',date:'2026-10-14'})
 assert.deepEqual(folderSuggestions('D:\\logs\\unknown\\20260230'), {name:'',date:''})
 assert.deepEqual(folderSuggestions('D:\\PM1\\Module2\\20261014\\20261015'), {name:'',date:''})
})

test('register saves once, publishes only after success, and saves pending edits with it (-315)', async () => {
 const a=adapter(),pending=deferred();let calls=0
 a.save=async(data,revision)=>{calls++;await pending.promise;return {version:1,source:'mock',revision:revision+1,data}}
 const m=new SettingsModel(a,initialSettings()),value={name:'NewModule',pathTemplate:'D:\\EQ\\{날짜}'}
 const first=m.registerModule(value);assert.equal(await m.registerModule(value),false)
 assert.equal(m.snapshot().draft.modules.length,3);assert.equal(m.snapshot().saving,true)
 pending.resolve();assert.equal(await first,true);assert.equal(calls,1);assert.equal(m.capture().data.modules.length,4);assert.equal(m.dirty(),false)
 assert.equal(await m.registerModule(value),false);assert.equal(calls,1)
 m.edit('deviationPercent',12);assert.equal(await m.registerModule({...value,name:'Another'}),true);assert.equal(calls,2);assert.equal(m.capture().data.deviationPercent,12);assert.equal(m.dirty(),false)
})

test('register failure, conflict and disposed responses preserve saved modules without phantom additions', async () => {
 const a=adapter(),pending=deferred(),m=new SettingsModel(a,initialSettings()),value={name:'NewModule',pathTemplate:'D:\\EQ\\{날짜}'}
 const save=a.save;a.save=async()=>{throw Object.assign(Error('conflict'),{conflict:true})}
 assert.equal(await m.registerModule(value),false);assert.equal(m.snapshot().conflict,true);assert.equal(m.capture().data.modules.length,3);assert.equal(m.dirty(),false)
 const n=new SettingsModel({...adapter(),save:async()=>pending.promise},initialSettings()),task=n.registerModule(value)
 n.dispose();pending.resolve({version:1,source:'mock',revision:1,data:initialSettings()});assert.equal(await task,false);assert.equal(n.capture().data.modules.length,3)
 let fail=true;const retry=new SettingsModel({...adapter(),save:async(...args)=>{if(fail)throw Error('offline');return save(...args)}},initialSettings())
 assert.equal(await retry.registerModule(value),false);assert.equal(retry.snapshot().draft.modules.length,3);fail=false;assert.equal(await retry.registerModule(value),true);assert.equal(retry.capture().data.modules.length,4)
})
test('fixture settings valid and Windows/UNC date template inference preserves actual selection boundary',()=>{
 assert.deepEqual(settingsProblems(initialSettings()),[]);assert.equal(inferTemplate('C:\\EQ\\20261014\\PM1'),'C:\\EQ\\{날짜}\\PM1');assert.equal(inferTemplate('\\\\host\\share\\20261014\\PM1'),'\\\\host\\share\\{날짜}\\PM1')
 for(const path of ['C:\\no-date','C:\\20260230\\PM1','C:\\20261014\\20261015'])assert.throws(()=>inferTemplate(path))
 for(const path of ['relative\\{날짜}','http://host/{날짜}','C:\\x\\..\\{날짜}','\\\\?\\C:\\{날짜}','C:\\x\\{date}','C:\\{날짜}\\{날짜}','\\\\user@host\\share\\{날짜}'])assert.ok(pathProblem(path))
})
test('server paths only in the live web preview build',()=>{
 assert.ok(pathProblem('/data/logs/Module1/{날짜}'))
 assert.equal(pathProblem('/data/logs/Module1/{날짜}',false,true),'')
 assert.equal(pathProblem('C:\\EQ\\{날짜}',false,true),'')
 for(const path of ['/data/../{날짜}','/data/x','data/{날짜}'])assert.ok(pathProblem(path,false,true))
})
test('names/default references and numeric ranges block invalid draft',()=>{
 for(const edit of [v=>v.modules[0].name='alarm',v=>v.modules[0].name=' Module1',v=>v.modules[1].name='module1',v=>v.defaultModule='missing',v=>v.missingEndMinutes=0,v=>v.deviationPercent=101,v=>v.maxEvidenceLines=1.5,v=>v.retentionCount=0,v=>v.missingEndMinutes=NaN]){const value=initialSettings();edit(value);assert.ok(settingsProblems(value).length)}
})
test('dirty/discard and leave confirmation preserve last saved state',()=>{
 const m=new SettingsModel(adapter(),initialSettings());assert.equal(m.dirty(),false);m.edit('deviationPercent',8);assert.equal(m.requestLeave(),false);assert.equal(m.snapshot().leaveRequested,true);m.cancelLeave();assert.equal(m.dirty(),true);m.discard();assert.equal(m.snapshot().draft.deviationPercent,5);assert.equal(m.requestLeave(),true);m.dispose()
})
test('-497: common refresh preserves an edited settings draft and only reloads clean settings',async()=>{
 let loads=0;const a=adapter();a.load=async()=>({version:1,source:'mock',revision:1,data:initialSettings()});const load=a.load;a.load=async()=>{loads++;return load()}
 const m=new SettingsModel(a,initialSettings());await m.load();assert.equal(loads,1)
 m.edit('deviationPercent',8);await m.refresh();assert.equal(loads,1);assert.equal(m.snapshot().draft.deviationPercent,8);assert.equal(m.dirty(),true)
 m.discard();await m.refresh();assert.equal(loads,2);assert.equal(m.snapshot().draft.deviationPercent,5);m.dispose()
})
test('-391: 되돌리기 checks the connection column again and a save in a conflict says why',async()=>{
 let checks=0;const a=adapter(),check=a.check;a.check=async(...args)=>{checks++;return check(...args)}
 const m=new SettingsModel(a,initialSettings());await m.check(m.snapshot().draft.modules[0].id);assert.equal(checks,1)
 m.edit('deviationPercent',8);m.discard();assert.deepEqual(m.snapshot().checks,{})
 await new Promise(r=>setTimeout(r,0));assert.equal(checks,1+m.snapshot().draft.modules.length);assert.ok(Object.values(m.snapshot().checks).every(row=>row?.status==='available'))
 a.save=async()=>{throw Object.assign(Error('conflict'),{conflict:true})};m.edit('deviationPercent',8);assert.equal(await m.save(),false);assert.equal(m.snapshot().conflict,true)
 m.edit('deviationPercent',9);assert.equal(m.snapshot().error,'');assert.equal(await m.save(),false);assert.match(m.snapshot().error,/다른 곳에서 설정 변경됨/);assert.equal(m.snapshot().draft.deviationPercent,9);m.dispose()
})
test('save is immutable, duplicate start blocked and future capture cannot alter old snapshot',async()=>{
 const task=deferred();let calls=0;const a=adapter();a.save=async(data,revision)=>{calls++;await task.promise;return {version:1,source:'mock',revision:revision+1,data}};const m=new SettingsModel(a,initialSettings());m.edit('deviationPercent',8);const save=m.save();await m.save();m.edit('deviationPercent',20);assert.equal(calls,1);task.resolve();await save;assert.equal(m.snapshot().saved.data.deviationPercent,8);const old=m.capture();m.edit('deviationPercent',9);await m.save();assert.equal(old.data.deviationPercent,8);const copy=m.capture();copy.data.modules[0].name='changed';assert.equal(m.capture().data.modules[0].name,'Module1');m.dispose()
})
test('save failure and malformed echo preserve draft and original save for retry',async()=>{
 let fail=true;const a=adapter();const original=a.save;a.save=async(...args)=>{if(fail)throw Error();return original(...args)};const m=new SettingsModel(a,initialSettings());m.edit('retentionCount',30);await m.save();assert.equal(m.capture().revision,0);assert.equal(m.snapshot().draft.retentionCount,30);assert.ok(m.snapshot().error);fail=false;await m.save();assert.equal(m.capture().revision,1);m.dispose()
 const b=adapter();b.save=async(data,revision)=>({version:1,source:'mock',revision:revision+1,data:{...data,retentionCount:999}});const n=new SettingsModel(b,initialSettings());n.edit('retentionCount',30);await n.save();assert.equal(n.capture().revision,0);assert.ok(n.snapshot().error);n.dispose()
})
test('changed or deleted path ignores late checks even when adapter ignores AbortSignal',async()=>{
 const task=deferred();let row;const a=adapter();a.check=async value=>{row=value;return task.promise};const m=new SettingsModel(a,initialSettings());const pending=m.check('module1');m.editModule('module1',{pathTemplate:'C:\\NEW\\{날짜}'});task.resolve({source:'mock',moduleId:row.id,pathTemplate:row.pathTemplate,status:'available',days:['20261014']});await pending;assert.equal(m.snapshot().checks.module1,undefined);assert.equal(m.snapshot().checking.module1,false);m.dispose()
})
test('check failure retries and response must match module/path/source',async()=>{
 let fail=true;const a=adapter();const original=a.check;a.check=async(...args)=>{if(fail)throw Error();return original(...args)};const m=new SettingsModel(a,initialSettings());await m.check('module1');assert.ok(m.snapshot().checkErrors.module1);fail=false;await m.check('module1');assert.equal(m.snapshot().checks.module1.source,'mock');m.editModule('module1',{name:'ModuleOne'});assert.equal(m.snapshot().checks.module1,undefined);a.check=async row=>({...await original(row),moduleId:'other'});await m.check('module1');assert.equal(m.snapshot().checks.module1,undefined);m.dispose()
})
test('folder cancellation/error preserve path, browser mock path, dispose ignores late pick',async()=>{
 const m=new SettingsModel(adapter(),initialSettings());const path=m.snapshot().draft.modules[0].pathTemplate;await m.pick('module1',async()=>({status:'cancelled'}));assert.equal(m.snapshot().draft.modules[0].pathTemplate,path);await m.pick('module1',async()=>({status:'error',message:'test'}));assert.ok(m.snapshot().error);await m.pick('module1',async()=>({status:'selected',path:'MOCK:/fake'}),true);assert.equal(m.snapshot().draft.modules[0].pathTemplate,'C:\\SHERLOG_DEMO\\{날짜}\\Module1');assert.equal(m.snapshot().notice,'');const task=deferred();const p=m.pick('module1',async()=>task.promise);m.dispose();task.resolve({status:'selected',path:'C:\\NEW\\20261014'});await p;assert.notEqual(m.snapshot().draft.modules[0].pathTemplate,'C:\\NEW\\{날짜}')
})
test('-315: delete saves at once and clears the default preference; -351: the last module can be deleted too',async()=>{
 const m=new SettingsModel(adapter(),initialSettings());assert.equal(await m.removeModule('module1'),true);assert.equal(m.snapshot().draft.defaultModule,'');assert.equal(m.dirty(),false);assert.match(m.snapshot().notice,/삭제/)
 assert.equal(await m.removeModule('module2'),true);assert.equal(await m.removeModule('module3'),true);assert.equal(m.snapshot().draft.modules.length,0);assert.equal(m.capture().data.modules.length,0);assert.equal(m.snapshot().error,'')
 m.addModule();assert.equal(m.snapshot().draft.modules.length,1);assert.ok(settingsProblems(m.snapshot().draft).length);m.discard();assert.equal(m.snapshot().draft.modules.length,0);m.dispose()
})
test('-315: a failed immediate save keeps the change in the draft and says why; invalid drafts never call save',async()=>{
 let calls=0;const a=adapter();a.save=async()=>{calls++;throw Error('disk full')}
 const m=new SettingsModel(a,initialSettings());assert.equal(await m.removeModule('module1'),false);assert.equal(calls,1);assert.equal(m.snapshot().draft.modules.length,2);assert.equal(m.dirty(),true);assert.ok(m.snapshot().error)
 const b=new SettingsModel(adapter(),initialSettings());b.edit('deviationPercent',500);assert.equal(await b.updateModule('module1',{name:'Renamed'}),false);assert.match(b.snapshot().error,/0~100/);assert.equal(b.capture().data.modules[0].name,initialSettings().modules[0].name)
 assert.equal(await b.updateModule('missing',{name:'X'}),false)
 let writes=0;const c0=adapter(),c=new SettingsModel({...c0,save:async(...args)=>{writes++;return c0.save(...args)}},initialSettings());assert.equal(await c.updateModule('module1',{name:initialSettings().modules[0].name}),true);assert.equal(writes,0)  // an unchanged edit closes without a write
})
test('-315: connection is checked on its own after a save, not only from the row button',async()=>{
 const checked=[],a=adapter(),original=a.check;a.check=async(row,signal)=>{checked.push(row.id);return original(row,signal)}
 const m=new SettingsModel(a,initialSettings());assert.equal(await m.updateModule('module1',{pathTemplate:'D:\\New\\{날짜}\\PM1'}),true);await new Promise(r=>setTimeout(r,0))
 assert.ok(checked.includes('module1'));assert.ok(m.snapshot().checks.module1)
})
test('-341: a closed 모듈·경로 관리 starts no more checks, even a run still queued behind the one in flight',async()=>{
 const checked=[],gate=deferred(),a=adapter();a.check=async row=>{checked.push(row.id);await gate.promise;return {source:'mock',moduleId:row.id,pathTemplate:row.pathTemplate,status:'available',days:[]}}
 const m=new SettingsModel(a,initialSettings())
 assert.equal(await m.updateModule('module1',{pathTemplate:'D:\\New\\{날짜}\\PM1'}),true);await new Promise(r=>setTimeout(r,0))
 assert.deepEqual(checked,['module1'])  // the run after the first save is checking module1
 assert.equal(await m.updateModule('module2',{pathTemplate:'D:\\Other\\{날짜}'}),true)  // the run after this save waits behind it
 m.dispose();gate.resolve();await new Promise(r=>setTimeout(r,20))
 assert.deepEqual(checked,['module1'])  // the BE allows 2 path scans at once; a closed dialog must not keep scanning
})
test('alarm file template is distinct from directory root and requires valid date and log extension',()=>{
 assert.equal(inferAlarmTemplate('D:\\SCAMS\\Alarm\\20261014.log'),'D:\\SCAMS\\Alarm\\{날짜}.log')
 assert.equal(inferAlarmTemplate('D:\\20261014\\Alarm.txt'),'D:\\{날짜}\\Alarm.txt')
 for(const file of ['D:\\Alarm.log','D:\\20260230.log','D:\\20261014.exe','D:\\20261014\\20261014.log'])assert.throws(()=>inferAlarmTemplate(file))
 assert.ok(alarmFileProblem('D:\\Alarm\\{날짜}'));assert.equal(alarmFileProblem(''), '')
})
test('alarm picker retains path on cancel/error and suppresses late disposed replies',async()=>{
 const m=new SettingsModel(adapter(),initialSettings()),old=m.snapshot().draft.alarmFileTemplate
 await m.pickAlarm(async()=>({status:'cancelled'}));assert.equal(m.snapshot().draft.alarmFileTemplate,old)
 await m.pickAlarm(async()=>({status:'error',message:'test'}));assert.equal(m.snapshot().draft.alarmFileTemplate,old)
 await m.pickAlarm(async()=>({status:'selected',path:'C:\\20261015.txt'}));assert.equal(m.snapshot().draft.alarmFileTemplate,'C:\\{날짜}.txt')
 const task=deferred(),p=m.pickAlarm(async()=>task.promise);m.dispose();task.resolve({status:'selected',path:'D:\\20261014.log'});await p;assert.equal(m.snapshot().draft.alarmFileTemplate,'C:\\{날짜}.txt')
})
test('dialog path selection can be staged locally without changing saved list until apply',async()=>{
 const m=new SettingsModel(adapter(),initialSettings()),old=m.snapshot().draft.modules[0].pathTemplate;let local=''
 await m.pick('module1',async()=>({status:'selected',path:'C:\\20261014\\New'}),false,value=>local=value)
 assert.equal(local,'C:\\{날짜}\\New');assert.equal(m.snapshot().draft.modules[0].pathTemplate,old);assert.equal(m.dirty(),false)
 m.editModule('module1',{pathTemplate:local});assert.equal(m.dirty(),true);assert.equal(m.requestLeave('analysis'),false);assert.equal(m.snapshot().leaveTarget,'analysis');m.cancelLeave();assert.equal(m.requestLeave('home'),false);assert.equal(m.snapshot().leaveTarget,'home');m.dispose()
})

// Real Python/FastAPI/SQLite integration. No analysis engine or AI is simulated.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { spawnSync } from 'node:child_process'
import { request as httpRequest } from 'node:http'
import { BackendController } from '../src/main/backend-controller.ts'

test('real Python: settings/ETag, catalog, approved profile, job cancellation and interrupted recovery', {timeout:60000}, async()=>{
  const directory=mkdtempSync(join(process.env.SHERLOG_TEST_TMP || tmpdir(),'sherlog-real-'))
  const day=join(directory,'logs','20261006');mkdirSync(day,{recursive:true})
  for(const kind of ['sequence','submodule']) writeFileSync(join(day,kind+'.log'),'ts=2026-10-06 18:00:00|OK A\n')
  const bundle=process.env.SHERLOG_BACKEND_BUNDLE
  const controller=new BackendController({command:bundle ? join(bundle,'python','python.exe') : process.env.SHERLOG_PYTHON_EXECUTABLE || 'python',
    args:['-B','-X','utf8','-m','api'],cwd:bundle ? join(bundle,'app') : resolve('../backend'),resultDirectory:join(directory,'results')})
  const invoke=async(op,input={})=>{const result=await controller.invoke(op,input);assert.equal(result.ok,true,JSON.stringify(result));return result}
  try {
    assert.equal((await controller.start()).state,'ready')
    assert.deepEqual((await invoke('getHealth')).data,{status:'ok'})
    const initial=await invoke('getSettings')
    assert.ok(initial.etag)
    const discoveryRoot=join(directory,'discover')
    const discoveryDay=join(discoveryRoot,'20261006','PM1');mkdirSync(discoveryDay,{recursive:true})
    writeFileSync(join(discoveryDay,'Submodule1_10.log'),'[2026/10/06 10:00:00.000][Module1] [Submodule1] ===> Run F1 mode.\n')
    const discovery=await invoke('discoverModules',{body:{selected_path:discoveryRoot}})
    assert.equal(discovery.data.state,'found')
    assert.equal(discovery.data.modules[0].folder,'PM1')
    assert.equal(discovery.data.modules[0].log_names[0].pm,'Module1')
    assert.deepEqual(discovery.data.modules[0].log_names[0].evidence,[{source_file:'20261006/PM1/Submodule1_10.log',line_no:1}])
    assert.deepEqual((await invoke('getSettings')).data,initial.data)
    const settings={...initial.data,modules:[{module_id:null,equipment_id:'bridge-EQ',pm:'Module1',aliases:[],root:{path_template:join(directory,'logs','{날짜}'),source_type:'SYNTHETIC',masking_scope:'synthetic'},default_profile_version:null,default_baselines:[]}],default_module_id:null}
    const saved=await invoke('replaceSettings',{body:settings,if_match:initial.etag})
    assert.notEqual(saved.etag,initial.etag)
    const module_id=saved.data.modules[0].module_id
    settings.modules[0].module_id=module_id
    assert.equal((await controller.invoke('replaceSettings',{body:settings,if_match:initial.etag})).status,412)
    const files=await invoke('listCatalogFiles',{query:{module_id,target_date:'20261006'}})
    assert.equal(files.data.total_files,2)
    const profile={name:'bridge-synthetic',version:1,status:'draft',source:'manual',log_types:['sequence','submodule','alarm'].map(log_type=>({log_type,file_patterns:['^'+log_type+'[.]log$'],header:{regex:'^ts=(?P<ts>[^|]+)[|]',ts_format:'%Y-%m-%d %H:%M:%S'},rules:[{id:'ok',regex:'^OK (?P<value>[A-Za-z0-9]+)$',template:'OK <*>',event_type:'info'}]}))}
    const created=await invoke('createProfile',{body:{profile}})
    const version=created.data.profile_version
    const validation=await invoke('validateProfile',{query:{profile_version:version},if_match:created.etag,body:{selection:{module_id,target_date:'20261006'},allow_alarm_unavailable:true}})
    assert.equal(validation.data.report.can_proceed,true,JSON.stringify(validation.data.report))
    const approved=await invoke('approveProfile',{query:{profile_version:version},if_match:validation.etag})
    assert.equal(approved.data.profile.status,'approved')
    const body={module_id,target_date:'20261006',profile_version:version,mode:'full',baselines:[],allow_alarm_unavailable:false}
    const first=(await invoke('createJob',{body})).data
    assert.equal(first.stage,'awaiting_executor')
    const provisional=(await invoke('listExecutions',{path:{job_id:first.job_id},query:{limit:2}})).data
    assert.equal(provisional.page.provisional,true)
    assert.deepEqual(provisional.items,[])
    assert.equal((await controller.invoke('getJobSummary',{path:{job_id:first.job_id}})).status,409)
    assert.equal((await controller.invoke('getExecution',{path:{job_id:first.job_id,execution_id:'missing'}})).status,404)
    assert.equal((await controller.invoke('getTimeline',{path:{job_id:first.job_id},query:{execution_id:'missing'}})).status,404)
    assert.equal((await controller.invoke('getTimelineOverview',{path:{job_id:first.job_id},query:{execution_id:'missing'}})).status,404)
    assert.equal((await invoke('cancelJob',{path:{job_id:first.job_id}})).data.status,'cancelled')
    const summary=(await invoke('getJobSummary',{path:{job_id:first.job_id}})).data
    assert.equal(summary.results_available,false)
    assert.deepEqual(summary.wafer_tiles,{total:0,interrupted:0,attention:0,clear:0,unknown:0})
    assert.equal(summary.coverage.find(item=>item.source_root==='Module1').state,'unavailable')
    if (bundle) {
      await controller.stop()
      const seeded=spawnSync(join(bundle,'python','python.exe'),['-B','-X','utf8',resolve('tests/seed-packaged-source.py')],{
        input:JSON.stringify({file:join(day,'sequence.log'),profile:approved.data.profile,job:first.job_id,results:join(directory,'results')}),encoding:'utf8',windowsHide:true})
      assert.equal(seeded.status,0,seeded.stderr)
      const event=JSON.parse(seeded.stdout)
      assert.equal((await controller.start()).state,'ready')
      const input={path:{job_id:first.job_id},query:event}
      assert.equal((await invoke('getEvent',input)).data.record.event.event_id,event.event_id)
      const timeline=(await invoke('getTimeline',{path:{job_id:first.job_id},query:{execution_id:'synthetic-process',limit:1}})).data
      assert.equal(timeline.items[0].event.event_id,event.event_id)
      assert.equal(timeline.page.provisional,false)
      assert.equal(timeline.untimed_count,0)
      const overview=(await invoke('getTimelineOverview',{path:{job_id:first.job_id},query:{execution_id:'synthetic-process'}})).data
      assert.equal(overview.bins.reduce((sum,bin)=>sum+bin.events,0),1)
      assert.equal(overview.provisional,false)
      assert.equal(overview.coverage.find(item=>item.source_root==='Module1').state,'unavailable')
      const incidents=(await invoke('listIncidents',{path:{job_id:first.job_id},query:{execution_id:'synthetic-process'}})).data
      assert.equal(incidents.items[0].incident_id,'synthetic-incident')
      assert.equal(incidents.items[0].classification,null)
      assert.equal(incidents.coverage.find(item=>item.source_root==='Module1').state,'unavailable')
      const incident=(await invoke('getIncident',{path:{job_id:first.job_id,incident_id:'synthetic-incident'}})).data
      assert.equal(incident.incident.metrics.fixture,true)
      assert.equal(incident.evidence[0].record.event.event_id,event.event_id)
      assert.equal(incident.latest_analysis_id,'synthetic-analysis')
      const analyses=(await invoke('listAnalyses',{path:{job_id:first.job_id,incident_id:'synthetic-incident'}})).data
      assert.equal(analyses.items[0].analysis_id,'synthetic-analysis')
      assert.equal(analyses.items[0].usage.input_tokens,null)
      const analysisPath={job_id:first.job_id,analysis_id:'synthetic-analysis'}
      const analysis=(await invoke('getAnalysis',{path:analysisPath})).data
      assert.equal(analysis.status,'completed')
      assert.equal(analysis.response.evidence[0].event_id,event.event_id)
      assert.equal((await invoke('cancelAnalysis',{path:analysisPath})).data.status,'completed')
      const analysisInput={path:{job_id:first.job_id,incident_id:'synthetic-incident'},body:{purpose:'selection'}}
      assert.equal((await controller.invoke('createAnalysis',analysisInput)).status,409)
      const current=await invoke('getSettings')
      await invoke('replaceSettings',{if_match:current.etag,body:{...current.data,defaults:{...current.data.defaults,ai_enabled:true}}})
      const unavailable=await controller.invoke('createAnalysis',analysisInput)
      assert.equal(unavailable.status,503)
      assert.equal(unavailable.error.code,'AI_UNAVAILABLE')
      // CSV stays a native streaming HTTP API; never expose a generic URL/header
      // method or materialize a CSV in the renderer's JSON-only bridge.
      const csv=await new Promise((resolve,reject)=>{
        const owned=controller.run
        const req=httpRequest({hostname:'127.0.0.1',port:owned.port,
          path:'/api/jobs/'+encodeURIComponent(first.job_id)+'/timeline?execution_id=synthetic-process',
          headers:{'X-Sherlog-Session':owned.token,Accept:'text/csv'}},response=>{
            const chunks=[]
            response.on('data',chunk=>chunks.push(chunk))
            response.on('error',reject)
            response.on('end',()=>resolve({status:response.statusCode,type:response.headers['content-type'],body:Buffer.concat(chunks).toString('utf8')}))
          })
        req.on('error',reject);req.end()
      })
      assert.equal(csv.status,200)
      assert.equal(csv.type,'text/csv; charset=utf-8')
      assert.equal(csv.body.charCodeAt(0),0xfeff)
      assert.equal(csv.body.includes(event.event_id),true)
      assert.equal(csv.body.endsWith(',OK A\r\n'),true)
      const source=(await invoke('getSource',input)).data
      assert.equal(source.state,'unchanged')
      assert.equal(source.lines[0].text,'ts=2026-10-06 18:00:00|OK A')
      const judgment={path:{job_id:first.job_id,incident_id:'synthetic-incident'},body:{action:'note',note:'사용자 검토 완료'}}
      const savedJudgment=await invoke('appendFeedback',judgment)
      assert.equal(savedJudgment.status,201)
      assert.equal(savedJudgment.data.note,'사용자 검토 완료')
      assert.equal(savedJudgment.data.before,null)
      assert.deepEqual((await invoke('appendFeedback',judgment)).data,savedJudgment.data)
      const judgedIncident=(await invoke('getIncident',{path:judgment.path})).data.incident
      assert.deepEqual(judgedIncident.feedback,[savedJudgment.data])
      assert.equal(judgedIncident.classification,'core_error')
    }
    const interrupted=(await invoke('createJob',{body})).data
    const owned=controller.run.child
    owned.kill('SIGKILL')
    for(let i=0;i<100 && controller.getStatus().state==='ready';i++) await new Promise(resolve=>setTimeout(resolve,10))
    assert.equal(controller.getStatus().state,'failed')
    assert.equal((await controller.restart()).state,'ready')
    assert.equal((await invoke('getJob',{path:{job_id:interrupted.job_id}})).data.status,'failed')
    const quitting=(await invoke('createJob',{body})).data
    assert.equal((await controller.stop()).state,'stopped')
    assert.equal((await controller.start()).state,'ready')
    assert.equal((await invoke('getJob',{path:{job_id:quitting.job_id}})).data.status,'cancelled')
    assert.equal((await invoke('getSettings')).data.modules[0].root.path_template,settings.modules[0].root.path_template)
    const history=(await invoke('listJobs',{query:{status:'cancelled'}})).data
    assert.ok(history.items.some(item=>item.job_id===quitting.job_id))
    const removed=await invoke('deleteJob',{path:{job_id:quitting.job_id}})
    assert.equal(removed.status,204)
    assert.equal(removed.data,null)
    assert.equal((await controller.invoke('getJob',{path:{job_id:quitting.job_id}})).status,404)
  } finally {await controller.stop();rmSync(directory,{recursive:true,force:true})}
})

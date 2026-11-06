import test from 'node:test'
import assert from 'node:assert/strict'
import { ProfileAiSetupModel } from '../src/renderer/src/parsing-profile/backend/aiSetupModel.ts'
import { aiConnectionRevision, subscribeAiConnection } from '../src/renderer/src/analysis-settings/aiConnectionChanges.ts'
const summary=(extra={})=>({saved:true,readable:true,encryptionAvailable:true,baseUrl:'http://127.0.0.1:9/v1',model:'gpt-4o-mini',hasKey:false,...extra})
function fixture(overrides={},connectionOverrides={}){
 const api={getConnectionStatus:async()=>({state:'ready'}),getSettings:async()=>{throw Error('No permission settings read')},replaceSettings:async()=>{throw Error('No permission settings write')},...overrides}
 const connection={read:async()=>({ok:true,settings:summary()}),save:async()=>({ok:true,settings:summary(),backend:{state:'ready'}}),remove:async()=>({ok:true,settings:summary({saved:false}),backend:{state:'ready'}}),...connectionOverrides}
 return {model:new ProfileAiSetupModel(api,connection),api,connection}
}
test('a saved connection is enough without reading or writing an AI switch',async()=>{
 const f=fixture();assert.equal(await f.model.check(),true);assert.equal(f.model.canContinue(),true);assert.equal('aiEnabled' in f.model.snapshot(),false)
})
test('missing, unreadable or unavailable desktop settings never become ready',async()=>{
 for(const value of [summary({saved:false}),summary({readable:false}),summary({baseUrl:''}),summary({model:''})]){const f=fixture({}, {read:async()=>({ok:true,settings:value})});assert.equal(await f.model.check(),false)}
 const f=fixture(),browser=new ProfileAiSetupModel(f.api,undefined);assert.equal(await browser.check(),false);assert.match(browser.snapshot().error,/Electron/)
})
test('unsaved edits block continuation; read failures can be retried',async()=>{
 const f=fixture();assert.equal(await f.model.check(),true);f.model.setConnectionDirty(true);assert.equal(f.model.canContinue(),false);assert.equal(await f.model.check(),false)
 f.model.setConnectionDirty(false);f.connection.read=async()=>({ok:false,code:'STORED_UNREADABLE'});assert.equal(await f.model.check(),false);assert.ok(f.model.snapshot().error)
 f.connection.read=async()=>({ok:true,settings:summary()});assert.equal(await f.model.check(),true);assert.equal(f.model.snapshot().error,'')
})
test('secure save passes the key only to IPC; restart failure blocks continuation',async()=>{
 let sent,status='failed';const f=fixture({getConnectionStatus:async()=>({state:status})},{save:async input=>{sent=input;return {ok:true,settings:summary({hasKey:true}),backend:{state:'failed'}}}})
 await f.model.check();await f.model.connectionApi.save({baseUrl:summary().baseUrl,model:summary().model,keyAction:'replace',apiKey:'test-only-not-a-real-secret'})
 assert.equal(sent.apiKey,'test-only-not-a-real-secret');assert.equal(JSON.stringify(f.model.snapshot()).includes(sent.apiKey),false);assert.equal(f.model.ready(),false)
 status='ready';assert.equal(await f.model.check(),true);await f.model.connectionApi.remove();assert.equal(f.model.ready(),false)
})
test('successful inline save/delete invalidate the mounted settings form; reads and failed writes do not',async()=>{
 const before=aiConnectionRevision(),f=fixture();let notifications=0;const unsubscribe=subscribeAiConnection(()=>notifications++)
 await f.model.check();await f.model.connectionApi.read();assert.equal(aiConnectionRevision(),before)
 await f.model.connectionApi.save({baseUrl:summary().baseUrl,model:summary().model,keyAction:'remove'});await f.model.connectionApi.remove();assert.equal(notifications,2)
 unsubscribe();const failed=fixture({}, {save:async()=>({ok:false,code:'SAVE_FAILED'})});await failed.model.connectionApi.save({});assert.equal(aiConnectionRevision(),before+2)
})
test('a pending connection mutation blocks readiness checks',async()=>{
 let finish;const f=fixture({}, {save:()=>new Promise(resolve=>finish=resolve)});const pending=f.model.connectionApi.save({baseUrl:summary().baseUrl,model:summary().model,keyAction:'remove'})
 assert.equal(f.model.busy(),true);assert.equal(await f.model.check(),false);finish({ok:true,settings:summary(),backend:{state:'ready'}});await pending;assert.equal(f.model.busy(),false)
})
test('disposed or older checks do not overwrite a new screen check',async()=>{
 let finish,calls=0;const f=fixture({}, {read:()=>++calls===1?new Promise(resolve=>finish=resolve):Promise.resolve({ok:true,settings:summary()})})
 const old=f.model.check();f.model.dispose();f.model.activate();assert.equal(await f.model.check(),true);finish({ok:true,settings:summary({saved:false})});assert.equal(await old,false);assert.equal(f.model.ready(),true);assert.equal(f.model.busy(),false)
})

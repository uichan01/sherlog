import type { IpcMain, IpcMainInvokeEvent } from 'electron'
import { AI_CONNECTION_READ, AI_CONNECTION_SAVE, AI_CONNECTION_DELETE, AI_CONNECTION_TEST, type AiConnectionResult, type AiConnectionTestResult } from '../shared/ai-connection.ts'
import { AiConnectionStore, ConnectionError } from './ai-connection-storage.ts'
import type { BackendController } from './backend-controller.ts'
import { testAiConnection } from './ai-connection-test.ts'
import { debugLog } from './debug-log.ts'

export function registerAiConnectionIpc(ipc:Pick<IpcMain,'handle'>,store:AiConnectionStore,backend:Pick<BackendController,'getStatus'|'restart'|'invoke'|'hasPendingRequests'>,authorized:(event:IpcMainInvokeEvent)=>boolean,probe= testAiConnection){
  let changing=false,checking=false
  ipc.handle(AI_CONNECTION_READ,(event,...args):AiConnectionResult=>{
    if(!authorized(event))return {ok:false,code:'CALLER_NOT_ALLOWED'}
    if(args.length)return {ok:false,code:'VALIDATION_ERROR'}
    try{return {ok:true,settings:store.summary()}}catch{return {ok:false,code:'STORED_UNREADABLE'}}
  })
  ipc.handle(AI_CONNECTION_TEST,async(event,...args):Promise<AiConnectionTestResult>=>{
    if(!authorized(event))return {ok:false,code:'CALLER_NOT_ALLOWED'}
    if(args.length!==1)return {ok:false,code:'VALIDATION_ERROR'}
    if(changing)return {ok:false,code:'AI_CONFIGURATION_BUSY'}
    if(checking)return {ok:false,code:'AI_TEST_BUSY'}
    checking=true
    try{const result=await probe(store.resolve(args[0]));debugLog('ai_test',{ok:result.ok,code:result.ok?null:result.code,http:result.ok?null:result.httpStatus??null});return result}
    catch(error){debugLog('ai_test',{ok:false,code:error instanceof ConnectionError?error.code:'AI_CONNECTION_FAILED'});return {ok:false,code:error instanceof ConnectionError?error.code:'AI_CONNECTION_FAILED'}}
    finally{checking=false}
  })
  for(const [channel,save] of [[AI_CONNECTION_SAVE,true],[AI_CONNECTION_DELETE,false]] as const)ipc.handle(channel,async(event,...args):Promise<AiConnectionResult>=>{
    if(!authorized(event))return {ok:false,code:'CALLER_NOT_ALLOWED'}
    if(args.length!==(save?1:0))return {ok:false,code:'VALIDATION_ERROR'}
    if(changing)return {ok:false,code:'AI_CONFIGURATION_BUSY'}
    if(checking)return {ok:false,code:'AI_TEST_BUSY'}
    changing=true
    try{
      if(backend.hasPendingRequests())return {ok:false,code:'ACTIVE_REQUESTS'}
      const state=backend.getStatus().state
      if(state==='starting'||state==='stopping')return {ok:false,code:'AI_CONFIGURATION_BUSY'}
      if(state==='ready')for(const status of ['queued','parsing','analyzing']){
        const result=await backend.invoke('listJobs',{query:{status,limit:1}})
        if(!result.ok)return {ok:false,code:'BACKEND_CHECK_FAILED'}
        if((result.data as {items:unknown[]}).items.length)return {ok:false,code:'ACTIVE_JOBS'}
      }
      const settings=save?store.save(args[0]):store.remove()
      try{return {ok:true,settings,backend:await backend.restart()}}
      catch{return {ok:true,settings,backend:{state:'failed',code:'BACKEND_START_FAILED'}}}
    }catch(error){return {ok:false,code:error instanceof ConnectionError?error.code:'SAVE_FAILED'}}
    finally{changing=false}
  })
  return ()=>changing
}

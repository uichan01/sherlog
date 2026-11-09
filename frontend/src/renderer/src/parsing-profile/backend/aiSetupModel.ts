import { notifyAiConnectionChanged } from '../../analysis-settings/aiConnectionChanges.ts'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { AiConnectionApi, AiConnectionResult, AiConnectionSummary } from '../../../../shared/ai-connection.ts'

type SetupApi = Pick<BackendApi, 'getConnectionStatus'>
type State = { checking:boolean; connectionBusy:boolean; connectionDirty:boolean; connection:AiConnectionSummary|null; backendReady:boolean; error:string }

export class ProfileAiSetupModel {
  private state:State = { checking:false,connectionBusy:false,connectionDirty:false,connection:null,backendReady:false,error:'' }
  private listeners=new Set<()=>void>()
  private epoch=0
  private disposed=false
  private api:SetupApi
  private connection:AiConnectionApi|undefined
  readonly connectionApi:AiConnectionApi|undefined
  constructor(api:SetupApi, connection:AiConnectionApi|undefined){
    this.api=api;this.connection=connection
    // Reuse the existing form and secure IPC. Only the public summary enters state.
    if(connection)this.connectionApi={
      read:()=>this.connectionRequest(()=>connection.read()),
      save:input=>this.connectionRequest(()=>connection.save(input),true),
      remove:()=>this.connectionRequest(()=>connection.remove(),true),
      test:async input=>{
        const epoch=this.epoch;this.patch({connectionBusy:true})
        try{return await connection.test(input)}finally{if(epoch===this.epoch)this.patch({connectionBusy:false})}
      },
    }
  }
  snapshot=()=>this.state
  subscribe=(listener:()=>void)=>{this.listeners.add(listener);return()=>{this.listeners.delete(listener)}}
  private patch(change:Partial<State>){if(this.disposed)return;this.state={...this.state,...change};this.listeners.forEach(listener=>listener())}
  activate=()=>{this.disposed=false;this.patch({checking:false,connectionBusy:false})}
  dispose=()=>{this.disposed=true;this.epoch++}
  busy=()=>this.state.checking||this.state.connectionBusy
  canContinue=()=>Boolean(this.state.connection?.saved&&this.state.connection.readable&&this.state.connection.baseUrl&&this.state.connection.model)&&this.state.backendReady&&!this.state.connectionDirty
  ready=this.canContinue
  setConnectionDirty=(connectionDirty:boolean)=>this.patch({connectionDirty})
  private async connectionRequest(request:()=>Promise<AiConnectionResult>,mutating=false):Promise<AiConnectionResult>{
    const epoch=this.epoch;this.patch({connectionBusy:true})
    try{const result=await request();if(mutating&&result.ok)notifyAiConnectionChanged();if(!this.disposed&&epoch===this.epoch&&result.ok)this.patch({connection:result.settings,...(result.backend?{backendReady:result.backend.state==='ready'}:{})});return result}
    finally{if(epoch===this.epoch)this.patch({connectionBusy:false})}
  }
  async check():Promise<boolean>{
    if(this.disposed||this.busy()||this.state.connectionDirty)return false
    const epoch=++this.epoch;this.patch({checking:true,backendReady:false,error:''})
    const valid=()=>!this.disposed&&epoch===this.epoch
    try{
      const [connection,status]=await Promise.all([this.connection?.read(),this.api.getConnectionStatus()])
      if(!valid())return false
      this.patch({connection:connection?.ok?connection.settings:null,backendReady:status.state==='ready'})
      if(!this.connection)this.patch({error:'AI 접속 설정은 설치한 Electron 앱에서 변경할 수 있습니다.'})
      else if(!connection?.ok)this.patch({error:'AI 접속 설정을 읽지 못했습니다. 접속 설정에서 다시 읽어 주세요.'})
      return this.ready()
    }catch{if(valid())this.patch({error:'AI 설정을 확인하지 못했습니다. 연결 상태를 확인한 뒤 다시 시도해 주세요.'});return false}
    finally{if(valid())this.patch({checking:false})}
  }
}

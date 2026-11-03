import type { PatchComparisonDataset } from './types.ts'

const wave = (base:number, offset:number, count=31) => Array.from({length:count},(_,index)=>Number((base + Math.sin(index*.73+offset)*.08 + Math.cos(index*.31+offset)*.035).toFixed(3)))

export function patchComparisonFixture(module='Module1', afterDate='20261014'): PatchComparisonDataset {
  const beforeDate=String(Number(afterDate)-7)
  const evidence=(name:string,line:number,id:string,date=afterDate)=>[{file:`SYNTHETIC_PROC_${name}.log`,timestamp:`${date.slice(0,4)}-${date.slice(4,6)}-${date.slice(6)} 09:17:${String(line%60).padStart(2,'0')}.000`,line,executionId:id}]
  return {
    source:'mock', module, recipe:'TEST_RCP_03',
    before:{id:'before',date:beforeDate,time:'09:00–12:30',runs:11,versionLabel:'패치 전'},
    after:{id:'after',date:afterDate,time:'08:55–12:41',runs:8,versionLabel:'패치 후'},
    errorRate:{before:.18,after:.38},
    events:[
      {id:'retry',kind:'added',label:'Run FUNCTION138 재시도',before:0,after:.38,firstObserved:'WR-1014-07',evidence:evidence('Sequence',413,'WR-1014-07')},
      {id:'transfer',kind:'added',label:'[0170013] Wafer Transfer Timeout',before:0,after:.13,firstObserved:'WR-1014-07',evidence:evidence('Alarm',444,'WR-1014-07')},
      {id:'retry-count',kind:'added',label:'Submodule13 · RetryCount = 1',before:0,after:.38,firstObserved:'WR-1014-02',evidence:evidence('Submodule13',251,'WR-1014-02')},
      {id:'heartbeat',kind:'removed',label:'Submodule9 · Heartbeat OK',before:42,after:0,firstObserved:'—',evidence:evidence('Submodule9',198,'WR-1007-03',beforeDate)},
      {id:'order',kind:'reordered',label:'FUNCTION115 ↔ FUNCTION122',before:'115 → 122',after:'122 → 115',firstObserved:'패치 후 8회 모두',evidence:[...evidence('Sequence',302,'WR-1014-01'),...evidence('Sequence',326,'WR-1014-08')]},
    ],
    frequencies:[
      {label:'Temperature Out of Range',before:1,after:1},{label:'V_ITK Hardware Interlock',before:.55,after:1.13},{label:'Process Aborted by Interlock',before:.09,after:.25},{label:'Sensor Volt Out of Range',before:0,after:.13},{label:'ERROR · WaitSeconds Error',before:.09,after:.13},
    ],
    durations:[{step:'PROC 2',before:12.6,after:12.2},{step:'PROC 4',before:22.4,after:22.6},{step:'PROC 5',before:34,after:35.9},{step:'POST 2',before:6.1,after:6.1}],
    parameters:{
      voltage:{label:'Sensor Volt',unit:'V',min:23.4,max:24.4,before:Array.from({length:11},(_,i)=>wave(24.02,i)),after:Array.from({length:8},(_,i)=>wave(23.91,i+.4))},
      pressure:{label:'Chamber Pressure',unit:'mTorr',min:1.16,max:1.24,before:Array.from({length:11},(_,i)=>wave(24.02,i).map(v=>1.2+(v-24.02)*.08)),after:Array.from({length:8},(_,i)=>wave(24.02,i+.4).map(v=>1.198+(v-24.02)*.08))},
      power:{label:'RF Power',unit:'W',min:492,max:508,before:Array.from({length:11},(_,i)=>wave(24.02,i).map(v=>500+(v-24.02)*13)),after:Array.from({length:8},(_,i)=>wave(24.02,i+.4).map(v=>501+(v-24.02)*13))},
    }
  }
}

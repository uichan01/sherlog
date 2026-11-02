import type { DiscoveryResult, DiscoverModules } from './moduleDiscovery.ts'
// Explicit synthetic fixture: never used as a fallback for an actual API error.
export const createMockDiscovery=():DiscoverModules=>async(input,signal)=>{
 await new Promise<void>(resolve=>setTimeout(resolve,250));if(signal.aborted)throw new DOMException('Aborted','AbortError')
 const root=input.selected_path.replace(/[\\/]+$/,''),date=input.target_date||'20261014'
 const empty:DiscoveryResult={state:'found',root,date_count:3,oldest_date:'20261006',newest_date:'20261014',scanned_dates:input.target_date?[date]:['20261006','20261007','20261014'],modules:[],sampled_files:3,sampled_lines:150}
 if(date==='20261001')return {...empty,state:'date_missing',scanned_dates:[],sampled_files:0,sampled_lines:0}
 if(date==='20261002')return {...empty,state:'no_modules',scanned_dates:[date],sampled_files:0,sampled_lines:0}
 if(root.endsWith('no-dates'))return {...empty,state:'no_dates',date_count:0,oldest_date:null,newest_date:null,scanned_dates:[],sampled_files:0,sampled_lines:0}
 return {...empty,modules:[['PM1',['Module1']],['PM2',['Module2','Module6']],['PM3',[]]].map(([folder,names])=>({folder:folder as string,path_template:root+'\\{날짜}\\'+folder,first_date:input.target_date?date:'20261006',last_date:date,date_count:input.target_date?1:3,log_names:(names as string[]).map((pm,i)=>({pm,line_count:50-i*10,evidence:[{source_file:date+'/'+folder+'/Submodule1_10.log',line_no:i+1}]}))}))}
}

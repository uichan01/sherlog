import type { ConnectionStatus } from './backend.ts'

export const AI_CONNECTION_READ = 'sherlog:ai-connection:read'
export const AI_CONNECTION_SAVE = 'sherlog:ai-connection:save'
export const AI_CONNECTION_DELETE = 'sherlog:ai-connection:delete'
export type AiConnectionSummary = { saved:boolean; readable:boolean; encryptionAvailable:boolean; baseUrl:string; model:string; hasKey:boolean }
export type AiConnectionWrite = { baseUrl:string; model:string; keyAction:'keep'|'replace'|'remove'; apiKey?:string }
export type AiConnectionCode = 'CALLER_NOT_ALLOWED'|'VALIDATION_ERROR'|'INSECURE_KEY'|'ENCRYPTION_UNAVAILABLE'|'STORED_UNREADABLE'|'SAVE_FAILED'|'DELETE_FAILED'|'AI_CONFIGURATION_BUSY'|'ACTIVE_REQUESTS'|'ACTIVE_JOBS'|'BACKEND_CHECK_FAILED'
export type AiConnectionResult = {ok:true; settings:AiConnectionSummary; backend?:ConnectionStatus}|{ok:false;code:AiConnectionCode}
export type AiConnectionApi = {read:()=>Promise<AiConnectionResult>;save:(input:AiConnectionWrite)=>Promise<AiConnectionResult>;remove:()=>Promise<AiConnectionResult>}

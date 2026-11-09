import type { ConnectionStatus } from './backend.ts'

export const AI_CONNECTION_READ = 'sherlog:ai-connection:read'
export const AI_CONNECTION_SAVE = 'sherlog:ai-connection:save'
export const AI_CONNECTION_DELETE = 'sherlog:ai-connection:delete'
export const AI_CONNECTION_TEST = 'sherlog:ai-connection:test'
export type AiConnectionSummary = { saved:boolean; readable:boolean; encryptionAvailable:boolean; baseUrl:string; model:string; hasKey:boolean }
export type AiConnectionWrite = { baseUrl:string; model:string; keyAction:'keep'|'replace'|'remove'; apiKey?:string }
export type AiConnectionCode = 'CALLER_NOT_ALLOWED'|'VALIDATION_ERROR'|'INSECURE_KEY'|'ENCRYPTION_UNAVAILABLE'|'STORED_UNREADABLE'|'SAVE_FAILED'|'DELETE_FAILED'|'AI_CONFIGURATION_BUSY'|'ACTIVE_REQUESTS'|'ACTIVE_JOBS'|'BACKEND_CHECK_FAILED'|'AI_TEST_BUSY'
export type AiConnectionResult = {ok:true; settings:AiConnectionSummary; backend?:ConnectionStatus}|{ok:false;code:AiConnectionCode}
export type AiConnectionTestCode = AiConnectionCode|'AI_AUTH_FAILED'|'AI_ACCESS_DENIED'|'AI_NOT_FOUND'|'AI_RATE_LIMITED'|'AI_SERVER_ERROR'|'AI_REQUEST_REJECTED'|'AI_TIMEOUT'|'AI_CONNECTION_FAILED'|'AI_RESPONSE_INVALID'|'AI_REDIRECT_BLOCKED'|'AI_OUTPUT_LIMIT'
export type AiConnectionTestResult = {ok:true;elapsedMs:number}|{ok:false;code:AiConnectionTestCode;httpStatus?:number}
export type AiConnectionApi = {read:()=>Promise<AiConnectionResult>;save:(input:AiConnectionWrite)=>Promise<AiConnectionResult>;remove:()=>Promise<AiConnectionResult>;test:(input:AiConnectionWrite)=>Promise<AiConnectionTestResult>}

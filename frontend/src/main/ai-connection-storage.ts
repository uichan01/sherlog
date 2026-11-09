import { existsSync, readFileSync, mkdirSync, writeFileSync, renameSync, unlinkSync } from 'node:fs'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import type { AiConnectionSummary, AiConnectionWrite, AiConnectionCode } from '../shared/ai-connection.ts'
import type { AiConnection } from './ai-connection.ts'

type Cipher = {isEncryptionAvailable:()=>boolean;encryptString:(value:string)=>Buffer;decryptString:(value:Buffer)=>string}
export class ConnectionError extends Error {
  code:AiConnectionCode
  constructor(code:AiConnectionCode){super(code);this.code=code}
}
const printable=(s:unknown,max:number):s is string=>typeof s==='string'&&s.length>0&&s.length<=max&&/^[!-~]+$/.test(s)
const modelName=(s:unknown):s is string=>typeof s==='string'&&s.length>0&&s.length<=200&&s===s.trim()&&/^[ -~]+$/.test(s)
export function validateConnection(value:AiConnection){
  if(!printable(value.base_url,2048)||!modelName(value.model))throw new ConnectionError('VALIDATION_ERROR')
  let url:URL
  try{url=new URL(value.base_url)}catch{throw new ConnectionError('VALIDATION_ERROR')}
  if(!/^https?:\/\/[^/]/i.test(value.base_url)||!['http:','https:'].includes(url.protocol)||!url.hostname||url.username||url.password||value.base_url.includes('?')||value.base_url.includes('#'))throw new ConnectionError('VALIDATION_ERROR')
  if(value.api_key!==undefined&&value.api_key!==''&&!printable(value.api_key,1024))throw new ConnectionError('VALIDATION_ERROR')
  if(value.api_key&&url.protocol==='http:'&&!['localhost','127.0.0.1','[::1]'].includes(url.hostname))throw new ConnectionError('INSECURE_KEY')
}
export class AiConnectionStore {
  directory:string;file:string;cipher:Cipher
  constructor(directory:string,cipher:Cipher){this.directory=directory;this.file=join(directory,'ai-connection.bin');this.cipher=cipher}
  privateValue():AiConnection|null {
    try{
      if(!this.cipher.isEncryptionAvailable())return null
      const value=JSON.parse(this.cipher.decryptString(readFileSync(this.file)))
      if(!value||typeof value!=='object'||Object.keys(value).some(k=>!['base_url','model','api_key'].includes(k)))return null
      validateConnection(value)
      return value
    }catch{return null}
  }
  summary():AiConnectionSummary {
    const encryptionAvailable=this.cipher.isEncryptionAvailable(),saved=existsSync(this.file),value=this.privateValue()
    return {saved,readable:!saved||Boolean(value),encryptionAvailable,baseUrl:value?.base_url??'',model:value?.model??'',hasKey:Boolean(value?.api_key)}
  }
  resolve(input:unknown):AiConnection {
    if(!input||typeof input!=='object'||Array.isArray(input))throw new ConnectionError('VALIDATION_ERROR')
    const data=input as AiConnectionWrite
    if(Object.keys(data).some(k=>!['baseUrl','model','keyAction','apiKey'].includes(k))||!['keep','replace','remove'].includes(data.keyAction)|| (data.keyAction!=='replace'&&data.apiKey!==undefined)|| (data.keyAction==='replace'&&!printable(data.apiKey,1024)))throw new ConnectionError('VALIDATION_ERROR')
    const old=this.privateValue()
    if(data.keyAction==='keep'&&existsSync(this.file)&&!old)throw new ConnectionError('STORED_UNREADABLE')
    const key=data.keyAction==='replace'?data.apiKey:data.keyAction==='keep'?old?.api_key:undefined
    const value:AiConnection={base_url:data.baseUrl,model:data.model,...(key?{api_key:key}:{})}
    validateConnection(value)
    return value
  }
  save(input:unknown):AiConnectionSummary {
    const value=this.resolve(input)
    if(!this.cipher.isEncryptionAvailable())throw new ConnectionError('ENCRYPTION_UNAVAILABLE')
    const temp=join(this.directory,`ai-connection-${randomUUID()}.tmp`)
    try{
      // Encrypt before creating any file. Never stage the plaintext or echo errors.
      const bytes=this.cipher.encryptString(JSON.stringify(value))
      mkdirSync(this.directory,{recursive:true})
      writeFileSync(temp,bytes,{flag:'wx',mode:0o600})
      renameSync(temp,this.file)
    }catch{throw new ConnectionError('SAVE_FAILED')}
    finally{try{unlinkSync(temp)}catch{/* Missing temporary file is expected after rename. */}}
    return this.summary()
  }
  remove():AiConnectionSummary {
    try{if(existsSync(this.file))unlinkSync(this.file)}catch{throw new ConnectionError('DELETE_FAILED')}
    return this.summary()
  }
}

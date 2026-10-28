// Legacy wizard/result UI tests deliberately inject mock adapters through the test-only entry.
// Production built-renderer/API behavior is covered by settings-api/catalog-api-smoke.cjs.
const {spawn}=require('node:child_process')
const {resolve}=require('node:path')
exports.startMockRenderer=async(root,env)=>{
 const url='http://127.0.0.1:5192/harness.html'
 const server=spawn(process.execPath,[resolve(root,'node_modules/vite/bin/vite.js'),'--config','vite.test.config.ts','--port','5192','--strictPort'],{cwd:root,env,stdio:'pipe'})
 for(let index=0;index<60;index++){try{if((await fetch(url)).ok)return {url,close:()=>server.kill()}}catch{}await new Promise(resolve=>setTimeout(resolve,100))}
 server.kill();throw Error('Mock renderer test server unavailable')
}

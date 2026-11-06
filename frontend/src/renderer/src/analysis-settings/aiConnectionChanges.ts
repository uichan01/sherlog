// Settings stays mounted behind result pages and the new-analysis wizard.
// Invalidate its secure form whenever an inline dialog saves/removes a connection.
let revision=0
const listeners=new Set<()=>void>()
export const aiConnectionRevision=()=>revision
export const subscribeAiConnection=(listener:()=>void)=>{listeners.add(listener);return()=>{listeners.delete(listener)}}
export function notifyAiConnectionChanged(){revision++;listeners.forEach(listener=>listener())}

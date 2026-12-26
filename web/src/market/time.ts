import {onMounted,onUnmounted,ref,watch} from 'vue'
import {api,clock,type Clock} from '../hub'

export const instant = (beijing:string) => Date.parse(beijing + '+08:00')
let anchor=performance.now()
watch(clock,()=>{anchor=performance.now()},{flush:'sync'})

export function useNow() {
  const read=()=>instant(clock.value.now)+(clock.value.fixed ? 0 : performance.now()-anchor)
  const now=ref(read())
  let ticker:ReturnType<typeof setInterval>|undefined
  let sync:ReturnType<typeof setInterval>|undefined
  onMounted(()=>{
    if(clock.value.fixed)return
    ticker=setInterval(()=>{now.value=read()},1000)
    sync=setInterval(async()=>{
      // A countdown is informative. The server rechecks the time on every purchase.
      try { clock.value=await api<Clock>('/public/clock') } catch { /* retain last server anchor */ }
    },60000)
  })
  onUnmounted(()=>{clearInterval(ticker);clearInterval(sync)})
  return now
}

export function countdown(target:string, now:number) {
  const left=Math.max(Math.ceil((instant(target)-now)/1000),0)
  const days=Math.floor(left/86400)
  const face=[Math.floor(left/3600)%24,Math.floor(left/60)%60,left%60]
    .map(n=>String(n).padStart(2,'0')).join(':')
  return (days?days+' 天 ':'') + face
}

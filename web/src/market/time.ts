import {onMounted,onUnmounted,ref} from 'vue'
import {clock,elapsed} from '../hub'

export const instant = (beijing:string) => Date.parse(beijing + '+08:00')

export function useNow() {
  const read=()=>instant(clock.value.now)+elapsed()
  const now=ref(read())
  let ticker:ReturnType<typeof setInterval>|undefined
  onMounted(()=>{
    if(!clock.value.fixed)ticker=setInterval(()=>{now.value=read()},1000)
  })
  onUnmounted(()=>clearInterval(ticker))
  return now
}

export function countdown(target:string, now:number) {
  const left=Math.max(Math.ceil((instant(target)-now)/1000),0)
  const days=Math.floor(left/86400)
  const face=[Math.floor(left/3600)%24,Math.floor(left/60)%60,left%60]
    .map(n=>String(n).padStart(2,'0')).join(':')
  return (days?days+' 天 ':'') + face
}

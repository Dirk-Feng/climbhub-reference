import {computed,onUnmounted,ref,watch} from 'vue'
import {actor,api,ApiError,errorText,notify} from '../hub'
import {streamTurn,type Reply,type Strategy} from './stream'

export interface Turn {
  question:string
  stages:string[]
  reply?:Reply
  error?:string
  expired?:boolean
}
export interface Thread {
  version:1|2
  key:string
  conversationId?:string
  consent:boolean
  renewConsent:boolean
  revoked:boolean
  turns:Turn[]
  updated:number
}
const create=(version:1|2=2):Thread=>({version,key:crypto.randomUUID(),turns:[],consent:false,renewConsent:false,revoked:false,updated:Date.now()})
const ttl=20*60*1000

export function useThreads(){
  const sessions=ref<Thread[]>([create()])
  const selected=ref(sessions.value[0].key)
  const active=computed(()=>sessions.value.find(t=>t.key===selected.value)??sessions.value[0])
  const draft=ref('')
  const strategy=ref<Strategy>('dynamic')
  const waiting=ref(false)
  let current:AbortController|undefined

  function reset(){
    current?.abort()
    sessions.value=[create()]
    selected.value=sessions.value[0].key
    draft.value=''
  }
  watch(actor,(next,previous)=>{
    if(previous && previous.id!==next?.id)reset()
    // Guest handles are scoped to anonymous sessions. Start a fresh summary from the last
    // few visible prompts on sign-in, without sending the former guest capability.
    if(!previous&&next)for(const s of sessions.value){
      s.conversationId=undefined
      s.consent=false
      s.renewConsent=false
      s.revoked=false
    }
  })

  // 仅真实勾选动作发送一次续授权标志，禁止沿用历史消息或服务端旧状态。
  function setConsent(enabled:boolean){
    if(waiting.value)return
    const thread=active.value
    thread.consent=enabled&&!!actor.value
    thread.renewConsent=thread.consent
    if(!enabled)thread.revoked=true
  }
  function switchTo(key:string){
    if(waiting.value||key===selected.value)return
    if(active.value.consent)setConsent(false)
    selected.value=key
    if(active.value.version===1&&strategy.value==='discover')strategy.value='dynamic'
    draft.value=''
  }
  function start(version=active.value.version){
    if(waiting.value)return
    if(sessions.value.length>=6)return notify('当前有 6 个对话，请先删除一个。',true)
    const next=create(version)
    sessions.value.unshift(next)
    switchTo(next.key)
  }
  function chooseVersion(version:1|2) {
    if(waiting.value||version===active.value.version)return
    if(active.value.turns.length){
      start(version)
      return
    }
    active.value.version=version
    active.value.consent=active.value.renewConsent=active.value.revoked=false
    if(version===1&&strategy.value==='discover')strategy.value='dynamic'
  }
  async function remove(thread:Thread){
    if(waiting.value)return
    if(thread.conversationId){
      try { await api('/chat/forget',{conversationId:thread.conversationId}) }
      catch(e) {
        if(!(e instanceof ApiError&&e.status===409)) {
          notify(errorText(e),true)
          return
        }
      }
    }
    if(waiting.value)return
    sessions.value=sessions.value.filter(s=>s.key!==thread.key)
    if(!sessions.value.length)return reset()
    if(thread.key===selected.value)switchTo(sessions.value[0].key)
  }
  const sweep=setInterval(()=>{
    if(waiting.value)return
    const count=sessions.value.length
    sessions.value=sessions.value.filter(s=>!s.turns.length||Date.now()-s.updated<ttl)
    if(count===sessions.value.length)return
    if(!sessions.value.length)reset()
    else if(!sessions.value.some(s=>s.key===selected.value))switchTo(sessions.value[0].key)
    notify('超过 20 分钟未使用的对话已清除')
  },15000)

  async function send(message:string){
    if(waiting.value||!message.trim())return
    const thread=active.value
    if(Date.now()-thread.updated>=ttl&&thread.turns.length){
      reset()
      return notify('对话已过期，请重新输入找馆条件',true)
    }
    const history=thread.turns.filter(t=>t.reply).slice(-6).map(t=>t.question)
    const input={
      version:thread.version,message:message.trim(),history,consent:thread.consent&&!!actor.value,
      renewConsent:thread.renewConsent&&thread.consent&&!!actor.value,
      conversationId:thread.conversationId,strategy:strategy.value
    }
    thread.renewConsent=false
    waiting.value=true
    draft.value=''
    thread.turns.push({question:input.message,stages:[]})
    if(thread.turns.length>30)thread.turns.shift()
    const turn=thread.turns.at(-1)!
    const identity=actor.value
    current=new AbortController()
    const controller=current
    const timer=setTimeout(()=>controller.abort(),37000)
    try {
      const reply=await streamTurn(input,stage=>turn.stages.push(stage),controller.signal)
      if(identity!==actor.value)throw new Error('身份已变化，请重新查询')
      thread.conversationId=reply.conversationId
      thread.consent=reply.access.allowed
      thread.revoked=reply.access.revoked
      turn.reply=reply
      thread.updated=Date.now()
    }catch(e){
      thread.consent=false
      turn.expired=e instanceof ApiError&&e.status===409
      turn.error=controller.signal.aborted?'本次查询已中止，没有采用未完成的结果。':errorText(e)
    }finally{
      clearTimeout(timer)
      if(controller===current){
        waiting.value=false
        current=undefined
      }
    }
  }
  function cancel(){current?.abort()}
  onUnmounted(()=>{clearInterval(sweep);current?.abort()})
  return {sessions,selected,active,draft,strategy,waiting,chooseVersion,setConsent,start,switchTo,remove,send,cancel}
}

import {computed,onBeforeUnmount,ref} from 'vue'
import {actor,api,ApiError,busy,errorText,issue,notify,show} from '../hub'
import type {Card} from '../market/types'

type Attempt = {
  shopId:number
  memberId:number
  orderId:number
  cardId:number
  requestId:string
}
type Decision = Pick<Attempt,'memberId'|'cardId'|'orderId'> & {
  replay:boolean
  remaining:number|null
}
type Receipt = Decision & {
  status:'SUCCEEDED'|'REVERSED'
  visit:{
    id:number
    memberId:number
    shopId:number
    shopName:string
    cardId:number
    name:string
    usedAt:string
    reversed:boolean
    reason:string|null
  }
}

type Outcome = Receipt | (Decision & {status:'REJECTED'|'CANCELLED',visit:null,message:string})
type Action = 'query'|'verify'|'cancel'

// 只保存本标签页、当前操作员待核对的请求，不缓存会员姓名或服务端余额。
export function useRedemption(shopId:number, refresh:()=>Promise<void>) {
  const operator=actor.value!
  const key='ch-reference-desk-'+operator.orgId+'-'+operator.id
  const attempts=ref<Attempt[]>([])
  const draft=ref<{memberName:string,card:Card}>()
  const pending=ref<Attempt>()
  const found=ref<Receipt>()
  const rejected=ref('')
  const cancelled=ref(false)
  const last=ref<Receipt>()
  const missing=ref(false)
  const blocked=ref(false)
  let mounted=true
  onBeforeUnmount(()=>{mounted=false})
  const active=()=>mounted&&actor.value===operator
  try {
    const entries=JSON.parse(sessionStorage.getItem(key)||'[]')
    if(!Array.isArray(entries)||!entries.every(a=>a&&/^[a-f0-9-]{36}$/.test(a.requestId)&&
      [a.memberId,a.cardId,a.orderId,a.shopId].every(n=>Number.isSafeInteger(n)&&n>0)))throw new Error()
    attempts.value=entries
  }catch{blocked.value=true}
  function persist(next:Attempt[]) {
    try{
      if(next.length)sessionStorage.setItem(key,JSON.stringify(next))
      else sessionStorage.removeItem(key)
      attempts.value=next
      return true
    }catch{
      blocked.value=true
      issue.value='无法保存核销编号，请检查浏览器存储并核对流水。'
      return false
    }
  }
  const outstanding=computed(()=>attempts.value.filter(a=>a.shopId===shopId))
  const find=(cardId:number)=>attempts.value.find(a=>a.cardId===cardId)
  const forget=(a:Attempt)=>persist(attempts.value.filter(other=>other.requestId!==a.requestId))
  const path='/merchant/'+shopId+'/verify'
  function open(card:Card,memberName:string) {
    if(find(card.id)||busy.value||blocked.value)return
    draft.value={card,memberName}
    pending.value=undefined
    resetResult()
    show('verify')
  }
  function acknowledge() {
    if((!found.value&&!cancelled.value)||!pending.value||!active())return
    if(!forget(pending.value))return
    last.value=found.value
    if(cancelled.value)notify('已取消，本编号不会扣减权益')
    show('')
  }
  function resume(a:Attempt) {
    if(a.shopId!==shopId||busy.value)return
    draft.value=undefined
    pending.value=a
    show('verify')
    return resolve(a,'query')
  }
  function confirm() {
    if(!active()||busy.value||blocked.value)return
    if(pending.value){
      if(missing.value||rejected.value)return resolve(pending.value,'verify')
      return
    }
    const card=draft.value!.card
    if(find(card.id))return
    const a={shopId,requestId:crypto.randomUUID(),cardId:card.id,memberId:card.memberId,orderId:card.orderId}
    // 必须先落盘再发 POST，页面在发送后任意时刻刷新都能取回原编号。
    if(!persist([...attempts.value,a]))return
    return resolve(a,'verify')
  }
  function cancel(){
    if(!active()||busy.value||!pending.value||found.value||cancelled.value)return
    return resolve(pending.value,'cancel')
  }
  function resetResult(){
    found.value=undefined
    missing.value=false
    rejected.value=''
    cancelled.value=false
  }
  async function send(a:Attempt, action:Action):Promise<Outcome>{
    const {requestId,cardId,memberId,orderId}=a
    const query=()=>api<Outcome>(path+'/'+requestId)
    if(action==='query')return query()
    try{
      return await api<Outcome>(path+(action==='cancel'?'/cancel':''),{requestId,cardId,memberId,orderId})
    }catch(e){
      // A conflict alone is not a terminal result. Recover the durable decision, including a
      // concurrent success, instead of guessing from the text of an HTTP error.
      if(action==='verify'&&e instanceof ApiError&&e.status===409)return query()
      throw e
    }
  }
  async function resolve(a:Attempt, action:Action) {
    const recovering=!!pending.value
    resetResult()
    busy.value=true
    issue.value=''
    try {
      const result=await send(a,action)
      if(!active())return
      pending.value=a
      draft.value=undefined
      if(result.cardId!==a.cardId||result.memberId!==a.memberId||result.orderId!==a.orderId)
        throw new Error('核销结果与原请求不符，请联系负责人核对流水。')
      if(result.visit){
        const v=result.visit
        if(v.shopId!==shopId||v.cardId!==a.cardId||v.memberId!==a.memberId)
          throw new Error('核销流水与原请求不符，请联系负责人核对。')
        found.value=result
      }else if(result.status==='CANCELLED'){
        cancelled.value=true
      }else if(result.status==='REJECTED'){
        rejected.value=result.message
      }else throw new Error('响应不完整，请重新查询原结果。')
      await refresh()
      if(active()&&!recovering&&result.visit&&!result.replay){
        acknowledge()
        notify('核销成功 · 到店流水 #'+result.visit.id)
      }
    }catch(e){
      if(!active())return
      pending.value=a
      draft.value=undefined
      if(action==='query'&&e instanceof ApiError&&e.status===404){
        missing.value=true
      }else if(action==='verify'&&!recovering&&e instanceof ApiError&&[400,403,422].includes(e.status)){
        forget(a)
        show('')
        notify(errorText(e),true)
        await refresh()
      }else{
        issue.value=errorText(e)
      }
    }finally{busy.value=false}
  }
  return {draft,pending,found,last,missing,rejected,cancelled,blocked,outstanding,find,open,confirm,resume,cancel,acknowledge}
}

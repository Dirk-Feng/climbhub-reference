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
type Receipt = {
  replay:boolean
  remaining:number|null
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

// 只保存本标签页、当前操作员待核对的请求，不缓存会员姓名或服务端余额。
export function useRedemption(shopId:number, refresh:()=>Promise<void>) {
  const operator=actor.value!
  const key='ch-reference-desk-'+operator.orgId+'-'+operator.id
  const attempts=ref<Attempt[]>([])
  const draft=ref<{memberName:string,card:Card}>()
  const pending=ref<Attempt>()
  const found=ref<Receipt>()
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
    found.value=undefined
    missing.value=false
    show('verify')
  }
  function acknowledge() {
    if(!found.value||!pending.value||!active())return
    if(!forget(pending.value))return
    last.value=found.value
    show('')
  }
  function resume(a:Attempt) {
    if(a.shopId!==shopId||busy.value)return
    draft.value=undefined
    pending.value=a
    show('verify')
    return resolve(a,false)
  }
  function confirm() {
    if(!active()||busy.value||blocked.value)return
    if(pending.value){
      if(missing.value)return resolve(pending.value,true)
      return
    }
    const card=draft.value!.card
    if(find(card.id))return
    const a={shopId,requestId:crypto.randomUUID(),cardId:card.id,memberId:card.memberId,orderId:card.orderId}
    // 必须先落盘再发 POST，页面在发送后任意时刻刷新都能取回原编号。
    if(!persist([...attempts.value,a]))return
    return resolve(a,true)
  }
  async function resolve(a:Attempt, write:boolean) {
    const {requestId,cardId,memberId,orderId}=a
    const recovering=!!pending.value
    found.value=undefined
    missing.value=false
    busy.value=true
    issue.value=''
    try {
      const result=write
        ? await api<Receipt>(path,{requestId,cardId,memberId,orderId})
        : await api<Receipt>(path+'/'+requestId)
      if(!active())return
      const v=result.visit
      if(v.shopId!==shopId||v.cardId!==cardId||v.memberId!==memberId)
        throw new Error('核销结果与原请求不符，请联系负责人核对流水。')
      pending.value=a
      found.value=result
      await refresh()
      if(active()&&!recovering&&!result.replay){
        acknowledge()
        notify('核销成功 · 到店流水 #'+v.id)
      }
    }catch(e){
      if(!active())return
      pending.value=a
      draft.value=undefined
      if(!write&&e instanceof ApiError&&e.status===404){
        // 查询不到不能证明失败，允许等待或显式重发同一份载荷。
        missing.value=true
      // 重发的失败无法排除原请求仍在运行，绝不由此换号。
      }else if(write&&!recovering&&e instanceof ApiError&&[400,403,404,409,422].includes(e.status)){
        forget(a)
        show('')
        notify(errorText(e),true)
        await refresh()
      }else{
        issue.value=errorText(e)
      }
    }finally{busy.value=false}
  }
  return {draft,pending,found,last,missing,blocked,outstanding,find,open,confirm,resume,acknowledge}
}

import {computed,ref,watch} from 'vue'
import {actor,api,ApiError,busy,errorText,go,issue,show} from '../hub'
import type {PublicCampaign,PublicItem,Receipt} from './types'
import {clearPayment,confirmed,outstanding,recovered,rejected,remember,type Quote,type PaymentResult} from './paymentRecovery'

type Choice = {item:PublicItem, campaign?:PublicCampaign, quick:boolean}
const selection=ref<Choice|null>(null)
const pending=ref<Quote|null>(null)
let storageBlocked=false
export const pendingOrder=computed(()=>pending.value!==null)
export const choice=computed(()=>selection.value)
export const checking=ref(false)
export const ready=ref(false)
export const received=ref<PaymentResult|null>(null)

watch(actor,()=>{
  selection.value=null
  received.value=null
  pending.value=null
  storageBlocked=false
  ready.value=false
  if(!actor.value)return
  try {
    pending.value=outstanding(actor.value.id)
  }catch { storageBlocked=true }
},{immediate:true})

export function checkout(item:PublicItem,campaign?:PublicCampaign,quick=false) {
  if(!actor.value) return show('account')
  if(pending.value)return resume()
  selection.value={item,campaign,quick}
  ready.value=false
  received.value=null
  show('checkout')
}
export function resume() {
  selection.value=null
  ready.value=false
  received.value=null
  show('checkout')
  return queryResult()
}
function quote({item,campaign}:Choice):Quote {
  return {
    requestId:crypto.randomUUID(),productId:item.id,
    price:campaign?.price??item.price,
    revision:campaign?.revision??item.revision,
    ...(campaign?{campaignId:campaign.id,productRevision:item.revision}:{})
  }
}
function forget(q:Quote) {
  pending.value=null
  if(!actor.value)return
  try{
    clearPayment(actor.value.id,q)
    pending.value=outstanding(actor.value.id)
  }catch{storageBlocked=true}
}
function done(q:Quote,result:PaymentResult) {
  forget(q)
  issue.value=''
  received.value=result
  if(selection.value?.quick) {
    show('')
    go('wallet')
  }
}
export const openQuote=computed(()=>pending.value)
export async function pay() {
  if(busy.value||!actor.value)return
  const q=pending.value|| (selection.value&&quote(selection.value))
  if(!q)return
  const buyer=actor.value
  if(storageBlocked){
    issue.value='无法核对本地支付记录，请检查浏览器存储，刷新并查看订单后再购买。'
    return
  }
  // Persist before the first POST. A failed write must not invent an in-flight payment.
  if(!pending.value){
    try{
      const earlier=outstanding(buyer.id)
      if(earlier){
        pending.value=earlier
        return resume()
      }
      remember(buyer.id,q)
    }catch{
      issue.value='无法保存支付编号，本次未提交。请检查浏览器存储后重试。'
      return
    }
    pending.value=q
  }
  busy.value=true
  issue.value=''
  ready.value=false
  const {campaignId,...body}=q
  try {
    const path=campaignId ? '/campaigns/'+campaignId+'/buy':'/pay'
    const receipt=await api<PaymentResult>(path,body)
    if(buyer===actor.value)done(q,confirmed(q,receipt))
  } catch(e) {
    if(buyer!==actor.value)return
    issue.value=errorText(e)
    if(e instanceof ApiError && rejected(q,e.status,e.code)){
      forget(q)
      ready.value=true
    }
  } finally {busy.value=false}
}
export async function refreshTerms() {
  const current=selection.value, buyer=actor.value
  if(!current||current.campaign||busy.value||!ready.value)return
  busy.value=true
  try{
    const item=await api<PublicItem>('/public/products/'+current.item.id)
    if(actor.value!==buyer)return
    if(item.remaining===0)throw new Error('票卡已售罄')
    checkout(item,undefined,current.quick)
  }catch(e){
    if(actor.value===buyer)issue.value=errorText(e)
  }finally{busy.value=false}
}
export async function queryResult() {
  if(!pending.value||busy.value)return
  const buyer=actor.value
  issue.value=''
  checking.value=true
  busy.value=true
  try{
    const q=pending.value
    const receipt=await api<Receipt>('/orders/request/'+q.requestId)
    if(buyer===actor.value)done(q,recovered(q,receipt))
  }catch(e){
    if(buyer===actor.value)issue.value=e instanceof ApiError && e.status===404
      ? '暂未查到成功记录，原请求可能仍在处理。可稍后查询，或用原请求重试。':errorText(e)
  }finally{
    checking.value=false
    busy.value=false
  }
}

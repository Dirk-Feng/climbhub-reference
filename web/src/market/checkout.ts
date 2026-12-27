import {computed,ref,watch} from 'vue'
import {actor,api,ApiError,busy,errorText,go,issue,show} from '../hub'
import type {PublicCampaign,Card,PublicItem,Receipt} from './types'

// Only keep the quote and request ID while the result is uncertain. Replaying the exact
// same request is safe even for ordinary tickets that may be purchased more than once.
type Quote = {
  requestId:string
  productId:number
  price:number
  revision:number
  productRevision?:number
  campaignId?:number
}
type Result = {card:Card, replay:boolean}
type Choice = {item:PublicItem, campaign?:PublicCampaign, quick:boolean}
const storageKey = ()=>'ch-reference-open-payment-'+actor.value?.id
const selection=ref<Choice|null>(null)
const pending=ref<Quote|null>(null)
let storageBlocked=false
export const pendingOrder=computed(()=>pending.value!==null)
export const choice=computed(()=>selection.value)
export const checking=ref(false)
export const ready=ref(false)
export const received=ref<Result|null>(null)

watch(actor,()=>{
  selection.value=null
  received.value=null
  pending.value=null
  storageBlocked=false
  ready.value=false
  if(!actor.value)return
  try {
    const q=JSON.parse(sessionStorage.getItem(storageKey())||'null')
    if(q&&/^[a-f0-9-]{36}$/.test(q.requestId)&&Number.isSafeInteger(q.productId)
      &&(!q.campaignId||Number.isSafeInteger(q.campaignId)))pending.value=q
    else if(q!==null)storageBlocked=true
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
function forget() {
  pending.value=null
  try{sessionStorage.removeItem(storageKey())}
  catch{storageBlocked=true}
}
function done(result:Result) {
  forget()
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
    try{sessionStorage.setItem(storageKey(),JSON.stringify(q))}
    catch{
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
    const receipt=await api<Result>(path,body)
    if(buyer===actor.value)done(receipt)
  } catch(e) {
    if(buyer!==actor.value)return
    issue.value=errorText(e)
    // A rejected quote must be reviewed on a freshly fetched product. A network loss
    // or a retryable response must not generate a second purchase.
    if(e instanceof ApiError && [400,403,404,409,422].includes(e.status)){
      forget()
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
    const receipt=await api<Receipt>('/orders/request/'+pending.value.requestId)
    if(buyer===actor.value)done({card:receipt.card,replay:true})
  }catch(e){
    if(buyer===actor.value)issue.value=e instanceof ApiError && e.status===404
      ? '暂未查到成功记录。可再次查询，或用原请求重试。':errorText(e)
  }finally{
    checking.value=false
    busy.value=false
  }
}

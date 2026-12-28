import type {Card,Receipt} from './types'

export type Quote = {
  requestId:string
  productId:number
  price:number
  revision:number
  productRevision?:number
  campaignId?:number
}
export type PaymentResult = {card:Card, replay:boolean}

const prefix = (buyer:number)=>'ch-reference-open-payment-'+buyer
const positive = (n:unknown):n is number=>typeof n==='number'&&Number.isSafeInteger(n)&&n>0

// 本地数据只用于查单、恢复原载荷。价格、版本、所属用户仍由后端裁决。
function decode(raw:string|null):Quote {
  const q=JSON.parse(raw??'null')
  if(!q||typeof q.requestId!=='string'||!/^[a-f0-9-]{36}$/.test(q.requestId)
      ||!positive(q.productId)||!positive(q.price)||!positive(q.revision)
      ||(q.campaignId!==undefined&&(!positive(q.campaignId)||!positive(q.productRevision)))) {
    throw new Error('支付记录格式异常，请先核对订单')
  }
  return {
    requestId:q.requestId, productId:q.productId, price:q.price, revision:q.revision,
    ...(q.campaignId?{campaignId:q.campaignId, productRevision:q.productRevision}:{})
  }
}

// 不存凭证、姓名或卡券。每笔独立键，跨标签页完成时只能移除自己这笔。
export function remember(buyer:number, q:Quote) {
  localStorage.setItem(prefix(buyer)+':'+q.requestId, JSON.stringify(q))
}

export function outstanding(buyer:number):Quote|null {
  const key=prefix(buyer)
  const legacy=sessionStorage.getItem(key)
  if(legacy!==null)return decode(legacy)
  for(let i=0;i<localStorage.length;i++){
    const name=localStorage.key(i)
    if(name?.startsWith(key+':')){
      const quote=decode(localStorage.getItem(name))
      if(name!==key+':'+quote.requestId)throw new Error('支付记录编号不一致')
      return quote
    }
  }
  return null
}

export function clearPayment(buyer:number, q:Quote) {
  const key=prefix(buyer)
  localStorage.removeItem(key+':'+q.requestId)
  const legacy=sessionStorage.getItem(key)
  if(legacy!==null&&decode(legacy).requestId===q.requestId)sessionStorage.removeItem(key)
}

export function rejected(q:Quote, status:number, code?:string) {
  // 普通购买仅凭服务端明确裁决清除原号。单次权限失败不能否定更早那次请求。
  return [400,404,409,422].includes(status)&&(q.campaignId!==undefined||code==='PURCHASE_REJECTED')
}

export function confirmed(q:Quote, result:PaymentResult):PaymentResult {
  const card=result?.card
  if(typeof result?.replay!=='boolean'||!positive(card?.id)||!positive(card?.orderId)
     ||!positive(card?.memberId)||card.price!==q.price||!card.name) {
    throw new Error('支付回执不完整，请按原编号查询订单。')
  }
  return result
}

export function recovered(q:Quote, receipt:Receipt):PaymentResult {
  const order=receipt?.order
  const result=confirmed(q,{card:receipt?.card,replay:true})
  if(order?.status!=='PAID'||order.id!==result.card.orderId||order.cardId!==result.card.id
     ||order.memberId!==result.card.memberId||order.productId!==q.productId
     ||order.price!==q.price||order.campaignId!==(q.campaignId??null)) {
    throw new Error('订单与原支付信息不匹配，请先核对订单。')
  }
  return result
}

export type TicketType = 'SINGLE' | 'COUNT' | 'TIME'
export type CardStatus = 'UNUSED' | 'ACTIVE' | 'EXPIRED' | 'EXHAUSTED' | 'NOT_YET_PURCHASED'
export type SaleStatus = 'UPCOMING' | 'LIVE' | 'SOLD_OUT' | 'ENDED' | 'DISABLED'
export interface Page<T> { items:T[], page:number, size:number, total:number }
export interface Item {
  id:number
  revision:number
  name:string
  shopId:number
  shopName:string
  type:TicketType
  price:number
  uses:number|null
  days:number
  shopIds:number[]
  shopNames:string[]
  enabled:boolean
  hidden:boolean
  stock:number|null
  sold:number
  remaining:number|null
}
export interface Campaign {
  id:number
  title:string
  revision:number
  productId:number
  product:Item
  shopId:number
  price:number
  start:string
  end:string
  stock:number
  sold:number
  remaining:number
  limitPerUser:number
  enabled:boolean
  hidden:boolean
  status:SaleStatus
  revenue:number
}
// The public shop catalogue never needs operational sales or revenue counters.
export type PublicItem = Omit<Item,'sold'>
export type PublicCampaign = Omit<Campaign,'product'|'sold'|'revenue'> & {product:PublicItem}
export interface Eligibility {
  eligible:boolean
  status:SaleStatus|'LIMIT_REACHED'
  bought:number
  limitPerUser:number
}
export interface Card {
  id:number
  orderId:number
  memberId:number
  shopId:number
  shopName:string
  name:string
  type:TicketType
  price:number
  uses:number|null
  remaining:number|null
  days:number
  shopIds:number[]
  shopNames:string[]
  purchasedAt:string
  activatedAt:string|null
  activateBy:string
  expiresAt:string
  status:CardStatus
}
export interface TicketOrder {
  id:number
  memberId:number
  cardId:number
  shopId:number
  shopName:string
  name:string
  price:number
  purchasedAt:string
  type:TicketType
  productId:number
  campaignId:number|null
  campaignTitle:string|null
  status:'PAID'
}
export interface Receipt { order:TicketOrder, card:Card }
export interface Message { id:number, orderId:number, title:string, body:string, createdAt:string, read:boolean }
export interface Trend { date:string, sales:number, orders:number, visits:number }
export interface Incident { id:number, shopName:string, kind:string, detail:string, at:string }
export interface Report {
  sales:number
  orderCount:number
  visitCount:number
  reversalCount:number
  validCount:number
  trend:Trend[]
  exceptions:Incident[]
}
export interface DayReport {day:string, orders:number, amount:number}
export const saleLabel = {
  LIVE:'进行中', UPCOMING:'即将开始', SOLD_OUT:'已售罄', ENDED:'已结束',
  DISABLED:'已停用', LIMIT_REACHED:'已达限购'
}
export const priceText = (n:number) => '¥'+n.toLocaleString('zh-CN')

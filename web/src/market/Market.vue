<script setup lang="ts">
import {onActivated,ref,nextTick,watch} from 'vue'
import {ChevronLeft,ChevronRight,RefreshCw,Ticket,Zap} from '@lucide/vue'
import {api,useQuery,typeName,page} from '../hub'
import Pager from '../Pager.vue'
import QueryState from '../QueryState.vue'
import CampaignClock from './CampaignClock.vue'
import TicketArt from './TicketArt.vue'
import {useNow} from './time'
import {priceText,type PublicItem,type PublicCampaign,type Page,type TicketType} from './types'

const now=useNow()
const type=ref<TicketType|''>('')
const current=ref(1),activityPage=ref(1)
const {data:products,error,loading,reload}=useQuery([type,current],()=>
  api<Page<PublicItem>>('/public/products',null,{type:type.value,page:current.value,size:9}))
const offers=useQuery(activityPage,()=>api<Page<PublicCampaign>>('/public/campaigns',null,{page:activityPage.value,size:4}))
function refresh(){
  return Promise.all([reload(),offers.reload()])
}
const cards=ref<HTMLElement>()
const index=ref(0)
function select(i:number){
  const target=cards.value?.children[i] as HTMLElement|undefined
  if(target&&cards.value)cards.value.scrollLeft=target.offsetLeft
}
function track(){
  const row=cards.value
  if(!row||row.children.length<2)return
  const step=(row.children[1] as HTMLElement).offsetLeft
  if(step)index.value=Math.max(0,Math.min(row.children.length-1,Math.round(row.scrollLeft/step)))
}
watch(activityPage,()=>{index.value=0;select(0)})
let scrollY=0
function remember(){scrollY=window.scrollY}
onActivated(async()=>{
  if(!products.value&&!offers.data.value)return
  const selected=index.value
  await refresh()
  await nextTick()
  if(page.value==='market'){
    select(selected)
    window.scrollTo(0,scrollY)
  }
  scrollY=0
})
</script>
<template>
  <section class="market stack">
    <div class="row spread">
      <h1>票卡商城</h1>
      <button class="outline small" @click="refresh"><RefreshCw/>更新库存</button>
    </div>
    <div class="row spread">
      <h2><Zap/>限时活动</h2>
      <small class="inventory">独立活动库存 · 仅模拟支付</small>
      <div class="controls row" v-if="offers.data.value&&offers.data.value.items.length>1">
        <button class="icon" aria-label="上一个活动" :disabled="index===0" @click="select(index-1)"><ChevronLeft/></button>
        <small aria-live="polite">{{index+1}} / {{offers.data.value.items.length}}</small>
        <button class="icon" aria-label="下一个活动" :disabled="index>=offers.data.value.items.length-1" @click="select(index+1)"><ChevronRight/></button>
      </div>
    </div>
    <QueryState :error="offers.error.value" :loading="offers.loading.value&&!offers.data.value" :empty="!offers.data.value?.items.length?'暂无公开活动':''" @retry="offers.reload"/>
    <div class="promotions" ref="cards" @scroll="track">
      <a v-for="a in offers.data.value?.items" :key="a.id" :href="'#campaign/'+a.id" class="campaign" :class="a.status" @click="remember">
        <CampaignClock :campaign="a" :now="now" @expired="offers.reload"/>
        <h2>{{a.title}}</h2>
        <p>{{a.product.shopName}} · 每人限 {{a.limitPerUser}} 张</p>
        <div class="row spread">
          <strong class="price">{{priceText(a.price)}} <del v-if="a.price<a.product.price">{{priceText(a.product.price)}}</del></strong>
          <span class="promo-cta">{{a.status==='LIVE'?'去抢购':'看详情'}}<ChevronRight/></span>
        </div>
        <div class="row"><progress :max="a.stock" :value="a.remaining"/><span>剩 {{a.remaining}} / {{a.stock}}</span></div>
      </a>
    </div>
    <Pager v-if="offers.data.value" v-model:page="activityPage" :size="4" :total="offers.data.value.total" :busy="offers.loading.value"/>
    <div class="row spread wrapline catalogue">
      <h2><Ticket/>常售票卡</h2>
      <div class="row wrapline">
        <button class="filter" :class="{on:!type}" :aria-pressed="!type" @click="type='';current=1">全部</button>
        <button v-for="(label,key) in typeName" :key="key" class="filter" :class="{on:type===key}" :aria-pressed="type===key" @click="type=key;current=1">{{label}}</button>
      </div>
    </div>
    <QueryState :loading="loading&&!products" :error="error" :empty="!products?.items.length?'暂无在售票卡':''" @retry="reload"/>
    <div class="goods">
      <a v-for="p in products?.items" :key="p.id" class="good sheet flush" :href="'#product/'+p.id" @click="remember">
        <TicketArt :type="p.type"/>
        <div>
          <small>{{p.shopName}}</small>
          <h3>{{p.name}}</h3>
          <p>{{p.type==='COUNT'?p.uses+' 次':typeName[p.type]}} · {{p.days}} 天 · {{p.shopIds.length}} 家适用</p>
          <div class="row spread">
            <b class="price">{{priceText(p.price)}}</b>
            <span v-if="p.remaining!=null" class="tag">{{p.remaining?'剩 '+p.remaining+' 张':'已售罄'}}</span>
            <ChevronRight v-else/>
          </div>
        </div>
      </a>
    </div>
    <Pager v-model:page="current" :size="9" :total="products?.total" :busy="loading"/>
  </section>
</template>

<style scoped>
.promotions,.goods {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:17px}
.promotions {position:relative}
.catalogue {margin-top:10px}
.controls {display:none}
.campaign {
  --accent:var(--bright);
  display:flex; flex-direction:column; gap:10px; position:relative; overflow:hidden; isolation:isolate;
  border-radius:19px; padding:25px; color:white; background:#12473c;
}
.campaign::after {
  position:absolute; content:''; z-index:-1; top:-25%; right:-16%; width:51%; height:150%;
  background:repeating-linear-gradient(122deg,transparent 0 19px,#c1ff8c1c 20px 42px);
}
.campaign::before {content:'';z-index:-1;position:absolute;inset:0;background:repeating-radial-gradient(ellipse at 120% 150%,transparent 0 18px,#ffffff0c 19px 20px)}
.campaign.UPCOMING {--accent:#baf2ff;background:#253f61}
.campaign.SOLD_OUT,.campaign.ENDED {--accent:#e0e5e1;background:#47544e}
.campaign h2 {font-size:24px; margin-top:6px}
.campaign p {color:#e7f4e9; font-size:14px}
.campaign .price,.promo-clock {color:var(--accent)}
.campaign .price {font-size:29px}
.campaign del {font-size:15px;font-weight:400;color:#fff9}
.campaign .row:last-child {font-size:12px}
.campaign progress {appearance:none; border:none; flex:1; background:#ffffff42; height:6px; border-radius:8px; overflow:hidden}
.campaign progress::-webkit-progress-bar {background:transparent}
.campaign progress::-webkit-progress-value {background:var(--accent)}
.promo-cta {display:inline-flex;align-items:center;background:var(--accent);color:var(--ink);border-radius:30px;font-weight:700;padding:9px 11px 9px 17px}
.goods {grid-template-columns:repeat(3,minmax(0,1fr))}
@media(min-width:1061px){.promotions:has(>a:last-child:nth-child(3)){grid-template-columns:repeat(3,minmax(0,1fr))}}
.good {display:grid;grid-template-columns:35% minmax(0,1fr);align-items:center;gap:14px;padding:12px}
.good svg.ticket-art {height:auto;border-radius:11px;background:#f2f5f0}
.good h3 {font-size:16px;margin:5px 0}
.good p {font-size:13px;color:var(--muted)}
.good:hover,.campaign:hover {box-shadow:0 5px 22px #172f2619}
@media(max-width:1060px){.goods{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:760px){
  .goods,.promotions {grid-template-columns:1fr;gap:12px}
  .controls {display:flex;gap:3px}
  .inventory {display:none}
  .promotions {display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none}
  .campaign {padding:18px;gap:7px;scroll-snap-align:start;flex:0 0 94%;min-width:0}
  .campaign:only-child {flex-basis:100%}
  .campaign:focus-visible {outline-offset:-4px}
  .campaign h2 {font-size:21px}
  .campaign .price {font-size:25px}
  .market .filter {padding:6px 12px}
  .market h2 {margin:4px 0}
}
</style>

<script setup lang="ts">
import {computed,watch} from 'vue'
import {ChevronLeft,ChevronRight,RefreshCw,ShieldCheck,Store,Ticket} from '@lucide/vue'
import {actor,api,show,time,typeName,useQuery} from '../hub'
import QueryState from '../QueryState.vue'
import CampaignClock from './CampaignClock.vue'
import TicketArt from './TicketArt.vue'
import {checkout,received,ready} from './checkout'
import {useNow} from './time'
import {priceText,saleLabel,type PublicItem,type PublicCampaign,type Eligibility} from './types'

const {id,promo}=defineProps<{id:number,promo:boolean}>()
const now=useNow()
const {data,loading,error,reload}=useQuery(actor,async()=>{
  const campaign=promo?await api<PublicCampaign>('/public/campaigns/'+id):null
  const item=campaign?.product??await api<PublicItem>('/public/products/'+id)
  const access=actor.value&&campaign?await api<Eligibility>('/campaigns/'+id+'/eligibility'):null
  return {campaign,item,access}
})
const item=computed(()=>data.value?.item)
const promoInfo=computed(()=>data.value?.campaign)
const access=computed(()=>data.value?.access)
const status=computed(()=>{
  if(promoInfo.value) return saleLabel[access.value?.status??promoInfo.value.status]
  return item.value?.remaining===0?'已售罄':'在售'
})
const canBuy=computed(()=>promoInfo.value?promoInfo.value.status==='LIVE'&&(!actor.value||access.value?.eligible):item.value?.remaining!==0)
watch([received,ready],()=>{if(received.value||ready.value)reload()})
</script>
<template>
  <section class="narrow stack">
    <div class="row spread">
      <a href="#market" class="row"><ChevronLeft/>票卡商城</a>
      <button class="small outline" @click="reload"><RefreshCw/>刷新资格</button>
    </div>
    <QueryState :error="error" :loading="!item&&loading" @retry="reload"/>
    <article v-if="item" class="sheet flush">
      <div class="offer-head">
        <TicketArt :type="item.type"/>
        <div>
          <small>{{typeName[item.type]}} · {{item.shopName}}</small>
          <h1>{{promoInfo?.title||item.name}}</h1>
            <b class="price">{{priceText(promoInfo?.price??item.price)}}</b>
          <del v-if="promoInfo&&promoInfo.price<item.price">{{priceText(item.price)}}</del>
        </div>
      </div>
      <div v-if="promoInfo" class="promo-strip">
        <CampaignClock :campaign="promoInfo" :now="now" @expired="reload"/>
      </div>
      <div class="stack inset">
        <div class="row spread">
          <h2><Ticket/>{{promoInfo?item.name:'权益详情'}}</h2>
          <span class="badge" :class="{OPEN:canBuy}">{{status}}</span>
        </div>
        <div v-if="promoInfo" class="stack">
          <p>活动时间 · 北京时间<br>{{time(promoInfo.start)}} 至 {{time(promoInfo.end)}}</p>
          <p>剩余 {{promoInfo.remaining}} / {{promoInfo.stock}} 张 · 每人限购 {{promoInfo.limitPerUser}} 张</p>
          <p v-if="access" class="qualification">已购 {{access.bought}} 张 · {{access.eligible?'符合抢购资格':access.status==='LIMIT_REACHED'?'已达限购，无法重复购买':'当前不符合资格'}}</p>
        </div>
        <p v-else>{{item.remaining==null?'常售 · 不限量':'普通库存剩余 '+item.remaining+' 张'}}</p>
        <div class="benefits">
          <div><b>{{item.uses==null?'不限次':item.uses+' 次'}}</b>可用次数</div>
          <div><b>{{item.days}} 天</b>激活后有效</div>
          <div><b>{{item.shopIds.length}} 家</b>适用岩馆</div>
        </div>
        <p>购卡后 30 天内首次核销激活，多店共享同一份权益。</p>
        <button v-if="!actor" class="lime" @click="show('account')">登录查询购买资格</button>
        <button v-else :disabled="!canBuy||loading" class="lime" @click="checkout(item,promoInfo??undefined)">{{canBuy?(promoInfo?'立即抢购':'模拟购买'):status}}</button>
        <h3>适用岩馆</h3>
        <a class="row spread" v-for="(name,i) in item.shopNames" :key="item.shopIds[i]" :href="'#shop/'+item.shopIds[i]">
          <span class="row"><Store/>{{name}}</span><ChevronRight/>
        </a>
        <p class="notice"><ShieldCheck/>以服务端确认时的价格、活动资格和库存为准。演示交易不产生实际扣款。</p>
      </div>
    </article>
  </section>
</template>
<style scoped>
.offer-head {display:grid;grid-template-columns:36% 1fr;gap:18px;padding:22px;align-items:center}
.offer-head h1 {font-size:24px;margin:9px 0}
.ticket-art {border-radius:14px}
.price {font-size:28px}
del {margin-left:10px;color:var(--muted)}
.promo-strip {background:#123e34;padding:14px 22px;color:var(--bright)}
.qualification {padding:12px 15px;border-radius:10px;background:#f1f8ec}
.benefits {display:flex;justify-content:space-around;text-align:center;padding-block:12px;border-block:1px solid var(--line);font-size:12px;color:var(--muted)}
.benefits b {display:block;color:var(--ink);font-size:17px;margin-bottom:4px}
@media(max-width:660px){.offer-head h1{font-size:18px}.offer-head{padding:15px;gap:12px}.price{font-size:22px}.promo-strip{padding:12px}}
</style>

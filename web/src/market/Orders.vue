<script setup lang="ts">
import {ref} from 'vue'
import {BadgeCheck,ChevronLeft,ChevronRight,RefreshCw,Ticket,Wallet} from '@lucide/vue'
import {actor,api,states,time,typeName,useQuery} from '../hub'
import Pager from '../Pager.vue'
import QueryState from '../QueryState.vue'
import TicketArt from './TicketArt.vue'
import {priceText,type Page,type TicketOrder,type Receipt} from './types'

const current=ref(1)
const {id}=defineProps<{id?:number}>()
const {data,loading,error,reload}=useQuery([actor,current,()=>id],async()=>{
  if(id) return {receipt:await api<Receipt>('/orders/'+id)}
  return {page:await api<Page<TicketOrder>>('/orders',null,{page:current.value,size:10})}
})
</script>
<template>
  <section class="narrow stack">
    <div class="row spread">
      <a class="row" :href="id?'#orders':'#account'"><ChevronLeft/>{{id?'全部订单':'个人中心'}}</a>
      <button class="small outline" @click="reload"><RefreshCw/>刷新</button>
    </div>
    <h1>{{id?'订单详情':'我的订单'}}</h1>
    <QueryState :error="error" :loading="loading" :empty="data?.page&&!data.page.items.length?'暂无订单，去商城看看吧':''" @retry="reload"/>
    <article class="sheet stack" v-if="data?.receipt">
      <div class="row spread">
        <h2><BadgeCheck/>模拟支付成功</h2>
        <b class="price">{{priceText(data.receipt.order.price)}}</b>
      </div>
      <h3>{{data.receipt.order.name}}</h3>
      <div class="row spread"><small>订单</small>#{{data.receipt.order.id}}</div>
      <div class="row spread"><small>销售店</small>{{data.receipt.order.shopName}}</div>
      <div class="row spread" v-if="data.receipt.order.campaignId"><small>活动</small>{{data.receipt.order.campaignTitle}}</div>
      <div class="row spread"><small>购买时间</small>{{time(data.receipt.order.purchasedAt)}}</div>
      <div class="row spread divided">
        <h2><Ticket/>卡号 #{{data.receipt.card.id}}</h2>
        <span class="badge" :class="data.receipt.card.status">{{states[data.receipt.card.status]}}</span>
      </div>
      <p>{{typeName[data.receipt.card.type]}} · {{data.receipt.card.remaining==null?'不限次':'余 '+data.receipt.card.remaining+' 次'}} · 激活后 {{data.receipt.card.days}} 天<br>
        适用 {{data.receipt.card.shopNames.join('、')}}<br>
        {{data.receipt.card.activatedAt?'有效至':'激活截止'}} {{time(data.receipt.card.expiresAt)}}
      </p>
      <a href="#wallet" class="button lime"><Wallet/>查看票夹与使用记录</a>
      <a href="#visits" class="button outline">到店记录与评价<ChevronRight/></a>
    </article>
    <a v-if="data?.page&&!data.page.items.length" href="#market" class="button lime"><Ticket/>去商城选票</a>
    <a class="order sheet row" v-for="o in data?.page?.items" :key="o.id" :href="'#order/'+o.id">
      <TicketArt :type="o.type"/>
      <div>
        <small>订单 #{{o.id}} · {{time(o.purchasedAt)}}</small>
        <h3>{{o.name}}</h3>
        <small>{{o.shopName}} · 已模拟支付</small>
        <p v-if="o.campaignTitle">{{o.campaignTitle}}</p>
        <b class="price">{{priceText(o.price)}}</b>
      </div>
      <ChevronRight/>
    </a>
    <Pager v-model:page="current" :size="10" :total="data?.page?.total" :busy="loading"/>
  </section>
</template>
<style scoped>
.order {gap:17px}
.order div {flex:1}
.order h3 {margin:5px 0}
.order p {font-size:13px}
.order .ticket-art {width:21%;border-radius:10px}
</style>

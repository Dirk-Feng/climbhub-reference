<script setup lang="ts">
import {ref} from 'vue'
import {Eye,EyeOff,RefreshCw,Search,Workflow} from '@lucide/vue'
import {api,busy,dialog,show,submit,time,typeName,useQuery} from '../hub'
import {priceText,saleLabel,type Campaign,type Item,type Page,type TicketOrder} from '../market/types'
import Modal from '../Modal.vue'
import PageHeading from '../PageHeading.vue'
import Pager from '../Pager.vue'
import QueryState from '../QueryState.vue'

const {orders=false,initialShop,initialOrder}=defineProps<{orders?:boolean,initialShop?:number,initialOrder?:number}>()
const mode=ref<'products'|'campaigns'|'orders'>(orders?'orders':'products')
const current=ref(1),size=15
const shopId=ref(initialShop??''),orderId=ref(initialOrder??'')
const criteria=ref({shopId:shopId.value,orderId:orderId.value})
function filter(){
  criteria.value={shopId:shopId.value,orderId:orderId.value}
  current.value=1
}
const {data,error,reload,loading}=useQuery([mode,current,criteria],async()=>{
  const params={...criteria.value,page:current.value,size}
  const url='/platform/'+mode.value
  if(mode.value==='products')return {items:await api<Page<Item>>(url,null,params)}
  if(mode.value==='campaigns')return {promos:await api<Page<Campaign>>(url,null,params)}
  return {orders:await api<Page<TicketOrder>>(url,null,params)}
})
const reason=ref(''),target=ref<{id:number,label:string,hide:boolean}>()
function select(item:Item|Campaign) {
  target.value={id:item.id,label:'title' in item?item.title:item.name,hide:!item.hidden}
  reason.value=''
  show('moderate')
}
function moderate() {
  const {id,hide}=target.value!
  submit(async()=>{
    await api('/platform/'+mode.value+'/'+id,{hidden:hide,reason:reason.value})
    await reload()
  },hide?'已隐藏，历史权益保留':'已解除隐藏')
}
</script>
<template>
  <PageHeading :title="orders?'模拟交易':'商城治理'" :sub="orders?'按销售店或订单编号查询已支付订单。':'仅控制公开可见性，不调整商家的价格、库存和活动配置。'">
    <button class="outline" @click="reload"><RefreshCw/>刷新</button>
  </PageHeading>
  <section class="sheet flush">
    <div class="toolbar row spread wrapline">
      <div v-if="!orders" class="segment">
        <button :aria-pressed="mode==='products'" @click="mode='products';current=1">商品</button>
        <button :aria-pressed="mode==='campaigns'" @click="mode='campaigns';current=1">抢购活动</button>
      </div>
      <form class="row wrapline" @submit.prevent="filter">
        <input type="number" class="compact-query" v-model="shopId" min="1" aria-label="销售店编号" placeholder="销售店编号">
        <input type="number" class="compact-query" v-if="orders" v-model="orderId" min="1" aria-label="订单编号" placeholder="订单编号">
        <button class="small"><Search/>查询</button>
        <button v-if="criteria.shopId||criteria.orderId" type="button" class="plain small" @click="shopId='';orderId='';filter()">清空</button>
      </form>
    </div>
    <QueryState :loading="loading&&!data" :error="error" @retry="reload"
      :empty="!data?.orders?.total&&!data?.items?.total&&!data?.promos?.total?'没有符合条件的记录':''"/>
    <div v-if="data" class="scroll">
      <table v-if="data.orders?.items.length">
        <thead><tr><th>订单 / 卡号</th><th>购买时间</th><th>销售店</th><th>票卡 / 活动</th><th>模拟实付</th><th>状态</th><th>关联查询</th></tr></thead>
        <tbody><tr v-for="o in data.orders.items" :key="o.id">
          <td><b>#{{o.id}}</b><small>卡号 #{{o.cardId}}</small></td><td>{{time(o.purchasedAt)}}</td><td><a :href="'#shops/shop/'+o.shopId" class="drill">{{o.shopName}}</a><small>#{{o.shopId}}</small></td>
          <td>{{o.name}}<small>{{o.campaignTitle||'普通购买'}}</small></td>
          <td><b>{{priceText(o.price)}}</b></td><td><span class="badge OPEN">已支付</span></td>
          <td><a class="drill row" :href="'#operations/order/'+o.id"><Workflow/>投递与日报</a></td>
        </tr></tbody>
      </table>
      <table v-else-if="data.items?.items.length||data.promos?.items.length">
        <thead><tr><th>名称 / 编号</th><th>销售店</th><th>价格</th><th>已售</th><th>状态</th><th>平台治理</th></tr></thead>
        <tbody><tr v-for="r in data.items?.items||data.promos?.items" :key="r.id">
          <td><b>{{'title' in r?r.title:r.name}}</b><small>#{{r.id}} · {{'title' in r?r.product.name:typeName[r.type]}}</small></td>
          <td><a :href="'#shops/shop/'+r.shopId" class="drill">{{'product' in r?r.product.shopName:r.shopName}}</a><small>#{{r.shopId}}</small></td>
          <td>{{priceText(r.price)}}</td><td>{{r.sold}}</td>
          <td>
            <span class="badge" :class="{CLOSED:r.hidden,OPEN:!r.hidden&&r.enabled}">
              {{r.hidden?'已隐藏':'product' in r?saleLabel[r.status]:r.enabled?'在售':'停售'}}
            </span>
          </td>
          <td>
            <button class="small outline" @click="select(r)">
              <Eye v-if="r.hidden"/><EyeOff v-else/>{{r.hidden?'恢复':'隐藏'}}
            </button>
          </td>
        </tr></tbody>
      </table>
    </div>
    <Pager v-model:page="current" :total="data?.orders?.total??data?.items?.total??data?.promos?.total" :size="size" :busy="loading"/>
  </section>
  <Modal v-if="dialog==='moderate'&&target" :heading="target.hide?'隐藏公开展示':'恢复公开展示'">
    <form class="stack" @submit.prevent="moderate">
      <h3>{{target.label}}</h3>
      <p class="notice">记录治理原因并写入审计。{{target.hide?'隐藏后将停止新增销售。':'解除隐藏后仍需满足上架和销售条件。'}}</p>
      <label>治理原因<textarea required v-model.trim="reason" maxlength="160"/></label>
      <button :disabled="busy">确认{{target.hide?'隐藏':'恢复'}}</button>
    </form>
  </Modal>
</template>

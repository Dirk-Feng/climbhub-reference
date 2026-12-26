<script setup>
import {computed,ref} from 'vue'
import {BadgeCheck,Banknote,CreditCard,History,Receipt,RefreshCw,Search,Undo2,Users} from '@lucide/vue'
import {api,busy,dialog,show,states,submit,time,useQuery} from './hub'
import Pager from './Pager.vue'
import Modal from './Modal.vue'
import Overview from './Overview.vue'
import PageHeading from './PageHeading.vue'
import QueryState from './QueryState.vue'

const props=defineProps({shop:Object,view:String,heading:String})
const desk=props.view==='desk', base='/merchant/'+props.shop.id
const q=ref(''), picked=ref(null)
const current=ref(1), orderPage=ref(1), visitPage=ref(1)
const {data,loading,error,reload}=useQuery([current,orderPage,visitPage],()=>desk
  ? api(base+'/members',null,{q:q.value,page:current.value,size:20})
  : api(base+'/ledger',null,{orderPage:orderPage.value,visitPage:visitPage.value,size:20}))
function search() {
  picked.value=null
  if(current.value!==1) current.value=1
  else reload()
}
const member=computed(()=>desk&&(data.value?.find(m=>m.id===picked.value)||data.value?.[0]))
const history=computed(()=>desk?member.value?.visits:data.value?.visits)
const visit=ref({}),reason=ref(''),card=ref({}),request=ref('')
const canUse=c=>['UNUSED','ACTIVE'].includes(c.status)&&c.shopIds.includes(props.shop.id)
function verify(c) {
  card.value=c
  request.value=crypto.randomUUID()
  show('verify')
}
function reverse(v) {
  visit.value=v
  reason.value=''
  show('reverse')
}
function confirm() {
  const checkIn=dialog.value==='verify'
  submit(async()=>{
    if(checkIn) await api(base+'/verify',{cardId:card.value.id,requestId:request.value})
    else await api(base+'/reverse',{visitId:visit.value.id,reason:reason.value})
    await reload()
  },checkIn?'核销成功，已记录到店':'已撤销，到店与权益状态已更新')
}
</script>

<template>
  <PageHeading :title="heading" :sub="desk?'查找本主体会员，按当前门店核验权益。':'订单归销售店，到店和撤销归实际核销店。'">
    <button class="outline" @click="reload"><RefreshCw/>刷新记录</button>
  </PageHeading>
  <form v-if="desk" class="finder row" @submit.prevent="search()">
    <label class="search"><Search/><input type="search" v-model.trim="q" placeholder="会员名、会员编号或卡号"></label>
    <button>查找会员</button>
  </form>
  <QueryState :loading="!data&&loading" :error="error" :empty="desk&&!data?.length?'暂无匹配会员，试试其他名称或编号':''" @retry="reload"/>
  <Pager v-if="desk" v-model:page="current" :size="20" :count="data?.length" :busy="loading"/>
  <template v-if="data">
    <template v-if="!desk">
      <Overview :items="[['模拟销售额','¥'+data.sales,Banknote],['销售订单',data.orderCount,Receipt],['有效到店',data.validCount,BadgeCheck],['已撤销',data.reversalCount,Undo2]]"/>
      <section v-if="data.visitCount" class="sheet flow">
        <div class="row spread">
          <h2><History/>到店构成</h2>
          <small>共 {{data.visitCount}} 笔核销流水</small>
        </div>
        <div class="flow-track" aria-hidden="true">
          <div :style="{width:100*data.validCount/data.visitCount+'%'}"></div>
        </div>
        <div class="row spread">
          <small>有效 {{data.validCount}} 笔 · {{Math.round(100*data.validCount/data.visitCount)}}%</small>
          <small>撤销 {{data.reversalCount}} 笔</small>
        </div>
      </section>
      <section class="sheet flush">
        <div class="toolbar row spread"><h2><Receipt/>销售订单</h2><small>全部时间 · {{data.orderCount}} 笔</small></div>
        <div class="scroll" v-if="data.orders.length">
          <table>
            <thead><tr><th>订单编号</th><th>购买时间</th><th>会员编号</th><th>票卡</th><th>卡号</th><th>模拟实付</th></tr></thead>
            <tbody><tr v-for="o in data.orders" :key="o.id">
              <td>#{{o.id}}</td><td>{{time(o.purchasedAt)}}</td><td>#{{o.memberId}}</td><td>{{o.name}}<small v-if="o.campaignTitle">{{o.campaignTitle}}</small></td><td>#{{o.cardId}}</td><td><b>¥{{o.price}}</b></td>
            </tr></tbody>
          </table>
        </div>
        <QueryState v-else empty="本店暂无销售订单"/>
        <Pager v-model:page="orderPage" :size="20" :total="data.orderCount" :busy="loading"/>
      </section>
    </template>
    <div v-else-if="member" class="desk">
      <div class="sheet flush">
        <div class="toolbar"><h2><Users/>会员 <small>· {{data.length}}</small></h2></div>
        <div class="people">
          <button v-for="m in data" :key="m.id" :class="{chosen:m.id===member.id}" @click="picked=m.id">
            <span class="avatar">{{m.name.slice(0,1)}}</span>
            <div>{{m.name}}<small>会员 #{{m.id}} · {{m.cards.length}} 张票卡</small></div>
          </button>
        </div>
      </div>
      <div class="sheet flush">
        <div class="toolbar row spread">
          <h2><CreditCard/>{{member.name}} 的票卡</h2>
          <span class="badge OPEN">本店可用 {{member.cards.filter(canUse).length}} 张</span>
        </div>
        <div class="scroll">
          <table>
            <thead><tr><th>名称 / 卡号</th><th>余额 / 状态</th><th>适用门店 / 截止</th><th>操作</th></tr></thead>
            <tbody><tr v-for="c in member.cards" :key="c.id">
              <td><b>{{c.name}}</b><small>卡号 #{{c.id}} · 订单 #{{c.orderId}}</small><small>售自 {{c.shopName}}</small></td>
              <td><b>{{c.remaining==null?'不限次':'余 '+c.remaining+' 次'}}</b><small>{{states[c.status]}}</small></td>
              <td class="multiline">{{c.shopNames.join('、')}}<small>{{c.activatedAt?'到期':'激活截止'}} {{time(c.expiresAt)}}</small></td>
              <td><button v-if="canUse(c)" class="small" @click="verify(c)"><BadgeCheck/>核销</button>
                <small v-else>{{c.shopIds.includes(shop.id)?states[c.status]:'仅可查看'}}</small>
              </td>
            </tr></tbody>
          </table>
        </div>
      </div>
    </div>
    <section v-if="history" class="sheet flush">
      <div class="toolbar row spread"><h2><History/>{{desk?'会员到店记录':'核销与撤销'}}</h2>
        <small>{{desk?'跨店记录':'本店流水'}} · 共 {{desk?history.length:data.visitCount}} 笔</small>
      </div>
      <div class="scroll" v-if="history.length">
        <table>
          <thead><tr><th>流水</th><th>核销时间</th><th>实际门店</th><th>会员 / 卡号</th><th>状态</th><th>操作与原因</th></tr></thead>
          <tbody><tr v-for="v in history" :key="v.id">
            <td>#{{v.id}}</td><td>{{time(v.usedAt)}}</td><td>{{v.shopName}}</td><td>#{{v.memberId}} / #{{v.cardId}}</td>
            <td><span class="badge" :class="{OPEN:!v.reversed}">{{v.reversed?'已撤销':'有效到店'}}</span></td>
            <td class="multiline">
              <template v-if="v.reversed">{{v.reason}}<small>{{time(v.reversedAt)}}</small></template>
              <button v-else-if="v.shopId===shop.id" class="outline small" @click="reverse(v)"><Undo2/>撤销</button>
              <small v-else>仅原店可撤销</small>
            </td>
          </tr></tbody>
        </table>
      </div>
      <QueryState v-else empty="暂无核销记录"/>
      <Pager v-if="!desk" v-model:page="visitPage" :size="20" :total="data.visitCount" :busy="loading"/>
    </section>
  </template>
  <Modal v-if="dialog==='verify'" heading="确认到店核销">
    <div class="stack">
      <h3>{{card.name}} · 卡号 #{{card.id}}</h3>
      <p>本次将在 {{shop.name}} 为 {{member.name}} 记录一次到店{{card.remaining!=null?'，扣除 1 次，预计剩余 '+(card.remaining-1)+' 次':''}}。</p>
      <button :disabled="busy" @click="confirm"><BadgeCheck/>确认核销</button>
    </div>
  </Modal>
  <Modal v-if="dialog==='reverse'" heading="撤销这笔到店">
    <form class="stack" @submit.prevent="confirm">
      <p class="notice">撤销 {{shop.name}} 的流水 #{{visit.id}} 后，将重算权益和评价资格，销售订单保留。</p>
      <label>撤销原因<textarea v-model.trim="reason" maxlength="200" required></textarea></label>
      <button :disabled="busy" class="danger">确认撤销</button>
    </form>
  </Modal>
</template>

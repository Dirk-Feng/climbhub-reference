<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {Activity,AlertTriangle,Bell,CheckCircle,Clock,Database,RefreshCw,RotateCcw,Search,Send} from '@lucide/vue'
import {api,busy,dialog,go,show,submit,time,useQuery} from '../hub'
import {priceText} from '../market/types'
import Modal from '../Modal.vue'
import ReportRepair from './ReportRepair.vue'
import PageHeading from '../PageHeading.vue'
import QueryState from '../QueryState.vue'

interface Event {
  id:number
  orderId:number
  traceId:string
  kind:'NOTICE'|'REPORT'
  status:'PENDING'|'SENT'|'DEAD'|'DONE'
  attempts:number
  error:string|null
  createdAt:string
  receiver:string|null
  lagMs:number|null
}
interface OrderImpact {
  orderId:number
  cardId:number
  shopId:number
  shopName:string
  name:string
  price:number
  day:string
  noticeId:number|null
  reportOrders:number
  reportAmount:number
}
interface Outbox {
  pending:number|null
  sent:number|null
  failed:number|null
  delivered:number|null
  events:Event[]
  order?:OrderImpact|null
  page:number
  size:number
  hasMore:boolean
  partial:boolean
}
interface Metrics {
  instance:string
  cacheHits:number
  cacheMisses:number
  cacheBypass:number
  venueQueries:number
  eventsSent:number
  eventsApplied:number
  eventsDuplicate:number
  eventsIgnored:number
  eventsErrors:number
  sqlWaiting:number
  sqlActive:number
  sqlIdle:number
  requests:number
  guideActive:number
  guideOutcomes:number
  guideDegraded:number
}
const states={PENDING:'待发送',SENT:'已发送',DEAD:'失败',DONE:'已消费'}
const {orderId}=defineProps<{orderId?:number}>()
const q=ref(''),status=ref(''),kind=ref(''),from=ref(''),to=ref(''),page=ref(1)
const query=ref('')
watch(q,(value,_,cleanup)=>{
  const timer=setTimeout(()=>query.value=value,200)
  cleanup(()=>clearTimeout(timer))
})
watch([query,status,kind,from,to],()=>page.value=1,{flush:'sync'})
const {data,loading,error,reload}=useQuery([()=>orderId,query,status,kind,from,to,page],
  ()=>api<Outbox>('/platform/events',null,{
    orderId,status:status.value,kind:kind.value,q:query.value,from:from.value,to:to.value,page:page.value,size:20
  }))
const impact=computed(()=>data.value?.order)
const node=useQuery(()=>orderId,()=>orderId?null:api<Metrics>('/platform/metrics'))
const exact=computed(()=>/^[1-9]\d*$/.test(q.value)&&Number.isSafeInteger(Number(q.value)))
const rows=computed(()=>data.value?.events)
const cards=[
  {code:'PENDING',total:'pending',icon:Clock},
  {code:'SENT',total:'sent',icon:Send},
  {code:'DEAD',total:'failed',icon:AlertTriangle},
  {code:'DONE',total:'delivered',icon:CheckCircle},
] as const
function clear(){
  query.value=q.value=kind.value=status.value=from.value=to.value=''
  page.value=1
}
const focus=ref<Event>()
function replay() {
  submit(async()=>{
    await api('/platform/events/'+focus.value!.id+'/replay',{})
    await reload()
  },'已请求重放，请刷新核对结果')
}
</script>

<template>
  <PageHeading :title="orderId?'订单 #'+orderId+' · 投递与日报':'消息与运行监控'"
    :sub="orderId?'仅统计本单事件。业务日期按北京时间，销售日报汇总该店当天已入账的订单。':'点选统计卡片查看对应状态的全部记录。默认失败优先，同组按事件号倒序排列。'">
    <a class="drill" v-if="orderId" href="#operations">返回全部事件</a>
    <button class="outline" @click="reload();node.reload()"><RefreshCw/>更新快照</button>
  </PageHeading>

  <section v-if="impact" class="sheet stack impact">
    <div class="row spread wrapline">
      <div>
        <small>销售店 · {{impact.shopName}}　/　卡号 #{{impact.cardId}}</small>
        <h2>{{impact.name}} · {{priceText(impact.price)}}</h2>
      </div>
      <a class="drill" :href="'#transactions/order/'+impact.orderId">查看原订单 →</a>
    </div>
    <div class="pair divided">
      <div>
        <small><Bell/>本单站内消息</small>
        <h3>{{impact.noticeId?'通知 #'+impact.noticeId+' 已生成':'未查到通知'}}</h3>
      </div>
      <div>
        <small><Activity/>{{impact.day}} · 销售店日报</small>
        <h3>{{impact.reportOrders}} 笔 · {{priceText(impact.reportAmount)}}</h3>
      </div>
    </div>
    <ReportRepair :key="impact.orderId" :day="impact.day" :shop-id="impact.shopId" :shop-name="impact.shopName" @rebuilt="reload"/>
    <a class="drill" :href="'#transactions/shop/'+impact.shopId">查询该店全部交易 →</a>
  </section>
  <QueryState v-else-if="data&&orderId" empty="未查到该订单，请核对编号"/>
  <section class="overview" aria-label="事件统计">
    <div v-for="card in cards" :key="card.code" :class="{selected:status===card.code}">
      <button class="plain" :aria-label="'查看'+states[card.code]+'事件'" :aria-pressed="status===card.code"
        @click="status=status===card.code?'':card.code">
        <span class="row spread">{{states[card.code]}}<component :is="card.icon"/></span>
        <strong>{{data?.[card.total]??'—'}}</strong>
      </button>
    </div>
  </section>
  <p v-if="data?.partial" role="status">统计暂不可用，已返回明细。请稍后更新快照。</p>
  <details class="sheet" v-if="!orderId" open>
    <summary><Activity/>本次采样实例 {{node.data.value?.instance}} · 本地计数随进程重启清零</summary>
    <QueryState :error="node.error.value" :loading="node.loading.value" @retry="node.reload"/>
    <div v-if="node.data.value" class="gauges">
      <div><Activity/>助手在途 / 累计结果 / 降级<b>{{node.data.value.guideActive}} / {{node.data.value.guideOutcomes}} / {{node.data.value.guideDegraded}}</b></div>
      <div><Database/>SQL 活跃 / 空闲 / 等待<b>{{node.data.value.sqlActive}} / {{node.data.value.sqlIdle}} / {{node.data.value.sqlWaiting}}</b></div>
      <div><Activity/>HTTP 请求 / 查馆查询<b>{{node.data.value.requests}} / {{node.data.value.venueQueries}}</b></div>
      <div><Activity/>缓存命中 / 未命中 / 降级<b>{{node.data.value.cacheHits}} / {{node.data.value.cacheMisses}} / {{node.data.value.cacheBypass}}</b></div>
      <div><Bell/>发送 / 应用 / 去重<b>{{node.data.value.eventsSent}} / {{node.data.value.eventsApplied}} / {{node.data.value.eventsDuplicate}}</b></div>
      <div><AlertTriangle/>发送失败 / 过期回写<b>{{node.data.value.eventsErrors}} / {{node.data.value.eventsIgnored}}</b></div>
    </div>
  </details>
  <section class="sheet flush">
    <div class="toolbar row spread wrapline">
      <form v-if="!orderId" class="row wrapline" @submit.prevent="exact&&go('operations/order/'+q)">
        <label class="search"><Search/><input type="search" v-model.trim="q" maxlength="36" aria-label="筛选本页事件及全部历史记录" placeholder="订单号、事件号或追踪编号"></label>
        <button class="small" :disabled="!exact">按订单精确查</button>
      </form>
      <b v-else>本单投递记录</b>
      <select v-model="kind" class="compact-query" aria-label="事件类型">
        <option value="">全部业务</option><option value="NOTICE">站内消息</option><option value="REPORT">经营统计</option>
      </select>
      <select v-model="status" class="compact-query" aria-label="投递状态">
        <option value="">全部状态</option><option v-for="(label,key) in states" :key="key" :value="key">{{label}}</option>
      </select>
      <div class="row wrapline" v-if="!orderId">
        <label class="row">业务日期<input type="date" v-model="from" aria-label="开始日期"></label>
        <label class="row">至<input type="date" v-model="to" aria-label="结束日期"></label>
      </div>
      <button class="plain small" @click="clear">清除筛选</button>
    </div>
    <QueryState v-if="error||loading&&!data" :loading="loading" :error="error" @retry="reload"/>
    <div v-else-if="rows?.length" class="scroll">
      <table><thead><tr><th>事件 / 订单</th><th>业务</th><th>创建时间</th><th>追踪编号</th><th>状态</th><th>尝试</th><th>处置</th></tr></thead>
        <tbody><tr v-for="r in rows" :key="r.id">
          <td><b>#{{r.id}}</b><small><a class="drill" :href="(orderId?'#transactions/order/':'#operations/order/')+r.orderId">订单 #{{r.orderId}}</a></small></td><td>{{r.kind==='NOTICE'?'站内消息':'经营统计'}}</td>
          <td>{{time(r.createdAt)}}</td><td class="multiline"><code>{{r.traceId}}</code></td>
          <td><span class="badge" :class="{OPEN:r.status==='DONE',CLOSED:r.status==='DEAD'}">{{states[r.status]}}</span></td>
          <td>{{r.attempts}}<small v-if="r.receiver">实例 {{r.receiver}}<br>{{r.lagMs==null?'历史回执':r.lagMs+' ms'}}</small></td><td class="multiline">
            <small v-if="r.error">{{r.error}}</small>
            <button class="outline small" v-if="r.status==='DEAD'" @click="focus=r;show('replay')"><RotateCcw/>重放</button>
            <small v-else-if="!r.error">—</small>
          </td>
        </tr></tbody>
      </table>
    </div>
    <QueryState v-else :empty="impact&&!status&&!kind&&!data?.events.length?'本单没有投递记录，历史导入订单可能早于消息机制。':'当前列表没有匹配事件'"/>
    <div class="toolbar row spread" v-if="!orderId">
      <small>第 {{page}} 页 · 每页 20 条 · 统计随业务、日期和关键词筛选更新</small>
      <div class="row">
        <button class="outline small" :disabled="page===1||loading" @click="page--">上一页</button>
        <button class="outline small" :disabled="!data?.hasMore||loading" @click="page++">下一页</button>
      </div>
    </div>
  </section>
  <Modal v-if="dialog==='replay'&&focus" heading="重放失败事件">
    <div class="stack"><p>将重新投递订单 #{{focus.orderId}} 的事件 #{{focus.id}}。该操作会写入审计日志。</p>
      <button :disabled="busy" @click="replay">确认重放</button>
    </div>
  </Modal>
</template>
<style scoped>
.overview>div.selected {box-shadow:0 0 0 2px var(--teal)}
.overview button {display:block;color:inherit;text-align:left;width:100%;padding:0}
.toolbar label.row {font-size:13px}
.toolbar input[type=date] {width:155px}
summary svg {margin-right:7px;color:var(--teal)}
.toolbar form {flex:1}
.toolbar .search {width:min(300px,100%)}
.impact h2,.impact h3 {margin-top:6px}
.impact h2 {font-size:21px}
.impact .pair {gap:20px}
.impact {background:linear-gradient(115deg,#fafff5,white);overflow-wrap:anywhere}
.gauges {display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:14px;margin-top:17px}
.gauges>div {font-size:13px;color:var(--muted)}
.gauges svg {margin-right:5px;width:15px;height:15px}
.gauges b {display:block;margin-top:6px;color:var(--ink);font-size:20px}
code {font-size:12px}
</style>

<script setup lang="ts">
import {computed,ref} from 'vue'
import {Activity,AlertTriangle,Bell,CheckCircle,Clock,Database,RefreshCw,RotateCcw,Search,Send} from '@lucide/vue'
import {api,busy,dialog,show,submit,time,useQuery} from '../hub'
import Overview from '../Overview.vue'
import Modal from '../Modal.vue'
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
}
interface Outbox {pending:number,sent:number,failed:number,delivered:number,events:Event[]}
interface Metrics {
  instance:string
  cacheHits:number
  cacheMisses:number
  cacheBypass:number
  venueQueries:number
  eventsSent:number
  eventsApplied:number
  eventsDuplicate:number
  sqlActive:number
  sqlIdle:number
  requests:number
}
const states={PENDING:'待发送',SENT:'已发送',DEAD:'失败',DONE:'已消费'}
const {data,loading,error,reload}=useQuery(()=>true,()=>api<Outbox>('/platform/events'))
const node=useQuery(()=>true,()=>api<Metrics>('/platform/metrics'))
const q=ref(''),status=ref('')
const rows=computed(()=>data.value?.events.filter(r=>
  (!status.value||status.value===r.status)&&(!q.value||r.traceId?.includes(q.value)||String(r.orderId)===q.value||String(r.id)===q.value)
))
const focus=ref<Event>()
function replay() {
  submit(async()=>{
    await api('/platform/events/'+focus.value!.id+'/replay',{})
    await reload()
  },'已请求重放，请刷新核对结果')
}
</script>

<template>
  <PageHeading title="消息与运行监控" sub="按订单、事件或追踪编号检查最近 100 条投递记录。仅允许重放失败事件。">
    <button class="outline" @click="reload();node.reload()"><RefreshCw/>更新快照</button>
  </PageHeading>
  <QueryState :loading="loading&&!data" :error="error" @retry="reload"/>
  <Overview v-if="data" :items="[['待发送',data.pending,Clock],['已发送',data.sent,Send],['失败',data.failed,AlertTriangle],['已消费',data.delivered,CheckCircle]]"/>
  <details class="sheet" open>
    <summary><Activity/>本次采样实例 {{node.data.value?.instance}} · 本地计数随进程重启清零</summary>
    <QueryState :error="node.error.value" :loading="node.loading.value" @retry="node.reload"/>
    <div v-if="node.data.value" class="gauges">
      <div><Database/>SQL 活跃 / 空闲连接<b>{{node.data.value.sqlActive}} / {{node.data.value.sqlIdle}}</b></div>
      <div><Activity/>HTTP 请求 / 查馆查询<b>{{node.data.value.requests}} / {{node.data.value.venueQueries}}</b></div>
      <div><Activity/>缓存命中 / 未命中 / 降级<b>{{node.data.value.cacheHits}} / {{node.data.value.cacheMisses}} / {{node.data.value.cacheBypass}}</b></div>
      <div><Bell/>发送 / 应用 / 去重<b>{{node.data.value.eventsSent}} / {{node.data.value.eventsApplied}} / {{node.data.value.eventsDuplicate}}</b></div>
    </div>
  </details>
  <section class="sheet flush" v-if="data">
    <div class="toolbar row spread wrapline">
      <label class="search"><Search/><input type="search" v-model.trim="q" placeholder="订单号、事件号或追踪编号"></label>
      <select v-model="status" class="compact-query" aria-label="投递状态">
        <option value="">全部状态</option><option v-for="(label,key) in states" :key="key" :value="key">{{label}}</option>
      </select>
    </div>
    <div v-if="rows?.length" class="scroll">
      <table><thead><tr><th>事件 / 订单</th><th>业务</th><th>创建时间</th><th>追踪编号</th><th>状态</th><th>尝试</th><th>处置</th></tr></thead>
        <tbody><tr v-for="r in rows" :key="r.id">
          <td><b>#{{r.id}}</b><small>订单 #{{r.orderId}}</small></td><td>{{r.kind==='NOTICE'?'站内消息':'经营统计'}}</td>
          <td>{{time(r.createdAt)}}</td><td class="multiline"><code>{{r.traceId}}</code></td>
          <td><span class="badge" :class="{OPEN:r.status==='DONE',CLOSED:r.status==='DEAD'}">{{states[r.status]}}</span></td>
          <td>{{r.attempts}}</td><td class="multiline">
            <small v-if="r.error">{{r.error}}</small>
            <button class="outline small" v-if="r.status==='DEAD'" @click="focus=r;show('replay')"><RotateCcw/>重放</button>
            <small v-else-if="!r.error">—</small>
          </td>
        </tr></tbody>
      </table>
    </div>
    <QueryState v-else empty="当前列表没有匹配事件"/>
  </section>
  <Modal v-if="dialog==='replay'&&focus" heading="重放失败事件">
    <div class="stack"><p>将重新投递订单 #{{focus.orderId}} 的事件 #{{focus.id}}。该操作会写入审计日志。</p>
      <button :disabled="busy" @click="replay">确认重放</button>
    </div>
  </Modal>
</template>
<style scoped>
summary svg {margin-right:7px;color:var(--teal)}
.gauges {display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:14px;margin-top:17px}
.gauges>div {font-size:13px;color:var(--muted)}
.gauges svg {margin-right:5px;width:15px;height:15px}
.gauges b {display:block;margin-top:6px;color:var(--ink);font-size:20px}
code {font-size:12px}
</style>

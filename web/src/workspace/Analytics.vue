<script setup lang="ts">
import {computed,ref} from 'vue'
import {Activity,AlertTriangle,ArrowUpRight,Banknote,BadgeCheck,ChartNoAxesCombined,Receipt,RefreshCw,Undo2} from '@lucide/vue'
import {api,time,today,useQuery} from '../hub'
import {priceText,type Report,type DayReport} from '../market/types'
import Overview from '../Overview.vue'
import PageHeading from '../PageHeading.vue'
import QueryState from '../QueryState.vue'

const {shopId,exceptionsOnly=false}=defineProps<{shopId?:number,exceptionsOnly?:boolean}>()
const base=shopId?'/merchant/'+shopId:'/platform'
const {data,loading,error,reload}=useQuery(()=>shopId,()=>api<Report>(base+'/analytics'))
const reports=useQuery(()=>shopId,()=>shopId&&!exceptionsOnly?api<DayReport[]>(base+'/reports'):null)
const heading=computed(()=>exceptionsOnly?'异常记录':shopId?'经营概览':'平台统计')
const subtitle=computed(()=>exceptionsOnly?'复核已撤销的流水及库存提醒。':shopId?'本店累计销售和到店趋势。跨店使用不重复计入销售。':'汇总各销售店的交易与各核销店的有效到店。')
const metrics={sales:'销售额',orders:'订单',visits:'到店'}
const metric=ref<keyof typeof metrics>('sales')
const values=computed(()=>data.value?.trend.map(r=>r[metric.value])||[])
const peak=computed(()=>Math.max(1,...values.value))
const amount=(n:number)=>metric.value==='sales'?priceText(n):String(n)
const total=computed(()=>amount(values.value.reduce((sum,v)=>sum+v,0)))
const incident:Record<string,string>={REVERSAL:'已撤销',LOW_STOCK:'低库存',SOLD_OUT:'售罄',REVERSE:'已撤销'}
</script>
<template>
  <PageHeading :title="heading" :sub="subtitle">
    <button class="outline" @click="reload();reports.reload()"><RefreshCw/>更新数据</button>
    <a :href="shopId?'#ledger':'#transactions'" class="button">查询交易<ArrowUpRight/></a>
  </PageHeading>
  <QueryState :loading="loading&&!data" :error="error" @retry="reload"/>
  <template v-if="data">
    <template v-if="!exceptionsOnly">
      <Overview :items="[['模拟销售额',priceText(data.sales),Banknote],['累计订单',data.orderCount,Receipt],['有效到店',data.validCount,BadgeCheck],['已撤销',data.reversalCount,Undo2]]"/>
      <div class="analysis" :class="{full:!shopId}">
        <section class="sheet stack chart">
          <div class="row spread wrapline">
            <h2><ChartNoAxesCombined/>近七日趋势</h2>
            <div class="segment">
              <button v-for="(label,key) in metrics" :key="key" :aria-pressed="metric===key" @click="metric=key">{{label}}</button>
            </div>
          </div>
          <div class="row spread">
            <span>合计 <b>{{total}}</b></span>
            <small>{{data.trend[0]?.date}} 至 {{today}}</small>
          </div>
          <div v-if="data.trend.length" class="plot" role="img" :aria-label="'七天'+metrics[metric]+'，合计'+total">
            <div v-for="(d,i) in data.trend" :key="d.date" class="tick" :class="{today:d.date===today}">
              <div class="bar" :style="{height:values[i]/peak*100+'%'}"><b>{{amount(values[i])}}</b></div>
              <small>{{d.date.slice(5).replace('-','/')}}</small>
            </div>
          </div>
          <QueryState v-else empty="尚无七日趋势"/>
        </section>
        <section v-if="shopId" class="sheet stack">
          <h2><Activity/>异步销售日报</h2>
          <p class="small muted">按订单事件汇总，消息积压时可能滞后。可与上方实时数据对照。</p>
          <QueryState :loading="reports.loading.value&&!reports.data.value" :error="reports.error.value" :empty="!reports.data.value?.length?'暂无已送达的销售事件':''" @retry="reports.reload"/>
          <div class="daily">
            <div v-for="r in reports.data.value" :key="r.day" class="row spread divided">
              <span>{{r.day}}</span><small>{{r.orders}} 笔</small><b>{{priceText(r.amount)}}</b>
            </div>
          </div>
        </section>
      </div>
    </template>
    <section class="sheet flush">
      <div class="toolbar row spread">
        <h2><AlertTriangle/>{{exceptionsOnly?'近期记录':'近期异常与提醒'}}</h2>
        <a v-if="!exceptionsOnly" class="row small" href="#exceptions">查看记录<ArrowUpRight/></a>
      </div>
      <div v-if="data.exceptions.length" class="scroll">
        <table>
          <thead><tr><th>类型</th><th>门店</th><th>编号</th><th>详情</th><th>时间</th></tr></thead>
          <tbody><tr v-for="r in data.exceptions.slice(0,exceptionsOnly?undefined:4)" :key="r.kind+'-'+r.id">
            <td><span class="badge RESET">{{incident[r.kind]||r.kind}}</span></td>
            <td>{{r.shopName}}</td><td>#{{r.id}}</td><td class="multiline">{{r.detail}}</td><td>{{time(r.at)||'—'}}</td>
          </tr></tbody>
        </table>
      </div>
      <QueryState v-else empty="当前没有异常记录"/>
    </section>
  </template>
</template>
<style scoped>
.analysis {display:grid;grid-template-columns:minmax(0,1.65fr) minmax(260px,1fr);gap:20px}
.analysis.full {grid-template-columns:1fr}
.chart {overflow:hidden}
.chart span b {font-size:24px;letter-spacing:-1px}
.daily {max-height:230px;overflow:auto}
.daily .row {padding:12px 0;font-size:14px}
.plot {
  height:157px; display:flex;justify-content:space-around;align-items:stretch;gap:5px;
  margin:14px 0 30px; background:repeating-linear-gradient(#edf1ed 0 1px,transparent 1px 25%);
  border-bottom:1px solid var(--line);
}
.tick {position:relative;flex:1;display:flex;align-items:flex-end;justify-content:center}
.plot .bar {min-height:2px;position:relative;padding:0;background:#85c6a3;width:min(36px,65%);border-radius:6px 6px 0 0;border:0}
.tick.today .bar {background:#12634e}
.tick b {position:absolute;bottom:calc(100% + 6px);left:50%;transform:translateX(-50%);font-size:12px;font-variant-numeric:tabular-nums;white-space:nowrap}
.tick small {position:absolute;top:calc(100% + 8px);font-size:12px}
.tick.today small {color:var(--teal);font-weight:600}
@media(max-width:1190px){.analysis{grid-template-columns:1fr}}
@media(max-width:560px){.tick small,.tick b{font-size:10px}}
</style>

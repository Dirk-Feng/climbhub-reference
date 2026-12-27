<script setup lang="ts">
import {computed,ref} from 'vue'
import {Activity,Clock3,MessagesSquare} from '@lucide/vue'
import {format,percent,type ReviewRun} from './review'

const props=defineProps<{reports:ReviewRun[],local:boolean}>()
const options=computed(()=>props.reports.filter(r=>r.kind===(props.local?'local':'independent')))
const index=ref(0)
const run=computed(()=>options.value[index.value])
const control=computed(()=>props.local?props.reports.find(
  r=>r.kind==='independent'&&r.split==='paired'&&r.stage===run.value?.stage&&r.n===run.value?.n
):null)
const labels={first:'首次',regression:'同题回归',acceptance:'最终验收 · 同题'} as const
const categories:Record<string,string>={
  support:'依据不足',abstention:'证据不足时的处理',refusal:'拒绝处理',fees:'费用',payment:'支付方式',
  clarification:'追问',consent:'授权','not-complete':'未完成',slots:'时段','missing-venue':'缺少候选',selection:'场馆选择'
}
const models={
  decisionOnly:'决策全对且未回退',
  providerOnly:'决策全对且任务通过',
  noFallbackTask:'未回退且任务通过',
  afterFallback:'发生回退后通过'
} as const
const choices={
  selectedWhenSingle:'仅一个可选动作 · 选对工具',
  selectedWhenMultiple:'有多个可选动作 · 选对工具',
  parametersWhenMultiple:'有多个可选动作 · 参数正确',
  strictCompletionWithChoice:'有选择空间的场景 · 严格完成'
}
const quality={hard:'硬条件满足',support:'依据充分',toolAccuracy:'工具选择正确',parameterAccuracy:'调用参数正确'} as const
</script>
<template>
  <div v-if="run" class="measures stack">
    <div class="row spread wrapline">
      <h3>{{local?run.model:'离线规则'}} · {{run.split==='paired'?'配对样本':'全部场景'}}</h3>
      <select v-if="options.length>1" aria-label="复核记录" v-model="index">
        <option v-for="(r,i) in options" :value="i" :key="r.path+r.split">
          {{labels[r.stage]}} · {{r.split==='paired'?'配对样本':'全部场景'}} · {{r.n}} 例
        </option>
      </select>
    </div>
    <div class="kpis">
      <div class="headline">
        <span class="caption">应用任务成功率{{local?'（含回退）':''}}</span>
        <strong>{{percent(run.passed,run.n)}}</strong>
        <small>{{run.passed}} / {{run.n}} 例</small>
      </div>
      <div>
        <span class="caption"><MessagesSquare/>用户消息</span>
        <strong>{{run.turns}}</strong>
        <small>工具调用 {{run.calls}} 次</small>
      </div>
      <div>
        <span class="caption"><Clock3/>每轮 P95</span>
        <strong>{{format(run.p95Ms)}}<em> ms</em></strong>
        <small>平均 {{format(run.meanMs)}} ms</small>
      </div>
      <div>
        <span class="caption"><Activity/>{{local?'模型请求':'未通过场景'}}</span>
        <strong>{{local?run.providerCalls:run.n-run.passed}}</strong>
        <small>{{local?'回退 '+run.fallbackTurns+' 轮':'按完整对话计分'}}</small>
      </div>
    </div>
    <p v-if="run.stage!=='first'" class="notice">
      <template v-if="run.stage==='acceptance'">干净副本 · 91cf78b。</template>
      同题复测用于确认修改效果，不能作为新的独立成绩。
    </p>
    <p v-if="local">
      模型参与了 {{run.providerCases}} 个场景、{{run.providerTurns}} 轮。
      <template v-if="control">同批样本的离线应用通过 {{control.passed}} / {{control.n}} 例。</template>
      有模型参与的场景可能由规则接管，应用成功率包含这部分。
    </p>
    <p v-else-if="run.stage==='first'">首次独立评测，只有整段任务通过才计为成功。{{run.split==='paired'?'配对样本是全部场景的子集，不重复计数。':''}}离线策略无法衡量真实模型能力。</p>
    <section class="breakdown">
      <div v-if="local" class="model">
        <h3>模型独立决策与规则回退</h3>
        <div v-for="(label,key) in models" :key="key" class="metric" :data-key="key">
          <div class="row spread">
            <span>{{label}}</span>
            <b>{{run[key]?.[1]?run[key][0]+' / '+run[key][1]:'无样本'}}</b>
          </div>
          <progress v-if="run[key]?.[1]" :aria-label="label" :value="run[key][0]" :max="run[key][1]"/>
        </div>
        <small>前三项以实际请求模型的场景为分母。最后一项仅统计发生回退的场景。</small>
      </div>
      <div>
        <h3>分项核对</h3>
        <div v-for="(label,key) in quality" :key="key" class="metric" :data-key="key">
          <div class="row spread">
            <span>{{label}}</span>
            <b>{{run[key]?.[1]?run[key][0]+' / '+run[key][1]:'无样本'}}</b>
          </div>
          <progress v-if="run[key]?.[1]" :aria-label="label" :value="run[key][0]" :max="run[key][1]"/>
        </div>
        <small>各项仅核对适用记录，分母可能不同。</small>
      </div>
      <div v-if="!local" class="issues">
        <h3>未通过的原因</h3>
        <p v-if="!Object.keys(run.issues).length">未记录问题。</p>
        <div class="issue-grid">
          <p v-for="(n,k) in run.issues" :key="k" class="row spread"><span :title="k">{{categories[k]||k}}</span><b>{{n}} 次</b></p>
        </div>
        <small>一个场景可以出现多类问题。</small>
      </div>
    </section>
    <div v-if="run.choices" class="choices">
      <b>模型有多少次真正的选择？</b>
      <div class="pair">
        <div class="row spread" v-for="(label,k) in choices" :key="k" :data-choice="k">
          <span>{{label}}</span>
          <b>{{run.choices![k][1]?run.choices![k].join(' / '):'无样本'}}</b>
        </div>
      </div>
      <small>前三项按模型请求数统计，包含发起后取消的请求。严格完成要求至少有一次多选、全程决策正确、未回退且最终通过。</small>
    </div>
    <div v-if="local" class="tokens">
      <b>实际用量</b>
      <span>收到用量报告 {{run.reportedRequests}} / {{run.providerCalls}} 次请求，覆盖 {{run.reportedUsageTurns}} / {{run.providerTurns}} 个模型轮次</span>
      <span v-for="(n,k) in run.usage" :key="k">{{k}} {{format(n)}}</span>
      <span v-if="run.firstResponse?.meanMs!=null">首次响应均值 {{format(run.firstResponse.meanMs)}} ms</span>
      <span>多余调用 {{run.unnecessary}} 次</span>
      <span>重复调用 {{run.duplicates}} 次</span>
    </div>
    <details v-if="run.failed?.length" class="failed">
      <summary>查看未通过的场景编号（{{run.failed.length}}）</summary>
      <p>{{run.failed.join(' · ')}}</p>
      <p v-if="local">记录的问题按类别统计，同题可有多项。{{Object.entries(run.issues).map(([k,n])=>(categories[k]||k)+' × '+n).join(' · ')}}</p>
    </details>
    <small>evidence/v21/{{run.path}}{{run.choices?' · 同目录 decisions.json':''}}</small>
  </div>
  <p v-else class="notice">本批次尚未归档，暂无可展示的测量结果。</p>
</template>
<style scoped>
.measures {gap:14px}
select {max-width:100%;width:auto;min-height:36px;font-size:14px;padding:6px}
.kpis {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.kpis>div {padding:17px 18px;border-radius:14px;background:#f2f6f2}
.kpis .caption {display:flex;align-items:center;font-weight:500;color:#47594d;font-size:13px}
.kpis .caption svg {width:16px;height:16px;color:var(--teal)}
.kpis strong {display:block;font-size:clamp(23px,2.2vw,29px);line-height:1.6;letter-spacing:-.6px;margin:4px 0;font-variant-numeric:tabular-nums}
.kpis em {font-style:normal;font-size:14px;letter-spacing:0}
.kpis .headline {background:#124536;color:var(--bright)}
.headline .caption,.headline small {color:#e1f1e7}
.breakdown {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:15px}
.breakdown>div {padding:16px 18px;border:1px solid var(--line);border-radius:14px;line-height:1.5;font-size:14px}
.breakdown h3 {font-size:15px;margin-bottom:14px}
.breakdown small {display:block;font-size:12px;margin-top:13px}
.metric {margin-top:10px}
.metric b {font-size:13px;font-variant-numeric:tabular-nums;flex-shrink:0}
progress {border:0;width:100%;display:block;border-radius:6px;height:6px;margin-top:6px;overflow:hidden;accent-color:#18745c}
progress::-webkit-progress-bar {background:#e9eeeb}
progress::-webkit-progress-value {background:#16735d}
.model progress::-webkit-progress-value {background:#35658e}
.issues p {font-size:13px;padding:5px 0;border-bottom:1px solid #edf0ed}
.issues b {color:#99532a}
.issue-grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,170px),1fr));gap:0 25px}
.choices {display:grid;gap:9px;font-size:13px}
.choices .pair {gap:6px 32px}
.choices .row {border-bottom:1px solid var(--line);padding-bottom:5px}
.choices b {flex-shrink:0}
.choices small {font-size:12px}
.tokens {display:flex;flex-wrap:wrap;gap:6px 14px;font-size:13px;background:#f2f7f8;border-radius:10px;padding:10px 14px}
.failed summary {color:var(--teal);font-weight:600}
.failed p {font-size:13px;margin-top:8px}
@media(max-width:850px){
  .kpis {grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
}
@media(max-width:650px){
  .kpis>div {padding:12px 11px}
  .kpis .caption,.kpis small,.kpis em {font-size:12px}
  .kpis strong {font-size:20px}
  .breakdown,.choices .pair {grid-template-columns:minmax(0,1fr)}
}
</style>

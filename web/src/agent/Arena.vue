<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {ChevronLeft,ChartColumn,RefreshCw} from '@lucide/vue'
import {modes,strategies} from './labels'
import Review from './Review.vue'
import type {ReviewData} from './review'

defineProps<{standalone?:boolean}>()

type Split='dev'|'holdout'
type Pair=[number,number]
type Experiment='A'|'B'|'C'|'D'|'E'
type Metric='hard'|'clarification'|'benefits'|'fees'|'followup'|'schedule'|'topic'|'sourceChecks'|'publicChecks'|'businessOutcome'
interface AgentRun extends Partial<Record<Metric,Pair>> {
  split:Split
  experiment:Experiment
  variant:string
  n:number
  passed:number
  turns:number
  model?:string
  fallbackTurns?:number
  providerOnly?:Pair
  providerCalls?:number
  usage?:Record<string,number>
  meanMs:number
  p95Ms:number
  calls:number
  schemaBytes:number
  messageBytes:number
  knowledgeBytes:number
  issues?:Record<string,number>
}
interface RagRun {
  split:Split
  method:string
  n:number
  chunking:'heading'|'fixed'
  recall5:number
  recall10:number
  mrr10:number
  ndcg10:number
  mean_ms:number
  p50_ms:number
  p95_ms:number
}
interface Reports {
  agent:{path:string,clock:string,model:keyof typeof modes,runs:AgentRun[]}[]
  rag:RagRun[]
  review?:ReviewData
}

const experiments={A:'知识检索',B:'工具发现',C:'长期对话',D:'联合任务',E:'费用与排期'}
const labels:Record<string,string>={
  arena:'首次评测','arena/dev-hybrid':'混合检索开发试跑','arena/pilot':'开发试跑','arena/regression':'回归评测','arena/local':'联合推荐首测',
  'checks/local-retest':'联合推荐复测','checks/local-k01':'脚法咨询','checks/local-range':'共享次卡排程',
  'checks/local-all-tools':'评价与营业活动','checks/local-j-pass':'用卡找馆','arena/remote':'工具决策实测',
  'checks/final-arena':'交付前完整复跑','checks/review-arena':'交付前最终复跑','checks/depleted-retry':'超时单题重试'
}
const names:Record<string,string>={
  ...strategies,recent:'近期原话',summary:'结构化摘要',mixed:'摘要与原话',selective:'按任务选择',
  java:'仅业务查询',joint:'业务与知识',single:'单次推荐',multi:'多日规划',changed:'变更重排',
  bm25:'BM25',lexical:'BM25 + 同义词',dense:'Dense',hybrid:'Hybrid',rerank:'Hybrid + Rerank',rewrite:'Hybrid + 同义词'
}
const metrics:Record<Metric,string>={
  hard:'硬条件',clarification:'追问',followup:'多轮修改',fees:'费用',
  benefits:'权益',schedule:'排期',topic:'引用主题',sourceChecks:'引用定位',publicChecks:'公开事实',businessOutcome:'业务结果'
}
const baseline=ref<HTMLElement>()
const data=ref<Reports>()
const failed=ref(false)
const selected=ref<Experiment>('A')
const split=ref<Split>('holdout')
const chunking=ref<RagRun['chunking']>('heading')
const group=ref(0)
const report=computed(()=>data.value?.agent[group.value])
const rag=computed(()=>data.value?.rag.filter(r=>r.split===split.value&&r.chunking===chunking.value))
const runs=computed(()=>report.value?.runs.filter(r=>r.split===split.value&&r.experiment===selected.value))
const percent=(n:number)=>(100*n).toFixed(1)+'%'
const format=(value:number)=>value?.toLocaleString('zh-CN',{maximumFractionDigits:2})??'—'
const loading=ref(false)
async function load(){
  loading.value=true
  failed.value=false
  try{
    const res=await fetch('/arena-summary.json',{cache:'no-store'})
    if(!res.ok)throw new Error()
    const result=await res.json() as Reports
    if(!Array.isArray(result.agent)||!Array.isArray(result.rag))throw new Error()
    data.value=result
    group.value=Math.max(0,result.agent.findIndex(g=>g.runs.some(r=>r.split===split.value)))
    if(!result.rag.length&&result.agent.length)selected.value='B'
  }catch{failed.value=true}
  finally{loading.value=false}
}
function chooseGroup(){
  const list=report.value?.runs
  if(list?.length&&!list.some(r=>r.split===split.value))split.value=list[0].split
}
onMounted(load)
</script>
<template>
  <section class="arena stack">
    <div class="row spread">
      <a v-if="standalone" href="/#chat" class="logo"><img src="/mark.svg" alt="">ClimbHub</a>
      <a v-else href="#chat" class="row"><ChevronLeft/>返回助手</a>
      <button class="outline small" :disabled="loading" @click="load"><RefreshCw/>重新读取</button>
    </div>
    <header>
      <div class="eyebrow"><span class="beam"></span>CLIMBHUB ARENA</div>
      <h1>评测看板</h1>
      <p>比较本地实验的任务质量、耗时和上下文开销。</p>
    </header>
    <Review v-if="data?.review&&!failed&&!loading" :review="data.review" @history="baseline?.scrollIntoView({block:'start'})"/>
    <h2 ref="baseline" class="baseline">V2 历史基线</h2>
    <div class="tabs">
      <button v-for="(name,key) in experiments" :key="key" :aria-pressed="selected===key" @click="selected=key">
        <span>{{key}}</span>{{name}}
      </button>
    </div>
    <p v-if="loading" role="status">读取已保存的汇总…</p>
    <p v-else-if="failed" class="error">无法读取汇总文件，请检查前端构建与实验输出。</p>
    <section v-else class="sheet stack">
      <div class="row spread wrapline">
        <h2><ChartColumn/>{{experiments[selected]}}</h2>
        <div class="controls row wrapline">
          <select v-if="selected==='A'" aria-label="切分策略" v-model="chunking">
            <option value="heading">结构切分</option><option value="fixed">定长切分</option>
          </select>
          <select v-else-if="data?.agent.length" aria-label="实验记录" v-model="group" @change="chooseGroup">
            <option v-for="(g,i) in data.agent" :key="g.path" :value="i">{{labels[g.path]||g.path}} · {{modes[g.model]||g.model}}</option>
          </select>
          <select aria-label="数据集" v-model="split">
            <option value="holdout">留出集</option><option value="dev">开发集</option>
          </select>
        </div>
      </div>
      <template v-if="selected==='A'">
        <p>按标注问题比较前五条的召回率。排名质量和查询耗时分开记录，召回率不代表回答正确率。</p>
        <div v-if="rag?.length" class="records methods">
          <article v-for="r in rag" :key="r.method">
            <div class="row spread">
              <h3>{{names[r.method]||r.method}}</h3>
              <small>{{r.n}} 题</small>
            </div>
            <div class="row spread primary">Recall@5 <strong>{{percent(r.recall5)}}</strong></div>
            <progress :value="r.recall5" max="1" aria-label="Recall@5"/>
            <dl>
              <dt>Recall@10</dt><dd>{{percent(r.recall10)}}</dd>
              <dt>MRR@10</dt><dd>{{r.mrr10?.toFixed(3)??'—'}}</dd>
              <dt>NDCG@10</dt><dd>{{r.ndcg10?.toFixed(3)??'—'}}</dd>
              <dt>平均耗时</dt><dd>{{format(r.mean_ms)}} ms</dd>
              <dt>P50</dt><dd>{{format(r.p50_ms)}} ms</dd>
              <dt>P95</dt><dd>{{format(r.p95_ms)}} ms</dd>
            </dl>
          </article>
        </div>
        <p v-else class="notice">当前组合尚无检索记录。可调整切分方式或数据集。</p>
        <small>数据文件　evidence/v2/rag/summary.json</small>
      </template>
      <template v-else>
        <p v-if="report">
          {{modes[report.model]||report.model}} · 演示时间 {{report.clock.replace('T',' ').slice(0,16)}}<br>
          每个任务全部轮次通过才计为成功。耗时按每轮统计，工具调用和字节数为全程累计。
          <template v-if="report.model==='offline'">离线决策器反映程序行为，无法据此推断真实模型的能力。</template>
          <template v-else>应用任务成功率包括降级后的结果。只有每轮均实际调用模型且无降级的任务才计入全程模型样本。</template>
          <template v-if="selected==='D'">联合任务要求知识引用，可展开分项核对业务表现。</template>
          <template v-if="selected==='E'">各组是不同类型的任务，难度和样本量会影响结果。</template>
        </p>
        <div v-if="runs?.length" class="records">
          <article v-for="r in runs" :key="r.variant+'-'+r.model">
            <div class="row spread">
              <h3>{{names[r.variant]||r.variant}}</h3>
              <small>{{r.passed}} / {{r.n}} 例</small>
            </div>
            <small v-if="r.model&&r.model!==report?.model">{{r.model}}</small>
            <div class="row spread primary">应用任务成功率 <strong>{{r.n?percent(r.passed/r.n):'—'}}</strong></div>
            <progress :value="r.passed" :max="r.n||1" aria-label="任务成功率"/>
            <p v-if="report?.model!=='offline'" class="notice">
              {{r.fallbackTurns??'未知'}} 轮降级。
              <template v-if="r.providerOnly?.[1]">全程模型样本通过 {{r.providerOnly[0]}} / {{r.providerOnly[1]}} 例。</template>
              <template v-else>缺少全程模型样本，无法判断模型表现。</template>
            </p>
            <dl>
              <dt>对话轮次</dt><dd>{{r.turns}}</dd>
              <dt>平均耗时</dt><dd>{{format(r.meanMs)}} ms</dd>
              <dt>P95</dt><dd>{{format(r.p95Ms)}} ms</dd>
              <dt>工具调用</dt><dd>{{r.calls}}</dd>
              <dt>工具定义</dt><dd>{{format(r.schemaBytes)}} B</dd>
              <template v-if="r.providerCalls">
                <dt>模型调用</dt><dd>{{r.providerCalls}}</dd>
              </template>
              <template v-for="(v,k) in r.usage" :key="k"><dt>{{k}}</dt><dd>{{format(v)}}</dd></template>
              <dt>模型消息</dt><dd>{{format(r.messageBytes)}} B</dd>
              <dt>知识上下文</dt><dd>{{format(r.knowledgeBytes)}} B</dd>
            </dl>
            <details>
              <summary>分项通过数与问题</summary>
              <dl>
                <template v-for="(label,m) in metrics" :key="m">
                  <template v-if="r[m]?.[1]"><dt>{{label}}</dt><dd>{{r[m]![0]}} / {{r[m]![1]}}</dd></template>
                </template>
                <template v-for="(n,error) in r.issues" :key="error"><dt>{{error}}</dt><dd>{{n}} 次</dd></template>
              </dl>
            </details>
          </article>
        </div>
        <p v-else class="notice">当前组合尚无 Agent 记录。可调整实验记录或数据集。</p>
        <small v-if="report">数据文件　evidence/v2/{{report.path}}/summary.json</small>
      </template>
    </section>
  </section>
</template>
<style scoped>
.arena {max-width:1040px;margin:auto}
.baseline {margin-top:12px;scroll-margin-top:16px}
.arena a.row {font-weight:600;font-size:14px}
.arena header {border-radius:20px;color:white;padding:26px 30px;background:repeating-radial-gradient(ellipse at 95% -60%,transparent 0 28px,#ffffff14 29px 30px),#123e33}
.arena h1 {margin:10px 0 6px}
.arena header p {color:#dbece5}
.arena p {font-size:14px}
.tabs {display:flex;gap:10px;overflow:auto;scrollbar-width:thin;padding:3px}
.tabs button {font-size:14px;flex:1;background:white;color:var(--ink);border:1px solid var(--line)}
.tabs button:hover {border-color:var(--teal)}
.tabs button[aria-pressed=true] {background:var(--bright);border-color:transparent}
.tabs button span {font-size:12px;color:var(--teal)}
.controls {min-width:0}
.controls select {width:auto;max-width:100%;font-size:14px;min-height:36px;padding:6px}
.records {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,218px),1fr));gap:14px}
article {border-radius:14px;background:#f4f7f3;padding:17px;min-width:0}
article h3 {font-size:16px}
.primary {font-size:14px;margin:14px 0 5px;color:var(--teal)}
strong {font-size:24px}
progress {width:100%;height:7px;border:none;border-radius:6px;overflow:hidden;display:block;margin-bottom:18px}
progress::-webkit-progress-bar {background:#dce6db}
progress::-webkit-progress-value {background:#168065}
dl {display:grid;grid-template-columns:1fr auto;gap:7px;font-size:13px;margin:10px 0 0}
dt {color:var(--muted)}
dd {margin:0;text-align:right;font-variant-numeric:tabular-nums}
details {margin-top:14px}
@media(min-width:860px){.methods {grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:680px) {
  .arena header {padding:21px 18px}
  .tabs {gap:4px}
  .tabs button {flex-direction:column;gap:2px;padding:6px 4px;font-size:12px}
  .tabs button span {font-size:10px}
}
</style>

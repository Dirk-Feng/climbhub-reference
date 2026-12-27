<script setup lang="ts">
import {computed, ref} from 'vue'
import {Activity,CheckCircle2,Workflow} from '@lucide/vue'
import {modes,strategies,tasks,type Reply} from './stream'

const {reply,stages}=defineProps<{reply:Reply, stages:string[]}>()
const expanded=ref(false)
const trace=computed(()=>reply.trace)
const statuses:Record<string,string>={
  ok:'已完成',denied:'权限不足',clarify:'需要补充条件',timeout:'查询超时',conflict:'结果冲突',
  bad_output:'输出格式异常',duplicate:'重复调用',bad_arguments:'参数无效',limit:'已达预算上限',
  error:'执行异常',none:'无匹配'
}
</script>

<template>
  <details class="proof">
    <summary><Workflow/>执行轨迹 · {{trace.calls.length}} 次调用 · {{trace.ms}} ms</summary>
    <div class="stack">
      <div class="row wrapline">
        <span class="tag">{{modes[reply.mode]||reply.mode}} · {{trace.modelName||'默认'}}</span>
        <span v-if="trace.task" class="tag">{{tasks[trace.task]||trace.task}}</span>
        <span class="tag">{{strategies[trace.strategy]||trace.strategy}}</span>
        <span class="tag">{{statuses[trace.status]||trace.status}}</span>
        <span v-if="trace.fallback" class="badge RESET">降级 · {{trace.fallback}}</span>
      </div>
      <p v-if="trace.failure" class="error">失败原因 · {{trace.failure}}</p>
      <div class="facts">
        <span>最多可选工具 <b>{{trace.toolCount}}</b></span>
        <span>定义累计 <b>{{trace.schemaBytes}} B</b></span>
        <span>模型决策 <b>{{trace.rounds}} 轮</b></span>
        <span>会话摘要 <b>{{trace.summaryBytes}} B</b></span>
        <span v-if="trace.contextBytes!=null">上下文 <b>{{trace.contextBytes}} B</b></span>
        <span v-if="trace.knowledgeBytes!=null">知识片段 <b>{{trace.knowledgeBytes}} B</b></span>
        <span>HTTP 查询 <b>{{trace.httpCalls}} 次</b></span>
        <span>重试 <b>{{trace.retries}} 次</b></span>
        <span v-if="trace.firstResponseMs!=null">首次响应 <b>{{trace.firstResponseMs}} ms</b></span>
        <span v-if="trace.allocations!=null">尝试分配 <b>{{trace.allocations}} 次</b></span>
      </div>
      <div v-if="trace.usage"><b>模型报告用量</b>
        <p>{{Object.entries(trace.usage).map(([k,v])=>k+' '+v).join(' · ')}}</p>
      </div>
      <div v-if="reply.conditions.length"><b>识别的需求</b><p>{{reply.conditions.join('、')}}</p></div>
      <div v-if="trace.constraints&&Object.keys(trace.constraints).length">
        <button class="plain small" :aria-expanded="expanded" @click="expanded=!expanded">{{expanded?'收起':'查看'}}结构化条件</button>
        <pre v-if="expanded">{{JSON.stringify(trace.constraints,null,2)}}</pre>
      </div>
      <div v-if="trace.required?.length"><b>所需证据</b><p>{{trace.required.join(' · ')}}</p></div>
      <div v-if="trace.skills?.length"><b>加载的 Skills</b><p>{{trace.skills.join(' · ')}}</p></div>
      <div v-if="stages.length"><b>执行阶段</b><p>{{stages.join(' → ')}}</p></div>
      <div v-if="trace.calls.length">
        <b>实际调用</b>
        <div v-for="(call,i) in trace.calls" :key="i" class="tool">
          <div class="row spread">
            <code>{{i+1}}. {{call.name}}</code>
            <span>{{call.ms}} ms</span>
          </div>
          <p>第 {{call.batch}} 轮{{call.shopId?' · 岩馆 #'+call.shopId:''}} · {{statuses[call.status]||call.status}}{{call.bytes!=null?' · '+call.bytes+' B':''}}</p>
          <span>{{call.summary}}</span>
        </div>
      </div>
      <div v-if="trace.retrieval?.length">
        <b>知识检索 · 本轮引用顺序</b>
        <div v-for="(hit,i) in trace.retrieval" :key="hit.id" class="tool">
          <div class="row spread">
            <b>{{i+1}}. {{hit.title}} · {{hit.section}}</b>
            <code>{{hit.score?.toFixed(4)}}</code>
          </div>
          <p>{{hit.method}} · {{hit.id}}</p>
          <span v-for="(rank,key) in hit.ranks" :key="key">{{key}} #{{rank}}　</span>
        </div>
      </div>
      <div v-if="trace.model.length">
        <b>候选工具与模型请求</b>
        <div v-for="(step,i) in trace.model" :key="i" class="tool">
          第 {{i+1}} 轮 · {{step.mode?modes[step.mode]:step.phase}} · 输入 {{step.inputBytes}} B · 定义 {{step.schemaBytes}} B · {{step.ms}} ms
          <p>{{step.tools.join('、')}}</p>
          <p v-if="step.tokens">模型报告用量 · {{Object.entries(step.tokens).map(([k,v])=>k+' '+v).join(' · ')}}</p>
        </div>
      </div>
      <div v-if="Object.keys(trace.excluded).length">
        <b>排除原因</b>
        <p v-for="(n,reason) in trace.excluded" :key="reason">{{reason}} · {{n}} 家</p>
      </div>
      <div v-if="trace.evidence.length"><b>业务依据</b>
        <p v-for="reason in trace.evidence" :key="reason"><CheckCircle2/>{{reason}}</p>
      </div>
      <small><Activity/>实例 {{trace.instance}}{{trace.passInstance?' · 权益查询实例 '+trace.passInstance:''}}<br>请求 {{trace.id}}</small>
    </div>
  </details>
</template>
<style scoped>
.proof {font-size:13px;color:var(--muted);scroll-margin:12px}
.proof summary {font-weight:600;color:var(--teal)}
.proof summary svg {margin:0 4px;width:15px;height:15px}
.proof .stack {border-top:1px solid var(--line);margin-top:12px;padding-top:15px;gap:14px}
.proof b {color:var(--ink)}
.proof .badge {white-space:normal}
.facts {display:grid;grid-template-columns:1fr 1fr;gap:8px}
.tool,pre {margin-top:8px;border-radius:9px;padding:9px 12px;background:var(--paper);font-size:12px}
.tool code {font-size:13px;font-weight:700;color:var(--teal)}
.tool .spread>*:last-child {flex-shrink:0}
pre {white-space:pre-wrap}
</style>

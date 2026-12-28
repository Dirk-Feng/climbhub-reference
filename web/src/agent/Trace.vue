<script setup lang="ts">
import {computed, ref} from 'vue'
import {Activity,CheckCircle2,Workflow} from '@lucide/vue'
import {modes,strategies,tasks,type Reply} from './stream'
import {decision} from './outcome'

const {reply,stages}=defineProps<{reply:Reply, stages:string[]}>()
const expanded=ref(false)
const trace=computed(()=>reply.trace)
const statuses:Record<string,string>={
  ok:'已完成',denied:'请求被拒',clarify:'需要补充条件',timeout:'查询超时',conflict:'结果冲突',
  bad_output:'输出格式异常',duplicate:'重复调用',bad_arguments:'参数无效',limit:'已达预算上限',
  error:'执行异常',none:'无匹配',partial:'仅完成部分查询',too_large:'返回过大',time_budget:'超出时间限制',
  token_budget:'达到 Token 限制',provider_unavailable:'模型不可用'
}
const sources:Record<string,string>={
  knowledge:'演示教材',find_gyms:'岩馆资料',confirm_gym:'业务复核',my_passes:'授权票夹',
  market:'票卡商城',calendar:'营业日历',peer_samples:'岩友反馈',discover:'工具目录'
}
const phases:Record<string,string>={understand:'需求理解',choose:'动作选择'}
const grounding={supported:'有相关教材',insufficient:'教材不足',partial:'部分有依据'}
const transport={mcp:'MCP',direct:'内部函数'}
</script>

<template>
  <details class="proof">
    <summary><Workflow/>执行轨迹 · {{trace.calls.length}} 次调用 · {{trace.ms}} ms</summary>
    <div class="stack">
      <div class="row wrapline">
        <span class="tag">{{decision(reply)}}</span>
        <span v-if="trace.modelName&&reply.mode!=='offline'" class="tag">配置 · {{trace.modelName}}</span>
        <span v-if="trace.task" class="tag">{{tasks[trace.task]||trace.task}}</span>
        <span class="tag">{{strategies[trace.strategy]||trace.strategy}}</span>
        <span class="tag">{{statuses[trace.status]||trace.status}}</span>
        <span v-if="trace.grounding" class="tag">{{grounding[trace.grounding]||trace.grounding}}</span>
        <span v-if="trace.transport" class="tag">工具模式 · {{transport[trace.transport]||trace.transport}}</span>
        <span v-if="trace.fallback==='request_correction'" class="badge RESET">请求纠正</span>
        <span v-else-if="trace.fallback" class="badge RESET">回退 · {{statuses[trace.fallback]||trace.fallback}}</span>
      </div>
      <p v-if="trace.failure" class="error">失败原因 · {{trace.failure}}</p>
      <div class="facts">
        <span>最多可选工具 <b>{{trace.toolCount}}</b></span>
        <span>定义累计 <b>{{trace.schemaBytes}} B</b></span>
        <span>决策轮次 <b>{{trace.rounds}} 轮</b></span>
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
      <div v-if="trace.scope?.days?.length" class="scope">
        <b>召回与筛选</b>
        <small>每时段最多 {{trace.scope.pageLimit}} 页，每页 {{trace.scope.pageSize}} 家</small>
        <p v-for="(d,i) in trace.scope.days" :key="i">
          {{d.date}}　{{d.pages}} 页 · 查询 {{d.scanned}} 家 · 支付判断前 {{d.eligibleBeforePayment}} 家
        </p>
        <p v-if="trace.scope.eligibleAfterPayment!=null">
          支付可行 {{trace.scope.eligibleAfterPayment}} 家 · 策略最多看 {{trace.scope.modelLimit}} 家
        </p>
        <p v-if="trace.task==='plan'">规划搜索上限 {{trace.scope.transitionLimit}} 次尝试</p>
        <p v-if="trace.scope.shownToPolicy!=null">
          交给策略 {{trace.scope.shownToPolicy}} {{trace.task==='plan'?'场':'家'}} ·
          展示 {{trace.task==='plan'?(reply.plan?.sessions.length??0)+' 场':reply.candidates.length+' 家'}}
        </p>
        <p v-if="trace.scope.truncated" class="notice">搜索范围受限，可能遗漏其他可行方案。</p>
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
        <small>按发起顺序排列，同轮可并行。字节数为工具结果体积。</small>
        <div v-for="(call,i) in trace.calls" :key="i" class="tool">
          <div class="row spread">
            <code>{{i+1}}. {{call.name}}</code>
            <span>{{call.ms}} ms</span>
          </div>
          <p>第 {{call.batch}} 轮 · {{sources[call.name]||'工具'}}
            <template v-if="call.transport"> · {{transport[call.transport]||call.transport}}</template>
            · {{statuses[call.status]||call.status}}{{call.bytes!=null?' · '+call.bytes+' B':''}}
          </p>
          <p v-if="call.params||call.shopId" class="params">参数摘要 · {{call.params||'岩馆 #'+call.shopId}}</p>
          <span>{{call.summary}}</span>
        </div>
      </div>
      <div v-if="trace.groundingDetail" class="scope">
        <b>教材补查</b>
        <p>首轮 {{trace.groundingDetail.initial.length}} 条 · 补查 {{trace.groundingDetail.additional}} 次 · 仍缺 {{trace.groundingDetail.unresolved}} 项</p>
        <small>首轮来源 {{transport[trace.groundingDetail.transport]}} · 证据处理 {{trace.groundingDetail.ms}} ms</small>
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
          第 {{i+1}} 轮 · {{phases[step.phase]||step.phase}} · {{modes[step.mode??reply.mode]}} · 输入 {{step.inputBytes}} B · 定义 {{step.schemaBytes}} B · {{step.ms}} ms
          <p>{{step.tools.join('、')}}</p>
          <p v-if="step.tokens">模型报告用量 · {{Object.entries(step.tokens).map(([k,v])=>k+' '+v).join(' · ')}}</p>
        </div>
      </div>
      <div v-if="Object.keys(trace.excluded).length">
        <b>排除原因</b>
        <p v-for="(n,reason) in trace.excluded" :key="reason">{{reason}} · {{n}} 次</p>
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
.proof .badge,.proof .tag {white-space:normal;max-width:100%}
.proof .stack>div>small {display:block;font-size:12px}
.scope,.tool .params {color:#245741}
.scope {border-left:3px solid #c0e2c9;padding-left:13px}
.scope small {margin:3px 0}
.facts {display:grid;grid-template-columns:1fr 1fr;gap:8px}
.tool,pre {margin-top:8px;border-radius:9px;padding:9px 12px;background:var(--paper);font-size:12px}
.tool code {font-size:13px;font-weight:700;color:var(--teal)}
.tool .spread>*:last-child {flex-shrink:0}
pre {white-space:pre-wrap}
</style>

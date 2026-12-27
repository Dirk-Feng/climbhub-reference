<script setup lang="ts">
import {ref} from 'vue'
import {ArrowDown,ChartNoAxesCombined,History} from '@lucide/vue'
import AgentReview from './AgentReview.vue'
import EvidenceReview from './EvidenceReview.vue'
import BusinessReview from './BusinessReview.vue'
import type {ReviewData} from './review'

const props=defineProps<{review:ReviewData}>()
defineEmits<{history:[]}>()
const topics={tasks:'独立任务',local:'本地模型',support:'引用支持',business:'业务边界',failures:'失败复盘'}
const selected=ref<keyof typeof topics>(props.review.reports.length?'tasks':'business')
</script>
<template>
  <section class="revision stack">
    <header class="row spread wrapline">
      <h2><ChartNoAxesCombined/>V2.1 专项复核</h2>
      <button class="plain" @click="$emit('history')"><History/>V2 历史基线<ArrowDown/></button>
    </header>
    <div class="switches" role="group" aria-label="复核类型">
      <button v-for="(title,k) in topics" :key="k" class="plain" :aria-pressed="selected===k" @click="selected=k">{{title}}</button>
    </div>
    <AgentReview v-if="selected==='tasks'||selected==='local'" :key="selected" :local="selected==='local'" :reports="review.reports"/>
    <EvidenceReview v-else-if="selected==='support'" :review="review"/>
    <BusinessReview v-else-if="selected==='business'" :review="review"/>
    <div v-else class="examples stack">
      <h3>从失败中能得出什么结论？</h3>
      <article>
        <b>次数卡被当成任意票卡</b>
        <p>只有时间卡时，V2 将「次数卡」识别为 ANY，可能错误推荐。V2.1 区分卡的种类和使用要求。打开「业务边界」，可切换单次和多日结果。</p>
        <small>evidence/v21/business/ · before.jsonl、after.jsonl</small>
      </article>
      <article>
        <b>第九家馆是唯一可行解</b>
        <p>V2 先截断到前八家，再核对次卡，导致漏选。V2.1 先核对可用权益。仍有查询上限，不能把范围内没找到解释成全城无解。</p>
        <button class="plain" @click="selected='business'">切换规模和适用馆排名 →</button>
      </article>
      <article>
        <b>顶绳证据不足 · sport-override</b>
        <p>V2 的冻结用例期望支持顶绳，但目标馆只明确标注直壁与先锋。保留无匹配结果和原始失败分数，避免凭运动大类承诺具体墙区。</p>
        <small>evidence/v2/arena/regression/ · 冻结评判与业务事实冲突</small>
      </article>
      <article>
        <b>工具查询超时 · depleted</b>
        <p>V2 交付前按需发现组的查馆调用超时，缺少首轮计划，后续也无法解释变化。单独重试通过，原始评测仍计失败。并发是否为直接原因尚未确认。</p>
        <small>evidence/v2/checks/ · review-arena 与 depleted-retry</small>
      </article>
    </div>
  </section>
</template>
<style scoped>
.revision {padding:24px;border:1px solid var(--line);border-radius:18px;background:white;overflow-wrap:anywhere;scroll-margin-top:12px}
.revision>header button,.examples button {color:var(--teal);font-size:13px}
.revision>header button svg {width:15px;height:15px}
.switches {display:flex;gap:7px;flex-wrap:wrap}
.switches button {border-radius:20px;background:#eff3ee;min-height:35px;padding:5px 14px;font-size:14px;font-weight:500}
.switches button:hover {background:#daebd9}
.switches button[aria-pressed=true] {color:white;background:#16533f}
.examples article {background:#f3f7f2;border-radius:13px;padding:16px 18px}
.examples p {margin:6px 0}
.examples small {font-size:12px}
@media(max-width:650px){
  .revision {padding:15px}
  .revision h2 {font-size:17px}
  .revision>header button {font-size:12px}
  .revision>header button svg:first-child {display:none}
  .switches {gap:6px}
  .switches button {font-size:13px;padding:3px 9px}
}
</style>

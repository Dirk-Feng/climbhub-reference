<script setup lang="ts">
import {computed,ref} from 'vue'
import {format,percent,type ReviewData} from './review'
const props=defineProps<{review:ReviewData}>()
const method=ref(props.review.reviewed.length?'reviewed':'summary')
const records=computed(()=>method.value==='after/reviewed'?props.review.later:
  method.value==='reviewed'?props.review.reviewed:props.review.rag)
const methods={
  v2_course:'V2 · 固定章节与检索',
  standard:'V2 · 混合检索与改写',
  local:'Qwen3-0.6B · 选句（含回退）',
  adaptive:'V2.1 · 拆分问题、补查章节'
}
const categories={direct:'直接支持',partial:'部分支持',insufficient:'依据不足'}
</script>
<template>
  <section class="support stack">
    <div class="row spread wrapline">
      <h3>首条引用能支持问题吗？</h3>
      <select v-if="review.reviewed.length" aria-label="支持度评审方法" v-model="method">
        <option value="reviewed">复核原文后</option>
        <option value="summary">按冻结映射</option>
        <option v-if="review.later.length" value="after/reviewed">修改后同题复核</option>
      </select>
    </div>
    <p>复用 V2 留出题。每题只评第一条片段对问题的支持程度，不能据此判断整段回答质量或独立泛化能力。</p>
    <div class="row wrapline legend">
      <span v-for="(label,k) in categories" :key="k"><i :class="k"/>{{label}}</span>
    </div>
    <article v-for="r in records" :key="r.method" :data-method="r.method">
      <header class="row spread wrapline">
        <b>{{methods[r.method]||r.method}}</b>
        <strong>直接支持 {{percent(r.direct,r.n)}}</strong>
      </header>
      <div class="bar" aria-hidden="true">
        <div v-for="(_,k) in categories" :key="k" :class="k" :style="{flexGrow:r[k]}"/>
      </div>
      <div class="row spread wrapline">
        <span>{{r.n}} 题　{{r.direct}} 条直接 · {{r.partial}} 条部分 · {{r.insufficient}} 条不足</span>
        <small>平均 {{format(r.mean_ms)}} ms · P95 {{format(r.p95_ms)}} ms</small>
      </div>
    </article>
    <p v-if="method==='after/reviewed'" class="notice">修改后仅复跑 V2.1 方案。其余三行沿用首轮成绩。</p>
    <p>本地模型从前四条候选中选择来源和原句，校验失败时可能回退原文。<template v-if="method!=='summary'">首轮逐段复核的 7 条直接支持中，有 4 条使用回退原文。</template>耗时包含各自的证据组织成本。</p>
    <small>evidence/v21/rag/{{method}}.json</small>
  </section>
</template>
<style scoped>
.support {gap:14px}
select {width:auto;min-height:36px;font-size:14px;padding:6px 9px}
.legend {gap:16px;font-size:13px}
.legend span {display:flex;align-items:center;gap:6px}
.legend i {width:11px;height:11px;border-radius:3px}
.direct {background:#197b64}
.partial {background:#ebbb57}
.insufficient {background:#d7795d}
article {padding:13px 18px;background:#f5f7f4;border-radius:13px}
header {font-size:15px}
strong {font-size:14px;color:#17624f}
article span {font-size:13px}
.bar {margin:9px 0;display:flex;height:13px;border-radius:6px;overflow:hidden}
@media(max-width:600px){
  .legend {gap:10px;font-size:12px}
  article {padding:13px}
  article .row:last-child>* {font-size:12px}
}
</style>

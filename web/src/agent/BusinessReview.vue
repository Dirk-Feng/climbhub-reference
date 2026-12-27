<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ArrowRight} from '@lucide/vue'
import {format,percent,type ReviewData} from './review'

const {review}=defineProps<{review:ReviewData}>()
const plan=ref(false)
const size=ref(9)
const selected=ref(9)
const rows=computed(()=>review.fixtures.filter(f=>f.current.plan===plan.value))
const sizes=computed(()=>[...new Set(rows.value.flatMap(r=>r.current.pages&&r.current.n?[r.current.n]:[]))])
const options=computed(()=>rows.value.filter(r=>r.current.pages&&r.current.n===size.value))
watch(options,all=>{if(!all.some(r=>r.current.eligible===selected.value))selected.value=all.at(-1)?.current.eligible??1})
const current=computed(()=>options.value.find(r=>r.current.eligible===selected.value))
const aliases=computed(()=>rows.value.filter(r=>r.current.alias))
const reasons:Record<string,string>={closed:'闭馆',reset:'换线',facility:'必要设施',price:'低价票'}
const extras=computed(()=>rows.value.filter(r=>r.current.reason))
function result(row:ReviewData['fixtures'][number]['current']){
  if(row.status==='ok')return '第 '+row.selected+' 家 · '+row.payment
  return row.status==='none'?'未找到':row.status==='partial'?'范围不足，无法确定':row.status
}
</script>
<template>
  <div class="business stack">
    <div class="row spread wrapline">
      <h3>唯一可用的场馆在哪里？</h3>
      <div class="row">
        <button class="small outline" :aria-pressed="!plan" @click="plan=false">单次找馆</button>
        <button class="small outline" :aria-pressed="plan" @click="plan=true">多日训练</button>
      </div>
    </div>
    <p>用合成场馆复现距离截断问题。所有场馆均营业，只有指定排名的场馆能用本人的次卡。切换规模和排名，查看实际测试记录。</p>
    <div class="pair">
      <label>场馆规模
        <select v-model="size" aria-label="场馆规模"><option v-for="n in sizes" :value="n" :key="n">{{n}} 家</option></select>
      </label>
      <label>唯一适用馆的排名
        <select v-model="selected" aria-label="适用馆排名"><option v-for="r in options" :key="r.current.eligible" :value="r.current.eligible">第 {{r.current.eligible}} 家</option></select>
      </label>
    </div>
    <div v-if="current" class="duel" aria-live="polite">
      <div>
        <small>V2 · 先保留前 8 家</small>
        <strong>{{result(current.prior)}}</strong>
        <p>每时段查询 {{current.prior.pages}} 页</p>
      </div>
      <ArrowRight/>
      <div>
        <small>V2.1 · 先核对权益</small>
        <strong>{{result(current.current)}}</strong>
        <p>每时段 {{current.current.pages}} 页 · 扫描 {{current.current.scanned}} 家</p>
      </div>
      <p v-if="current.current.truncated">仍有未核对场馆。超出搜索上限的结果保留不确定性。</p>
    </div>
    <div class="pair summaries">
      <div>
        <h3>仅持有时间卡</h3>
        <p>要求只使用次数卡，正确结果应为无匹配。</p>
        <p v-for="r in aliases" :key="r.current.alias" class="line">
          <b>{{r.current.alias}}</b><span>{{r.prior.kind}} · {{r.prior.payment||'无匹配'}}</span>
          <ArrowRight/><strong>{{r.current.kind}} · {{r.current.payment||'无匹配'}}</strong>
        </p>
      </div>
      <div v-if="review.before&&review.after">
        <h3>跨店商品的响应体积</h3>
        <p>25 家馆的 Java 列表，同一轻量请求。</p>
        <p class="sizes"><span>{{format(review.before.compact)}} B</span><ArrowRight/><strong>{{format(review.after.compact)}} B</strong></p>
        <small>缩小 {{percent(review.before.compact-review.after.compact,review.before.compact)}} · 完整列表仍为 {{format(review.after.full)}} B</small>
      </div>
    </div>
    <details>
      <summary>闭馆、换线、设施与票价限制</summary>
      <p v-for="r in extras" :key="r.current.reason">
        {{reasons[r.current.reason!]||r.current.reason}} · {{r.current.n}} 家中仅第 {{r.current.eligible}} 家可行　{{result(r.prior)}} → {{result(r.current)}}
      </p>
    </details>
    <small>evidence/v21/business/ · before.jsonl、after.jsonl、payload-before.txt、payload-after.txt</small>
  </div>
</template>
<style scoped>
.business {gap:14px}
.business button[aria-pressed=true] {background:#164c3c;color:white}
.duel {display:grid;grid-template-columns:1fr 26px 1fr;gap:6px 20px;align-items:center;padding:20px 23px;background:#f2f6f1;border-radius:14px}
.duel small {display:block}
.duel strong {display:block;font-size:21px;line-height:1.5;margin:6px 0}
.duel>p {grid-column:1/-1;color:#8e5209}
.summaries>div {padding:18px;border:1px solid var(--line);border-radius:14px}
.summaries p {margin:7px 0;font-size:13px}
.line,.sizes {display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.sizes span,.sizes strong {font-size:19px}
.line b {width:45px}
.duel svg,.line svg,.sizes svg {color:#5d8b77}
strong {color:var(--teal)}
.duel div:first-child strong {color:#52645e}
@media(max-width:760px){
  .summaries {grid-template-columns:1fr}
  .duel {padding:14px;grid-template-columns:1fr 16px 1fr;gap:8px}
  .duel strong {font-size:16px}
  .duel small,.duel p {font-size:12px}
  .line {gap:4px 6px}
  .line b {width:100%}
}
</style>

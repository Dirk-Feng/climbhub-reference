<script setup lang="ts">
import {computed} from 'vue'
import {ArrowDown,ArrowUpRight,BookOpenText,Info,SlidersHorizontal,Sparkles} from '@lucide/vue'
import Trace from './Trace.vue'
import SchedulePlan from './SchedulePlan.vue'
import CitedCopy from './CitedCopy.vue'
import VenueOption from './VenueOption.vue'
import Comparison from './Comparison.vue'
import {claimFor,decision,limitation,paymentNote} from './outcome'
import {tasks,type Citation,type Reply} from './stream'
import type {Edit} from './Adjust.vue'

const {reply,stages,latest,prior}=defineProps<{reply:Reply,stages:string[],latest:boolean,prior?:Reply}>()
defineEmits<{
  visit:[id:number,when:{at?:string,until?:string}]
  adjust:[edit:Edit]
  cite:[source:Citation,claim:string]
  review:[]
  compose:[]
}>()
const recommendation=computed(()=>reply.candidates.find(c=>c.id===reply.shopId))
const others=computed(()=>reply.candidates.filter(c=>c.id!==reply.shopId))
const paragraphs=computed(()=>reply.answer.split(/\n{2,}/).map(text=>{
  const [title,...rest]=text.split('\n')
  return rest.length&&/\[\d+\]$/.test(title)?{title,text:rest.join('\n')}:{title:'',text}
}))
const timing=computed(()=>({at:reply.trace.at,until:reply.trace.until}))
const alternative=computed(()=>paymentNote(reply))
const reason=computed(()=>limitation(reply))
const claims=computed(()=>reply.citations?.map((_,i)=>claimFor(reply,i))??[])
</script>

<template>
  <article class="answer sheet stack">
    <header class="row spread wrapline metadata">
      <div class="row wrapline">
        <b class="row"><Sparkles/>{{reply.trace.task?tasks[reply.trace.task]:'攀岩助手'}}</b>
        <small :class="{fallback:reply.trace.fallback}">{{decision(reply)}} · 只读</small>
      </div>
      <small v-if="!latest">历史答复</small>
      <button v-else class="plain" aria-label="继续提问" @click="$emit('compose')"><span>继续提问</span><ArrowDown/></button>
    </header>
    <div v-if="reason" class="notice" role="status">
      <b><Info/>{{reason}}</b>
      <p v-if="reply.trace.scope?.truncated">还有场馆未核对。可缩小出行范围后再查。</p>
    </div>
    <p v-if="alternative" class="note"><Info/>{{alternative}}</p>
    <Comparison :reply="reply" :prior="prior"/>
    <SchedulePlan v-if="reply.plan" :plan="reply.plan" :editable="latest" :sources="reply.citations"
      @visit="(id,when)=>$emit('visit',id,when)" @cite="(c,t)=>$emit('cite',c,t)"
      @change="(slot,session)=>$emit('adjust',{field:'when',slot,session})"
      @payment="$emit('adjust',{field:'payment'})"
      @budget="$emit('adjust',{field:'budget'})"/>
    <VenueOption v-else-if="recommendation" :card="recommendation" primary v-bind="timing"
      @click="$emit('visit',recommendation.id,timing)"/>
    <details v-if="!reply.plan&&recommendation&&others.length" class="alternatives">
      <summary>对比其他候选 · {{others.length}} 家</summary>
      <VenueOption v-for="card in others" :key="card.id" :card="card" v-bind="timing"
        @click="$emit('visit',card.id,timing)"/>
    </details>
    <div class="pre copy">
      <p v-for="(part,i) in paragraphs" :key="i">
        <b v-if="part.title"><CitedCopy :text="part.title" :sources="reply.citations" @cite="(c,t)=>$emit('cite',c,t)"/></b>
        <CitedCopy :text="part.text" :sources="reply.citations" @cite="(c,t)=>$emit('cite',c,t)"/>
      </p>
    </div>
    <button v-if="reply.suggestedProfile&&latest" class="review" @click="$emit('review')">
      <SlidersHorizontal/>核对并保存偏好<ArrowUpRight/>
    </button>
    <section v-if="reply.citations?.length" class="sources">
      <h3><BookOpenText/>知识来源</h3>
      <small>演示教材未经专业审核，无法核实现场线路。</small>
      <button v-for="(item,i) in reply.citations" :key="item.id" class="plain"
        @click="$emit('cite',item,claims[i])">
        <b>{{i+1}}</b>
        <span>{{item.title}} <small>· {{item.section}}{{claims[i]?'':' · 延伸阅读'}}</small></span>
        <ArrowUpRight/>
      </button>
    </section>
    <Trace :reply="reply" :stages="stages"/>
  </article>
</template>
<style scoped>
.answer {gap:15px;line-height:1.8;scroll-margin-top:12px;overflow-wrap:anywhere}
.metadata {font-size:14px}
.metadata svg {color:var(--teal)}
.metadata small,.metadata button {font-size:12px}
.metadata button {gap:4px;font-weight:500;color:var(--teal)}
.metadata button svg {width:14px;height:14px}
.metadata .fallback {color:#8e5209;font-weight:600}
.note {color:#3b5d65;background:#f1f7f8;padding:10px 14px;border-radius:10px;font-size:13px}
.notice b {display:flex;align-items:center;gap:6px}
.notice p {margin:4px 0 0;color:inherit}
.copy p {line-height:1.82;color:#293d33}
.copy p+p {margin-top:13px}
.copy b {display:block;color:var(--ink);margin-bottom:3px}
.alternatives button {margin-top:10px}
.sources {padding:12px 16px;border-radius:12px;background:#f5f7f4}
.sources h3 {font-size:13px;display:flex;gap:6px;align-items:center;margin-bottom:6px;color:var(--teal)}
.sources>small {display:block;font-size:12px;margin-bottom:6px}
.sources button {width:100%;justify-content:start;font-size:14px;font-weight:500;min-height:33px;white-space:normal;padding-block:4px;line-height:1.55}
.sources b {font-size:12px;background:#e0ebe3;border-radius:5px;min-width:20px;flex-shrink:0;text-align:center;color:var(--teal)}
.sources svg {width:16px;height:16px}
.sources button svg {margin-left:auto}
.review {align-self:flex-start}
@media(max-width:430px){
  .metadata .row:has(.fallback)+button span {display:none}
  .metadata button {min-height:26px}
}
@media(max-width:600px){
  .answer {gap:12px}
  .sources {padding:12px}
  .sources button {min-height:38px}
}
</style>

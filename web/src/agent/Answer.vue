<script setup lang="ts">
import {computed} from 'vue'
import {ArrowUpRight,BookOpenText,ChevronRight,Clock3,SlidersHorizontal,Sparkles} from '@lucide/vue'
import {time} from '../hub'
import GymArt from '../GymArt.vue'
import Trace from './Trace.vue'
import SchedulePlan from './SchedulePlan.vue'
import CitedCopy from './CitedCopy.vue'
import {modes,tasks,type Citation,type Reply} from './stream'
import type {Edit} from './Adjust.vue'

const {reply,stages,latest}=defineProps<{reply:Reply,stages:string[],latest:boolean}>()
defineEmits<{
  visit:[id:number,when:{at?:string,until?:string}]
  adjust:[edit:Edit]
  cite:[source:Citation,claim:string]
  review:[]
}>()
const recommendation=computed(()=>reply.candidates.find(c=>c.id===reply.shopId))
const others=computed(()=>reply.candidates.filter(c=>c.id!==reply.shopId))
const paragraphs=computed(()=>reply.answer.split(/\n{2,}/).map(text=>{
  const [title,...rest]=text.split('\n')
  return rest.length&&/\[\d+\]$/.test(title)?{title,text:rest.join('\n')}:{title:'',text}
}))
const timing=computed(()=>({at:reply.trace.at,until:reply.trace.until}))
function claim(i:number){
  const session=reply.plan?.sessions.find(s=>s.citationId===reply.citations?.[i]?.id)
  const exercise=session&&session.date+' '+session.start+' · '+session.topic
  const section=reply.citations?.[i]?.section
  return exercise||(section&&reply.answer.split('\n').includes(section+' ['+(i+1)+']')?section:'')
}
</script>
<template>
  <article class="answer sheet stack">
    <div class="row spread wrapline metadata">
      <div class="row">
        <Sparkles/><b>{{reply.trace.task?tasks[reply.trace.task]:'攀岩助手'}}</b>
        <small>{{modes[reply.mode]||reply.mode}}{{reply.trace.fallback?' · 已降级为离线模拟':''}} · 只读</small>
      </div>
      <small v-if="!latest">历史答复</small>
      <small v-else-if="reply.trace.status==='clarify'">请补充条件</small>
      <small v-else-if="reply.trace.status==='none'">暂无匹配</small>
    </div>
    <SchedulePlan v-if="reply.plan" :plan="reply.plan" :editable="latest" :sources="reply.citations"
      @visit="(id,when)=>$emit('visit',id,when)" @cite="(c,t)=>$emit('cite',c,t)"
      @change="(slot,session)=>$emit('adjust',{field:'when',slot,session})"
      @budget="$emit('adjust',{field:'budget'})"/>
    <template v-else-if="recommendation">
      <button class="jump outline" @click="$emit('visit',recommendation.id,timing)">
        <GymArt :id="recommendation.id"/>
        <span>
          <b>{{recommendation.name}}</b>
          <small>{{recommendation.sport}} · {{recommendation.wall}}</small>
          <small><Clock3/>{{recommendation.hours?.join(' / ')||'营业时段待确认'}}</small>
          <small><strong>{{recommendation.price!=null?'¥'+recommendation.price+' 起':'票价未知'}}</strong> · 距参考点 {{recommendation.distanceKm}} km</small>
          <small v-if="recommendation.cost!=null"><strong>预计新增 ¥{{recommendation.cost}}</strong> · {{recommendation.payment}}</small>
          <small v-if="recommendation.remaining!=null">预计用后余 {{recommendation.remaining}} 次</small>
          <small v-if="recommendation.expiresAt">预计有效至 {{time(recommendation.expiresAt)}}</small>
        </span>
        <ChevronRight/>
      </button>
    </template>
    <div class="pre copy">
      <p v-for="(part,i) in paragraphs" :key="i">
        <b v-if="part.title"><CitedCopy :text="part.title" :sources="reply.citations" @cite="(c,t)=>$emit('cite',c,t)"/></b>
        <CitedCopy :text="part.text" :sources="reply.citations" @cite="(c,t)=>$emit('cite',c,t)"/>
      </p>
    </div>
    <button v-if="reply.suggestedProfile&&latest" class="review" @click="$emit('review')">
      <SlidersHorizontal/>核对并保存偏好<ChevronRight/>
    </button>
    <details v-if="!reply.plan&&recommendation&&others.length">
      <summary>其他符合条件的候选 · {{others.length}} 家</summary>
      <button v-for="card in others" :key="card.id" class="secondary plain" @click="$emit('visit',card.id,timing)">
        <span>{{card.name}} <small>{{card.sport}} · {{card.wall}} · {{card.hours?.join(' / ')||'营业时段待确认'}}</small>
          <small>{{card.price!=null?'¥'+card.price+' 起':'票价未知'}} · {{card.reason}}</small></span><ChevronRight/>
      </button>
    </details>
    <section v-if="reply.citations?.length" class="sources">
      <h3><BookOpenText/>知识来源</h3>
      <button v-for="(item,i) in reply.citations" :key="item.id" class="plain"
        @click="$emit('cite',item,claim(i))">
        <b>{{i+1}}</b>
        <span>{{item.title}} <small>· {{item.section}}{{claim(i)?'':' · 延伸阅读'}}</small></span>
        <ArrowUpRight/>
      </button>
    </section>
    <Trace :reply="reply" :stages="stages"/>
  </article>
</template>
<style scoped>
.answer {gap:15px;line-height:1.8;scroll-margin-top:12px}
.metadata {font-size:14px}
.metadata svg {color:var(--teal)}
.metadata small {font-size:12px}
.copy p {line-height:1.82;color:#293d33}
.copy p+p {margin-top:13px}
.copy b {display:block;color:var(--ink);margin-bottom:3px}
.answer .jump {width:100%;padding:10px;text-align:left;white-space:normal;background:#f1f7ef;border-radius:14px;border-color:#dcead9}
.answer .jump:hover {background:#e9f5db}
.jump span {flex:1}
.answer .jump svg.gym-art {width:148px;height:100px}
.jump strong {font-size:14px;color:var(--teal)}
.jump small svg {height:13px;width:13px;margin-right:3px}
.jump small {color:#485d54}
.jump b {display:block;font-size:16px}
.jump small,.secondary small {display:block;font-size:12px;font-weight:400;line-height:1.6}
.secondary {margin:12px 0;white-space:normal;width:100%;justify-content:space-between}
.sources {padding:12px 16px;border-radius:12px;background:#f5f7f4}
.sources h3 {font-size:13px;display:flex;gap:6px;align-items:center;margin-bottom:6px;color:var(--teal)}
.sources button {width:100%;justify-content:start;font-size:14px;font-weight:500;min-height:33px;white-space:normal;padding-block:4px;line-height:1.55}
.sources b {font-size:12px;background:#e0ebe3;border-radius:5px;min-width:20px;flex-shrink:0;text-align:center;color:var(--teal)}
.sources svg {width:16px;height:16px}
.sources button svg {margin-left:auto}
.review {align-self:flex-start}
@media(max-width:600px){
  .answer {gap:12px}
  .answer .jump svg.gym-art {width:72px;height:90px}
  .answer .jump {gap:7px;padding:8px}
  .jump b {font-size:15px}
  .sources {padding:12px}
  .sources button {min-height:38px}
}
</style>

<script setup lang="ts">
import {ArrowUpRight,CalendarDays,CalendarSync,ChevronRight,Clock3,NotebookTabs,Ticket} from '@lucide/vue'
import {time,shift} from '../hub'
import type {Citation,Plan,Session} from './stream'
import CitedCopy from './CitedCopy.vue'

const props=defineProps<{plan:Plan,sources?:Citation[],editable:boolean}>()
defineEmits<{
  visit:[id:number,when:{at:string,until:string}]
  change:[index:number,session:Session]
  cite:[source:Citation,claim:string]
  budget:[]
}>()
const weekday=(date:string)=>'周'+'日一二三四五六'[new Date(date+'T12:00:00Z').getUTCDay()]
function timing(s:Session){
  const endDay=s.end<=s.start?shift(s.date,1):s.date
  return {at:s.date+'T'+s.start,until:endDay+'T'+s.end}
}
const sourceOf=(session:Session)=>props.sources?.find(c=>c.id===session.citationId)
</script>

<template>
  <section v-if="plan.sessions.length" class="itinerary">
    <header>
      <div>
        <h3><CalendarDays/>训练计划 · {{plan.sessions.length}} 次</h3>
        <small>仅预估，不购票、不扣卡</small>
      </div>
      <div class="cost">
        <span>新增合计 <strong>¥{{plan.total}}</strong></span>
        <button v-if="editable" @click="$emit('budget')">{{plan.budget==null?'设置预算':'预算 ¥'+plan.budget}}<ChevronRight/></button>
        <small v-else-if="plan.budget!=null">预算 ¥{{plan.budget}}</small>
      </div>
    </header>
    <div v-if="plan.changes.length" class="changes">
      <b>本次调整</b>
      <p v-for="change in plan.changes" :key="change">{{change}}</p>
    </div>
    <article v-for="(s,i) in plan.sessions" :key="i">
      <div class="date"><small>{{s.date.slice(5).replace('-','/')}}</small><b>{{weekday(s.date)}}</b></div>
      <div class="session">
        <div class="row spread">
          <b class="row when"><Clock3/>{{s.start}}–{{s.end<=s.start?'次日':''}}{{s.end}}</b>
          <button v-if="editable" class="plain reschedule" :aria-label="'第'+(i+1)+'次改期'" @click="$emit('change',i,s)">
            <CalendarSync/>改期
          </button>
        </div>
        <h3>{{s.topic}}</h3>
        <button class="plain destination" @click="$emit('visit',s.shopId,timing(s))">
          {{s.shop}} · {{s.wall}} <ArrowUpRight/>
        </button>
        <p>
          <CitedCopy :text="s.exercise" :sources="sources" @cite="(c,t)=>$emit('cite',c,t)"/>
          <button v-if="sourceOf(s)" class="plain drill" :aria-label="'第'+(i+1)+'次练习依据'"
            @click="$emit('cite',sourceOf(s)!,s.date+' '+s.start+' · '+s.topic)"><NotebookTabs/>依据</button>
        </p>
        <div class="row spread fees">
          <div>
            <span><Ticket/>{{s.payment}}</span>
            <small>
              {{s.price==null?'单次票价待确认':'单次票 ¥'+s.price}}
              <template v-if="s.remaining!=null"> · 预计用后余 {{s.remaining}} 次</template>
              <template v-if="s.expiresAt"> · 预计有效至 {{time(s.expiresAt)}}</template>
            </small>
          </div>
          <b>新增 ¥{{s.cost}}</b>
        </div>
      </div>
    </article>
  </section>
  <details v-if="plan.alternatives.length" class="alternatives" :open="!plan.sessions.length">
    <summary>其他选择</summary>
    <p v-for="option in plan.alternatives" :key="option">{{option}}</p>
  </details>
</template>

<style scoped>
.itinerary {border-radius:17px;border:1px solid var(--line);overflow:hidden}
header {background:repeating-radial-gradient(ellipse at 64% -170%,transparent 0 18px,#ffffff0d 19px 20px),#103c31;color:white;padding:16px 22px;display:flex;align-items:center;justify-content:space-between;gap:8px}
header h3,.when {display:flex;align-items:center;gap:6px;line-height:1.6}
header h3 svg {color:var(--bright)}
header small {font-size:12px;color:#b7d5c3}
.cost {display:grid;text-align:right;color:#e1f2ea;font-size:13px}
.cost span {line-height:1.35;white-space:nowrap}
.cost strong {font-size:24px;color:var(--bright)}
.cost button {justify-self:end;font-size:13px;color:white;min-height:24px;padding:0 5px;background:#ffffff19;border-radius:6px;gap:2px;margin-top:4px}
.cost button:hover {background:#ffffff38}
.cost button svg {width:14px;height:14px}
.changes {background:#ecf7e4;color:#215644;padding:12px 20px;font-size:14px}
article {display:flex;align-items:flex-start;padding:17px 20px 18px;gap:16px}
article+article {border-top:1px dashed #cddad2}
.session {flex:1;min-width:0}
.date {flex-shrink:0;text-align:center;line-height:1.55;padding:6px 9px;background:#ebf3ed;border-radius:12px;color:var(--teal)}
.date small {font-size:12px;display:block;color:inherit;font-variant-numeric:tabular-nums}
.date b {font-size:16px}
.when {font-size:13px;color:#386052;font-variant-numeric:tabular-nums}
.session h3 {margin:4px 0;font-size:17px}
.session svg {width:16px;height:16px}
.session .plain {color:var(--teal);font-size:13px;gap:4px;border-radius:5px}
.session .plain:hover {background:#edf5ea}
.session .destination {white-space:normal;font-size:14px}
.session .reschedule {color:var(--muted);min-height:26px}
.session p {font-size:14px;margin:4px 0 9px}
.session .drill {margin-inline:5px}
.fees {background:#f4f7f3;border-radius:10px;padding:9px 12px;font-size:13px;line-height:1.7}
.fees b {color:var(--teal);flex-shrink:0}
.fees span {font-weight:600}
.fees svg {margin-right:6px}
.fees small {display:block;font-size:12px}
.alternatives p {font-size:14px;padding-top:5px}
@media(max-width:600px) {
  header {padding:13px}
  header h3 {font-size:16px}
  .cost strong {font-size:19px}
  article {display:grid;padding:13px;gap:6px}
  .date {display:flex;gap:5px;align-items:center;justify-self:start;border-radius:6px;padding:2px 6px}
  .date b {font-size:13px}
  .session>div:first-child {margin-left:84px;margin-top:-31px;gap:3px}
  .session h3 {font-size:16px;margin:7px 0 3px}
  .session .when {font-size:12px}
  .changes {padding:10px 14px}
  .fees {padding:7px 9px}
}
@media(max-width:395px){
  .when svg,.reschedule svg {display:none}
}
@media(max-width:360px){
  .session>div:first-child {margin:0}
  header h3 svg {display:none}
}
</style>

<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUpRight,CalendarDays,Footprints,MapPin,RefreshCw,SlidersHorizontal,Route,MessagesSquare} from '@lucide/vue'

const props=defineProps<{consent:boolean,classic:boolean}>()
defineEmits<{ask:[text:string]}>()
const more=ref(false)
const gym='我在杭州，抱石 V3，明天下午想练静态平衡，预算 100 元以内，最近换过线更好。只推荐一家。'
const ideas=computed(()=>props.classic?[
  {title:'找岩馆',icon:MapPin,text:gym},
  {title:'练抱石',icon:MessagesSquare,text:'杭州明天下午抱石两小时'},
  {title:'自驾去爬',icon:Route,text:'杭州，明天下午必须有停车场'}
]:more.value?[
  {title:'边学边找馆',icon:Route,text:'推荐小脚点练习，再找家杭州岩馆，明天下午去。'},
  {title:'比较岩馆',icon:MessagesSquare,text:'杭州明天下午，比较两家抱石馆的单次票价和岩友反馈。'},
  {title:'记住偏好',icon:SlidersHorizontal,text:'以后帮我记住，稳定 V3，不爱大仰角，周末下午有空，最好有停车场。'}
]:[
  {title:'练脚法',icon:Footprints,text:'稳定 V3，缓板上的小脚点踩不稳，应该怎么练？'},
  {title:'找岩馆',icon:MapPin,text:'杭州明天下午练静态平衡，100 元内，最近换过线更好。',prompt:gym},
  {title:'排训练',icon:CalendarDays,
    text:'这周从 V3 冲 V4，练两到三次。'+(props.consent?'优先用卡，总预算 100 元。':'总预算 300 元。'),
    prompt:'我在杭州，目前稳定 V3，想冲 V4，主要练脚法和静态平衡。周三、周五晚上和周末下午有空，帮我安排这周练两到三次，'+
      (props.consent?'优先使用现有次卡，额外总预算不超过 100 元。':'额外总预算不超过 300 元。')}
])
</script>
<template>
  <section class="ideas">
    <header class="row spread">
      <h2>试试这样问</h2>
      <button v-if="!classic" class="plain small" @click="more=!more"><RefreshCw/>换一组</button>
    </header>
    <div class="samples">
      <button v-for="idea in ideas" :key="idea.title" :class="{suggest:idea.icon===MapPin}"
        @click="$emit('ask',idea.prompt||idea.text)">
        <span class="row"><i><component :is="idea.icon"/></i>{{idea.title}}<ArrowUpRight/></span>
        <span class="example">{{idea.text}}</span>
      </button>
    </div>
  </section>
</template>
<style scoped>
header {margin-bottom:13px}
header h2 {font-size:18px}
header button.plain {color:var(--muted);font-weight:500;min-height:30px}
.samples {display:grid;gap:14px;grid-template-columns:repeat(3,minmax(0,1fr))}
.samples button {display:flex;flex-direction:column;white-space:normal;align-items:stretch;justify-content:flex-start;text-align:left;gap:13px;padding:17px;color:var(--ink);border:1px solid var(--line);background:white;border-radius:17px}
.samples button:not(:disabled):hover {border-color:#a2c6b4;box-shadow:0 4px 18px #0c3e2a0b;background:#fcfff9}
.samples button:not(:disabled):hover .row>svg {transform:translate(2px,-2px);color:var(--teal)}
.samples .row>svg {color:#74877e;width:17px;height:17px;transition:transform .15s;margin-left:auto}
.samples i {display:grid;place-items:center;width:36px;height:36px;border-radius:12px;background:#e4f6ba;color:#3e6223}
.samples button:nth-child(2) i {background:#ffe9d5;color:#b65825}
.samples button:nth-child(3) i {background:#dbeefc;color:#245e85}
.example {font-size:14px;font-weight:400;line-height:1.7;color:#4d6155}
@media(max-width:680px) {
  header {margin-bottom:7px}
  header h2 {font-size:16px}
  .samples {grid-template-columns:1fr;gap:8px}
  .samples button {gap:4px;padding:11px 14px 11px 57px;position:relative;border-radius:14px}
  .samples i {position:absolute;left:12px;top:13px;width:34px;height:34px}
  .example {font-size:13px;line-height:1.55}
}
</style>

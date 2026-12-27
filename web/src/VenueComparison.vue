<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUpRight} from '@lucide/vue'
import {states} from './hub'
import GymArt from './GymArt.vue'
import Modal from './Modal.vue'

type Status='OPEN'|'CLOSED'|'RESET'|'UNKNOWN'
interface Summary {
  id:number
  name:string
  facilities:string[]
  status:Status
  hours:string[]
  reason:string
  distanceKm:number
  minPrice:number|null
  walls:{id:number,name:string,status:Status,lastReset:string|null}[]
}
const props=defineProps<{shops:Summary[],when:string}>()
defineEmits<{visit:[id:number]}>()
// Both columns always use the same page, origin, price filters and time window.
const selected=ref([0,1])
const pair=computed(()=>selected.value.map(index=>props.shops[index]))
function pick(side:number,event:Event){
  const index=Number((event.target as HTMLSelectElement).value)
  if(index===selected.value[1-side])selected.value.reverse()
  else selected.value[side]=index
}
</script>

<template>
  <Modal heading="对比岩馆">
    <p>{{when}} · 北京时间</p>
    <small>选择本页两家岩馆。距离按同一参考点计算。</small>
    <div class="pair compare">
      <article v-for="(s,i) in pair" :key="i">
        <select :value="selected[i]" :aria-label="i?'右侧岩馆':'左侧岩馆'" @change="pick(i,$event)">
          <option v-for="(option,index) in shops" :key="option.id" :value="index">{{option.name}}</option>
        </select>
        <GymArt :id="s.id"/>
        <h3>{{s.name}}</h3>
        <small>{{s.distanceKm}} km</small>
        <div class="price" v-if="s.minPrice!=null">¥{{s.minPrice}} <small>单次起</small></div>
        <p v-else>暂无可售单次票</p>
        <span class="badge" :class="s.status">{{states[s.status]}}</span>
        <p>{{s.hours?.join(' / ')||s.reason}}</p>
        <h4>墙区与换线</h4>
        <p v-for="w in s.walls" :key="w.id">
          <b>{{w.name}}</b> · {{states[w.status]}}
          <small v-if="w.lastReset">最近换线 {{w.lastReset.slice(0,10)}}</small>
        </p>
        <p v-if="!s.walls.length">暂无墙区资料</p>
        <h4>设施</h4>
        <p>{{s.facilities.join('、')||'未公布'}}</p>
        <button class="outline small" @click="$emit('visit',s.id)">看详情<ArrowUpRight/></button>
      </article>
    </div>
  </Modal>
</template>

<style scoped>
.compare {margin-top:14px;font-size:13px}
article {min-width:0;display:flex;flex-direction:column;align-items:start;gap:6px}
.gym-art {border-radius:12px;margin:4px 0}
h4 {margin:6px 0 0;border-top:1px solid var(--line);padding-top:9px;width:100%}
h3 {font-size:16px}
small {display:block;font-size:12px}
.price small {display:inline}
p {line-height:1.65}
button {width:100%;margin-top:auto}
</style>

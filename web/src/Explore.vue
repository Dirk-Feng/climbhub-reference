<script setup>
import {computed,ref,onActivated} from 'vue'
import {ArrowUpRight, Sparkles, MapPin, SlidersHorizontal, List, Map, Clock3, RefreshCw, X, Search} from '@lucide/vue'
import {api,useQuery,dialog,show,states,time,clock} from './hub'
import Pager from './Pager.vue'
import GymArt from './GymArt.vue'
import Modal from './Modal.vue'
import QueryState from './QueryState.vue'

defineEmits(['visit'])
const map=ref(false)
const defaults={city:'杭州',lat:30.25,lng:120.16}
const filters=ref({...defaults}), draft=ref({})
const current=ref(1)
const {data:shops,error,reload,loading}=useQuery([filters,current],()=>api('/public/shops',null,{...filters.value,page:current.value,size:12}))
onActivated(()=>{if(shops.value) reload()})
function apply(f) {current.value=1;filters.value={...f}; show('')}
function edit() {draft.value={...filters.value};show('filters')}
const count=computed(()=>Object.keys(filters.value).filter(k=>filters.value[k]!=='' && filters.value[k]!=null && filters.value[k]!==false && filters.value[k]!==defaults[k]).length)
const at=computed(()=>filters.value.at||clock.value.now)
const until=computed(()=>filters.value.until)
const timing=computed(()=>({at:filters.value.at,until:until.value,lat:filters.value.lat,lng:filters.value.lng}))
const positions=computed(()=>{
  const points=[filters.value,...(shops.value||[])]
  // Relative local view. Keep a consistent scale on both axes.
  const radius=Math.max(.001,...points.flatMap(p=>[Math.abs(+p.lng-filters.value.lng),Math.abs(+p.lat-filters.value.lat)]))
  return points.map(p=>({left:50+(+p.lng-filters.value.lng)/radius*38+'%',top:50-(+p.lat-filters.value.lat)/radius*38+'%'}))
})
</script>

<template>
  <section class="explore">
    <div class="hero">
      <div class="eyebrow"><span class="beam"></span> CLIMBHUB &nbsp; / &nbsp; EXPLORE</div>
      <h1>下一攀，去哪儿？</h1>
      <a href="#chat" class="button lime"><Sparkles/>问问找馆助手 <ArrowUpRight/></a>
    </div>
    <div class="row spread section-head">
      <button class="city plain" @click="edit"><MapPin/>{{filters.city||'全部城市'}} <span>·</span> 探索岩馆</button>
      <button class="outline small" @click="map=!map"><List v-if="map"/><Map v-else/>{{map?'列表':'位置图'}}</button>
    </div>
    <div class="row chips">
      <button class="filter" :class="{on:count}" @click="edit"><SlidersHorizontal/>筛选{{count?' ('+count+')':''}}</button>
      <button v-for="sport in ['抱石','难度']" :key="sport" class="filter" :class="{on:filters.sport===sport}" @click="apply({...filters,sport:filters.sport===sport?'':sport})">{{sport}}</button>
      <button class="filter" :class="{on:filters.open}" @click="apply({...filters,open:!filters.open})">计划开放</button>
      <button class="filter" :class="{on:filters.maxPrice===100}" @click="apply({...filters,maxPrice:filters.maxPrice===100?'':100})">¥100 以内</button>
      <button v-if="count" class="plain" @click="apply(defaults)"><X/>重置</button>
    </div>
    <div class="row spread small muted">
      <span>{{time(at)}}{{until?' 至 '+time(until):''}} · 按参考点距离排序</span>
      <button class="icon" aria-label="刷新岩馆" @click="reload"><RefreshCw/></button>
    </div>
    <QueryState :loading="loading" :error="error" :empty="!shops?.length?'没有符合条件的岩馆，试试调整筛选':''" @retry="reload"/>
    <template v-if="shops?.length && !loading">
      <section v-if="map" class="location">
        <p>模拟相对位置 · 上北下南 · 参考点 {{filters.lat}}, {{filters.lng}}</p>
        <div class="map">
          <strong class="pin center" :style="positions[0]">参考点</strong>
          <button v-for="(s,i) in shops" :key="s.id" class="pin" :style="positions[i+1]" @click="$emit('visit',s.id,timing)">
            <MapPin/>{{i+1}}
          </button>
        </div>
      </section>
      <div class="venues" :class="{compact:map}">
        <button class="venue" v-for="(s,i) in shops" :key="s.id" @click="$emit('visit',s.id,timing)">
          <div class="cover"><GymArt :id="s.id"/><span class="badge" :class="s.status">{{states[s.status]}}</span>
            <span v-if="s.walls.some(w=>w.status==='RESET')" class="flag caution">局部换线</span>
            <span v-else-if="i===0&&current===1" class="flag">距离最近</span>
          </div>
          <div class="caption">
            <div class="row spread">
              <h3>{{map?(i+1)+'. ':''}}{{s.name}}</h3>
              <b v-if="s.minPrice!=null" class="price">¥{{s.minPrice}}<small> 起</small></b>
            </div>
            <p><MapPin/>{{s.distanceKm}} km · {{s.city}} {{s.address}}</p>
            <p><Clock3/>{{s.hours?.join(' / ')||s.reason}}</p>
            <div class="row wrapline">
              <span class="tag" v-for="t in [...new Set(s.walls.map(w=>w.sport)),...s.facilities].slice(0,5)" :key="t">{{t}}</span>
            </div>
          </div>
        </button>
      </div>
    </template>
    <Pager v-model:page="current" :size="12" :count="shops?.length" :busy="loading"/>
    <Modal v-if="dialog==='filters'" heading="按计划找馆">
      <form class="stack" @submit.prevent="apply(draft)">
        <div class="pair">
          <label>城市<input v-model.trim="draft.city" placeholder="全部城市"></label>
          <label>设施<input v-model.trim="draft.facility" placeholder="例如 淋浴"></label>
          <label>参考纬度<input v-model.number="draft.lat" required type="number" min="-90" max="90" step="any"></label>
          <label>参考经度<input v-model.number="draft.lng" required type="number" min="-180" max="180" step="any"></label>
          <label>最远距离 (km)<input v-model.number="draft.km" type="number" min="0" step="any" placeholder="不限"></label>
          <label>单次票上限 (元)<input v-model.number="draft.maxPrice" type="number" min="0" placeholder="不限"></label>
        </div>
        <label>到访时间 · 北京时间，默认现在<input v-model="draft.at" type="datetime-local" :required="!!draft.until"></label>
        <label>离开时间 · 选填<input v-model="draft.until" type="datetime-local" :min="draft.at"></label>
        <label class="check"><input type="checkbox" v-model="draft.open">仅看计划开放的岩馆</label>
        <div class="row spread"><button type="button" class="outline" @click="draft={...defaults}">恢复默认</button><button><Search/>查找岩馆</button></div>
      </form>
    </Modal>
  </section>
</template>

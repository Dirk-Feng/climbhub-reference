<script setup>
import {computed,ref,onActivated,nextTick} from 'vue'
import {ArrowUpRight, GitCompareArrows, Sparkles, MapPin, SlidersHorizontal, List, Map, Clock3, RefreshCw, X, Search, ChevronDown, CalendarDays} from '@lucide/vue'
import {request,useQuery,dialog,show,states,time,clock,shift,today,page} from './hub'
import VenueMap from './VenueMap.vue'
import VenueComparison from './VenueComparison.vue'
import Pager from './Pager.vue'
import GymArt from './GymArt.vue'
import Modal from './Modal.vue'
import QueryState from './QueryState.vue'

const emit=defineEmits(['visit'])
const map=ref(false)
const defaults={city:'杭州',lat:30.25,lng:120.16}
const filters=ref({...defaults}), draft=ref({})
const current=ref(1)
const {data:result,error,reload,loading}=useQuery([filters,current],async()=>{
  const response=await request('/public/shops',null,{...filters.value,page:current.value,size:12})
  const items=await response.json()
  return {items,more:response.headers.get('X-Has-More')==='true'}
})
const shops=computed(()=>result.value?.items)
let scrollY=0
function visit(id){
  if(dialog.value==='compare')show('')
  scrollY=window.scrollY
  emit('visit',id,timing.value)
}
onActivated(async()=>{
  if(!shops.value)return
  await reload()
  await nextTick()
  if(!page.value)window.scrollTo(0,scrollY)
  scrollY=0
})
function apply(f) {
  current.value=1
  filters.value={...f,facility:f.facility?.split(/[、，,\s]+/).filter(Boolean).join(',')}
  show('')
}
function edit() {draft.value={...filters.value};show('filters')}
const count=computed(()=>Object.keys(filters.value).filter(k=>filters.value[k]!=null && filters.value[k]!==false && (k==='city'||filters.value[k]!=='') && filters.value[k]!==defaults[k]).length)
const at=computed(()=>filters.value.at||clock.value.now)
const until=computed(()=>filters.value.until)
const timing=computed(()=>({at:filters.value.at,until:until.value,lat:filters.value.lat,lng:filters.value.lng}))
const tomorrow=computed(()=>shift(today.value,1))
const shortTime=computed(()=>time(at.value).slice(5)+(until.value?' 至 '+time(until.value).slice(5):''))
const choices=computed(()=>[
  {key:'facility',text:filters.value.facility},
  {key:'km',text:filters.value.km!==''&&filters.value.km!=null?filters.value.km+' km 以内':''},
  {key:'maxPrice',text:filters.value.maxPrice!==100&&filters.value.maxPrice!==''&&filters.value.maxPrice!=null?'¥'+filters.value.maxPrice+' 以内':''}
].filter(c=>c.text))
</script>

<template>
  <section class="explore">
    <div class="hero">
      <div class="eyebrow"><span class="beam"></span> CLIMBHUB &nbsp; / &nbsp; EXPLORE</div>
      <h1>下一攀，<span>去哪儿？</span></h1>
      <a href="#chat" class="button lime"><Sparkles/>问问找馆助手 <ArrowUpRight/></a>
    </div>
    <div class="row spread section-head">
      <button class="city plain" @click="edit"><MapPin/>{{filters.city||'全部城市'}} <ChevronDown/></button>
      <button class="when plain" @click="edit"><Clock3/>{{filters.at?shortTime:'现在出发'}}</button>
      <button class="outline small" @click="map=!map"><List v-if="map"/><Map v-else/>{{map?'列表':'位置图'}}</button>
    </div>
    <div class="row chips">
      <button class="filter" :class="{on:count}" @click="edit"><SlidersHorizontal/>筛选</button>
      <button v-for="sport in ['抱石','难度']" :key="sport" class="filter" :aria-pressed="filters.sport===sport" :class="{on:filters.sport===sport}" @click="apply({...filters,sport:filters.sport===sport?'':sport})">{{sport}}</button>
      <button class="filter" :class="{on:filters.open}" :aria-pressed="!!filters.open" @click="apply({...filters,open:!filters.open})">计划开放</button>
      <button class="filter" :class="{on:filters.maxPrice===100}" :aria-pressed="filters.maxPrice===100" @click="apply({...filters,maxPrice:filters.maxPrice===100?'':100})">¥100 以内</button>
      <button v-for="choice in choices" :key="choice.key" class="filter on" @click="apply({...filters,[choice.key]:''})">{{choice.text}}<X/></button>
      <button v-if="count" class="plain" @click="apply(defaults)"><X/>重置</button>
    </div>
    <div class="row spread small muted">
      <span role="status">本页 {{shops?.length??0}} 家 · {{time(at)}} · 由近到远</span>
      <div class="row">
        <button v-if="shops?.length>1" class="plain small compare-button" :disabled="loading" @click="show('compare')">
          <GitCompareArrows/>对比岩馆
        </button>
        <button class="icon" aria-label="刷新岩馆" @click="reload"><RefreshCw/></button>
      </div>
    </div>
    <QueryState :loading="loading&&!shops" :error="error" :empty="!shops?.length?'没有符合条件的岩馆，试试调整筛选':''" @retry="reload"/>
    <div v-if="shops?.length" :class="{'map-view':map}">
      <VenueMap v-if="map" :origin="filters" :shops="shops" @visit="visit"/>
      <div class="venues" :class="{compact:map}">
        <button class="venue" v-for="(s,i) in shops" :key="s.id" @click="visit(s.id)">
          <div class="cover"><GymArt :id="s.id"/><span class="badge" :class="s.status">{{states[s.status]}}</span>
            <span v-if="s.walls.some(w=>w.status==='RESET')" class="flag caution">局部换线</span>
            <span v-else-if="i===0&&current===1" class="flag">距离最近</span>
          </div>
          <div class="caption">
            <div class="row spread">
              <h3>{{map?(i+1)+'. ':''}}{{s.name}}</h3>
              <b v-if="s.minPrice!=null" class="price">¥{{s.minPrice}}<small> 起</small></b>
            </div>
            <p><MapPin/><b>{{s.distanceKm}} km</b>&nbsp; · {{s.city}} {{s.address}}</p>
            <p><Clock3/>{{s.hours?.join(' / ')||s.reason}}</p>
            <div class="row wrapline">
              <span class="tag" v-for="t in [...new Set(s.walls.map(w=>w.sport)),...s.facilities].slice(0,5)" :key="t">{{t}}</span>
            </div>
          </div>
        </button>
      </div>
    </div>
    <Pager v-model:page="current" :size="12" :more="result?.more" :busy="loading"/>
    <VenueComparison v-if="dialog==='compare'&&shops?.length>1" :shops="shops"
      :when="time(at)+(until?' 至 '+time(until):'')" @visit="visit"/>
    <Modal v-if="dialog==='filters'" heading="按计划找馆">
      <form class="stack" @submit.prevent="apply(draft)">
        <div class="pair">
          <label>城市<input v-model.trim="draft.city" placeholder="全部城市"></label>
          <label>设施<input v-model.trim="draft.facility" placeholder="淋浴、停车场"></label>
          <label>参考纬度<input v-model.number="draft.lat" required type="number" min="-90" max="90" step="any"></label>
          <label>参考经度<input v-model.number="draft.lng" required type="number" min="-180" max="180" step="any"></label>
          <label>最远距离 (km)<input v-model.number="draft.km" type="number" min="0" step="any" placeholder="不限"></label>
          <label>单次票上限 (元)<input v-model.number="draft.maxPrice" type="number" min="0" placeholder="不限"></label>
        </div>
        <div class="row wrapline">
          <button type="button" class="small outline" @click="draft.at=tomorrow+'T14:00';draft.until=tomorrow+'T17:00'"><CalendarDays/>明天 14:00–17:00</button>
          <button type="button" class="small outline" @click="draft.at='';draft.until=''">恢复当前时间</button>
        </div>
        <label>到访时间 · 北京时间，默认现在<input v-model="draft.at" type="datetime-local" :required="!!draft.until"></label>
        <label>离开时间 · 选填<input v-model="draft.until" type="datetime-local" :min="draft.at"></label>
        <label class="check"><input type="checkbox" v-model="draft.open">仅看计划开放的岩馆</label>
        <div class="row spread"><button type="button" class="outline" @click="draft={...defaults}">恢复默认</button><button><Search/>查找岩馆</button></div>
      </form>
    </Modal>
  </section>
</template>

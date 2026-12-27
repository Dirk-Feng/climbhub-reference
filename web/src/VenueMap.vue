<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUp,ArrowUpRight,ChevronLeft,ChevronRight} from '@lucide/vue'

type Position={lat:number,lng:number}
type Venue=Position&{id:number,name:string,distanceKm:number,address:string}
const {origin,shops}=defineProps<{origin:Position,shops:Venue[]}>()
defineEmits<{visit:[id:number]}>()
const chosen=ref(0)
const selected=computed(()=>shops[chosen.value]??shops[0])

// 等距圆只用于本地示意。经度按参考纬度缩放，店铺距离以服务端返回值为准。
const pins=computed(()=>{
  const scale=Math.cos(origin.lat*Math.PI/180)
  const offsets=shops.map(s=>({
    x:((s.lng-origin.lng+540)%360-180)*scale,
    y:origin.lat-s.lat
  }))
  const radius=Math.max(0.00001,...offsets.map(p=>Math.hypot(p.x,p.y)))
  return offsets.map(p=>({left:50+p.x/radius*40+'%',top:50+p.y/radius*40+'%'}))
})
</script>

<template>
  <section class="location" v-if="selected" aria-label="相对位置示意">
    <div class="row spread">
      <small>相对位置 · 无道路信息</small>
      <small>上北 <ArrowUp/></small>
    </div>
    <div class="map">
      <span class="pin center" title="参考点" aria-label="参考点"></span>
      <button v-for="(venue,i) in shops" :key="venue.id" class="pin" :style="pins[i]"
        :aria-label="venue.name+' · '+venue.distanceKm+' 公里'" :aria-pressed="venue.id===selected.id" @click="chosen=i">{{i+1}}</button>
    </div>
    <div class="row spread">
      <small class="origin">参考点 {{origin.lat}}, {{origin.lng}}</small>
      <div v-if="shops.length>1" class="row">
        <button class="icon" aria-label="上一家" @click="chosen=(chosen+shops.length-1)%shops.length"><ChevronLeft/></button>
        <button class="icon" aria-label="下一家" @click="chosen=(chosen+1)%shops.length"><ChevronRight/></button>
      </div>
    </div>
    <button class="pick row spread" @click="$emit('visit',selected.id)">
      <span><b>{{shops.indexOf(selected)+1}}. {{selected.name}}</b><small>{{selected.distanceKm}} km · {{selected.address}}</small></span>
      <ArrowUpRight/>
    </button>
  </section>
</template>

<style scoped>
.location {
  background:#f9fcf7; border:1px solid var(--line); border-radius:20px; padding:14px 16px;
  position:sticky; top:14px; align-self:start;
}
.map {
  position:relative; width:min(100%,390px); aspect-ratio:1; margin:4px auto; isolation:isolate;
  background:
    linear-gradient(transparent calc(50% - .5px),#89ae9780 50%, transparent calc(50% + .5px)),
    linear-gradient(90deg,transparent calc(50% - .5px),#89ae9780 50%, transparent calc(50% + .5px)),
    repeating-radial-gradient(circle,#e3efe5 0 calc(14% - 1px),#bed8c7 14%);
  border-radius:50%;
}
.pin {
  position:absolute; min-height:0; width:36px; height:36px; border-radius:50%;
  padding:0; border:2px solid white; box-shadow:0 2px 8px #12342e32; translate:-50% -50%;
}
.pin[aria-pressed=true] {background:var(--bright);color:var(--ink);border-color:var(--ink);z-index:1}
.pin:focus-visible {z-index:2}
.center,.origin::before {background:var(--teal);box-shadow:0 0 0 6px #0a96642b;border:2px solid white;width:17px;height:17px;left:50%;top:50%}
.origin::before {display:inline-block;content:'';height:9px;width:9px;vertical-align:middle;border-radius:50%;margin:0 8px 0 5px}
.pick {text-align:left;white-space:normal;padding:14px 18px;width:100%;margin-top:8px;border-radius:14px}
.pick small {display:block;color:#c9dfd5;font-weight:400;margin-top:3px}
.pick svg {color:var(--bright)}
@media(max-width:760px){.location{position:static}.map{max-width:268px}}
</style>

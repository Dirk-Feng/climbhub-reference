<script setup>
import {computed,ref,watch} from 'vue'
import {ChevronLeft,ChevronRight,MapPin,Megaphone,Clock3,Ticket,CalendarDays,Mountain,Rss} from '@lucide/vue'
import {api,clock,disciplines,states,time,typeName,useQuery,shift,today} from './hub'
import GymArt from './GymArt.vue'
import QueryState from './QueryState.vue'
import Pager from './Pager.vue'
import {checkout,ready} from './market/checkout'
import {saleLabel} from './market/types'
const props=defineProps({id:Number,from:String,timing:Object})
const chosen=ref(props.timing.at?.slice(0,10)||today.value)
const month=ref(chosen.value.slice(0,7))
const promoPage=ref(1),reviewPage=ref(1)
const promos=useQuery(promoPage,()=>api('/public/campaigns',null,{shopId:props.id,page:promoPage.value,size:6}))
const at=computed(()=>chosen.value+(props.timing.at||clock.value.now).slice(10))
const until=computed(()=>{
  const {at,until}=props.timing
  if(!at||!until)return null
  // 切换日期后保留原到访长度，包括跨午夜的区间。输入为不带时区的北京时间。
  const days=(Date.parse(until.slice(0,10))-Date.parse(at.slice(0,10)))/86400000
  return shift(chosen.value,days)+until.slice(10)
})
const path='/public/shops/'+props.id
// 选日期时保留日历节点与焦点，避免移动端整页折叠、跳回顶部。
const {data:s,error,loading,reload}=useQuery(()=>props.id,()=>api(path,null,{at:at.value,until:until.value,lat:props.timing.lat,lng:props.timing.lng}))
watch(chosen,reload)
const calendar=useQuery(month,()=>api(path+'/calendar',null,{month:month.value}))
const day=computed(()=>calendar.data.value?.find(d=>d.date===chosen.value))
const affected=computed(()=>calendar.data.value?.filter(d=>d.events.length)??[])
const offset=computed(()=>(new Date(month.value+'-01T12:00:00Z').getUTCDay()+6)%7)
const feedback=useQuery(reviewPage,()=>api('/shops/'+props.id+'/reviews',null,{page:reviewPage.value,size:10}))
watch(ready,rejected=>{if(rejected)reload()})
function move(n) {
  chosen.value=shift(month.value+'-01',0,n)
  month.value=chosen.value.slice(0,7)
}
function resetDay() {
  chosen.value=today.value
  month.value=chosen.value.slice(0,7)
}
function jump(el) {
  el.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})
}
</script>

<template>
  <a :href="'#'+from" class="back"><ChevronLeft/>返回{{from==='chat'?'助手':from?'商品':'探索'}}</a>
  <QueryState :loading="!s && loading" :error="error" @retry="reload"/>
  <div v-if="s" class="detail">
    <div class="stack">
      <section class="sheet flush">
        <GymArt :id="s.id"/>
        <div class="inset stack">
          <div class="row spread"><h1>{{s.name}}</h1><span class="badge" :class="loading?'':s.status">{{loading?'更新中':states[s.status]}}</span></div>
          <p><MapPin/><template v-if="timing.lat!=null">{{s.distanceKm}} km · </template>{{s.city}} · {{s.address}}</p>
          <button class="plain hours" @click="jump($refs.calendarSection)">
            <Clock3/><span>{{chosen}} · {{loading?'更新中':s.hours?.join(' / ')||s.reason}}</span><ChevronRight/>
          </button>
          <div class="row wrapline" v-if="s.facilities.length"><small>设施</small><span class="tag" v-for="f in s.facilities" :key="f">{{f}}</span></div>
          <p v-if="s.intro"><b>商家自述</b>　{{s.intro}}</p>
          <p v-if="s.notice" class="notice"><Megaphone/>公告 · {{s.notice}}</p>
          <div class="row spread wrapline">
            <b v-if="s.minPrice!=null" class="price">¥{{s.minPrice}} <small>单次起</small></b>
            <button class="lime" @click="jump($refs.tickets)"><Ticket/>查看票卡与模拟购票</button>
          </div>
          <div class="shortcuts">
            <button class="plain small" @click="jump($refs.calendarSection)"><CalendarDays/>营业日历</button>
            <button class="plain small" @click="jump($refs.walls)"><Mountain/>墙区动态</button>
            <button class="plain small" @click="jump($refs.reviews)"><Rss/>岩友反馈</button>
          </div>
        </div>
      </section>
      <section class="sheet stack" ref="calendarSection">
        <div class="row spread">
          <h2><CalendarDays/>营业日历</h2>
          <button class="small outline" @click="resetDay">回到今天</button>
        </div>
        <div class="row spread">
          <button class="icon" @click="move(-1)" aria-label="上月"><ChevronLeft/></button>
          <b>{{month}}</b>
          <button class="icon" @click="move(1)" aria-label="下月"><ChevronRight/></button>
        </div>
        <QueryState :error="calendar.error.value" :loading="calendar.loading.value" @retry="calendar.reload"/>
        <div class="calendar" v-if="calendar.data.value">
          <small v-for="w in '一二三四五六日'" :key="w">{{w}}</small>
          <i v-for="n in offset" :key="n"></i>
          <button v-for="d in calendar.data.value" :key="d.date" :class="[d.status,{chosen:d.date===chosen,has:d.special||d.events?.length}]"
          :aria-label="d.date+' '+states[d.status]" :aria-pressed="chosen===d.date" @click="chosen=d.date">{{+d.date.slice(8)}}</button>
        </div>
        <small>绿色为计划开放，圆点表示特殊安排。点击日期看详情。</small>
        <div role="status" :aria-busy="loading" class="day">
          <p><Clock3/>{{chosen}} · {{loading?'正在核对排期':s.hours?.join(' / ')||s.reason}}</p>
          <small v-if="!loading">{{s.reason}}</small>
        </div>
        <p v-for="event in day?.events" :key="event.id" class="notice">
          {{s.walls.find(w=>w.id===event.wallId)?.name||'全馆'}} · {{event.reason}}<br>{{time(event.start)}} 至 {{time(event.end)}}
        </p>
        <details v-if="affected.length">
          <summary>本月有换线或临时闭馆的日期 · {{affected.length}} 天</summary>
          <button v-for="d in affected" :key="d.date" class="plain small event-day" @click="chosen=d.date">
            {{d.date}}　{{d.events.map(e=>e.reason).join('、')}}<ChevronRight/>
          </button>
        </details>
      </section>
    </div>
    <div class="stack">
      <section class="sheet stack" ref="walls" :aria-busy="loading">
        <h2><Mountain/>墙区动态</h2>
        <small>{{time(at)}}{{until?' 至 '+time(until):''}} · 计划不代表现场确认</small>
        <div v-for="w in s.walls" :key="w.id" class="divided">
          <div class="row spread"><h3><span class="tag">{{w.sport}}</span> {{w.name}}</h3><span class="badge" :class="loading?'':w.status">{{loading?'更新中':states[w.status]}}</span></div>
          <p>{{w.style}}<template v-if="!loading&&w.status!=='OPEN'"> · {{w.reason}}</template></p>
          <small v-if="!loading">{{w.lastReset?'最近换线 '+time(w.lastReset):'暂无近期换线信息'}}</small>
        </div>
        <p v-if="!s.walls.length">尚未公布墙区。</p>
      </section>
      <section class="sheet stack" ref="tickets" id="tickets">
        <h2><Ticket/>在售票卡</h2>
        <QueryState :error="promos.error.value" @retry="promos.reload"/>
        <a v-for="a in promos.data.value?.items" :key="a.id" class="row spread event-link" :href="'#campaign/'+a.id">
          <b>{{saleLabel[a.status]}} · {{a.title}}</b><span>¥{{a.price}} <ChevronRight/></span>
        </a>
        <Pager v-model:page="promoPage" :size="6" :total="promos.data.value?.total" :busy="promos.loading.value"/>
        <div v-for="p in s.products" :key="p.id" class="divided">
          <div class="row spread"><h3><a :href="'#product/'+p.id">{{p.name}}<ChevronRight/></a></h3><b class="price">¥{{p.price}}</b></div>
          <p>{{typeName[p.type]}} · {{p.uses?p.uses+' 次 · ':''}}激活后 {{p.days}} 天</p>
          <div class="row spread"><small>适用 {{p.shopNames?.join('、')||s.name}}</small><button class="small" :disabled="p.remaining===0" @click="checkout(p,undefined,true)">{{p.remaining===0?'已售罄':'模拟购票'}}</button></div>
        </div>
        <p v-if="!s.products.length">暂时没有在售票卡。</p>
      </section>
      <section class="sheet stack" ref="reviews">
        <h2><Rss/>岩友反馈</h2>
        <QueryState :loading="feedback.loading.value" :error="feedback.error.value" :empty="!feedback.data.value?.reviews.length?'还没有有效到店反馈':''" @retry="feedback.reload"/>
        <div v-for="g in feedback.data.value?.groups" :key="g.discipline+g.level">
          <b>{{disciplines[g.discipline]}} · {{g.level}}</b> <small>样本 {{g.samples}} 条</small>
          <div class="row wrapline"><span v-for="(n,key) of g.tags" :key="key" class="tag">{{key}} ×{{n}}</span></div>
        </div>
        <div v-for="r in feedback.data.value?.reviews" :key="r.id" class="divided">
          <small>{{disciplines[r.discipline]}} {{r.level}} · {{r.tags.join(' / ')}}</small>
          <p v-if="r.text">{{r.text}}</p>
        </div>
        <Pager v-model:page="reviewPage" :size="10" :count="feedback.data.value?.reviews.length" :busy="feedback.loading.value"/>
      </section>
    </div>
  </div>
</template>
<style scoped>
section {scroll-margin-top:16px}
.hours {color:var(--teal);white-space:normal;font-size:14px;justify-content:flex-start}
.hours svg:last-child {margin-left:auto}
.shortcuts {display:flex;justify-content:space-between;border-top:1px solid var(--line);padding-top:12px}
.shortcuts button {padding:0;gap:4px}
.shortcuts svg,h3 .tag {color:var(--teal)}
.event-day {white-space:normal;margin-top:8px}
.day {padding:12px 14px;background:#f0f7ee;border-radius:12px}
.day p {font-weight:600;color:var(--ink)}
@media(max-width:360px){.shortcuts svg{display:none}}
</style>

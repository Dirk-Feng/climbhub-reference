<script setup>
import {computed,ref} from 'vue'
import {CalendarClock,Mountain,Plus,PenLine,RefreshCw,Settings2,Trash2} from 'lucide-vue-next'
import {api,busy,clock,dialog,show,shift,splitTags,submit,time,today,useQuery} from './hub'
import Modal from './Modal.vue'
import QueryState from './QueryState.vue'

const props=defineProps({shop:Object})
const base='/manage/shops/'+props.shop.id
const {data,error,loading,reload}=useQuery(()=>props.shop.id,()=>api(base+'/schedule'))
const week=computed(()=>Array.from('一二三四五六日',(name,i)=>({name:'周'+name,day:i+1,rule:data.value?.rules.find(r=>r.day===i+1)})))
const special=computed(()=>data.value?.rules.filter(r=>r.date).sort((a,b)=>a.date.localeCompare(b.date)))
const rules=ref({}),wall=ref({}),event=ref({}),removal=ref({})
function editHours(day=null,rule={}) {
  rules.value={day,date:day?null:rule.date||shift(today.value,1),hours:rule.hours?.join(' ')||''}
  show('hours')
}
function editWall(w={}) {
  wall.value={id:w.id,name:w.name||'',sport:w.sport||'抱石',style:w.style||''}
  show('wall')
}
function plan(wallId=null) {
  const date=shift(today.value,1)
  event.value={wallId,start:date+'T14:00',end:date+'T18:00',reason:''}
  show('event')
}
function update(path,body) {
  submit(async()=>{
    await api(base+path,body)
    await reload()
  },'营业计划已更新')
}
function remove(path,body,text) {
  removal.value={path,body,text}
  show('remove')
}
</script>

<template>
  <QueryState :error="error" :loading="!data&&loading" @retry="reload"/>
  <template v-if="data">
    <section class="sheet flush">
      <div class="toolbar row spread wrapline">
        <h2><Mountain/>墙区</h2>
        <div class="row wrapline">
          <button class="icon" @click="reload" aria-label="刷新计划"><RefreshCw/></button>
          <button class="outline small" @click="editWall()"><Plus/>新增墙区</button>
          <button class="small" @click="plan()"><CalendarClock/>临时闭馆</button>
        </div>
      </div>
      <div v-if="data.walls.length" class="scroll"><table>
        <thead><tr><th>墙区名称</th><th>项目</th><th>风格</th><th>操作</th></tr></thead>
        <tbody><tr v-for="w in data.walls" :key="w.id">
          <td><b>{{w.name}}</b></td><td><span class="tag">{{w.sport}}</span></td><td>{{w.style}}</td>
          <td><div class="actions"><button @click="editWall(w)"><PenLine/>编辑</button><button @click="plan(w.id)"><Plus/>安排换线</button></div></td>
        </tr></tbody>
      </table></div>
      <QueryState v-else empty="尚未添加墙区"/>
    </section>
    <section class="sheet flush">
      <div class="toolbar"><h2><CalendarClock/>临时安排</h2></div>
      <div class="scroll" v-if="data.events.length"><table>
        <thead><tr><th>影响范围</th><th>时段</th><th>原因</th><th>状态</th><th>操作</th></tr></thead>
        <tbody><tr v-for="e in data.events" :key="e.id">
          <td><b>{{data.walls.find(w=>w.id===e.wallId)?.name||'全馆闭馆'}}</b><small v-if="e.wallId">局部换线</small></td>
          <td>{{time(e.start)}} 至 {{time(e.end)}}</td><td class="multiline">{{e.reason}}</td>
          <td><span class="badge" :class="{RESET:e.end>clock.now}">{{e.end<=clock.now?'已结束':e.start<=clock.now?'进行中':'待开始'}}</span></td>
          <td><button class="outline small" @click="remove('/events/'+e.id+'/remove',{},e.reason)"><Trash2/>解除</button></td>
        </tr></tbody>
      </table></div>
      <QueryState v-else empty="暂无临时安排"/>
    </section>
    <div class="columns">
      <section class="sheet stack">
        <h2><Settings2/>每周模板</h2>
        <div v-for="d in week" :key="d.day" class="row spread rule">
          <b>{{d.name}}</b><span>{{d.rule?d.rule.hours.join(' / ')||'休息':'未设置'}}</span>
          <button class="icon" :aria-label="'编辑'+d.name" @click="editHours(d.day,d.rule)"><PenLine/></button>
        </div>
      </section>
      <section class="sheet stack">
        <div class="row spread"><h2>特殊日期</h2><button class="outline small" @click="editHours()"><Plus/>添加日期</button></div>
        <p>完整覆盖当日营业模板，包含前一天跨入的时段。</p>
        <div class="row spread rule" v-for="s in special" :key="s.date">
          <button class="plain" @click="editHours(null,s)">{{s.date}}<PenLine/></button>
          <span>{{s.hours.join(' / ')||'休息'}}</span>
          <button class="icon" :aria-label="'移除'+s.date" @click="remove('/rules/remove',{date:s.date},s.date+' 的特殊计划')"><Trash2/></button>
        </div>
        <QueryState v-if="!special.length" empty="没有特殊日期"/>
      </section>
    </div>
  </template>
  <Modal v-if="dialog==='event'" :heading="event.wallId?'安排换线':'安排临时闭馆'">
    <form class="stack" @submit.prevent="update('/events',event)">
      <label>影响范围<select v-model="event.wallId">
        <option :value="null">全馆闭馆</option><option v-for="w in data.walls" :key="w.id" :value="w.id">{{w.name}} · 换线</option>
      </select></label>
      <label>开始时间<input required type="datetime-local" v-model="event.start"></label>
      <label>结束时间<input required type="datetime-local" v-model="event.end" :min="event.start"></label>
      <label>原因<input required v-model.trim="event.reason" maxlength="200"></label>
      <button :disabled="busy">保存安排</button>
    </form>
  </Modal>
  <Modal v-if="dialog==='wall'" :heading="wall.id?'编辑墙区':'新增墙区'">
    <form class="stack" @submit.prevent="update('/walls',wall)">
      <label>名称<input required v-model.trim="wall.name"></label>
      <label>项目<select v-model="wall.sport"><option>抱石</option><option>难度</option></select></label>
      <label>风格<input required v-model.trim="wall.style" placeholder="例如 缓板、平衡"></label>
      <button :disabled="busy">保存墙区</button>
    </form>
  </Modal>
  <Modal v-if="dialog==='hours'" :heading="rules.day?'编辑'+week[rules.day-1].name:'特殊日期'">
    <form class="stack" @submit.prevent="update('/rules',{...rules,hours:splitTags(rules.hours)})">
      <label v-if="!rules.day">日期<input type="date" required v-model="rules.date"></label>
      <label>营业时段 · 空格分隔多段<input v-model="rules.hours" placeholder="09:00-12:00 14:00-22:00"></label>
      <small>留空代表休息。{{rules.day?'可跨日，例如 15:00-02:00。':'仅支持当日时段，最晚至 24:00。'}}</small>
      <button :disabled="busy">保存时段</button>
    </form>
  </Modal>
  <Modal v-if="dialog==='remove'" heading="解除安排">
    <div class="stack"><p>将移除「{{removal.text}}」，按其他有效计划重算。</p><button class="danger" :disabled="busy" @click="update(removal.path,removal.body)">确认解除</button></div>
  </Modal>
</template>

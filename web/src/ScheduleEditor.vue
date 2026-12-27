<script setup>
import {computed,ref,shallowRef} from 'vue'
import {api,ApiError,busy,errorText,issue,submit,time} from './hub'
import Modal from './Modal.vue'

const props=defineProps({heading:String,base:String,path:String,body:Object,action:String,reload:Function})
const plan=defineModel({required:true})
// Freeze the displayed version at dialog open, even if a background refresh completes.
const initial=plan.value
const reviewed=shallowRef(null)
const conflict=ref(false),accepted=ref(false)
const canSubmit=computed(()=>!busy.value&&(!conflict.value||(reviewed.value&&accepted.value)))

function rows(snapshot){
  const result=new Map()
  for(const r of snapshot.rules){
    result.set(r.day?'周'+'一二三四五六日'[r.day-1]:r.date,r.hours.join(' / ')||'休息')
  }
  for(const w of snapshot.walls)result.set('墙区 #'+w.id,[w.name,w.sport,w.style].join(' · '))
  for(const e of snapshot.events){
    const target=e.wallId?'墙区 #'+e.wallId:'全馆'
    result.set('安排 #'+e.id,target+' '+time(e.start)+' 至 '+time(e.end)+' · '+e.reason)
  }
  return result
}
const changes=computed(()=>{
  if(!reviewed.value)return []
  const old=rows(initial),current=rows(reviewed.value)
  return [...new Set([...old.keys(),...current.keys()])]
    .filter(key=>old.get(key)!==current.get(key))
    .map(key=>({key,previous:old.get(key)??'未设置',next:current.get(key)??'已移除'}))
})
async function refresh(){
  if(busy.value)return
  busy.value=true
  issue.value=''
  try{
    const latest=await api(props.base+'/schedule')
    reviewed.value=latest
    plan.value=latest
  }catch(e){
    issue.value=errorText(e)
  }finally{
    busy.value=false
  }
}
function save(){
  if(!canSubmit.value)return
  submit(async()=>{
    const expectedVersion=(reviewed.value??initial).version
    try{
      await api(props.base+props.path,props.body,{expectedVersion})
    }catch(e){
      if(e instanceof ApiError&&e.status===409){
        conflict.value=true
        accepted.value=false
        reviewed.value=null
      }
      throw e
    }
    await props.reload()
  },'营业计划已更新')
}
</script>

<template>
  <Modal :heading="heading">
    <form class="stack" @submit.prevent="save">
      <slot/>
      <div v-if="conflict" class="notice stack" role="status">
        <template v-if="reviewed">
          <b>最新排班 · 版本 {{reviewed.version}}</b>
          <div v-if="changes.length" class="changes">
            <p v-for="row in changes" :key="row.key"><b>{{row.key}}</b>　{{row.previous}} → {{row.next}}</p>
          </div>
          <p v-else>版本已更新，当前安排与打开表单时相同。</p>
          <label class="check"><input type="checkbox" v-model="accepted">我已核对最新安排，确认按当前输入提交</label>
        </template>
        <template v-else>
          <p>已保留本次输入。请核对最新安排后再决定是否提交。</p>
          <button type="button" class="outline small" :disabled="busy" @click="refresh">重新加载排班</button>
        </template>
      </div>
      <button :class="{danger:path.endsWith('/remove')}" :disabled="!canSubmit">{{action}}</button>
    </form>
  </Modal>
</template>

<style scoped>
.changes { max-height: 170px; overflow: auto; overflow-wrap: anywhere; }
.changes p + p { margin-top: 8px; }
</style>

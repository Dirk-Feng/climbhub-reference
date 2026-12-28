<script setup lang="ts">
import {onMounted,ref,watch} from 'vue'
import {Check,ShieldCheck,Trash2} from '@lucide/vue'
import {actor,api,busy,errorText,issue,request,show,submit} from '../hub'
import Modal from '../Modal.vue'
import type {Preferences} from './stream'

const props=defineProps<{proposal?:Partial<Preferences>|null}>()
const profile=ref<Preferences>()
const loading=ref(false)
const confirmDelete=ref(false)
const url='/guide/preferences'
const user=actor.value
watch(actor,()=>show(''))
async function load(){
  loading.value=true
  issue.value=''
  try{
    const saved=await api<Preferences>(url)
    // A proposal can prefill controls but never silently change the opt-in switch.
    if(user===actor.value)profile.value={...saved,...props.proposal,enabled:saved.enabled}
  }catch(e){
    if(user===actor.value)issue.value=errorText(e)
  }finally{loading.value=false}
}
onMounted(()=>{if(user)load()})

async function persist(method:'PUT'|'DELETE',data?:Preferences){
  const response=await request(url,data,{},{method})
  await response.json()
}
function save(){
  if(!profile.value||!user||user!==actor.value)return
  const data={...profile.value}
  for(const key of ['city','grade','goal','wall','availability'] as const)data[key]=data[key]?.trim()||null
  data.grade=data.grade?.toUpperCase()||null
  const amount=data.budget
  data.budget=amount==null||String(amount)===''?null:Number(amount)
  submit(()=>persist('PUT',data),
    data.enabled?'已保存并启用偏好，下一次提问时使用':'已保存偏好，暂停在回答中使用')
}
function erase(){
  if(user&&user===actor.value)submit(()=>persist('DELETE'),'已删除攀岩偏好')
}
</script>

<template>
  <Modal heading="攀岩偏好">
    <div class="stack" v-if="!actor">
      <p>登录后可以保存常用偏好，下一次对话也能沿用。每次查询以当时的具体要求为准。</p>
      <button @click="show('account')">选择演示岩友</button>
    </div>
    <p v-else-if="loading" role="status">读取我的偏好…</p>
    <div v-else-if="confirmDelete" class="stack">
      <p>删除 {{actor.name}} 的全部攀岩偏好？已保留的对话记录不受影响。</p>
      <div class="pair">
        <button class="outline" :disabled="busy" @click="confirmDelete=false">取消</button>
        <button class="danger" :disabled="busy" @click="erase">确认删除</button>
      </div>
    </div>
    <form v-else-if="profile" @submit.prevent="save" class="stack">
      <p v-if="proposal" class="notice">已将这次提到的偏好填入表单。核对后点击保存才会更新。</p>
      <label class="check opt">
        <input type="checkbox" v-model="profile.enabled">在对话中使用偏好
        <span>{{profile.enabled?'开启':'暂停'}}</span>
      </label>
      <div class="pair">
        <label>攀岩类型
          <select v-model="profile.sport">
            <option :value="null">不限</option>
            <option>抱石</option>
            <option>难度</option>
          </select>
        </label>
        <label>稳定水平
          <input v-model.trim="profile.grade" placeholder="如 V3 或 5.10A" maxlength="5"
            pattern="([vV][0-9]{1,2}|5\.[0-9]{1,2}[a-dA-D]?)" title="示例 V3 或 5.10A">
        </label>
      </div>
      <label>常驻城市<input v-model.trim="profile.city" placeholder="如 杭州" minlength="2" maxlength="12" pattern="[一-鿿]{2,12}" title="请填写 2–12 个汉字"></label>
      <label>训练目标<input v-model.trim="profile.goal" placeholder="如 脚法和静态平衡" maxlength="60"></label>
      <label>常用时段<input v-model.trim="profile.availability" placeholder="如 周末下午" maxlength="60"></label>
      <div class="pair">
        <label>偏好墙型<input v-model.trim="profile.wall" placeholder="如 缓板" maxlength="60"></label>
        <label>通常预算（元）<input type="number" min="0" max="1000000" v-model="profile.budget" placeholder="不限"></label>
        <label class="check"><input type="checkbox" v-model="profile.avoidOverhang">少选大仰角</label>
        <label class="check"><input type="checkbox" v-model="profile.parking">优先有停车场</label>
      </div>
      <small><ShieldCheck/>只保存表单内的偏好。每次以你当下的要求为先，读卡仍需单独授权。暂停使用会保留已保存的字段。</small>
      <div class="row spread">
        <button type="button" class="plain remove" :disabled="busy" @click="confirmDelete=true"><Trash2/>删除偏好</button>
        <button :disabled="busy"><Check/>保存偏好</button>
      </div>
    </form>
    <button class="outline" v-else @click="load">重新读取</button>
  </Modal>
</template>
<style scoped>
.opt {padding:12px 14px;border-radius:12px;background:#ecf6e6;font-weight:600}
.opt span {font-size:13px;margin-left:auto;color:var(--teal)}
.remove {font-size:14px;color:#97361c!important}
small {line-height:1.75}
</style>

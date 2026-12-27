<script setup>
import {onMounted,ref} from 'vue'
import {CheckCircle2,AlertTriangle} from '@lucide/vue'
import {area,clock,pending,start,toast,notify} from './hub'
import Public from './Public.vue'
import Admin from "./Admin.vue"

const ready=ref(false)
const reload=()=>location.reload()
onMounted(async()=>{
  try { await start() } catch(e){ notify(e.message,true) }
  ready.value=true
})
</script>

<template>
  <div v-if="pending" class="progress"></div>
  <div v-if="ready && !clock.now" class="blank" role="alert">
    <AlertTriangle/>无法获取演示时间，请检查服务连接。
    <button class="outline" @click="reload">重新连接</button>
  </div>
  <Public v-else-if="ready && area==='public'"/>
  <Admin v-else-if="ready"/>
  <div v-if="toast" class="toast" role="status" @click="toast=null">
    <AlertTriangle v-if="toast.error" color="#ff9776"/><CheckCircle2 v-else color="#c5fa4d"/>{{toast.text}}
  </div>
</template>

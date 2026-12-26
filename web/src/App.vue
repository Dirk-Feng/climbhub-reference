<script setup>
import {onMounted,ref} from 'vue'
import {CheckCircle2,AlertTriangle} from 'lucide-vue-next'
import {actor,area,dialog,pending,show,start,toast,notify} from './hub'
import Public from './Public.vue'
import Admin from "./Admin.vue"

const ready=ref(false)
onMounted(async()=>{
  try { await start() } catch(e){ notify(e.message,true) }
  ready.value=true
})
</script>

<template>
  <div v-if="pending" class="progress"></div>
  <Public v-if="ready && area==='public'"/>
  <Admin v-else-if="ready"/>
  <div v-if="toast" class="toast" role="status" @click="toast=null">
    <AlertTriangle v-if="toast.error" color="#ff9776"/><CheckCircle2 v-else color="#c5fa4d"/>{{toast.text}}
  </div>
</template>

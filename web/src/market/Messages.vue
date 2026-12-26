<script setup lang="ts">
import {onMounted,onUnmounted,ref} from 'vue'
import {Bell,Check,ChevronRight,RefreshCw} from '@lucide/vue'
import {actor,api,errorText,notify,time,useQuery} from '../hub'
import Pager from '../Pager.vue'
import QueryState from '../QueryState.vue'
import type {Message} from './types'

const current=ref(1)
const {data,loading,error,reload}=useQuery([actor,current],()=>api<Message[]>('/notifications',null,{page:current.value,size:10}))
const reading=ref<number|null>(null)
let timer:ReturnType<typeof setInterval>|undefined
// Stay on the first page to see delayed Kafka notifications arrive; avoid requests in hidden tabs.
onMounted(()=>{timer=setInterval(()=>{
  if(!document.hidden&&current.value===1&&!loading.value&&!reading.value)reload()
},8000)})
onUnmounted(()=>clearInterval(timer))
async function read(id:number) {
  reading.value=id
  try {
    await api('/notifications/'+id+'/read',{})
    await reload()
  }catch(e){notify(errorText(e),true)}
  finally {reading.value=null}
}
</script>
<template>
  <section class="narrow stack">
    <div class="row spread">
      <h1><Bell/>消息中心</h1>
      <button class="outline small" @click="reload"><RefreshCw/>刷新消息</button>
    </div>
    <small>订单成功后异步送达。停留在第一页可自动接收更新。</small>
    <QueryState :loading="!data&&loading" :error="error" :empty="!data?.length?'暂时没有消息，稍后再来看看':''" @retry="reload"/>
    <article v-for="n in data" :key="n.id" class="sheet stack">
      <div class="row spread"><h3 :class="{unread:!n.read}">{{n.title}}</h3><small>{{time(n.createdAt)}}</small></div>
      <p>{{n.body}}</p>
      <div class="row spread">
        <small v-if="n.read"><Check/>已读</small>
        <button v-else class="plain small" @click="read(n.id)" :disabled="reading!=null"><Check/>标为已读</button>
        <a class="button small outline" :href="'#order/'+n.orderId">订单 #{{n.orderId}}<ChevronRight/></a>
      </div>
    </article>
    <Pager v-model:page="current" :size="10" :count="data?.length" :busy="loading"/>
  </section>
</template>
<style scoped>
.unread::before {content:'';display:inline-block;background:#eb6a40;width:8px;height:8px;border-radius:50%;vertical-align:middle;margin-right:10px}
</style>

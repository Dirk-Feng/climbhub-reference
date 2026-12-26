<script setup>
import {nextTick,ref,watch} from 'vue'
import {ArrowUp,ArrowUpRight,Sparkles,RotateCcw,ShieldCheck} from '@lucide/vue'
import {actor,api,show} from './hub'
import GymArt from './GymArt.vue'

defineEmits(['visit'])
const sample='我在杭州，抱石 V3，明天下午想练静态平衡，预算 100 元以内，最近换过线更好。只推荐一家。'
const follow=['如果只去我现有次卡能用的馆呢？','那改到后天同一时间呢？']
const thread=ref([]), consent=ref(false), draft=ref(''), waiting=ref(false), bottom=ref()
watch(actor,(next,prev)=>{if(prev&&next?.id!==prev.id){thread.value=[];consent.value=false;draft.value=''}})
async function send(message) {
  if(waiting.value||!message.trim())return
  const history=thread.value.filter(t=>!t.error).slice(-6).map(t=>t.question)
  waiting.value=true
  draft.value=''
  thread.value.push({question:message})
  const turn=thread.value.at(-1)
  try{
    turn.reply=await api('/chat',{message,history,consent:consent.value})
  }catch(e){ turn.error=e.message }
  finally{
    waiting.value=false
    await nextTick()
    bottom.value?.scrollIntoView({block:'nearest'})
  }
}
</script>

<template>
  <section class="narrow stack chat">
    <div class="row spread"><h1><Sparkles/>找馆助手</h1><button class="small outline" :disabled="waiting" @click="thread=[];consent=false;draft=''"><RotateCcw/>新对话</button></div>
    <div v-if="!thread.length" class="sheet stack">
      <h2>这次，想怎么爬？</h2>
      <p>告诉我城市、时间、喜好和预算。每轮查询最新营业计划、墙区和票价。默认离线模拟模型，仅读取演示数据。</p>
      <button class="suggest" @click="send(sample)">{{sample}} <ArrowUpRight/></button>
    </div>
    <template v-for="(turn,i) in thread" :key="i">
      <div class="question">{{turn.question}}</div>
      <div class="answer sheet stack" v-if="turn.reply">
        <small><Sparkles/>{{turn.reply.mode==='offline'?'离线模拟模型':'在线模型'}} · 只读查询</small>
        <div class="pre">{{turn.reply.answer}}</div>
        <button v-if="turn.reply.shopId" class="jump outline" @click="$emit('visit',turn.reply.shopId,{at:turn.reply.trace?.at,until:turn.reply.trace?.until})">
          <GymArt :id="turn.reply.shopId"/>查看推荐岩馆详情<ArrowUpRight/>
        </button>
        <details v-if="turn.reply.trace?.calls"><summary>工具调用 {{turn.reply.trace.calls.length}} 次 · {{turn.reply.trace.ms}} ms</summary>
          <p v-for="(c,j) in turn.reply.trace.calls" :key="j">{{c.name}} · {{c.status}} · {{c.ms}} ms</p>
        </details>
      </div>
      <div v-else-if="turn.error" class="error">{{turn.error}} <button class="small" @click="send(turn.question)">重试</button></div>
      <p v-else>正在查询最新计划…</p>
    </template>
    <div ref="bottom" class="stack prompt-area">
      <div v-if="thread.length && !waiting" class="row wrapline">
        <button class="small outline" v-for="q in follow" :key="q" @click="send(q)">{{q}}</button>
        <button class="small outline" @click="send(thread.at(-1).question)">再查一次</button>
      </div>
      <label v-if="actor" class="check"><input type="checkbox" v-model="consent" :disabled="waiting">允许本次对话只读查询我的次卡</label>
      <button v-else class="plain" @click="show('account')"><ShieldCheck/>登录后可授权查询本人次卡</button>
      <form class="row composer" @submit.prevent="send(draft)">
        <textarea rows="2" maxlength="500" v-model="draft" placeholder="输入想去的城市、时间和偏好" @keydown.enter.exact.prevent="!$event.isComposing&&send(draft)"></textarea>
        <button class="lime" aria-label="发送" :disabled="waiting||!draft.trim()"><ArrowUp/></button>
      </form>
    </div>
  </section>
</template>

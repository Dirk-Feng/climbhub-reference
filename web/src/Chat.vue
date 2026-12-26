<script setup lang="ts">
import {computed,nextTick,onActivated,ref} from 'vue'
import {ArrowUp,ArrowUpRight,ChevronRight,Clock3,History,LoaderCircle,Plus,RefreshCw,ShieldCheck,Sparkles,Trash2} from '@lucide/vue'
import {actor,dialog,show} from './hub'
import GymArt from './GymArt.vue'
import Modal from './Modal.vue'
import Trace from './agent/Trace.vue'
import {useThreads} from './agent/threads'
import type {Reply} from './agent/stream'

const emit=defineEmits<{visit:[id:number,when:{at?:string,until?:string}]}>()
const sample='我在杭州，抱石 V3，明天下午想练静态平衡，预算 100 元以内，最近换过线更好。只推荐一家。'
const follow=['如果只去我现有次卡能用的馆呢？','那改到后天同一时间呢？','必须有停车场。','取消预算限制。','清空条件']
const {sessions,active,draft,waiting,strategy,start,switchTo,remove,send,setConsent}=useThreads()
const bottom=ref<HTMLElement>()
const latest=computed(()=>active.value.turns.at(-1))
function visit(id:number,r:Reply){emit('visit',id,{at:r.trace.at,until:r.trace.until})}
function focusLast(){
  nextTick(()=>bottom.value?.scrollIntoView({block:'nearest'}))
}
async function ask(message:string){
  const operation=send(message)
  focusLast()
  await operation
  focusLast()
}
function activate(id:string){
  switchTo(id)
  show('')
  focusLast()
}
onActivated(()=>{if(latest.value)focusLast()})
</script>

<template>
  <section class="chat-layout">
    <aside class="thread-list sheet stack">
      <div class="row spread">
        <h2><History/>本次对话</h2>
        <button class="icon" aria-label="开启空白对话" :disabled="waiting" @click="start"><Plus/></button>
      </div>
      <div v-for="(s,i) in sessions" :key="s.key" class="thread row" :class="{selected:s.key===active.key}">
        <button class="plain" :disabled="waiting" @click="activate(s.key)">
          <span>{{s.turns[0]?.question||'新对话 '+(sessions.length-i)}}</span>
        </button>
        <button class="icon" aria-label="删除对话" :disabled="waiting" @click="remove(s)"><Trash2/></button>
      </div>
      <small>仅本页临时保存，闲置 20 分钟后过期。切换对话会撤销已勾选的次卡授权。</small>
      <div v-if="latest?.reply?.conditions.length" class="divided stack">
        <b>当前找馆条件</b>
        <div class="row wrapline">
          <span v-for="v in latest.reply.conditions" :key="v" class="tag">{{v}}</span>
        </div>
        <button class="outline small" @click="ask('清空条件')">仅清空找馆条件</button>
      </div>
    </aside>
    <div class="chat stack">
      <div class="row spread wrapline">
        <h1><Sparkles/>找馆助手</h1>
        <div class="row">
          <button class="small outline mobile-history" @click="show('threads')" :disabled="waiting"><History/>历史</button>
          <button class="small outline" :disabled="waiting" @click="start"><Plus/>新对话</button>
        </div>
      </div>
      <div v-if="!active.turns.length" class="welcome stack">
        <div class="eyebrow"><span class="beam"></span> CLIMBHUB GUIDE</div>
        <h2>这次，想怎么爬？</h2>
        <p>说说城市、时间和偏好，我来核对开放计划、票价与近期换线。只读查询，不会代下单。</p>
        <button class="suggest" @click="ask(sample)">{{sample}}<ArrowUpRight/></button>
        <div class="row wrapline">
          <button v-for="q in ['杭州明天下午抱石两小时','杭州，明天下午必须有停车场']" :key="q"
            class="outline small" @click="ask(q)">{{q}}</button>
        </div>
        <small>默认离线模拟模型，连接真实演示业务。每次回答标明实际模式。请勿输入敏感信息。</small>
      </div>
      <template v-for="(turn,i) in active.turns" :key="active.key+'-'+i">
        <div class="question">{{turn.question}}</div>
        <div class="answer sheet stack" v-if="turn.reply">
          <div class="row spread wrapline">
            <small><Sparkles/>{{turn.reply.mode==='offline'?'离线模拟模型':'真实模型'}} · 只读查询</small>
            <small v-if="turn!==latest">历史答复</small>
          </div>
          <button v-for="card in turn.reply.candidates.filter(c=>c.id===turn.reply?.shopId)" :key="card.id" class="jump outline"
              @click="visit(card.id,turn.reply)">
              <GymArt :id="card.id"/>
              <span>
                <b>{{card.name}}</b>
                <small>{{card.sport}} · {{card.wall}}</small>
                <small><Clock3/>{{card.hours?.join(' / ')||'营业时段待确认'}}</small>
                <small><strong>{{card.price!=null?'¥'+card.price+' 起':'票价未知'}}</strong> · 距参考点 {{card.distanceKm}} km</small>
              </span>
              <ChevronRight/>
          </button>
          <div class="pre">{{turn.reply.answer}}</div>
          <template v-if="turn.reply.shopId">
            <details v-if="turn.reply.candidates.length>1">
              <summary>其他符合条件的候选 · {{turn.reply.candidates.length-1}} 家</summary>
              <button v-for="card in turn.reply.candidates.slice(1)" :key="card.id" class="secondary plain"
                @click="visit(card.id,turn.reply)">
                <span>{{card.name}} <small>{{card.sport}} · {{card.wall}} · {{card.hours?.join(' / ')||'营业时段待确认'}}</small>
                  <small>{{card.price!=null?'¥'+card.price+' 起':'票价未知'}} · {{card.reason}}</small></span><ChevronRight/>
              </button>
            </details>
          </template>
          <Trace :trace="turn.reply.trace" :conditions="turn.reply.conditions" :stages="turn.stages"/>
        </div>
        <div v-else-if="turn.error" class="error stack">
          {{turn.error}}
          <button v-if="turn.expired" class="small" @click="start">清空条件，开启新对话</button>
          <button v-else class="small" @click="ask(turn.question)" :disabled="waiting">重试</button>
        </div>
        <div v-else class="live" role="status" aria-live="polite">
          <div class="row"><LoaderCircle class="spin"/>{{turn.stages.at(-1)||'正在连接只读助手'}}…</div>
          <small v-if="turn.stages.length>1">{{turn.stages.slice(-4,-1).join(' › ')}}</small>
        </div>
      </template>
      <div ref="bottom" class="stack prompt-area">
        <div v-if="latest&&!waiting" class="quick row">
          <button class="small outline" @click="ask(latest.question)"><RefreshCw/>再查一次</button>
          <button class="small outline" v-for="q in follow" :key="q" @click="ask(q)">{{q}}</button>
        </div>
        <div v-if="latest?.reply?.conditions.length" class="quick mobile-conditions row">
          <span v-for="v in latest.reply.conditions" :key="v" class="tag">{{v}}</span>
        </div>
        <div class="row spread wrapline">
          <label v-if="actor" class="check"><input type="checkbox" :checked="active.consent"
            @change="setConsent(($event.target as HTMLInputElement).checked)" :disabled="waiting">允许本次对话只读查询我的次卡</label>
          <button v-else class="plain small" @click="show('account')"><ShieldCheck/>登录后可授权查询本人次卡</button>
          <select class="strategy" v-model="strategy" aria-label="工具发现方式" :disabled="waiting">
            <option value="dynamic">动态工具</option><option value="full">全量工具</option>
          </select>
        </div>
        <small role="status" class="consent-hint" v-if="actor&&active.revoked&&!active.consent">
          <ShieldCheck/>已停止读取次卡。重新勾选后再次提问即可授权。
        </small>
        <form class="row composer" @submit.prevent="ask(draft)">
          <textarea rows="2" maxlength="500" v-model="draft" aria-label="找馆需求" :placeholder="latest?'继续提问，或直接修改条件…':'输入城市、时间和训练偏好…'"
            @keydown.enter.exact.prevent="!$event.isComposing&&ask(draft)"></textarea>
          <button class="lime" aria-label="发送" :disabled="waiting||!draft.trim()"><ArrowUp/></button>
        </form>
      </div>
    </div>
  </section>
  <Modal v-if="dialog==='threads'" heading="本次对话">
    <div class="stack">
      <div v-for="(s,i) in sessions" :key="s.key" class="thread row" :class="{selected:s.key===active.key}">
        <button class="plain" @click="activate(s.key)"><span>{{s.turns[0]?.question||'新对话 '+(sessions.length-i)}}</span></button>
        <button class="icon" aria-label="删除对话" @click="remove(s)"><Trash2/></button>
      </div>
      <small>仅本页临时保存，闲置 20 分钟后过期。切换对话会撤销已勾选的次卡授权。</small>
    </div>
  </Modal>
</template>
<style scoped>
.chat-layout {display:grid;grid-template-columns:250px minmax(0,720px);gap:35px;max-width:1005px;margin:8px auto}
.thread-list {position:sticky;top:20px;align-self:start;gap:9px}
.thread-list h2 {font-size:17px}
.thread-list small {margin-top:10px}
.thread {padding:5px 8px;border-radius:11px;gap:5px}
.thread.selected {background:#ecf5e4}
.thread .plain {flex:1;font-weight:500;font-size:14px;padding-block:8px;justify-content:flex-start}
.thread .plain span {overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.thread .icon {height:27px;width:27px;color:var(--muted)}
.thread .icon svg {width:15px}
.welcome {border-radius:22px;background:repeating-radial-gradient(ellipse at 132% 80%,transparent 0 21px,#ffffff09 22px 23px),#153a32;color:white;padding:28px}
.welcome p,.welcome small {color:#d3e5da}
.welcome p {max-width:31em}
.welcome .outline {background:#ffffff0c;color:white;border-color:#ffffff40;white-space:normal}
.welcome .outline:not(:disabled):hover {background:#ffffff26}
.welcome h2 {font-size:26px}
.welcome .suggest {background:var(--bright);border-radius:15px;line-height:1.75;justify-content:space-between}
.chat .answer {width:100%;max-width:100%}
.live {color:var(--teal)}
.prompt-area {gap:9px}
.consent-hint {color:var(--teal);line-height:1.65}
.quick {overflow:auto;scrollbar-width:thin;padding-bottom:4px}
.quick button {flex:none}
.strategy {font-size:12px;width:auto;color:var(--muted);padding:4px;min-height:32px}
.chat .jump {width:100%;padding:10px;text-align:left;white-space:normal;background:#f1f7ef;border-radius:14px;border-color:#dcead9}
.chat .jump:hover {background:#e9f5db}
.chat .jump span {flex:1}
.chat .jump svg.gym-art {width:138px;height:96px}
.jump strong {font-size:14px;color:var(--teal)}
.jump small svg {height:13px;width:13px;margin-right:3px}
.jump small {color:#485d54}
.chat .answer .pre {font-size:15px}
.jump b {display:block;font-size:16px}
.jump small,.secondary small {display:block;font-size:12px;font-weight:400;line-height:1.55}
.secondary {margin:12px 0;white-space:normal;width:100%;justify-content:space-between}
@media(max-width:850px){
 .chat-layout {grid-template-columns:minmax(0,1fr);max-width:700px}
 .welcome {padding:17px}
 .welcome h2 {font-size:22px}
 .thread-list {display:none}
 .chat .jump svg.gym-art {width:76px;height:88px}
 .prompt-area .check {font-size:13px}
 .chat .answer .pre {font-size:14px}
 .quick {scrollbar-width:none}
}
@media(min-width:851px){.mobile-history,.mobile-conditions{display:none}}
</style>

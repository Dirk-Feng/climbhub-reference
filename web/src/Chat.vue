<script setup lang="ts">
import {computed,nextTick,onActivated,onDeactivated,ref,watch} from 'vue'
import {
  ArrowUp,ChartNoAxesColumn,History,LoaderCircle,Plus,RefreshCw,ShieldCheck,
  SlidersHorizontal,Sparkles,Square,SquarePen
} from '@lucide/vue'
import {actor,clock,dialog,show,time} from './hub'
import Modal from './Modal.vue'
import Answer from './agent/Answer.vue'
import Adjust,{type Edit} from './agent/Adjust.vue'
import Ideas from './agent/Ideas.vue'
import Preferences from './agent/Preferences.vue'
import Source from './agent/Source.vue'
import Threads from './agent/History.vue'
import {useThreads} from './agent/threads'
import {strategies,type Citation,type Reply,type Preferences as Profile} from './agent/stream'

const emit=defineEmits<{visit:[id:number,when:{at?:string,until?:string}]}>()
const {sessions,selected,active,draft,waiting,strategy,start,switchTo,remove,send,setConsent,cancel,chooseVersion}=useThreads()
const classic=computed(()=>active.value.version===1)
const tools=computed(()=>classic.value?{dynamic:strategies.dynamic,full:strategies.full}:strategies)
function changeVersion(event:Event) {
  const select=event.target as HTMLSelectElement
  chooseVersion(select.value==='1'?1:2)
  select.value=String(active.value.version)
}
const input=ref<HTMLTextAreaElement>()
const lastTurn=ref<HTMLElement>()
const latest=computed(()=>active.value.turns.at(-1))
const reply=computed(()=>latest.value?.reply)
const follow=computed(()=>{
  const result=reply.value
  if(!result)return []
  if(classic.value)return ['如果只去我现有次卡能用的馆呢？','那改到后天同一时间呢？','必须有停车场。','取消预算限制。']
  const {task,constraints,status}=result.trace
  const inPlan=task==='plan'
  const venue=task==='joint'||task==='search'
  const questions=new Map<string,string>()
  const add=(text:string)=>{
    const intent=text.replace(/[。？！]$/,'')
    if(!['再查一次','重新核对计划','重新规划','调整条件'].includes(intent))questions.set(intent,text)
  }
  if(venue||inPlan){
    if(constraints?.payment&&constraints.payment!=='off')add('取消用卡条件')
    if(status==='denied')return [...questions.values()]
    if(result.plan?.budget!=null||constraints?.budget!=null)add('取消预算限制')
    if(venue){
      add('必须有停车场')
      if(status==='ok'&&result.shopId)add('那改到后天同一时间呢？')
    }
  }
  for(const text of result.followUps||[])add(text)
  return [...questions.values()]
})
const edit=ref<Edit>()
const proposal=ref<Partial<Profile>|null>()
const reference=ref<{source:Citation,claim:string,reply:Reply}>()
function cite(reply:Reply,source:Citation,claim:string){
  reference.value={source,claim,reply}
  show('source')
}
function adjust(change:Edit){
  edit.value=change
  show('adjust')
}
function preferences(suggestion?:Partial<Profile>|null){
  proposal.value=suggestion
  show('guide-preferences')
}
function jumpToTurn(){
  nextTick(()=>{
    if(lastTurn.value?.isConnected)lastTurn.value.scrollIntoView({block:'start'})
  })
}
async function ask(message:string){
  if(waiting.value||!message.trim())return
  if(dialog.value==='adjust')show('')
  const next=send(message)
  jumpToTurn()
  await next
  jumpToTurn()
}
function compose(){
  input.value?.focus({preventScroll:true})
  input.value?.scrollIntoView({block:'center'})
}
watch(dialog,name=>{if(name!=='source')reference.value=undefined})
function activate(id:string){
  switchTo(id)
  show('')
  jumpToTurn()
}
function newThread(){
  start()
  window.scrollTo({top:0})
}
function enter(e:KeyboardEvent){
  if(e.isComposing||e.keyCode===229)return
  e.preventDefault()
  ask(draft.value)
}
watch(draft,()=>nextTick(()=>{
  if(input.value){
    input.value.style.height='auto'
    input.value.style.height=Math.min(input.value.scrollHeight+2,142)+'px'
  }
}))
let savedScroll=0
function visit(id:number,when:{at?:string,until?:string}){
  savedScroll=window.scrollY
  emit('visit',id,when)
}
onActivated(()=>{
  if(savedScroll)window.scrollTo({top:savedScroll,behavior:'instant'})
  else if(latest.value)jumpToTurn()
})
onDeactivated(()=>{if(!location.hash.startsWith('#shop/'))savedScroll=0})
</script>

<template>
  <section class="copilot">
    <aside class="sheet">
      <h2><Sparkles/>攀岩助手</h2>
      <button class="create" :disabled="waiting" @click="newThread"><Plus/>新对话</button>
      <Threads :sessions="sessions" :selected="selected" :waiting="waiting"
        @switch="activate" @remove="remove" @preferences="preferences()"/>
      <div v-if="reply?.conditions.length" class="filters">
        <div class="row spread">
          <b>本轮条件</b>
          <button class="plain small" :disabled="waiting" @click="ask('清空条件')">清空</button>
        </div>
        <div class="row wrapline">
          <span v-for="v in reply.conditions" :key="v" class="tag">{{v}}</span>
        </div>
      </div>
    </aside>
    <section class="column">
      <header class="mobile-head row spread">
        <button class="plain" aria-label="历史" :disabled="waiting" @click="show('threads')"><History/>历史</button>
        <div class="row">
          <button class="plain" :disabled="waiting" @click="preferences()"><SlidersHorizontal/>偏好</button>
          <button class="small" :disabled="waiting" @click="newThread"><Plus/>新对话</button>
        </div>
      </header>
      <header v-if="!latest" class="welcome">
        <div class="eyebrow"><span class="beam"></span>CLIMBHUB COPILOT</div>
        <h1>今天，<span>想怎么爬？</span></h1>
        <p>{{classic?'核对营业、墙区、价格和本人次卡。':'拆解动作，挑选岩馆，安排一周训练。'}}</p>
      </header>
      <div v-for="(turn,i) in active.turns" :key="active.key+'-'+i" class="turn"
        :ref="el=>{if(turn===latest)lastTurn=el as HTMLElement}">
        <div class="question">{{turn.question}}</div>
        <Answer v-if="turn.reply" :reply="turn.reply" :stages="turn.stages" :latest="turn===latest"
          :prior="active.turns[i-1]?.reply" @compose="compose"
          @visit="visit" @adjust="adjust" @cite="(c,t)=>cite(turn.reply!,c,t)" @review="preferences(turn.reply.suggestedProfile)"/>
        <div v-else-if="turn.error" class="error row spread wrapline" role="alert">
          {{turn.error}}
          <button v-if="turn.expired" class="small" @click="newThread">清空条件，开启新对话</button>
          <button v-else class="small" @click="ask(turn.question)" :disabled="waiting">重试</button>
        </div>
        <div v-else class="live" role="status" aria-live="polite">
          <div class="row"><LoaderCircle class="spin"/>{{turn.stages.at(-1)||'正在连接只读助手'}}…</div>
          <small v-if="turn.stages.length>1">{{turn.stages.slice(-4,-1).join(' › ')}}</small>
        </div>
      </div>
      <div v-if="reply?.conditions.length" class="quick mobile-conditions row">
        <span v-for="v in reply.conditions" :key="v" class="tag">{{v}}</span>
      </div>
      <div v-if="latest&&!waiting" class="quick row">
        <button class="small outline" @click="ask(reply?.trace.task==='plan'?'重新规划':latest.question)">
          <RefreshCw/>{{reply?.trace.task==='plan'?'重新规划':'再查一次'}}
        </button>
        <button v-if="!classic&&reply&&['search','joint','plan'].includes(reply.trace.task||'search')" class="small outline"
          @click="adjust({field:reply.trace.task==='plan'?'budget':'when'})"><SquarePen/>调整条件</button>
        <button class="small outline" v-for="q in follow" :key="q" @click="ask(q)">{{q}}</button>
        <button v-if="reply?.conditions.length" class="small outline mobile-clear" @click="ask('清空条件')">清空条件</button>
      </div>
      <div class="prompt-area">
        <form class="editor" @submit.prevent="ask(draft)">
          <div class="row mode">
            <select :value="active.version" aria-label="助手版本" :disabled="waiting" @change="changeVersion">
              <option value="2">V2 · 攀岩助手</option>
              <option value="1">V1 · 找馆</option>
            </select>
            <small>{{latest?'切换版本将开启新对话':classic?'仅找馆与次卡查询':'找馆、知识与训练计划'}}</small>
          </div>
          <textarea rows="2" maxlength="500" ref="input" v-model="draft" aria-label="找馆需求"
            :placeholder="latest?'继续提问，或直接修改条件…':'说说训练目标、时间或预算…'"
            @keydown.enter.exact="enter"></textarea>
          <div class="row spread">
            <label v-if="actor" class="check"><input type="checkbox" :checked="active.consent"
              @change="setConsent(($event.target as HTMLInputElement).checked)" :disabled="waiting">
              <span>允许<span class="long">本次对话只读</span>查询我的票卡</span>
            </label>
            <button v-else type="button" class="plain small login" aria-label="登录后可授权查询本人次卡"
              @click="show('account')"><ShieldCheck/><span>登录后<span class="long">可</span>授权查<span class="long">询本人</span>票卡</span></button>
            <div class="row tools">
              <select v-model="strategy" aria-label="工具发现方式" :disabled="waiting">
                <option v-for="(label,key) in tools" :key="key" :value="key">{{label}}</option>
              </select>
              <button v-if="waiting" type="button" class="stop" aria-label="停止回答" @click="cancel"><Square/></button>
              <button v-else type="submit" class="lime" aria-label="发送" :disabled="!draft.trim()"><ArrowUp/></button>
            </div>
          </div>
        </form>
        <small role="status" class="consent-hint" v-if="actor&&active.revoked&&!active.consent">
          <ShieldCheck/>已停止读取次卡。重新勾选后再次提问即可授权。
        </small>
      </div>
      <template v-if="!latest">
        <div class="caption-line row spread wrapline">
          <small>默认离线规则 · 只读查询，请勿输入敏感信息</small>
          <small>{{clock.fixed?'固定':''}}北京时间 {{time(clock.now)}}</small>
        </div>
        <Ideas :classic="classic" :consent="active.consent" @ask="ask"/>
        <a class="mobile-arena" href="#arena"><ChartNoAxesColumn/>评测看板</a>
      </template>
    </section>
  </section>
  <Modal v-if="dialog==='threads'" heading="对话记录">
    <Threads :sessions="sessions" :selected="selected" :waiting="waiting"
      @switch="activate" @remove="remove" @preferences="preferences()"/>
  </Modal>
  <Preferences v-if="dialog==='guide-preferences'" :proposal="proposal"/>
  <Source v-if="dialog==='source'&&reference" v-bind="reference"/>
  <Adjust v-if="dialog==='adjust'&&edit&&reply" :edit="edit" :reply="reply" :consent="active.consent" @ask="ask"/>
</template>
<style scoped>
.copilot {display:grid;grid-template-columns:248px minmax(0,1fr);gap:32px;align-items:start}
.copilot aside {position:sticky;top:20px;padding:22px 19px 14px;max-height:calc(100dvh - 40px);overflow:auto}
.copilot aside h2 {font-size:20px;display:flex;align-items:center;gap:3px}
.copilot aside h2 svg {width:22px;height:22px}
.create {background:#153c32;margin:19px 0 25px;width:100%}
.filters {font-size:14px;padding-top:11px;border-top:1px solid var(--line);margin:12px 0 5px}
.filters .row:first-child {margin-bottom:10px}
.filters button {color:var(--teal);font-weight:500}
.filters .tag {max-width:100%;flex-shrink:1}
.column {min-width:0}
.welcome {border-radius:22px;color:white;padding:clamp(31px,4.15vw,56px) 5%;
  background:url(/ascent.svg) right center/auto 100% no-repeat,#10392f;isolation:isolate;position:relative;overflow:hidden}
.welcome::after {content:'';inset:0 44% 0 0;position:absolute;z-index:-1;opacity:.13;
  background:repeating-radial-gradient(ellipse at 38% -85%,transparent 0 10px,#b3ecd0 11px,transparent 12px 21px);
  mask-image:linear-gradient(110deg,#080808,transparent 93%)}
.welcome h1 {font-size:clamp(32px,3.35vw,47px);letter-spacing:-.06em;margin:14px 0 12px;text-wrap:initial}
.welcome h1 span {color:var(--bright)}
.welcome p {font-size:15px;color:#deeee6}
.welcome .eyebrow {font-size:11px;letter-spacing:2.1px}
.turn {scroll-margin-top:16px}
.turn+.turn {margin-top:27px}
.question {max-width:86%;width:fit-content;padding:13px 18px;background:#163c32;color:white;border-radius:17px 17px 4px 17px;margin:0 0 15px auto;line-height:1.7;white-space:pre-line}
.live {padding:18px;color:var(--teal)}
.quick {overflow:auto;scrollbar-width:thin;padding-block:13px 2px;gap:7px}
.quick:not(.mobile-conditions) {flex-wrap:wrap}
.quick button {max-width:100%;white-space:normal;flex:none;font-weight:500;min-height:34px;border-radius:18px}
.quick button:hover {border-color:#acd4b4}
.prompt-area {margin-top:17px}
.editor {padding:15px 16px 12px 19px;border-radius:18px;border:1px solid #c9d8ce;background:white;box-shadow:0 4px 16px #1e54350a}
.editor:focus-within {border-color:#6da990;box-shadow:0 0 0 3px #27876012}
.editor textarea {border:0;resize:none;padding:3px 0;font-size:16px;min-height:58px;box-shadow:none;line-height:1.55}
.editor textarea::placeholder {color:#7c8980}
.editor .mode {margin-bottom:7px}
.mode small {font-size:12px}
.editor .login,.editor label {color:#486053;font-size:13px;font-weight:500;gap:7px}
.editor .login svg {color:var(--teal);width:18px;height:18px}
.editor select {font-size:13px;border:none;color:#56685e;padding:5px;background:#f5f7f4;width:auto;min-height:32px}
.tools button {min-height:40px;width:40px;border-radius:50%;padding:0}
.tools button svg {width:21px;height:21px;stroke-width:2.5}
.tools .stop svg {width:16px;height:16px;fill:currentColor}
.tools .lime:disabled {opacity:.8;color:#496037}
.consent-hint {display:block;color:var(--teal);margin-top:6px}
.caption-line {margin:10px 3px 25px}
.caption-line small {font-size:12px}
@media(min-width:881px){
  .mobile-head,.mobile-conditions,.mobile-clear,.mobile-arena {display:none}
}
@media(max-width:1100px) and (min-width:881px){
  .copilot {grid-template-columns:218px minmax(0,1fr);gap:23px}
  .welcome {padding-block:36px;background-position:calc(100% + 40px) center}
  .welcome p {font-size:14px}
}
@media(max-width:880px){
  .copilot {display:block;max-width:760px;margin:auto}
  .copilot aside {display:none}
  .mobile-head {margin-bottom:14px}
  .mobile-head .plain {font-weight:500;font-size:14px;color:#365545;gap:5px;min-height:36px}
  .mobile-head .plain svg,.mobile-arena svg {width:17px;height:17px}
  .mobile-head>div {gap:16px}
  .mobile-arena {display:flex;align-items:center;justify-content:center;font-size:13px;color:var(--muted);gap:6px;margin-top:19px}
}
@media(max-width:680px) {
  .welcome {border-radius:17px;background-position:calc(100% + 42px) center;padding:26px 20px}
  .welcome h1 {font-size:29px;margin:10px 0 6px}
  .welcome p {font-size:13px}
  .welcome .eyebrow {font-size:9px;letter-spacing:1.5px}
  .caption-line {margin:9px 0 14px}
  .caption-line small {font-size:11px}
  .caption-line small+small {display:none}
  .prompt-area {margin-top:13px}
  .editor {padding:10px 11px 9px 14px;border-radius:15px}
  .editor textarea {min-height:54px}
  .editor select {font-size:12px;padding:3px;min-height:30px}
  .editor .login,.editor label {font-size:13px}
  .tools {gap:6px}
  .tools button {width:36px;min-height:36px}
  .question {margin-bottom:11px;padding:11px 14px}
  .quick {scrollbar-width:none}
}
@media(max-width:520px) {
  .welcome {padding:22px 16px;background-position:calc(100% + 50px) center}
  .welcome h1 {font-size:clamp(24px,6.2vw,29px)}
  .welcome p {max-width:12em;line-height:1.6}
  .welcome::before {content:'';position:absolute;inset:0;background:linear-gradient(90deg,#10392f 14%,#10392fba 44%,transparent 67%);z-index:-1}
  .long {display:none}
}
@media(max-width:370px) {
  .welcome {background-position:calc(100% + 61px) center}
  .welcome h1 {font-size:22px}
  .editor .login,.editor label {font-size:12px;gap:4px}
  .editor>div {gap:4px}
  .editor .login svg {display:none}
}
</style>

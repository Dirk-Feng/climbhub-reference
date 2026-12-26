<script setup>
import {computed,ref,watch} from 'vue'
import {
  Users, ChartNoAxesCombined, CalendarClock, Ticket, KeyRound, Store, BadgeCheck,
  LogOut, ShieldCheck, Building2, MessagesSquare, ScrollText, ArrowRight, RefreshCw
} from 'lucide-vue-next'
import {actor,api,area,busy,clearUser,clock,dialog,go,issue,login,logout,page,roles,show,submit,time,title,useQuery} from './hub'
import Modal from './Modal.vue'
import QueryState from './QueryState.vue'
import Platform from './Platform.vue'
import Desk from './Desk.vue'
import Management from './Management.vue'
import './admin.css'

const governance=area==='platform'
const labels=governance ? [
  ['orgs','经营主体',Building2],['shops','岩馆档案',Store],['reviews','评价治理',MessagesSquare],['audit','审计日志',ScrollText]
] : [
  ['desk','会员核销',BadgeCheck],['ledger','销售与到店',ChartNoAxesCombined],['schedule','营业与换线',CalendarClock],
  ['products','票卡管理',Ticket],['profile','门店资料',Store],['team','人员与授权',Users]
]
const nav=computed(()=>labels.filter(([id])=>id!=='team'||actor.value?.role==='OWNER'))
const current=computed(()=>nav.value.find(([id])=>id===page.value)||nav.value[0])
const examples=governance?['platform']:['owner1','owner2','shop1','shop2','shop3','shop4']
const username=ref(examples[0]),password=ref(''),oldPassword=ref(''),newPassword=ref('')
const loggedIn=computed(()=>!!actor.value && !actor.value.mustChange)
const id=ref(0)
const {data:shops,reload,error,loading}=useQuery(loggedIn,()=>loggedIn.value&&!governance?api('/manage/shops'):null)
const shop=computed(()=>shops.value?.find(s=>s.id===id.value)||shops.value?.[0])
const demoPassword='Climb123!'
watch(shop,s=>{if(s) id.value=s.id})
watch(page,()=>show(''))
watch(actor,()=>{show('');password.value='';id.value=0})
watch(dialog,()=>{oldPassword.value='';newPassword.value=''})
function enter() {
  submit(()=>login({username:username.value,password:password.value}))
}
function update() {
  submit(async()=>{
    await api('/password',{oldPassword:oldPassword.value,newPassword:newPassword.value})
    clearUser()
  },'密码已更改，请使用新密码登录')
}
</script>

<template>
  <main v-if="!loggedIn" class="auth">
    <div class="auth-art">
      <div class="logo"><img src="/mark.svg" alt="">ClimbHub</div>
      <h1>让每一次攀爬，<br>都有好体验。</h1>
      <img src="/send.svg" alt="">
    </div>
    <div class="auth-main">
      <form class="stack" @submit.prevent="enter">
        <small><ShieldCheck/>本地演示 · 虚构业务数据</small>
        <h1>{{title}}</h1>
        <label>账号<input required v-model.trim="username" autocomplete="username"></label>
        <label>密码<input type="password" required v-model="password" autocomplete="current-password"></label>
        <button :disabled="busy">登录<ArrowRight/></button>
        <div class="example stack">
          <small>初始演示账号 · 点击填入</small>
          <div class="row wrapline">
            <button v-for="key in examples" type="button" :key="key" class="outline small" @click="username=key;password=demoPassword">{{key}}</button>
          </div>
          <small v-if="!governance">owner 为主体负责人，shop 为固定门店账号。重置后请手动输入新凭证。</small>
        </div>
      </form>
    </div>
  </main>
  <div v-else class="admin">
    <aside>
      <a class="logo" href="#"><img src="/mark.svg" alt="">ClimbHub</a>
      <small>{{title}}</small>
      <nav>
        <a v-for="[key,label,icon] in nav" :key="key" :href="'#'+key" :class="{active:current[0]===key}">
          <component :is="icon"/>{{label}}
        </a>
      </nav>
      <div class="account">
        <div class="row"><span class="avatar">{{actor.name.slice(0,1)}}</span><div><b>{{actor.name}}</b><br><small>{{roles[actor.role]}} · #{{actor.id}}</small></div></div>
        <div class="row spread">
          <button class="plain small" @click="show('password')"><KeyRound/>改密</button>
          <button class="plain small" @click="logout"><LogOut/>退出</button>
        </div>
      </div>
    </aside>
    <div class="body">
      <header class="bar row spread">
        <div class="row">
          <template v-if="governance"><ShieldCheck/><b>平台治理中心</b></template>
          <template v-else><Store/>
            <select v-if="shops?.length" v-model="id" aria-label="当前门店">
              <option v-for="s in shops" :key="s.id" :value="s.id">{{s.name}}</option>
            </select>
            <button class="icon" @click="reload" aria-label="刷新门店"><RefreshCw/></button>
          </template>
        </div>
        <div class="row"><span class="demo">演示数据 · 模拟支付</span><small>北京时间 {{time(clock.now)}}</small></div>
      </header>
      <main>
        <Platform v-if="governance" :view="current[0]" :heading="current[1]" :key="current[0]"/>
        <template v-else>
          <QueryState :loading="loading&&!shops" :error="error" :empty="!shops?.length&&current[0]!=='team'?'暂无可管理门店，请联系平台建馆':''" @retry="reload"/>
          <template v-if="shops && (shop||current[0]==='team')">
            <Desk v-if="['desk','ledger'].includes(current[0])" :key="current[0]+id" :shop="shop" :view="current[0]" :heading="current[1]"/>
            <Management v-else :shop="shop" :shops="shops" :key="current[0]+id" :view="current[0]" :heading="current[1]" @updated="reload"/>
          </template>
        </template>
      </main>
    </div>
  </div>
  <Modal v-if="actor?.mustChange || dialog==='password'" :locked="actor.mustChange" :heading="actor.mustChange?'请先更换临时密码':'修改登录密码'">
    <form class="stack" @submit.prevent="update">
      <p>修改后，该账号的全部会话都会失效，请重新登录。</p>
      <label>当前密码<input v-model="oldPassword" type="password" required autocomplete="current-password"></label>
      <label>新密码<input v-model="newPassword" minlength="8" maxlength="64" type="password" required autocomplete="new-password"></label>
      <button :disabled="busy">保存并重新登录</button>
      <button type="button" v-if="actor.mustChange" class="outline" @click="logout">退出</button>
    </form>
  </Modal>
</template>

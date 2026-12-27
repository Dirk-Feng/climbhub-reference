<script setup>
import {computed,defineAsyncComponent,ref,watch} from 'vue'
import {
  Users, ChartNoAxesCombined, CalendarClock, Ticket, KeyRound, Store, BadgeCheck,
  LogOut, ShieldCheck, Building2, MessagesSquare, ScrollText, ArrowRight, RefreshCw,
  LayoutDashboard, Tag, CreditCard, Receipt, Zap, Activity, AlertTriangle, UserRoundCog
} from '@lucide/vue'
import {actor,api,area,busy,clearUser,clock,dialog,login,logout,page,roles,show,submit,time,title,useQuery} from './hub'
import {platformRoute} from './routes'
import Modal from './Modal.vue'
import QueryState from './QueryState.vue'
import Platform from './Platform.vue'
import Desk from './Desk.vue'
import Management from './Management.vue'
import './admin.css'

const Analytics=defineAsyncComponent(()=>import('./workspace/Analytics.vue'))
const Products=defineAsyncComponent(()=>import('./workspace/Products.vue'))
const Campaigns=defineAsyncComponent(()=>import('./workspace/Campaigns.vue'))
const Operations=defineAsyncComponent(()=>import('./workspace/Operations.vue'))
const Identities=defineAsyncComponent(()=>import('./workspace/Identities.vue'))
const Transactions=defineAsyncComponent(()=>import('./workspace/Transactions.vue'))
const governance=area==='platform'
const labels=governance ? [
  ['orgs','经营主体',Building2],['overview','平台统计',LayoutDashboard],['brands','品牌关系',Tag],
  ['shops','岩馆档案',Store],['accounts','账号与权限',UserRoundCog],['market','商城治理',CreditCard],
  ['transactions','模拟交易',Receipt],['reviews','评价治理',MessagesSquare],['exceptions','异常记录',AlertTriangle],
  ['operations','消息与运行监控',Activity],['audit','审计日志',ScrollText]
] : [
  ['desk','会员核销',BadgeCheck],['overview','经营概览',LayoutDashboard],['ledger','销售与到店',ChartNoAxesCombined],
  ['products','票卡管理',Ticket],['campaigns','限时抢购',Zap],['schedule','营业与换线',CalendarClock],
  ['profile','门店资料',Store],['team','人员与授权',Users],['exceptions','异常记录',AlertTriangle]
]
const nav=computed(()=>labels.filter(([id])=>id!=='team'||actor.value?.role==='OWNER'))
const current=computed(()=>nav.value.find(([id])=>id===(governance?platformRoute.value.view:page.value))||nav.value[0])
const examples=governance?['platform']:['owner1','owner2','shop1','shop2','shop3','shop4']
const username=ref(examples[0]),password=ref(''),oldPassword=ref(''),newPassword=ref('')
const loggedIn=computed(()=>!!actor.value && !actor.value.mustChange)
const id=ref(0)
const {data:shops,reload,error,loading}=useQuery(actor,()=>loggedIn.value&&!governance?api('/manage/shops'):null)
const shop=computed(()=>shops.value?.find(s=>s.id===id.value)||shops.value?.[0])
const demoPassword='Climb123!'
watch(shop,s=>{if(s) id.value=s.id})
watch([page,id],()=>show(''))
watch(actor,()=>{
  show('')
  password.value=oldPassword.value=newPassword.value=''
  id.value=0
},{flush:'sync'})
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
      <form class="stack" aria-label="管理端登录" @submit.prevent="enter">
        <small><ShieldCheck/>本地演示 · 虚构业务数据</small>
        <h1>{{title}}</h1>
        <label>账号<input required v-model.trim="username" autocomplete="username"></label>
        <label>密码<input type="password" required v-model="password" autocomplete="current-password"></label>
        <button aria-label="登录" :disabled="busy">登录<ArrowRight aria-hidden="true"/></button>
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
  <div v-else class="admin" :key="actor.id">
    <aside>
      <a class="logo" href="#"><img src="/mark.svg" alt="">ClimbHub</a>
      <small>{{title}}</small>
      <nav>
        <a v-for="[key,label,icon] in nav" :key="key" :href="'#'+key" :class="{active:current[0]===key}"
           :aria-current="current[0]===key?'page':undefined">
          <component :is="icon"/>{{label}}
        </a>
      </nav>
      <div class="account">
        <div class="row"><span class="avatar">{{actor.name.slice(0,1)}}</span><div><b>{{actor.name}}</b><br><small>{{roles[actor.role]}} · #{{actor.id}}</small></div></div>
        <div class="row spread">
          <button class="plain small" @click="show('password')"><KeyRound/>改密</button>
          <button class="plain small" @click="logout" :disabled="busy"><LogOut/>退出</button>
        </div>
      </div>
    </aside>
    <div class="body">
      <header class="bar row spread">
        <div class="row">
          <template v-if="governance"><ShieldCheck/><b>平台治理中心</b><span class="trail">/　{{current[1]}}</span></template>
          <template v-else><Store/>
            <select v-if="shops?.length" :disabled="busy" v-model="id" aria-label="当前门店">
              <option v-for="s in shops" :key="s.id" :value="s.id">{{s.name}} · #{{s.id}}</option>
            </select>
            <button class="icon" @click="reload" aria-label="刷新门店"><RefreshCw/></button>
          </template>
        </div>
        <div class="row"><span class="demo">演示数据 · 模拟支付</span><small>北京时间 {{time(clock.now)}}</small></div>
      </header>
      <main>
        <Analytics v-if="['overview','exceptions'].includes(current[0])&&(governance||shop)"
          :key="current[0]+id" :shop-id="shop?.id" :exceptions-only="current[0]==='exceptions'"/>
        <Operations v-else-if="governance&&current[0]==='operations'" :key="page" :order-id="platformRoute.id"/>
        <Identities v-else-if="governance&&['accounts','brands'].includes(current[0])" :key="page"
          :brands="current[0]==='brands'" :account-id="platformRoute.id"/>
        <Transactions v-else-if="governance&&['transactions','market'].includes(current[0])" :key="page"
          :orders="current[0]==='transactions'" :initial-shop="platformRoute.scope==='shop'?platformRoute.id:undefined"
          :initial-order="platformRoute.scope==='order'?platformRoute.id:undefined"/>
        <Platform v-else-if="governance" :view="current[0]" :heading="current[1]" :key="page"
          :scope="platformRoute.scope" :target="platformRoute.id"/>
        <template v-else>
          <QueryState :loading="loading&&!shops" :error="error" :empty="!shops?.length&&current[0]!=='team'?'暂无可管理门店，请联系平台建馆':''" @retry="reload"/>
          <template v-if="shops && (shop||current[0]==='team')">
            <Desk v-if="['desk','ledger'].includes(current[0])" :key="current[0]+id" :shop="shop" :view="current[0]" :heading="current[1]"/>
            <Products v-else-if="current[0]==='products'" :key="id" :shop-id="shop.id"/>
            <Campaigns v-else-if="current[0]==='campaigns'" :key="id" :shop-id="shop.id"/>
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
      <button type="button" v-if="actor.mustChange" class="outline" @click="logout" :disabled="busy">退出</button>
    </form>
  </Modal>
</template>

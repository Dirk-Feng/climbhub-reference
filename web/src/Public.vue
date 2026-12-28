<script setup lang="ts">
import {computed,defineAsyncComponent,ref,watch} from 'vue'
import {
  ArrowUpRight,Bell,Compass,LogOut,Receipt,ShoppingBag,Sparkles,UserRound,Wallet
} from '@lucide/vue'
import {actor,clock,page,route,show,dialog,submit,login,logout,time} from './hub'
import {pendingOrder,resume} from './market/checkout'
import Checkout from './market/Checkout.vue'
import Modal from './Modal.vue'
import Explore from './Explore.vue'
import './public.css'

const Detail=defineAsyncComponent(()=>import('./Detail.vue'))
const WalletView=defineAsyncComponent(()=>import('./Wallet.vue'))
const Arena=defineAsyncComponent(()=>import('./agent/Arena.vue'))
const Chat=defineAsyncComponent(()=>import('./Chat.vue'))
const Market=defineAsyncComponent(()=>import('./market/Market.vue'))
const OfferDetail=defineAsyncComponent(()=>import('./market/OfferDetail.vue'))
const Orders=defineAsyncComponent(()=>import('./market/Orders.vue'))
const Account=defineAsyncComponent(()=>import('./market/Account.vue'))
const Messages=defineAsyncComponent(()=>import('./market/Messages.vue'))
const tabs=[
  ['','探索岩馆',Compass],['market','票卡商城',ShoppingBag],['chat','找馆助手',Sparkles],
  ['wallet','我的票夹',Wallet],['account','我的',UserRound]
] as const
const active=computed(()=>{
  const name=route.value.name
  if(name==='shop')return ''
  if(name==='arena')return 'chat'
  if(name==='visits')return 'wallet'
  if(name==='campaign'||name==='product')return 'market'
  return ['order','orders','messages'].includes(name)?'account':name
})
const from=ref('')
const timing=ref({})
function visit(id:number,when={}) {
  from.value=page.value
  timing.value=when
  location.hash='shop/'+id
}
watch(page,(next,previous)=>{
  show('')
  if(next.startsWith('shop/') && /^(product|campaign)\//.test(previous)){
    from.value=previous
    timing.value={}
  }
})
const loginAs=(username:string)=>submit(()=>login({username}))
</script>

<template>
  <div class="public">
    <header class="top"><div class="wrap row spread">
      <a class="logo" href="#"><img src="/mark.svg" alt="">ClimbHub <small>演示</small></a>
      <nav>
        <a v-for="[key,label,icon] in tabs" :key="key" :href="'#'+key" :class="{active:active===key}" :aria-current="active===key?'page':undefined">
          <component :is="icon"/>{{label}}
        </a>
      </nav>
      <div class="row">
        <a href="#messages" class="bell" aria-label="消息中心"><Bell/></a>
        <button class="profile" @click="show('account')"><UserRound/>{{actor?.name||'模拟登录'}}</button>
      </div>
    </div></header>
    <main class="wrap">
      <button v-if="actor&&pendingOrder&&dialog!=='checkout'" class="outline resume-payment" @click="resume">有一笔模拟支付待确认 · 查询结果</button>
      <KeepAlive>
        <Explore v-if="!route.name" @visit="visit"/>
        <Chat v-else-if="route.name==='chat'" @visit="visit"/>
        <Market v-else-if="route.name==='market'"/>
      </KeepAlive>
      <Arena v-if="route.name==='arena'"/>
      <Detail v-else-if="route.name==='shop'" :key="page" :id="route.id" :from="from" :timing="timing"/>
      <OfferDetail v-else-if="route.name==='product'||route.name==='campaign'" :key="page" :id="route.id" :promo="route.name==='campaign'"/>
      <WalletView v-else-if="route.name==='wallet'||route.name==='visits'" :key="page" :visits-only="route.name==='visits'"/>
      <template v-else-if="['messages','account','orders','order'].includes(route.name)">
        <section v-if="!actor" class="narrow sheet stack">
          <h2>登录岩友账号</h2><p>使用模拟身份，查看专属票卡、订单和站内消息。</p>
          <button @click="show('account')">选择演示身份</button>
        </section>
        <Account v-else-if="route.name==='account'"/>
        <Messages v-else-if="route.name==='messages'"/>
        <Orders v-else :key="page" :id="route.id"/>
      </template>
    </main>
    <footer class="wrap">虚构演示数据 · 仅模拟支付 · {{clock.fixed?'固定':''}}北京时间 {{time(clock.now)}}</footer>
    <Checkout/>
    <Modal v-if="dialog==='account'" :heading="actor?'演示身份':'选择演示岩友'">
      <div class="stack">
        <template v-if="actor">
          <h3>{{actor.name}} · #{{actor.id}}</h3>
          <a href="#account" class="button" @click="show('')"><UserRound/>个人中心</a>
          <a href="#wallet" class="button outline" @click="show('')"><Wallet/>查看我的票夹</a>
          <a href="#orders" class="button outline" @click="show('')"><Receipt/>查看我的订单</a>
          <button class="outline" @click="show('');logout()"><LogOut/>退出登录</button>
        </template>
        <template v-else>
          <p>受控模拟登录，仅限虚构数据。选择身份进入个人票夹，体验模拟购票与到店评价。</p>
          <button v-for="n in [1,2]" :key="n" class="outline spread" @click="loginAs('user'+n)">
            <UserRound/>岩友 0{{n}} · user{{n}}<ArrowUpRight/>
          </button>
        </template>
      </div>
    </Modal>
  </div>
</template>

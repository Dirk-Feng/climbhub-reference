<script setup>
import {computed,ref,watch} from 'vue'
import {Compass, Sparkles, Wallet, UserRound, LogOut, ArrowUpRight} from 'lucide-vue-next'
import {actor,clock,page,show,dialog,submit,login,logout,time} from './hub'
import Modal from './Modal.vue'
import Explore from './Explore.vue'
import Detail from './Detail.vue'
import WalletView from './Wallet.vue'
import Chat from './Chat.vue'
import './public.css'

const tabs=[['','探索岩馆',Compass],['chat','找馆助手',Sparkles],['wallet','我的票夹',Wallet]]
const shopId=computed(()=>Number(/^shop\/(\d+)$/.exec(page.value)?.[1]))
const active=computed(()=>shopId.value?'':page.value)
const from=ref('')
const timing=ref({})
function visit(id,when={}) {
  from.value=page.value
  timing.value=when
  location.hash='shop/'+id
}
watch(page,()=>show(''))
const loginAs=username=>submit(()=>login({username}))
</script>

<template>
  <div class="public">
    <header class="top"><div class="wrap row spread">
      <a class="logo" href="#"><img src="/mark.svg" alt="">ClimbHub <small>演示</small></a>
      <nav>
        <a v-for="[key,label,icon] in tabs" :key="key" :href="'#'+key" :class="{active:active===key}">
          <component :is="icon"/>{{label}}
        </a>
      </nav>
      <button class="profile" @click="show('account')"><UserRound/>{{actor?.name||'模拟登录'}}</button>
    </div></header>
    <main class="wrap">
      <KeepAlive>
        <Explore v-if="!page || (!shopId && !tabs.some(t=>t[0]===page))" @visit="visit"/>
        <Chat v-else-if="page==='chat'" :key="actor?.id||'visitor'" @visit="visit"/>
      </KeepAlive>
      <Detail v-if="shopId" :key="shopId" :id="shopId" :from="from" :timing="timing"/>
      <WalletView v-if="page==='wallet'"/>
    </main>
    <footer class="wrap">虚构演示数据 · 仅模拟支付 · {{clock.fixed?'固定':''}}北京时间 {{time(clock.now)}}</footer>
    <Modal v-if="dialog==='account'" :heading="actor?'演示身份':'选择演示岩友'">
      <div class="stack">
        <template v-if="actor">
          <h3>{{actor.name}} · #{{actor.id}}</h3>
          <a href="#wallet" class="button" @click="show('')"><Wallet/>查看我的票夹</a>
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

<script setup lang="ts">
import {Bell,ChevronRight,History,LogOut,Receipt,SlidersHorizontal,Wallet,UserRound} from '@lucide/vue'
import {actor,api,dialog,show,logout,useQuery} from '../hub'
import Preferences from '../agent/Preferences.vue'
import QueryState from '../QueryState.vue'
import type {Page,TicketOrder} from './types'

const {data,loading,error,reload}=useQuery(actor,async()=>{
  const [wallet,orders]=await Promise.all([
    api<{cardCount:number,visitCount:number}>('/wallet',null,{size:1}),
    api<Page<TicketOrder>>('/orders',null,{size:1})
  ])
  return {...wallet,orders:orders.total}
})
</script>
<template>
  <section class="narrow stack">
    <h1>个人中心</h1>
    <article class="pass stack">
      <div class="row">
        <span class="identity"><UserRound/></span>
        <div><h2>{{actor?.name}}</h2><span>岩友 #{{actor?.id}} · 模拟身份</span></div>
      </div>
      <div v-if="data" class="row stats">
        <a href="#wallet"><b>{{data.cardCount}}</b>票卡</a>
        <a href="#orders"><b>{{data.orders}}</b>订单</a>
        <a href="#visits"><b>{{data.visitCount}}</b>到店流水</a>
      </div>
    </article>
    <QueryState :loading="loading" :error="error" @retry="reload"/>
    <div class="sheet links">
      <a href="#wallet"><Wallet/>我的票夹<ChevronRight/></a>
      <a href="#orders"><Receipt/>订单与模拟支付<ChevronRight/></a>
      <a href="#visits"><History/>到店记录与评价<ChevronRight/></a>
      <button class="plain" @click="show('preferences')"><SlidersHorizontal/>攀岩偏好<ChevronRight/></button>
      <a href="#messages"><Bell/>消息中心<ChevronRight/></a>
    </div>
    <button class="outline" @click="logout"><LogOut/>退出登录</button>
  </section>
  <Preferences v-if="dialog==='preferences'"/>
</template>
<style scoped>
.identity {background:var(--bright);color:var(--ink);padding:14px;border-radius:50%}
.identity svg {width:25px;height:25px}
.stats {padding-top:16px;margin-top:14px;border-top:1px solid #ffffff30}
.stats a {flex:1;text-align:center;font-size:13px}
.stats b {display:block;font-size:24px}
.links {padding-block:0!important}
.links :is(a,button) {width:100%;border-radius:0;display:flex;gap:12px;align-items:center;padding:18px 2px;font-weight:600}
.links>*+* {border-top:1px solid var(--line)}
.links svg {color:var(--teal)}
.links svg:last-child {margin-left:auto}
</style>

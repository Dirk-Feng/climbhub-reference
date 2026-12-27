<script setup lang="ts">
import {computed,ref} from 'vue'
import {KeyRound,RefreshCw,Search} from '@lucide/vue'
import {api,dialog,roles,show,useQuery} from '../hub'
import Credentials from '../Credentials.vue'
import PageHeading from '../PageHeading.vue'
import QueryState from '../QueryState.vue'

interface Account {
  id:number
  name:string
  username:string
  role:'PLATFORM'|'SHOP'|'OWNER'
  orgId:number|null
  shopId:number|null
  enabled:boolean
  mustChange:boolean
  sessions:number
}
interface Org {id:number,name:string,active:boolean,shops:{id:number,name:string,brand:string,published:boolean}[]}
const {brands=false,accountId}=defineProps<{brands?:boolean,accountId?:number}>()
const q=ref(''),role=ref('')
const {data,loading,error,reload}=useQuery(()=>brands,async()=>{
  const orgs=await api<Org[]>('/platform/orgs')
  const accounts=brands?[]:await api<Account[]>('/platform/accounts')
  return {orgs,accounts}
})
const matches=(...values:(string|number|null|undefined)[])=>values.join(' ').toLowerCase().includes(q.value.toLowerCase())
const list=computed(()=>data.value?.accounts.filter(a=>
  (!accountId||a.id===accountId)&&(!role.value||a.role===role.value)&&matches(a.name,a.username,a.id,a.orgId,a.shopId)
))
const grouped=computed(()=>{
  const rows=new Map<string,{name:string,org:string,orgId:number,id:number,published:boolean}[]>()
  for(const org of data.value?.orgs??[]){
    for(const shop of org.shops){
      const brand=shop.brand||'未关联品牌'
      if(!matches(brand,shop.id,shop.name,org.name))continue
      if(!rows.has(brand))rows.set(brand,[])
      rows.get(brand)!.push({name:shop.name,org:org.name,orgId:org.id,id:shop.id,published:shop.published})
    }
  }
  return Array.from(rows,([brand,shops])=>({brand,shops,orgCount:new Set(shops.map(s=>s.orgId)).size}))
})
const focus=ref<Account>()
function reset(a:Account) {focus.value=a;show('credentials')}
const org=(a:Account)=>data.value?.orgs.find(o=>o.id===a.orgId)
</script>

<template>
  <PageHeading :title="brands?'品牌关系':'账号与权限'" :sub="brands?'同品牌可由不同主体经营，品牌不授予经营权限。':'平台只可重置负责人账号，店账号由各主体负责人管理。'">
    <button class="outline" @click="reload"><RefreshCw/>刷新</button>
  </PageHeading>
  <div class="row wrapline">
    <label class="search"><Search/><input type="search" v-model.trim="q" :placeholder="brands?'搜索品牌、门店或主体':'搜索姓名、账号或编号'"></label>
    <select v-if="!brands" v-model="role" class="compact-query" aria-label="角色筛选">
      <option value="">全部角色</option><option v-for="key in (['OWNER','SHOP','PLATFORM'] as const)" :key="key" :value="key">{{roles[key]}}</option>
    </select>
    <a v-if="accountId" href="#accounts" class="drill">账号 #{{accountId}} · 清除</a>
  </div>
  <QueryState :loading="loading&&!data" :error="error" :empty="(brands?!grouped.length:!list?.length)?'没有匹配的记录':''" @retry="reload"/>
  <template v-if="brands">
    <section class="sheet stack" v-for="g in grouped" :key="g.brand">
      <div class="row spread"><h2>{{g.brand}}</h2><span class="tag">{{g.orgCount}} 家主体 · {{g.shops.length}} 家门店</span></div>
      <div v-for="s in g.shops" :key="s.id" class="row spread divided">
        <a class="drill" :href="'#shops/shop/'+s.id">{{s.name}} · #{{s.id}}</a>
        <small>{{s.org}}</small><span class="badge" :class="{OPEN:s.published}">{{s.published?'已上架':'未公开'}}</span>
      </div>
    </section>
  </template>
  <section class="sheet flush" v-else-if="list?.length">
    <div class="scroll"><table>
      <thead><tr><th>账号</th><th>当前负责人</th><th>角色</th><th>权限范围</th><th>状态</th><th>会话数</th><th>凭证管理</th></tr></thead>
      <tbody><tr v-for="a in list" :key="a.id">
        <td><b>{{a.username}}</b><small>#{{a.id}}</small></td><td>{{a.name}}</td>
        <td>{{roles[a.role]}}</td><td>{{org(a)?.name||'平台治理'}}<small v-if="a.shopId">{{org(a)?.shops.find(s=>s.id===a.shopId)?.name}}</small></td>
        <td><span class="badge" :class="{OPEN:a.enabled&&!a.mustChange,RESET:a.mustChange}">{{a.enabled?(a.mustChange?'待改密':'已授权'):'未授权'}}</span></td>
        <td>{{a.sessions}}</td><td>
          <button class="small outline" v-if="a.role==='OWNER'&&org(a)?.active" @click="reset(a)"><KeyRound/>重置</button>
          <small v-else>{{a.role==='SHOP'?'由负责人管理':a.role==='PLATFORM'?'本人改密':'主体已停用'}}</small>
        </td>
      </tr></tbody>
    </table></div>
  </section>
  <Credentials v-if="dialog==='credentials'&&focus" :account="focus.id" :name="focus.username" @updated="reload"/>
</template>

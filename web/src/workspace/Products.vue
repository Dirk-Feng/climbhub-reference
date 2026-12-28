<script setup lang="ts">
import {computed,ref} from 'vue'
import {Boxes,PenLine,Plus,RefreshCw,Ticket} from '@lucide/vue'
import {api,ApiError,busy,dialog,show,submit,typeName,useQuery} from '../hub'
import type {Item,TicketType} from '../market/types'
import Modal from '../Modal.vue'
import PageHeading from '../PageHeading.vue'
import QueryState from '../QueryState.vue'

const {shopId}=defineProps<{shopId:number}>()
const path='/merchant/'+shopId+'/products'
const {data,loading,error,reload}=useQuery(()=>shopId,async()=>{
  const [offers,scope]=await Promise.all([
    api<Item[]>(path),
    api<{id:number,name:string}[]>('/manage/scope')
  ])
  return {offers,scope}
})
const q=ref('')
const filtered=computed(()=>data.value?.offers.filter(p=>!q.value||p.name.includes(q.value)||String(p.id)===q.value))
interface Form {
  id?:number
  name:string
  type:TicketType
  price:number|null
  uses:number|null
  days:number
  shopIds:number[]
  enabled:boolean
  revision?:number
}
const form=ref<Form>()
const conflict=ref<Item>()
function edit(item?:Item) {
  conflict.value=undefined
  if(item){
    const {id,name,type,price,uses,days,shopIds,enabled,revision}=item
    form.value={id,name,type,price,uses,days,shopIds:[...shopIds],enabled,revision}
  }else{
    form.value={name:'',type:'SINGLE',price:null,days:1,uses:1,shopIds:[shopId],enabled:true}
  }
  show('product')
}
function save() {
  const p=form.value!
  submit(async()=>{
    try{
      await api(path,{...p,uses:p.type==='TIME'?null:p.type==='SINGLE'?1:p.uses})
    }catch(e){
      if(p.id&&e instanceof ApiError&&e.status===409){
        const offers=await api<Item[]>(path)
        conflict.value=offers.find(row=>row.id===p.id&&row.revision!==p.revision)
        if(data.value)data.value={...data.value,offers}
      }
      throw e
    }
    await reload()
  },'票卡方案已保存')
}
const stock=ref<number|null>(null)
const unlimited=ref(false)
const focus=ref<Item>()
function setStock(item:Item){
  focus.value=item
  unlimited.value=item.stock==null
  stock.value=item.stock
  show('stock')
}
function adjust(){
  const p=focus.value!
  submit(async()=>{
    await api(path+'/'+p.id+'/stock',{stock:unlimited.value?null:stock.value,revision:p.revision})
    await reload()
  },'普通库存已更新')
}
</script>

<template>
  <PageHeading title="票卡管理" sub="维护普通票卡和销售配额。修改方案不会影响已发行的权益。">
    <button class="outline" @click="reload"><RefreshCw/>刷新</button>
    <button v-if="data" @click="edit()"><Plus/>新建票卡</button>
  </PageHeading>
  <QueryState :loading="!data&&loading" :error="error" @retry="reload"/>
  <section v-if="data" class="sheet flush">
    <div class="toolbar row spread wrapline">
      <h2><Ticket/>本店票卡 <small>· {{data.offers.length}}</small></h2>
      <input class="compact-query" v-model.trim="q" placeholder="搜索票卡名称或编号" type="search">
    </div>
    <div class="scroll" v-if="filtered?.length">
      <table>
        <thead><tr><th>名称 / 编号</th><th>售价</th><th>权益</th><th>适用店</th><th>普通库存</th><th>状态</th><th>操作</th></tr></thead>
        <tbody><tr v-for="p in filtered" :key="p.id">
          <td><b>{{p.name}}</b><small>{{typeName[p.type]}} · #{{p.id}}</small></td>
          <td><b>¥{{p.price}}</b></td>
          <td>{{p.uses==null?'不限次':p.uses+' 次'}}<small>激活后 {{p.days}} 天</small></td>
          <td class="multiline">{{p.shopNames.join('、')}}</td>
          <td>{{p.stock==null?'不限量':'余 '+p.remaining+' / '+p.stock}}<small>已售 {{p.sold}} 张</small></td>
          <td>
            <span class="badge" :class="{OPEN:p.enabled&&!p.hidden&&p.remaining!==0,CLOSED:p.hidden}">
              {{p.hidden?'平台隐藏':!p.enabled?'停售':p.remaining===0?'售罄':'在售'}}
            </span>
          </td>
          <td><div class="actions">
            <button @click="edit(p)"><PenLine/>编辑</button>
            <button @click="setStock(p)"><Boxes/>库存</button>
          </div></td>
        </tr></tbody>
      </table>
    </div>
    <QueryState v-else :empty="q?'没有匹配的方案':'暂无票卡，先创建一款单次票'"/>
  </section>
  <Modal v-if="dialog==='product'&&form&&data" :heading="form.id?'编辑票卡':'新建票卡'">
    <form class="stack" @submit.prevent="save">
      <label>票卡名称<input v-model.trim="form.name" required maxlength="64"></label>
      <div class="pair">
        <label>类型<select aria-label="类型" v-model="form.type"><option v-for="(label,key) in typeName" :key="key" :value="key">{{label}}</option></select></label>
        <label>售价 (元)<input v-model.number="form.price" type="number" min="1" max="999999" required></label>
        <label>激活后有效天数<input v-model.number="form.days" type="number" min="1" max="3650" required></label>
        <label v-if="form.type==='COUNT'">可用次数<input v-model.number="form.uses" type="number" min="1" max="1000" required></label>
      </div>
      <fieldset class="stack">
        <legend>适用店 · 共用权益</legend>
        <label v-for="s in data.scope" :key="s.id" class="check">
          <input type="checkbox" :value="s.id" :disabled="s.id===shopId" v-model="form.shopIds">{{s.name}}
        </label>
      </fieldset>
      <label class="check"><input type="checkbox" v-model="form.enabled">在售</label>
      <small v-if="!form.id">新票卡默认不限量。限量销售时请先取消在售，设置库存后再启售。</small>
      <section v-if="conflict" class="notice stack">
        <b>正在编辑第 {{form.revision}} 版，输入已保留。请核对第 {{conflict.revision}} 版</b>
        <span>{{conflict.name}} · ¥{{conflict.price}} · {{conflict.uses==null?'不限次':conflict.uses+' 次'}} · {{conflict.days}} 天 · {{conflict.shopNames.join('、')}}</span>
        <button type="button" class="outline" :disabled="busy" @click="edit(conflict)">放弃本次修改并载入最新版本</button>
      </section>
      <button :disabled="busy||!!conflict">保存票卡</button>
    </form>
  </Modal>
  <Modal v-if="dialog==='stock'&&focus" heading="调整普通库存">
    <form class="stack" @submit.prevent="adjust">
      <h3>{{focus.name}}</h3>
      <p>已售 {{focus.sold}} 张。总配额含已售，不含独立活动库存。</p>
      <label class="check"><input type="checkbox" v-model="unlimited">不限量</label>
      <label v-if="!unlimited">普通总配额<input v-model.number="stock" type="number" :min="focus.sold" max="1000000" required></label>
      <button :disabled="busy">保存库存</button>
    </form>
  </Modal>
</template>

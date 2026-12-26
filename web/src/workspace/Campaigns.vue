<script setup lang="ts">
import {computed,ref} from 'vue'
import {PenLine,Plus,RefreshCw,Zap} from '@lucide/vue'
import {api,busy,clock,dialog,show,shift,submit,time,today,useQuery} from '../hub'
import {priceText,saleLabel,type Campaign,type Item} from '../market/types'
import Modal from '../Modal.vue'
import PageHeading from '../PageHeading.vue'
import QueryState from '../QueryState.vue'

const {shopId}=defineProps<{shopId:number}>()
const base='/merchant/'+shopId
const path=base+'/campaigns'
const {data,loading,error,reload}=useQuery(()=>shopId,async()=>{
  const [promos,offers]=await Promise.all([api<Campaign[]>(path),api<Item[]>(base+'/products')])
  return {promos,offers}
})
function statusLabel(c:Campaign) {
  if(c.hidden || c.product.hidden) return '平台隐藏'
  if(c.status!=='DISABLED' || !c.enabled) return saleLabel[c.status]
  if(!c.product.enabled) return '商品已下架'
  if(c.price>c.product.price) return '需调整活动价'
  return '门店未公开'
}
interface Form {
  id?:number
  revision?:number
  productId?:number
  title:string
  start:string
  end:string
  price?:number
  stock?:number
  limitPerUser:number
  enabled:boolean
}
const form=ref<Form>()
const sold=ref(0)
const product=computed(()=>data.value?.offers.find(p=>p.id===form.value?.productId))
function edit(c?:Campaign){
  sold.value=c?.sold??0
  if(c){
    const {id,revision,title,productId,start,end,price,stock,limitPerUser,enabled}=c
    form.value={id,revision,title,productId,start,end,price,stock,limitPerUser,enabled}
  }else{
    form.value={title:'',start:clock.value.now.slice(0,16),end:shift(today.value,1)+'T22:00',limitPerUser:1,enabled:true}
  }
  show('campaign')
}
function save(){
  submit(async()=>{
    await api(path,form.value)
    await reload()
  },'活动已保存')
}
</script>

<template>
  <PageHeading title="限时抢购" sub="独立分配活动库存。抢购成功后按票卡方案发放权益。">
    <button class="outline" @click="reload"><RefreshCw/>更新数据</button>
    <button v-if="data?.offers.length" @click="edit()"><Plus/>创建活动</button>
    <a v-else-if="data" href="#products" class="button">先创建票卡</a>
  </PageHeading>
  <QueryState :loading="!data&&loading" :error="error" @retry="reload"/>
  <section v-if="data" class="sheet flush">
    <div class="toolbar row spread"><h2><Zap/>抢购计划</h2><small>北京时间 · 结束时刻起停止销售</small></div>
    <div class="scroll" v-if="data.promos.length">
      <table>
        <thead><tr><th>活动 / 票卡</th><th>销售时段</th><th>活动价</th><th>销量与配额</th><th>销售额</th><th>状态</th><th>操作</th></tr></thead>
        <tbody><tr v-for="a in data.promos" :key="a.id">
          <td><b>{{a.title}}</b><small>{{a.product.name}}</small></td>
          <td>{{time(a.start)}}<small>至 {{time(a.end)}}</small></td>
          <td>{{priceText(a.price)}}<small>限 {{a.limitPerUser}} 张 / 人</small></td>
          <td><b>{{a.sold}}</b> / {{a.stock}}<progress :max="a.stock" :value="a.sold"/></td>
          <td>{{priceText(a.revenue)}}</td>
          <td><span class="badge" :class="{OPEN:a.status==='LIVE',RESET:a.status==='UPCOMING'}">{{statusLabel(a)}}</span></td>
          <td><button class="outline small" @click="edit(a)"><PenLine/>编辑</button></td>
        </tr></tbody>
      </table>
    </div>
    <QueryState v-else empty="本店还没有抢购活动"/>
  </section>
  <Modal v-if="form&&dialog==='campaign'" :heading="form.id?'编辑活动':'创建活动'">
    <form class="stack" @submit.prevent="save">
      <p v-if="sold" class="notice">已售 {{sold}} 张，活动票卡、开始时间、价格和限购已锁定。</p>
      <label>活动名称<input v-model.trim="form.title" required maxlength="64"></label>
      <label>关联票卡<select aria-label="关联票卡" v-model="form.productId" :disabled="!!form.id" required>
        <option :value="undefined" disabled>请选择在售票卡</option>
        <option v-for="p in data?.offers" :key="p.id" :value="p.id" :disabled="!p.enabled||p.hidden">{{p.name}} · {{priceText(p.price)}}</option>
      </select></label>
      <div class="pair">
        <label>活动价 (元)<input required type="number" :disabled="!!sold" v-model.number="form.price" min="1" :max="product?.price"></label>
        <label>活动总库存<input required type="number" v-model.number="form.stock" :min="Math.max(1,sold)" max="1000000"></label>
      </div>
      <label>每人限购<input type="number" min="1" max="20" required v-model.number="form.limitPerUser" :disabled="!!sold"></label>
      <label>开始时间<input type="datetime-local" v-model="form.start" required :disabled="!!sold"></label>
      <label>结束时间<input type="datetime-local" v-model="form.end" required :min="form.start"></label>
      <label class="check"><input type="checkbox" v-model="form.enabled">启用活动</label>
      <button :disabled="busy">保存活动</button>
    </form>
  </Modal>
</template>

<style scoped>
progress {display:block;accent-color:var(--teal);width:100px;height:9px;margin-top:5px}
</style>

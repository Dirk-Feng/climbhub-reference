<script setup lang="ts">
import {ref} from 'vue'
import {RefreshCw} from '@lucide/vue'
import {api,busy,dialog,show,submit,useQuery} from '../hub'
import {priceText} from '../market/types'
import Modal from '../Modal.vue'
import QueryState from '../QueryState.vue'

interface Balance {orders:number,amount:number}
interface Comparison {
  sales:Balance
  deferred:Balance
  expected:Balance
  before:Balance
  after:Balance
  consistent:boolean
}

const {shopId,day,shopName}=defineProps<{shopId:number,day:string,shopName:string}>()
const emit=defineEmits<{rebuilt:[]}>()
const path='/platform/reports/'+shopId
const result=ref<Comparison>()
const {data,error,loading,reload}=useQuery(dialog,()=>dialog.value==='reconcile'
  ?api<Comparison>(path+'/check',null,{day}):null)
const amount=(b:Balance)=>b.orders+' 笔 · '+priceText(b.amount)

function rebuild(){
  submit(async()=>{
    result.value=await api<Comparison>(path+'/rebuild',{},{day})
    emit('rebuilt')
  },'已重建并复核该店当日日报')
}
</script>

<template>
  <div class="row wrapline">
    <button class="outline small" @click="show('reconcile')"><RefreshCw/>核对日报</button>
    <small role="status" v-if="result">
      重建前 {{amount(result.before)}}　重建后 {{amount(result.after)}}　待入账 {{amount(result.deferred)}}
    </small>
  </div>
  <Modal v-if="dialog==='reconcile'" heading="核对销售日报">
    <QueryState :loading="loading" :error="error" @retry="reload"/>
    <section v-if="data" class="stack">
      <h3>{{shopName}} · {{day}}</h3>
      <div class="row spread">模拟成交总计<b>{{amount(data.sales)}}</b></div>
      <div class="row spread">待入账<b>{{amount(data.deferred)}}</b></div>
      <div class="row spread">应入账<b>{{amount(data.expected)}}</b></div>
      <div class="row spread">当前日报<b>{{amount(data.before)}}</b></div>
      <b>{{data.consistent?'已入账金额与笔数一致':'日报有差异，建议核实后重建'}}</b>
      <p>重建时会再次计算该店当日已入账订单，保留原始流水并写入审计日志。待入账订单将在对应事件消费成功后计入。</p>
      <button :disabled="busy" @click="rebuild">确认重建日报</button>
    </section>
  </Modal>
</template>

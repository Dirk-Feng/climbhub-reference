<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUpRight} from '@lucide/vue'
import {shift,today} from '../hub'
import Modal from '../Modal.vue'
import type {Reply,Session} from './stream'

export type Edit={field:'when'|'budget'|'facility'|'payment',slot?:number,session?:Session}
const props=defineProps<{edit:Edit,reply:Reply,consent:boolean}>()
defineEmits<{ask:[message:string]}>()
const field=ref(props.edit.field)
const plan=computed(()=>props.reply.trace.task==='plan')
const slot=props.edit.slot
const date=ref(props.edit.session?.date||props.reply.trace.at?.slice(0,10)||shift(today.value,1))
const start=Number((props.edit.session?.start||props.reply.trace.at?.slice(11,16)||'15:00').slice(0,2))
const period=ref(start<12?'上午':start<18?'下午':'晚上')
const amount=ref<number|string>(plan.value?props.reply.plan?.budget??'':'')
const facility=ref('停车场')
const requirement=ref('必须有')
const payment=ref('只使用')
const kind=ref('次数卡')
const prompt=computed(()=>{
  if(field.value==='when'){
    const prefix=slot==null?'时间改到':'第'+(slot+1)+'次改到'
    return prefix+date.value+period.value+'，其他安排不要变。'
  }
  if(field.value==='budget'){
    if(String(amount.value)==='')return '取消预算限制。'
    return (plan.value?'额外总预算':'单次票预算')+'改为'+amount.value+'元。'
  }
  if(field.value==='payment'){
    return payment.value==='不限'?'取消用卡条件。':payment.value+kind.value+'。'
  }
  return requirement.value+facility.value+'。'
})
</script>

<template>
  <Modal :heading="slot==null?'调整条件':'第'+(slot+1)+'次训练改期'">
    <form class="stack" @submit.prevent="$emit('ask',prompt)">
      <label v-if="slot==null">调整项
        <select v-model="field">
          <option v-if="!plan" value="when">到访时间</option>
          <option value="budget">{{plan?'全程新增预算':'单次票预算'}}</option>
          <option value="facility">设施偏好</option>
          <option value="payment">用卡条件</option>
        </select>
      </label>
      <template v-if="field==='when'">
        <p v-if="edit.session" class="old">原定 {{edit.session.date}} {{edit.session.start}}–{{edit.session.end}}<br>{{edit.session.shop}} · {{edit.session.topic}}</p>
        <label>日期（北京时间）<input type="date" :min="today" v-model="date" required></label>
        <label>时段
          <select v-model="period"><option>上午</option><option>下午</option><option>晚上</option></select>
        </label>
      </template>
      <label v-else-if="field==='budget'">预算上限（元，留空取消限制）
        <input type="number" v-model="amount" min="0" max="1000000" step="1" placeholder="不限">
      </label>
      <template v-else-if="field==='payment'">
        <div class="pair">
          <label>用卡要求<select v-model="payment"><option>只使用</option><option>优先使用</option><option>不限</option></select></label>
          <label v-if="payment!=='不限'">票卡类型<select v-model="kind"><option>次数卡</option><option>时间卡</option><option>已有单次票</option></select></label>
        </div>
        <p v-if="payment==='不限'">取消用卡要求。若还希望停止查询票夹，请单独取消勾选授权。</p>
        <p v-else-if="!consent" class="notice">需先登录并在输入框下方勾选查询票卡，才能核对本人权益。</p>
        <p v-else>{{payment==='只使用'?'每次都必须有适用的票卡。':'优先减少新增费用，可能改用其他票卡或自付单次票。'}}仅模拟分配，不会扣卡。</p>
      </template>
      <div class="pair" v-else>
        <label>要求<select v-model="requirement"><option>必须有</option><option>最好有</option><option>不要求</option></select></label>
        <label>设施<select v-model="facility"><option>停车场</option><option>淋浴</option><option>储物柜</option><option>租鞋</option></select></label>
      </div>
      <p>将发送「{{prompt}}」</p>
      <button>更新并查询<ArrowUpRight/></button>
    </form>
  </Modal>
</template>
<style scoped>
.old {background:#f1f6ef;border-radius:10px;padding:10px 14px;font-size:14px}
</style>

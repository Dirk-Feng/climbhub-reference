<script setup>
import {ref} from 'vue'
import Modal from './Modal.vue'
import {api,busy,issue,show} from './hub'
const props=defineProps({account:Number,name:String})
const emit=defineEmits(['updated'])
const password=ref(''),credential=ref(null),org=ref({})
async function grant() {
  busy.value=true; issue.value=""
  try {
    credential.value=props.account ?
      await api('/accounts/'+props.account+'/reset',{password:password.value}) :
      await api('/platform/orgs',org.value)
    emit('updated')
  } catch(e) {issue.value=e.message} finally {busy.value=false}
  password.value=''
}
</script>
<template>
  <Modal v-if="credential" heading="请保存这份临时凭证" locked>
    <div class="stack">
      <p class="notice">仅本次展示，首次登录必须改密。请妥善转交，不要截图或公开。</p>
      <label>登录账号<input :value="credential.username" readonly @focus="$event.target.select()"></label>
      <label>临时密码<input :value="credential.password" readonly @focus="$event.target.select()"></label>
      <button @click="show('')">已保存，关闭</button>
    </div>
  </Modal>
  <Modal v-else :heading="account?'发放登录凭证':'新建经营主体'">
    <form class="stack" @submit.prevent="grant">
      <template v-if="account">
        <p class="notice">为 {{name}} 发放临时密码，账号 #{{account}} 的旧凭证与会话将立即失效。</p>
        <label>复验本人密码<input v-model="password" type="password" required autocomplete="current-password"></label>
      </template>
      <template v-else>
        <label>经营主体名称<input v-model.trim="org.name" required></label>
        <label>负责人姓名<input v-model.trim="org.ownerName" required></label>
        <label>负责人登录账号<input v-model.trim="org.username" required pattern="[a-zA-Z0-9_]{4,32}" placeholder="4–32 位字母、数字或下划线"></label>
      </template>
      <button :disabled="busy">{{account?'确认发放':'建档并开户'}}</button>
    </form>
  </Modal>
</template>

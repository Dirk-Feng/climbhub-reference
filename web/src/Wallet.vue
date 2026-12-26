<script setup>
import {ref} from 'vue'
import {RefreshCw,Wallet,History} from '@lucide/vue'
import {api,actor,show,dialog,submit,splitTags,typeName,states,time,useQuery,busy} from './hub'
import Pager from './Pager.vue'
import Modal from './Modal.vue'
import QueryState from './QueryState.vue'

const current=ref(1)
const {data,error,reload,loading}=useQuery([actor,current],()=>actor.value?api('/wallet',null,{page:current.value,size:10}):null)
const review=ref({})
function edit(v) {
  review.value={visitId:v.id,discipline:'BOULDER',level:'V3',tags:'',text:''}
  show('review')
}
function save() {
  submit(async()=>{
    await api('/reviews',{...review.value,tags:splitTags(review.value.tags)})
    await reload()
  },'反馈已发布')
}
</script>

<template>
  <section class="narrow stack">
    <div class="row spread"><h1><Wallet/>我的票夹</h1><button v-if="actor" class="outline small" @click="reload"><RefreshCw/>刷新</button></div>
    <div v-if="!actor" class="sheet stack"><p>登录后查看票卡和到店记录。</p><button @click="show('account')">模拟登录</button></div>
    <template v-else>
      <QueryState :loading="loading" :error="error" :empty="!data?.cardCount?'还没有票卡，去探索岩馆吧':''" @retry="reload"/>
      <article v-for="c in data?.cards" :key="c.id" class="pass stack" :class="{inactive:['EXPIRED','EXHAUSTED'].includes(c.status)}">
        <div class="row spread"><span>{{typeName[c.type]}} / 卡号 #{{c.id}}</span><span class="badge" :class="c.status">{{states[c.status]}}</span></div>
        <div class="row spread"><h2>{{c.name}}</h2><strong v-if="c.remaining!=null">余 {{c.remaining}} 次</strong></div>
        <span>适用 {{c.shopNames.join('、')}}</span>
        <span>{{c.activatedAt?'有效至 '+time(c.expiresAt):'激活截止 '+time(c.activateBy)+' · 激活后 '+c.days+' 天'}}</span>
        <a class="receipt-link" :href="'#order/'+c.orderId">订单详情 →</a>
        <details>
          <summary>订单 #{{c.orderId}} · ¥{{c.price}}</summary>
          <p>{{time(c.purchasedAt)}} · {{c.shopName}} · 会员 #{{c.memberId}}</p>
          <p v-if="c.activatedAt">激活时间 {{time(c.activatedAt)}}</p>
        </details>
      </article>
      <section class="sheet stack">
        <h2><History/>到店与评价</h2>
        <p v-if="!data?.visits.length">本页暂无到店记录。前台核销后，可在这里评价。</p>
        <div v-for="v in data?.visits" :key="v.id" class="row spread divided">
          <div>
            <b>{{v.shopName}} · 流水 #{{v.id}}</b>
            <p>{{time(v.usedAt)}} · 卡号 #{{v.cardId}}</p>
            <p v-if="v.reversed">已撤销 · {{v.reason}} · 评价资格失效</p>
          </div>
          <template v-if="!v.reversed"><small v-if="v.reviewed">已评价</small><button v-else class="small" @click="edit(v)">写评价</button></template>
        </div>
      </section>
      <Pager v-if="data" v-model:page="current" :size="10" :total="Math.max(data.cardCount,data.visitCount)" :busy="loading"/>
    </template>
  </section>
  <Modal v-if="dialog==='review'" heading="分享本次攀爬">
    <form class="stack" @submit.prevent="save">
      <div class="pair">
        <label>项目<select v-model="review.discipline"><option value="BOULDER">抱石</option><option value="ROPE">难度攀岩</option></select></label>
        <label>你的水平<input v-model.trim="review.level" required maxlength="16" placeholder="如 V3"></label>
      </div>
      <label>标签 · 空格分隔，最多 5 个<input v-model="review.tags" required placeholder="静态平衡 新手友好"></label>
      <label>体验感受<textarea v-model="review.text" maxlength="300" placeholder="说说这次的真实体验…"></textarea></label>
      <button :disabled="busy">发布反馈</button>
    </form>
  </Modal>
</template>

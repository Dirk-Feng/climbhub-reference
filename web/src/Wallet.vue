<script setup>
import {computed,ref} from 'vue'
import {RefreshCw,Wallet,History,ChevronRight,ShoppingBag} from '@lucide/vue'
import {api,actor,show,dialog,submit,splitTags,typeName,states,time,useQuery,busy} from './hub'
import Pager from './Pager.vue'
import Modal from './Modal.vue'
import QueryState from './QueryState.vue'

defineProps({visitsOnly:Boolean})
const current=ref(1)
const {data,error,reload,loading}=useQuery([actor,current],()=>actor.value?api('/wallet',null,{page:current.value,size:10}):null)
const review=ref({})
const chosenTags=computed(()=>splitTags(review.value.tags||''))
function edit(v) {
  review.value={visitId:v.id,discipline:'BOULDER',level:'V3',tags:'',text:''}
  show('review')
}
function toggleTag(tag) {
  const tags=splitTags(review.value.tags)
  if(tags.includes(tag))tags.splice(tags.indexOf(tag),1)
  else if(tags.length<5)tags.push(tag)
  review.value.tags=tags.join(' ')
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
    <div class="row spread">
      <h1 v-if="visitsOnly"><History/>到店与评价</h1>
      <h1 v-else><Wallet/>我的票夹</h1>
      <button v-if="actor" class="outline small" @click="reload"><RefreshCw/>刷新</button>
    </div>
    <div v-if="!actor" class="sheet stack"><p>登录后查看票卡和到店记录。</p><button @click="show('account')">模拟登录</button></div>
    <template v-else>
      <QueryState :loading="loading&&!data" :error="error" :empty="!visitsOnly&&data&&!data.cardCount?'尚未购买票卡':''" @retry="reload"/>
      <div class="row spread shortcut" v-if="data">
        <a v-if="visitsOnly" href="#wallet"><Wallet/>全部票卡 · {{data.cardCount}} <ChevronRight/></a>
        <a v-else href="#visits"><History/>到店与评价 · {{data.visitCount}} <ChevronRight/></a>
        <a href="#market"><ShoppingBag/>去商城</a>
      </div>
      <template v-if="!visitsOnly">
      <article v-for="c in data?.cards" :key="c.id" class="pass stack" :class="{inactive:['EXPIRED','EXHAUSTED'].includes(c.status)}">
        <div class="row spread"><span>{{typeName[c.type]}} / 卡号 #{{c.id}}</span><span class="badge" :class="c.status">{{states[c.status]}}</span></div>
        <div class="row spread"><h2>{{c.name}}</h2><strong>{{c.remaining==null?'不限次':'余 '+c.remaining+' 次'}}</strong></div>
        <progress v-if="c.type==='COUNT'" :max="c.uses" :value="c.remaining" :aria-label="'共 '+c.uses+' 次，剩余 '+c.remaining+' 次'"/>
        <span>适用 {{c.shopNames.join('、')}}</span>
        <span>{{c.activatedAt?'有效至 '+time(c.expiresAt):'激活截止 '+time(c.activateBy)+' · 激活后 '+c.days+' 天'}}</span>
        <a class="receipt-link" :href="'#order/'+c.orderId">订单详情 →</a>
        <details>
          <summary>订单 #{{c.orderId}} · ¥{{c.price}}</summary>
          <p>{{time(c.purchasedAt)}} · {{c.shopName}} · 会员 #{{c.memberId}}</p>
          <p v-if="c.activatedAt">激活时间 {{time(c.activatedAt)}}</p>
        </details>
      </article>
      </template>
      <section class="sheet stack" v-if="data">
        <h2 v-if="!visitsOnly"><History/>到店与评价</h2>
        <small v-else>每次有效到店可以发布一条评价。门店撤销核销后，原评价不再公开。</small>
        <p v-if="!data?.visits.length">本页暂无到店记录。前台核销后，可在这里评价。</p>
        <div v-for="v in data?.visits" :key="v.id" class="row spread divided">
          <div>
            <b>{{v.shopName}} · 流水 #{{v.id}}</b>
            <p>{{time(v.usedAt)}} · 卡号 #{{v.cardId}}</p>
            <p v-if="v.reversed">已撤销 · {{v.reason}} · 评价资格失效</p>
          </div>
          <template v-if="!v.reversed"><small v-if="v.reviewed" class="badge OPEN">已评价</small><button v-else class="small" @click="edit(v)">写评价</button></template>
        </div>
      </section>
      <Pager v-if="data" v-model:page="current" :size="10" :total="visitsOnly?data.visitCount:Math.max(data.cardCount,data.visitCount)" :busy="loading"/>
    </template>
  </section>
  <Modal v-if="dialog==='review'" heading="分享本次攀爬">
    <form class="stack" @submit.prevent="save">
      <div class="pair">
        <label>项目<select v-model="review.discipline"><option value="BOULDER">抱石</option><option value="ROPE">难度攀岩</option></select></label>
        <label>你的水平<input v-model.trim="review.level" required maxlength="16" placeholder="如 V3"></label>
      </div>
      <label>标签 · 空格分隔，最多 5 个<input v-model="review.tags" required placeholder="静态平衡 新手友好"></label>
      <div class="row wrapline">
        <button v-for="tag in ['静态平衡','新手友好','换线及时','保护到位']" :key="tag" type="button" class="small outline"
          :aria-pressed="chosenTags.includes(tag)" :disabled="chosenTags.length>=5&&!chosenTags.includes(tag)"
          @click="toggleTag(tag)">{{tag}}</button>
      </div>
      <label>体验感受<textarea v-model="review.text" maxlength="300" placeholder="说说这次的真实体验…"></textarea></label>
      <button :disabled="busy">发布反馈</button>
    </form>
  </Modal>
</template>
<style scoped>
.pass strong {white-space:nowrap}
.pass progress {height:6px;border:0;border-radius:6px;width:100%;overflow:hidden;appearance:none;background:#ffffff2e;color:var(--bright)}
.pass progress::-webkit-progress-bar {background:transparent}
.pass progress::-webkit-progress-value {background:var(--bright)}
.pass progress::-moz-progress-bar {background:var(--bright)}
.shortcut a {display:flex;align-items:center;gap:6px;color:var(--teal);font-size:14px;font-weight:600;min-height:36px}
.shortcut svg.lucide {width:16px}
button[aria-pressed=true] {background:#e7fad0;border-color:#95c37b}
</style>

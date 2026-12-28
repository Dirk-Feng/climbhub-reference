<script setup>
import {computed,ref} from 'vue'
import {BadgeCheck,Banknote,CreditCard,History,Receipt,RefreshCw,Search,Undo2,Users,UserRoundCheck,Clock3,Store,X} from '@lucide/vue'
import {api,busy,dialog,show,states,submit,time,useQuery} from './hub'
import {useRedemption} from './workspace/redemption'
import {useMemberFile} from './workspace/memberFile'
import Pager from './Pager.vue'
import Modal from './Modal.vue'
import Overview from './Overview.vue'
import PageHeading from './PageHeading.vue'
import QueryState from './QueryState.vue'

const props=defineProps({shop:Object,view:String,heading:String})
const desk=props.view==='desk', base='/merchant/'+props.shop.id
const q=ref(''), by=ref('ANY'), picked=ref(null)
const submitted=ref({q:'',by:'ANY'})
const current=ref(1), orderPage=ref(1), visitPage=ref(1)
const {data,loading,error,reload}=useQuery([current,orderPage,visitPage,submitted],()=>desk
  ? api(base+'/members',null,{...submitted.value,page:current.value,size:20})
  : api(base+'/ledger',null,{orderPage:orderPage.value,visitPage:visitPage.value,size:20}))
const dirty=computed(()=>q.value!==submitted.value.q||by.value!==submitted.value.by)
function search() {
  picked.value=null
  current.value=1
  submitted.value={q:q.value,by:by.value}
}
function clearSearch() {
  q.value=''
  by.value='ANY'
  search()
}
const number=computed(()=>submitted.value.by!=='NAME'&&/^\d{1,18}$/.test(submitted.value.q)
  ? Number(submitted.value.q):null)
const cardMatch=c=>submitted.value.by!=='MEMBER'&&c.id===number.value
const source=m=>({NAME:'姓名匹配',MEMBER:'会员编号匹配',CARD:'卡号匹配',BOTH:'会员编号与卡号匹配'})[m.match]
// Only an explicit selection or a single exact result opens a member's records.
const member=computed(()=>desk&&!dirty.value?(data.value?.find(m=>m.id===picked.value)
  ||(submitted.value.q&&data.value?.length===1?data.value[0]:undefined)):undefined)
const {profile,tickets,log,historyMode,allCards,refresh}=useMemberFile(base,member)
const cards=computed(()=>tickets.data?.items||[])
const history=computed(()=>desk?log.data?.items:data.value?.visits)
async function refreshRecords(){
  await reload()
  if(desk)await refresh()
}
const visit=ref({}),reason=ref('')
const {draft,pending,found,last,missing,rejected,cancelled,blocked,outstanding,find,open,confirm,resume,cancel,acknowledge}
  =useRedemption(props.shop.id,refresh)
const canUse=c=>['UNUSED','ACTIVE'].includes(c.status)&&c.shopIds.includes(props.shop.id)
const balance=n=>n==null?'不限次':'余 '+n+' 次'
function reverse(v) {
  visit.value=v
  reason.value=''
  show('reverse')
}
function undo() {
  submit(async()=>{
    await api(base+'/reverse',{visitId:visit.value.id,reason:reason.value})
    if(visit.value.id===last.value?.visit.id) last.value=undefined
    await (desk?refresh():reload())
  },'已撤销，到店与权益状态已更新')
}
</script>


<template>
  <PageHeading :title="heading" :sub="desk?shop.name+' · 核对会员身份和票卡后登记到店。':'订单归销售店，到店和撤销归实际核销店。'">
    <button class="outline" @click="last=null;refreshRecords()"><RefreshCw/>刷新记录</button>
  </PageHeading>
  <template v-if="desk">
    <form class="finder" @submit.prevent="search">
      <select aria-label="搜索类型" v-model="by">
        <option value="ANY">综合查找</option>
        <option value="CARD">精确卡号</option>
        <option value="MEMBER">会员编号</option>
        <option value="NAME">会员姓名</option>
      </select>
      <label class="search"><Search/><input type="search" aria-label="查找会员" v-model.trim="q"
        placeholder="会员名、会员编号或卡号" maxlength="64" :required="by==='CARD'||by==='MEMBER'"
        :pattern="by==='CARD'||by==='MEMBER'?'[0-9]{1,18}':undefined"></label>
      <button>查找会员</button>
      <button type="button" class="plain" @click="clearSearch">重置</button>
    </form>
    <p v-if="blocked" class="error" role="alert">无法读取或保存核销编号，已暂停新核销。请核对流水并检查浏览器存储。</p>
    <section v-for="a in outstanding" :key="a.requestId" class="notice row spread wrapline recovery">
      <div><b><Clock3/> 待核对核销</b><p>{{shop.name}} · 会员 #{{a.memberId}} · 卡号 #{{a.cardId}}</p></div>
      <button class="outline small" :disabled="busy" @click="resume(a)">查询原结果</button>
    </section>
    <section v-if="last" class="confirmed row spread" role="status">
      <div><b><BadgeCheck/> 流水 #{{last.visit.id}} · {{last.visit.reversed?'已撤销':'已核销'}}</b>
        <p>{{last.visit.shopName}} · 会员 #{{last.visit.memberId}} · 卡号 #{{last.visit.cardId}} · 核对时{{balance(last.remaining)}}</p>
      </div>
      <button class="icon" aria-label="收起核销结果" @click="last=null"><X/></button>
    </section>
  </template>
  <p v-if="desk&&dirty" class="muted">按回车查找会员，或重置查看全部。</p>
  <template v-else>
    <QueryState :loading="!data&&loading" :error="error" :empty="desk&&!data?.length?'暂无匹配会员，试试其他名称或编号':''" @retry="reload"/>
    <Pager v-if="desk" v-model:page="current" :size="20" :count="data?.length" :busy="loading"/>
    <template v-if="data">
    <template v-if="!desk">
      <Overview :items="[['模拟销售额','¥'+data.sales,Banknote],['销售订单',data.orderCount,Receipt],['有效到店',data.validCount,BadgeCheck],['已撤销',data.reversalCount,Undo2]]"/>
      <section v-if="data.visitCount" class="sheet flow">
        <div class="row spread">
          <h2><History/>到店构成</h2>
          <small>共 {{data.visitCount}} 笔核销流水</small>
        </div>
        <div class="flow-track" aria-hidden="true">
          <div :style="{width:100*data.validCount/data.visitCount+'%'}"></div>
        </div>
        <div class="row spread">
          <small>有效 {{data.validCount}} 笔 · {{Math.round(100*data.validCount/data.visitCount)}}%</small>
          <small>撤销 {{data.reversalCount}} 笔</small>
        </div>
      </section>
      <section class="sheet flush">
        <div class="toolbar row spread"><h2><Receipt/>销售订单</h2><small>全部时间 · {{data.orderCount}} 笔</small></div>
        <div class="scroll" v-if="data.orders.length">
          <table>
            <thead><tr><th>订单编号</th><th>购买时间</th><th>会员编号</th><th>票卡</th><th>卡号</th><th>模拟实付</th></tr></thead>
            <tbody><tr v-for="o in data.orders" :key="o.id">
              <td>#{{o.id}}</td><td>{{time(o.purchasedAt)}}</td><td>#{{o.memberId}}</td><td>{{o.name}}<small v-if="o.campaignTitle">{{o.campaignTitle}}</small></td><td>#{{o.cardId}}</td><td><b>¥{{o.price}}</b></td>
            </tr></tbody>
          </table>
        </div>
        <QueryState v-else empty="本店暂无销售订单"/>
        <Pager v-model:page="orderPage" :size="20" :total="data.orderCount" :busy="loading"/>
      </section>
    </template>
    <div v-else-if="data.length" class="desk">
      <div class="sheet flush">
        <div class="toolbar"><h2><Users/>会员 <small>· {{data.length}}</small></h2></div>
        <div class="people">
          <button v-for="m in data" :key="m.id" :class="{chosen:m.id===member?.id}" :aria-pressed="m.id===member?.id" @click="picked=m.id">
            <span class="avatar">{{m.name.slice(0,1)}}</span>
            <div>{{m.name}}<small>会员 #{{m.id}} · 查看资料</small>
              <span v-if="source(m)" class="match">{{source(m)}}</span></div>
          </button>
        </div>
      </div>
      <section v-if="!member" class="sheet choose">
        <UserRoundCheck/>
        <h2>找到 {{data.length}} 位会员，请先选择</h2>
        <p>{{number!==null?'会员编号和卡号属于不同会员，请核对匹配来源。':'请与岩友核对会员编号。'}}</p>
      </section>
      <div v-else class="sheet flush">
        <div class="toolbar row spread wrapline">
          <h2><CreditCard/>{{member.name}} <small>· 会员 #{{member.id}}</small></h2>
          <span class="badge OPEN">本页本店可用 {{cards.filter(canUse).length}} 张</span>
        </div>
        <div class="toolbar row spread wrapline">
          <small v-if="profile.data">{{time(profile.data.joinedAt)}} 加入</small>
          <button v-if="member.matchedCardId" class="outline small" @click="allCards=!allCards">
            {{allCards?'只看匹配票卡':'查看全部票卡'}}
          </button>
        </div>
        <QueryState :error="profile.error" @retry="profile.reload"/>
        <QueryState :loading="tickets.loading&&!tickets.data" :error="tickets.error"
          :empty="tickets.data&&!cards.length?'暂无匹配票卡':''" @retry="tickets.reload"/>
        <div class="scroll" v-if="cards.length">
          <table>
            <thead><tr><th>名称 / 卡号</th><th>余额 / 状态</th><th>适用门店 / 截止</th><th>操作</th></tr></thead>
            <tbody><tr v-for="c in cards" :key="c.id" :class="{target:cardMatch(c)}">
              <td><b>{{c.name}}</b><small>卡号 #{{c.id}} · 订单 #{{c.orderId}}</small><small>售自 {{c.shopName}}</small></td>
              <td><b>{{balance(c.remaining)}}</b><small>{{states[c.status]}}</small></td>
              <td class="multiline">{{c.shopNames.join('、')}}<small>{{c.activatedAt?'到期':'激活截止'}} {{time(c.expiresAt)}}</small></td>
              <td>
                <template v-if="find(c.id)">
                  <button v-if="find(c.id).shopId===shop.id" class="small outline" :disabled="busy" @click="resume(find(c.id))">核对结果</button>
                  <small v-else>请切回门店 #{{find(c.id).shopId}} 核对</small>
                </template>
                <button v-else-if="canUse(c)" class="small" :disabled="busy||blocked||loading||tickets.loading" @click="open(c,member.name)"><BadgeCheck/>核销</button>
                <small v-else>{{c.shopIds.includes(shop.id)?states[c.status]:'仅可查看'}}</small>
              </td>
            </tr></tbody>
          </table>
        </div>
        <Pager :page="tickets.page" :size="10" :more="tickets.more" :busy="tickets.loading" @update:page="tickets.move"/>
      </div>
    </div>
    <section v-if="member||!desk" class="sheet flush">
      <div class="toolbar row spread"><h2><History/>{{desk?'会员到店记录':'核销与撤销'}}</h2>
        <select v-if="desk" aria-label="到店记录类型" v-model="historyMode">
          <option value="visits">全部跨店流水</option>
          <option value="reversals">仅看撤销记录</option>
        </select>
        <small v-else>本店流水 · 共 {{data.visitCount}} 笔</small>
      </div>
      <QueryState v-if="desk" :loading="log.loading&&!log.data" :error="log.error" @retry="log.reload"/>
      <div class="scroll" v-if="history?.length">
        <table>
          <thead><tr><th>流水</th><th>核销时间</th><th>实际门店</th><th>会员 / 卡号</th><th>状态</th><th>操作与原因</th></tr></thead>
          <tbody><tr v-for="v in history" :key="v.id">
            <td>#{{v.id}}<small>{{v.name}}</small></td><td>{{time(v.usedAt)}}</td><td>{{v.shopName}}</td><td>#{{v.memberId}} / #{{v.cardId}}</td>
            <td><span class="badge" :class="{OPEN:!v.reversed}">{{v.reversed?'已撤销':'有效到店'}}</span></td>
            <td class="multiline">
              <template v-if="v.reversed">{{v.reason}}<small>{{time(v.reversedAt)}}</small></template>
              <button v-else-if="v.shopId===shop.id" class="outline small" @click="reverse(v)"><Undo2/>撤销</button>
              <small v-else>仅原店可撤销</small>
            </td>
          </tr></tbody>
        </table>
      </div>
      <QueryState v-else-if="history" :empty="desk&&historyMode==='reversals'?'暂无撤销记录':'暂无核销记录'"/>
      <Pager v-if="desk" :page="log.page" :size="10" :more="log.more" :busy="log.loading" @update:page="log.move"/>
      <Pager v-else v-model:page="visitPage" :size="20" :total="data.visitCount" :busy="loading"/>
    </section>
  </template>
  </template>
  <Modal v-if="dialog==='verify'&&(draft||pending)" :heading="pending?'核对上次核销':'确认到店核销'">
    <div class="stack" v-if="pending">
      <h3><Store/> {{shop.name}}</h3>
      <p>会员 #{{pending.memberId}} · 卡号 #{{pending.cardId}} · 订单 #{{pending.orderId}}</p>
      <template v-if="found">
        <div class="confirmed" role="status">
          <b>流水 #{{found.visit.id}} · {{found.visit.reversed?'已撤销':'已核销'}}</b>
          <p>{{found.visit.name}} · 当前{{balance(found.remaining)}}</p>
          <small>{{time(found.visit.usedAt)}} 到店</small>
          <p v-if="found.visit.reversed">撤销原因 · {{found.visit.reason}}</p>
        </div>
        <p>本次操作已有记录。下次到店请重新核销。</p>
        <button :disabled="busy" @click="acknowledge">已核对</button>
      </template>
      <template v-else-if="cancelled">
        <p class="confirmed" role="status">本次核销已取消。原编号不会再扣减权益，下次到店请重新核销。</p>
        <button :disabled="busy" @click="acknowledge">已核对</button>
      </template>
      <template v-else>
        <p class="notice" v-if="rejected">上次核销已拒绝 · {{rejected}}。余额恢复后可用原编号重试。</p>
        <p class="notice" v-else-if="missing">暂未查到流水，原请求可能仍在处理。若确认本次到店，请使用原编号重试。</p>
        <p v-else>正在核对或暂未获得结果，请勿重复登记。</p>
        <button class="outline" :disabled="busy" @click="resume(pending)"><RefreshCw/>再次查询</button>
        <button v-if="missing||rejected" :disabled="busy||blocked" @click="confirm">用原编号重试</button>
        <small>结束时若已核销，将返回真实流水。否则将永久取消这个编号。</small>
        <button class="outline" :disabled="busy" @click="cancel">结束本次核销</button>
      </template>
    </div>
    <div class="stack" v-else>
      <h3><Store/> {{shop.name}}</h3>
      <div class="ticket">
        <b>{{draft.memberName}} · 会员 #{{draft.card.memberId}}</b>
        <p>{{draft.card.name}} · 卡号 #{{draft.card.id}}</p>
        <p v-if="draft.card.remaining!=null">本次扣除 1 次，预计从 {{draft.card.remaining}} 次变为 {{draft.card.remaining-1}} 次。</p>
        <p v-else>有效期内不限次，本次登记一次到店。</p>
      </div>
      <button :disabled="busy||blocked" @click="confirm"><BadgeCheck/>确认核销</button>
    </div>
  </Modal>
  <Modal v-if="dialog==='reverse'" heading="撤销这笔到店">
    <form class="stack" @submit.prevent="undo">
      <h3>会员 #{{visit.memberId}} · 卡号 #{{visit.cardId}}</h3>
      <p>{{visit.name}} · {{time(visit.usedAt)}} 到店</p>
      <p class="notice">撤销 {{shop.name}} 的流水 #{{visit.id}} 后，将重算权益和评价资格，销售订单保留。</p>
      <label>撤销原因<textarea v-model.trim="reason" maxlength="200" required></textarea></label>
      <button :disabled="busy" class="danger">确认撤销</button>
    </form>
  </Modal>
</template>
<style scoped>
.finder {display:grid;align-items:center;grid-template-columns:132px minmax(170px,460px) auto auto;justify-content:start;gap:12px}
.finder select {min-height:47px;border:0;font-size:14px}
.finder .search {width:100%}
.finder .plain {padding:0 8px;color:var(--teal)}
.people .match {display:block;font-size:12px;color:var(--teal);margin-top:4px}
.people button {align-items:flex-start}
.choose {text-align:center;padding-block:40px}
.choose svg {color:var(--teal);width:30px;height:30px}
.choose h2 {margin:12px 0 5px}
.choose p,.confirmed p,.recovery p {font-size:14px}
.target td {background:#f5fbf0}
.target td:first-child {box-shadow:inset 3px 0 var(--teal)}
.recovery,.confirmed,.ticket {padding:16px 20px;border-radius:13px}
.confirmed,.ticket {background:#edf7eb;color:#174b39;border:1px solid #d1e9ce}
.ticket p {margin-top:8px}
.confirmed p,.recovery p {margin-top:4px}
@media(max-width:700px){
  .finder {grid-template-columns:minmax(0,1fr) auto auto;gap:8px}
  .finder .search {grid-area:1/1/2/4}
  .finder select {min-width:0}
}
</style>

<script setup>
import {computed,ref} from 'vue'
import {Plus,Search,RefreshCw,Building2,Store,ShieldCheck,Eye,EyeOff,KeyRound,PenLine} from '@lucide/vue'
import {api,busy,dialog,disciplines,show,splitTags,submit,time,useQuery} from './hub'
import Credentials from './Credentials.vue'
import Modal from './Modal.vue'
import Pager from './Pager.vue'
import Overview from './Overview.vue'
import PageHeading from './PageHeading.vue'
import ProfileFields from './ProfileFields.vue'
import QueryState from './QueryState.vue'

const props=defineProps({view:String, heading:String, scope:String, target:Number})
const isOrg=props.view==='orgs', isShop=props.view==='shops'
const sub={
  orgs:'按经营主体开立负责人账号，独立管理登录权限与公开状态。',
  shops:'维护岩馆公开资料与上架状态。营业和票卡由商家管理。',
  reviews:'仅未隐藏且到店有效的反馈计入公开样本。',
  audit:'最近 100 条操作记录，按写入顺序倒序排列。'
}
const reviewPage=ref(1)
const {data,loading,error,reload}=useQuery(reviewPage,()=>api('/platform/'+(isShop?'orgs':props.view),null,
  props.view==='reviews'?{page:reviewPage.value,size:25}:{}))
const stores=computed(()=>isOrg||isShop?data.value?.flatMap(o=>o.shops.map(s=>({...s,org:o.name,active:o.active})))||[]:[])
const q=ref(''),status=ref('')
const list=computed(()=>{
  let rows=isShop?stores.value:data.value||[]
  if(props.target)rows=rows.filter(s=>(props.scope==='org'?s.orgId:s.id)===props.target)
  if(status.value)rows=rows.filter(r=>isOrg ? r.active===(status.value==='yes') :
    isShop ? r.published===(status.value==='yes') : status.value==='invalid'?!r.valid:r.hidden===(status.value==='hidden'))
  if(!q.value) return rows
  return rows.filter(r=>[...Object.values(r),...(r.shops||[]).map(s=>s.name)].flat().join(' ').toLowerCase().includes(q.value.toLowerCase()))
})
const focus=ref({}),form=ref({}),confirm=ref({})
function edit(s={},orgId) {
  focus.value=s
  const {name='',city='杭州',brand='',address='',lat=30.25,lng=120.16,facilities=[],intro='',notice=''}=s
  form.value=s.id?{name,city,brand,address,lat,lng,facilities:facilities.join(' '),intro,notice}:
    {name,city,brand,address,lat,lng,username:'',orgId:orgId||data.value.find(o=>o.active)?.id}
  show('shop')
}
function save() {
  submit(async()=>{
    if(focus.value.id) await api('/platform/shops/'+focus.value.id+'/profile',{...form.value,facilities:splitTags(form.value.facilities)})
    else await api('/platform/shops',form.value)
    await reload()
  },focus.value.id?'已更正公开资料':'建馆完成，店账号待任命授权')
}
function ask(label,path,body,tip) {
  confirm.value={label,path,body,tip}
  show('confirm')
}
function execute() {
  submit(async()=>{
    await api('/platform/'+confirm.value.path,confirm.value.body)
    await reload()
  },'操作已完成')
}
</script>

<template>
  <PageHeading :title="heading" :sub="sub[view]">
    <button v-if="isOrg" @click="focus={};show('credentials')"><Plus/>新建主体</button>
    <button v-if="isShop&&data?.some(o=>o.active)" @click="edit()"><Plus/>新建岩馆</button>
  </PageHeading>
  <Overview v-if="(isOrg||isShop)&&data" :items="[['经营主体',data.length,Building2],['正常经营',data.filter(o=>o.active).length,ShieldCheck],['岩馆总数',stores.length,Store],['公开展示',stores.filter(s=>s.published).length,Eye]]"/>
  <section class="sheet flush">
    <div class="toolbar row wrapline">
      <label class="search"><Search/><input v-model.trim="q" :placeholder="view==='reviews'?'在本页搜索评价或门店':'搜索名称、编号或内容'" type="search"></label>
      <select v-if="isOrg||isShop" v-model="status" class="compact-query" aria-label="展示状态">
        <option value="">全部状态</option><option value="yes">{{isOrg?'经营中':'上架中'}}</option><option value="no">{{isOrg?'已停用':'未公开'}}</option>
      </select>
      <select v-if="view==='reviews'" v-model="status" class="compact-query" aria-label="本页评价状态">
        <option value="">本页全部评价</option><option value="invalid">到店撤销</option><option value="hidden">已隐藏</option><option value="shown">未隐藏</option>
      </select>
      <a v-if="target" href="#shops" class="drill">{{scope==='org'?'主体':'岩馆'}} #{{target}} · 清除</a>
      <button class="outline small" style="margin-left:auto" @click="reload"><RefreshCw/>刷新</button>
    </div>
    <QueryState :error="error" :loading="loading" :empty="!list.length?'暂无匹配记录':''" @retry="reload"/>
    <div v-if="list.length" class="scroll">
      <table v-if="isOrg">
        <thead><tr><th>主体 / 编号</th><th>负责人账号</th><th>门店</th><th>状态</th><th>操作</th></tr></thead>
        <tbody><tr v-for="o in list" :key="o.id">
          <td><b>{{o.name}}</b><small>#{{o.id}}</small></td>
          <td><a class="drill" :href="'#accounts/account/'+o.ownerId">{{o.username}}</a><small>{{o.enabled?'已授权':'待发凭证'}}</small></td>
          <td><a class="drill" :href="'#shops/org/'+o.id">{{o.shops.length}} 家岩馆</a><small>{{o.shops.filter(s=>s.published).length}} 家公开</small></td>
          <td><span class="badge" :class="o.active?'OPEN':'CLOSED'">{{o.active?'经营中':'已停用'}}</span></td>
          <td><div class="actions">
            <template v-if="o.active">
              <button @click="edit({},o.id)"><Plus/>建馆</button>
              <button @click="focus=o;show('credentials')"><KeyRound/>重置负责人</button>
            </template>
            <button :class="{warn:o.active}" @click="ask(o.active?'停用主体':'恢复主体','orgs/'+o.id+'/state',{active:!o.active},o.name+(o.active?' 的所有岩馆将下架，所有经营账号和会话会失效。':' 需重新逐级发放凭证，岩馆需手动上架。'))">{{o.active?'停用':'恢复'}}</button>
          </div></td>
        </tr></tbody>
      </table>
      <table v-else-if="isShop">
        <thead><tr><th>岩馆 / 地点</th><th>经营主体</th><th>店账号</th><th>展示</th><th>操作</th></tr></thead>
        <tbody><tr v-for="s in list" :key="s.id">
          <td><b>{{s.name}} · #{{s.id}}</b><small>{{s.city}} {{s.address}}</small></td>
          <td>{{s.org}}<small>品牌 · {{s.brand||'无'}}</small></td>
          <td><a class="drill" :href="'#accounts/account/'+s.accountId">{{s.username}}</a><small>{{s.managerName||'未任命'}} · {{s.enabled?'已授权':'待授权'}}</small></td>
          <td><span class="badge" :class="{OPEN:s.published}">{{s.published?'上架中':'未公开'}}</span></td>
          <td><div class="actions" v-if="s.active">
            <button @click="edit(s)"><PenLine/>更正</button>
            <button @click="ask(s.published?'下架岩馆':'上架岩馆','shops/'+s.id+'/publish',{published:!s.published},s.name+(s.published?' 将不再出现在找馆与助手中。':' 的公开资料将对所有岩友可见。'))">
              <EyeOff v-if="s.published"/><Eye v-else/>{{s.published?'下架':'上架'}}
            </button>
          </div><small v-else>主体停用</small>
          <div class="actions"><a class="drill" :href="'#market/shop/'+s.id">商品</a><a class="drill" :href="'#transactions/shop/'+s.id">交易</a></div></td>
        </tr></tbody>
      </table>
      <table v-else-if="view==='reviews'">
        <thead><tr><th>岩馆 / 流水</th><th>项目</th><th>岩友反馈</th><th>状态</th><th>操作</th></tr></thead>
        <tbody><tr v-for="r in list" :key="r.id">
          <td><a class="drill" :href="'#shops/shop/'+r.shopId">{{r.shopName}}</a><small>评价 #{{r.id}} · 到店 #{{r.visitId}}</small></td>
          <td>{{disciplines[r.discipline]}} · {{r.level}}</td>
          <td class="multiline">{{r.text}}<small>{{r.tags.join(' · ')}}</small></td>
          <td><span class="badge" :class="r.valid?'OPEN':'CLOSED'">{{r.valid?'有效到店':'到店撤销'}}</span><small>{{r.hidden?'已隐藏':'未隐藏'}}</small></td>
          <td><button class="outline small" @click="ask(r.hidden?'恢复评价':'隐藏评价','reviews/'+r.id,{hidden:!r.hidden},'将改变评价 #'+r.id+' 的展示状态，已撤销到店的评价始终不公开。')">{{r.hidden?'恢复':'隐藏'}}</button></td>
        </tr></tbody>
      </table>
      <table v-else>
        <thead><tr><th>日志</th><th>操作时间</th><th>操作者</th><th>动作</th><th>业务记录</th></tr></thead>
        <tbody><tr v-for="r in list" :key="r.id">
          <td>#{{r.id}}</td><td>{{time(r.at)}}</td><td>{{r.name}} · #{{r.actorId}}</td><td><span class="tag">{{r.action}}</span></td><td class="multiline">{{r.detail}}</td>
        </tr></tbody>
      </table>
    </div>
    <Pager v-if="view==='reviews'" v-model:page="reviewPage" :size="25" :count="data?.length" :busy="loading"/>
  </section>
  <Credentials v-if="dialog==='credentials'" :account="focus.ownerId" :name="focus.username" @updated="reload"/>
  <Modal v-if="dialog==='shop'" :heading="focus.id?'更正岩馆资料':'新建岩馆'">
    <form class="stack" @submit.prevent="save">
      <template v-if="!focus.id">
        <label>经营主体<select required v-model="form.orgId"><option v-for="o in data?.filter(o=>o.active)" :key="o.id" :value="o.id">{{o.name}}</option></select></label>
        <label>固定店账号<input required v-model.trim="form.username" pattern="[a-zA-Z0-9_]{4,32}" placeholder="4–32 位字母、数字或下划线"></label>
      </template>
      <label>岩馆名称<input required v-model.trim="form.name"></label>
      <div class="pair"><label>品牌 · 选填<input v-model.trim="form.brand"></label><label>城市<input required v-model.trim="form.city"></label></div>
      <label>详细地址<input required v-model.trim="form.address"></label>
      <div class="pair">
        <label>纬度<input v-model.number="form.lat" required type="number" min="-90" max="90" step="any"></label>
        <label>经度<input v-model.number="form.lng" required type="number" min="-180" max="180" step="any"></label>
      </div>
      <ProfileFields v-if="focus.id" v-model="form"/>
      <button :disabled="busy">保存岩馆</button>
    </form>
  </Modal>
  <Modal v-if="dialog==='confirm'" :heading="confirm.label">
    <div class="stack"><p>{{confirm.tip}}</p><button :disabled="busy" @click="execute">确认{{confirm.label}}</button></div>
  </Modal>
</template>

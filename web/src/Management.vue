<script setup>
import {computed,ref,watch} from 'vue'
import {Banknote,CalendarClock,KeyRound,Plus,Ticket,Users,UserRoundCheck,PenLine,Store} from 'lucide-vue-next'
import {api,busy,dialog,show,splitTags,submit,typeName,useQuery} from './hub'
import Credentials from './Credentials.vue'
import Modal from './Modal.vue'
import PageHeading from './PageHeading.vue'
import ProfileFields from './ProfileFields.vue'
import QueryState from './QueryState.vue'
import Schedule from './Schedule.vue'

const props=defineProps({view:String,heading:String,shop:Object,shops:Array})
const emit=defineEmits(['updated'])
const sub={
  products:'票价、上架和范围调整仅影响后续购买。销售店必须在适用范围内。',
  schedule:'按北京时间维护营业计划与局部换线。起点包含，终点不包含。',
  profile:'设施、介绍和公告发布后可在公开详情查看。',
  team:'员工先建档，再任命到店，最后发放门店固定账号的登录凭证。'
}
const products='/merchant/'+props.shop?.id+'/products'
const {data,loading,error,reload}=useQuery(()=>props.view,async()=>{
  if(props.view==='team') return api('/manage/staff')
  if(props.view==='products') {
    const [offers,scope]=await Promise.all([api(products),api('/manage/scope')])
    return {offers,scope}
  }
})
const profile=ref({})
watch(()=>props.shop,s=>{
  if(s&&props.view==='profile')profile.value={facilities:s.facilities.join(' '),intro:s.intro,notice:s.notice}
},{immediate:true})
function saveInfo() {
  submit(async()=>{
    await api('/manage/shops/'+props.shop.id+'/info',{...profile.value,facilities:splitTags(profile.value.facilities)})
    emit('updated')
  },'门店资料已保存')
}
const product=ref({})
function editProduct(p) {
  product.value=p?{...p,shopIds:[...p.shopIds]}:
    {name:'',type:'SINGLE',price:null,days:1,uses:1,enabled:true,shopIds:[props.shop.id]}
  show('product')
}
function saveProduct() {
  submit(async()=>{
    const p=product.value
    await api(products,{...p,uses:p.type==='TIME'?null:p.type==='SINGLE'?1:p.uses})
    await reload()
  },'票卡方案已保存')
}
const staffName=ref(''),staffId=ref(),focus=ref({})
function add() {
  submit(async()=>{
    await api('/manage/staff',{name:staffName.value})
    await reload()
  },'员工档案已建立')
}
function appoint() {
  submit(async()=>{
    await api('/manage/shops/'+focus.value.id+'/appoint',{staffId:staffId.value})
    emit('updated')
  },'店长已任命，请继续发放凭证')
}
</script>

<template>
  <PageHeading :title="heading" :sub="sub[view]">
    <button v-if="view==='products'&&data" @click="editProduct()"><Plus/>新建票卡</button>
    <button v-if="view==='team'" @click="staffName='';show('staff')"><Plus/>员工建档</button>
  </PageHeading>
  <QueryState :loading="!data&&loading" :error="error" @retry="reload"/>
  <Schedule v-if="view==='schedule'" :shop="shop"/>
  <section v-if="view==='profile'" class="sheet profile-form">
    <form class="stack" @submit.prevent="saveInfo">
      <div class="row spread"><h2><Store/>{{shop.name}}</h2><span class="badge" :class="{OPEN:shop.published}">{{shop.published?'已上架':'待上架'}}</span></div>
      <p>{{shop.city}} · {{shop.address}}</p>
      <ProfileFields v-model="profile"/>
      <button :disabled="busy" class="next">保存门店资料</button>
    </form>
  </section>
  <section v-if="view==='products'&&data" class="sheet flush">
    <div class="toolbar row spread"><h2><Ticket/>本店票卡</h2><small>在售 {{data.offers.filter(p=>p.enabled).length}} / {{data.offers.length}}</small></div>
    <div class="scroll" v-if="data.offers.length">
      <table>
        <thead><tr><th>名称 / 编号</th><th>售价</th><th>权益</th><th>适用门店</th><th>状态</th><th>操作</th></tr></thead>
        <tbody><tr v-for="p in data.offers" :key="p.id">
          <td><b>{{p.name}}</b><small>{{typeName[p.type]}} · #{{p.id}}</small></td>
          <td><b>¥{{p.price}}</b></td>
          <td>{{p.uses==null?'不限次':p.uses+' 次'}}<small>激活后 {{p.days}} 天</small></td>
          <td class="multiline">{{p.shopNames.join('、')}}</td>
          <td><span class="badge" :class="{OPEN:p.enabled}">{{p.enabled?'在售':'停售'}}</span></td>
          <td><button class="outline small" @click="editProduct(p)"><PenLine/>编辑</button></td>
        </tr></tbody>
      </table>
    </div>
    <QueryState v-else empty="暂无票卡，先创建一款单次票"/>
  </section>
  <Modal v-if="dialog==='product'" :heading="product.id?'编辑票卡':'新建票卡'">
    <form class="stack" @submit.prevent="saveProduct">
      <label>票卡名称<input v-model.trim="product.name" required maxlength="64"></label>
      <div class="pair">
        <label>类型<select v-model="product.type"><option v-for="(label,key) in typeName" :key="key" :value="key">{{label}}</option></select></label>
        <label>售价 (元)<input v-model.number="product.price" type="number" min="1" max="999999" required></label>
        <label>激活后有效天数<input v-model.number="product.days" type="number" min="1" max="3650" required></label>
        <label v-if="product.type==='COUNT'">可用次数<input v-model.number="product.uses" type="number" min="1" max="1000" required></label>
      </div>
      <fieldset class="stack">
        <legend>适用店 · 共用权益</legend>
        <label v-for="s in data.scope" :key="s.id" class="check">
          <input type="checkbox" :value="s.id" :disabled="s.id===shop.id" v-model="product.shopIds">{{s.name}}
        </label>
      </fieldset>
      <label class="check"><input type="checkbox" v-model="product.enabled">在售</label>
      <button :disabled="busy">保存票卡</button>
    </form>
  </Modal>
  <template v-if="view==='team'&&data">
    <section class="sheet flush">
      <div class="toolbar"><h2><KeyRound/>门店管理账号</h2></div>
      <div class="scroll" v-if="shops.length"><table>
        <thead><tr><th>岩馆</th><th>账号</th><th>店长</th><th>登录权限</th><th>操作</th></tr></thead>
        <tbody><tr v-for="s in shops" :key="s.id">
          <td><b>{{s.name}}</b></td>
          <td>{{s.username}}<small>#{{s.accountId}}</small></td>
          <td>{{s.managerName||'未任命'}}</td>
          <td><span class="badge" :class="{OPEN:s.enabled}">{{s.enabled?'已授权':'待授权'}}</span></td>
          <td><div class="actions">
            <button v-if="data.length" @click="focus=s;staffId=null;show('appoint')"><UserRoundCheck/>{{s.managerId?'更换店长':'任命店长'}}</button>
            <button v-if="s.managerId" @click="focus=s;show('credentials')"><KeyRound/>{{s.enabled?'重置密码':'发放凭证'}}</button>
            <small v-if="!data.length">请先员工建档</small>
          </div></td>
        </tr></tbody>
      </table></div>
      <QueryState v-else empty="暂无门店，请联系平台建馆"/>
    </section>
    <section class="sheet stack">
      <h2><Users/>员工档案</h2>
      <div class="row wrapline"><span class="tag" v-for="u in data" :key="u.id">{{u.name}} · #{{u.id}}</span></div>
      <p v-if="!data.length">暂无员工档案。</p>
    </section>
    <Modal v-if="dialog==='staff'" heading="员工建档">
      <form class="stack" @submit.prevent="add">
        <label>员工姓名<input required v-model.trim="staffName"></label>
        <button :disabled="busy">保存档案</button>
      </form>
    </Modal>
    <Modal v-if="dialog==='appoint'" heading="任命店长">
      <form class="stack" @submit.prevent="appoint">
        <p class="notice">{{focus.name}} 换任将保留账号 #{{focus.accountId}}，但旧凭证和会话立即失效。任命后需重新发放凭证。</p>
        <label>选择员工<select v-model="staffId" required>
          <option disabled :value="null">请选择</option>
          <option v-for="u in data" :key="u.id" :value="u.id" :disabled="u.id===focus.managerId">{{u.name}} · #{{u.id}}</option>
        </select></label>
        <button :disabled="busy||!staffId">确认任命</button>
      </form>
    </Modal>
    <Credentials v-if="dialog==='credentials'" :account="focus.accountId" :name="focus.username" @updated="emit('updated')"/>
  </template>
</template>

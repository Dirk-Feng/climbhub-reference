<script setup lang="ts">
import {computed} from 'vue'
import {BadgeCheck,LoaderCircle,ShieldCheck,Wallet} from '@lucide/vue'
import Modal from '../Modal.vue'
import {actor,busy,dialog,show,typeName} from '../hub'
import {checking,choice,pay,openQuote,queryResult,ready,received,refreshTerms} from './checkout'
import {priceText} from './types'

const price=computed(()=>priceText(openQuote.value?.price??choice.value?.campaign?.price??choice.value?.item.price??0))
const heading=computed(()=>received.value?'权益已到账':ready.value?'未完成购买':openQuote.value?'核对支付结果':'确认模拟支付')
</script>

<template>
  <Modal v-if="dialog==='checkout'" :heading="heading">
    <div class="stack">
      <template v-if="received">
        <div class="receipt">
          <BadgeCheck/>
          <h3>{{received.card.name}}</h3>
          <p>订单 #{{received.card.orderId}} · 卡号 #{{received.card.id}}</p>
          <small>{{received.replay?'已查到原交易，不重复扣款':'模拟支付成功'}}</small>
        </div>
        <a class="button" :href="'#order/'+received.card.orderId" @click="show('')">查看订单与权益</a>
        <a class="button outline" href="#wallet" @click="show('')"><Wallet/>打开票夹</a>
      </template>
      <template v-else-if="ready">
        <p>本次请求已被拒绝。请刷新商品后重新核对价格、库存与购买资格。</p>
        <button v-if="choice&&!choice.campaign" :disabled="busy" @click="refreshTerms">重新查看最新权益</button>
        <button class="outline" @click="show('')">知道了</button>
      </template>
      <template v-else-if="openQuote">
        <p v-if="busy" class="row" role="status"><LoaderCircle class="spin"/>{{checking?'核对中':openQuote.campaignId?'抢购处理中':'支付处理中'}}，请稍候…</p>
        <template v-else>
          <p class="notice">上次请求尚未确认，请先查询最终结果，避免重复购买。</p>
          <p>商品 #{{openQuote.productId}} · 模拟支付 {{price}}</p>
          <small>支付编号 {{openQuote.requestId}}</small>
          <button @click="queryResult">查询结果</button>
          <button class="outline" @click="pay">原请求重试 {{price}}</button>
          <a href="#orders" @click="show('')">核对我的订单</a>
        </template>
      </template>
      <template v-else-if="choice">
        <div class="row spread"><h3>{{choice.item.name}}</h3><b class="price">{{price}}</b></div>
        <p v-if="choice.campaign">{{choice.campaign.title}} · 每人限购 {{choice.campaign.limitPerUser}} 张</p>
        <dl class="quote">
          <dt>岩友</dt><dd>{{actor?.name}}</dd>
          <dt>销售店</dt><dd>{{choice.item.shopName}}</dd>
          <dt>适用门店</dt><dd>{{choice.item.shopNames.join('、')}}</dd>
          <dt>权益</dt><dd>{{typeName[choice.item.type]}} · {{choice.item.uses==null?'不限次':'共 '+choice.item.uses+' 次'}}</dd>
        </dl>
        <p>购买后 30 天内首次核销激活，有效期 {{choice.item.days}} 天。多店可用的票卡共用权益。</p>
        <p class="notice"><ShieldCheck/>仅模拟交易，无真实扣款。{{choice.campaign?'提交后以实际库存和资格校验结果为准。':'重复购买会生成新的票卡。'}}</p>
        <button :disabled="busy" @click="pay">确认模拟支付 {{price}}</button>
      </template>
    </div>
  </Modal>
</template>

<style scoped>
.receipt {padding:20px 10px;background:#f1f8ec;border-radius:15px;text-align:center}
.receipt svg {width:50px;height:50px;color:var(--teal);margin-bottom:10px}
.quote {display:grid;grid-template-columns:auto 1fr;gap:10px;margin:0;background:var(--paper);padding:16px;border-radius:12px;font-size:14px}
.quote dt {color:var(--muted)}
.quote dd {margin:0;text-align:right;overflow-wrap:anywhere;font-weight:600}
</style>

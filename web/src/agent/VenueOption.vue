<script setup lang="ts">
import {ArrowUpRight,Clock3,Ticket} from '@lucide/vue'
import {time} from '../hub'
import GymArt from '../GymArt.vue'
import type {Candidate} from './stream'
defineProps<{card:Candidate,primary?:boolean,at?:string,until?:string}>()
</script>

<template>
  <button class="option outline" :class="{jump:primary}">
    <GymArt :id="card.id"/>
    <span class="info">
      <b>{{card.name}}</b>
      <span>{{card.sport}} · {{card.wall}}</span>
      <span><Clock3/>{{card.hours?.join(' / ')||'营业时段待确认'}}</span>
      <span>{{card.price!=null?'单次票 ¥'+card.price+' 起':'票价待确认'}} · 距参考点 {{card.distanceKm}} km</span>
    </span>
    <span class="open"><ArrowUpRight/></span>
    <span class="quote" v-if="card.cost!=null">
      <span><Ticket/>{{card.payment}}<template v-if="card.remaining!=null"> · 预计用后余 {{card.remaining}} 次</template></span>
      <strong>预计新增 ¥{{card.cost}}</strong>
      <small v-if="card.expiresAt">预计有效至 {{time(card.expiresAt)}}</small>
    </span>
    <span v-if="!primary&&card.reason" class="reason">{{card.reason}}</span>
    <span class="detail">
      <span v-if="at&&until">
        {{time(at)}}–{{until.slice(0,10)===at.slice(0,10)?'':'次日'}}{{until.slice(11,16)}}
      </span>
      <b>查看场馆与排期</b>
    </span>
  </button>
</template>

<style scoped>
.option.outline {display:grid;grid-template-columns:130px minmax(0,1fr) auto 25px;gap:11px 18px;width:100%;padding:15px 18px 11px;
  text-align:left;white-space:normal;background:#f6f8f5;border:1px solid #dce8df;border-radius:15px;color:#455d50;font-size:13px;font-weight:400;line-height:1.66}
.option.jump {background:linear-gradient(100deg,#f1f7ef,#f9fcf8)}
.option.outline:hover {border-color:#92b492}
.option svg.gym-art {width:100%;height:92px;border-radius:11px}
.option .info {display:grid;gap:1px}
.info b {font-size:17px;color:var(--ink)}
.open {grid-column:4;grid-row:1;align-self:start;color:var(--teal)}
.info svg,.quote svg {width:15px;height:15px;margin-right:5px}
.quote {grid-column:3;grid-row:1;display:flex;flex-direction:column;font-size:13px;align-items:end;color:var(--teal)}
.quote strong {font-size:17px}
.quote small {font-size:12px}
.detail,.reason {grid-column:1/-1;display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.detail {border-top:1px solid #dce7df;padding-top:10px;justify-content:space-between;font-size:13px}
.detail b {color:var(--teal)}
@media(max-width:1080px) and (min-width:881px),(max-width:690px) {
  .option.outline {grid-template-columns:90px minmax(0,1fr) 20px;padding:13px;gap:10px}
  .option .quote {grid-column:1/-1;grid-row:2;display:grid;grid-template-columns:1fr auto;gap:3px 7px;align-items:center}
  .quote strong {font-size:14px}
  .quote small {grid-column:1/-1}
  .open {grid-column:3}
}
@media(max-width:500px) {
  .option.outline {grid-template-columns:72px minmax(0,1fr) 16px;padding:10px;gap:9px;font-size:12px}
  .option svg.gym-art {height:82px}
  .info b {font-size:15px}
  .detail,.quote {font-size:12px}
}
@media(max-width:380px) {
  .option.outline {grid-template-columns:62px minmax(0,1fr) 16px}
  .detail {display:grid}
}
</style>

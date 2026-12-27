<script setup lang="ts">
import {computed,watch} from 'vue'
import {Clock3, Zap} from '@lucide/vue'
import {clock} from '../hub'
import {countdown,instant} from './time'
import {saleLabel, type PublicCampaign} from './types'
const {campaign,now}=defineProps<{campaign:PublicCampaign,now:number}>()
const emit=defineEmits<{expired:[]}>()
const upcoming=computed(()=>campaign.status==='UPCOMING')
const target=computed(()=>upcoming.value?campaign.start:campaign.end)
const counting=computed(()=>upcoming.value||campaign.status==='LIVE')
watch(()=>counting.value&&now>=instant(target.value),boundary=>{if(boundary)emit('expired')})
</script>
<template>
  <div class="row promo-clock">
    <Clock3 v-if="upcoming"/><Zap v-else/>
    <strong>{{saleLabel[campaign.status]}}</strong>
    <template v-if="counting">
      · {{upcoming?'距开始':'距结束'}} {{countdown(target,now)}}
      <small v-if="clock.fixed">固定时钟</small>
    </template>
  </div>
</template>
<style scoped>
.promo-clock {font-size:14px;line-height:1.45;font-variant-numeric:tabular-nums;gap:5px;flex-wrap:wrap}
.promo-clock small {font-size:11px;color:inherit;opacity:.83;border:1px solid currentColor;padding:0 4px;border-radius:4px}
</style>

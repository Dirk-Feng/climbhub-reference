<script setup lang="ts">
import {computed} from 'vue'
import {ChevronLeft,ChevronRight} from '@lucide/vue'
const props=withDefaults(defineProps<{page:number,size:number,total?:number,count?:number,busy?:boolean,more?:boolean}>(),{more:undefined})
defineEmits<{'update:page':[page:number]}>()
const pages=computed(()=>props.total==null?undefined:Math.max(1,Math.ceil(props.total/props.size)))
const hasNext=computed(()=>pages.value?props.page<pages.value:props.more??props.count===props.size)
</script>

<template>
  <div class="pager row" v-if="page>1 || hasNext">
    <button type="button" class="small outline" :disabled="busy||page<=1" @click="$emit('update:page',page-1)"><ChevronLeft/>上一页</button>
    <small>第 {{page}} {{pages?' / '+pages:''}} 页{{total!=null?' · 共 '+total+' 条':''}}</small>
    <button type="button" class="small outline" :disabled="busy||!hasNext" @click="$emit('update:page',page+1)">下一页<ChevronRight/></button>
  </div>
</template>

<style scoped>
.pager { justify-content:center; margin:18px auto; flex-wrap:wrap; font-variant-numeric:tabular-nums; }
.pager button:disabled { cursor:default; }
</style>

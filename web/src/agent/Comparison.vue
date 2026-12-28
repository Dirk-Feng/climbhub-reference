<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowRight,GitCompareArrows} from '@lucide/vue'
import {changes} from './outcome'
import type {Reply} from './stream'
const props=defineProps<{reply:Reply,prior?:Reply}>()
const rows=computed(()=>changes(props.reply,props.prior))
const open=ref(false)
</script>
<template>
  <section v-if="rows.length" class="comparison" aria-label="与上一轮比较">
    <header class="row spread">
      <b><GitCompareArrows/>与上一轮比较 · {{rows.length}} 项变化</b>
      <button class="plain" v-if="rows.length>2" :aria-expanded="open" @click="open=!open">
        {{open?'收起':'查看全部'}}
      </button>
    </header>
    <div v-for="row in rows.slice(0,open?undefined:2)" :key="row.label" class="diff">
      <small>{{row.label}}</small>
      <span>{{row.before}}</span>
      <ArrowRight aria-label="改为"/>
      <strong>{{row.after}}</strong>
    </div>
  </section>
</template>
<style scoped>
.comparison {background:#f3f7ee;border:1px solid #e2ecd9;border-radius:13px;padding:12px 15px;color:#214d37;font-size:13px}
header svg {margin-right:6px}
header button {font-size:13px}
.diff {display:grid;text-wrap:balance;grid-template-columns:120px 1fr 20px 1fr;align-items:center;gap:10px;padding-top:7px;line-height:1.5}
.diff span {color:var(--muted)}
.diff small {font-size:12px}
svg {width:16px;height:16px;color:#498065}
@media(max-width:720px) {
  .diff {grid-template-columns:1fr 16px 1fr;gap:4px 6px}
  .diff small {grid-column:1/-1}
}
</style>

<script setup lang="ts">
import {computed} from 'vue'
import type {Citation} from './stream'
const props=defineProps<{text:string,sources?:Citation[]}>()
defineEmits<{cite:[source:Citation,claim:string]}>()
// Treat model output as text. Only link references present in this same response.
const parts=computed(()=>props.text.split(/(\[\d+\])/g).map((text,i,all)=>{
  const source=i%2?props.sources?.[Number(text.slice(1,-1))-1]:undefined
  // ClimbHub marks verified teaching headings as “section [N]”. A shop name
  // or unrelated business sentence containing the same numeral is plain text.
  const claim=all[i-1]?.trim().split('\n').at(-1)
  return {text,source:claim===source?.section?source:undefined,claim}
}))
</script>
<template>
  <template v-for="(part,i) in parts" :key="i">
    <button v-if="part.source" class="footnote" :aria-label="'查看来源 '+part.text+' '+part.source.title"
      @click="$emit('cite',part.source,part.claim||'')">{{part.text}}</button>
    <template v-else>{{part.text}}</template>
  </template>
</template>
<style scoped>
button.footnote {display:inline-block;vertical-align:.1em;margin-inline:3px;font-size:12px;line-height:1.75;min-height:22px;padding:0 6px;border-radius:6px;background:#e9f5e7;color:var(--teal)}
button.footnote:hover {background:var(--bright)}
</style>

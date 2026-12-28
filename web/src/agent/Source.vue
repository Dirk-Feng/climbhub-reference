<script setup lang="ts">
import {computed,ref} from 'vue'
import {BookOpenText,ChevronLeft,ChevronRight,Info} from '@lucide/vue'
import Modal from '../Modal.vue'
import {claimFor} from './outcome'
import type {Citation,Reply} from './stream'

const props=defineProps<{reply:Reply,source:Citation,claim:string}>()
const list=props.reply.citations??[props.source]
const start=list.findIndex(item=>item.id===props.source.id)
const index=ref(start)
const item=computed(()=>list[index.value])
const label=computed(()=>index.value===start?props.claim:claimFor(props.reply,index.value))
</script>
<template>
  <Modal :heading="label?'知识来源':'延伸阅读'">
    <div class="stack reading">
      <div class="row spread navigator" v-if="list.length>1">
        <button class="plain" aria-label="上一条来源" :disabled="index===0" @click="index--"><ChevronLeft/>上一条</button>
        <span>本轮来源 {{index+1}} / {{list.length}}</span>
        <button class="plain" aria-label="下一条来源" :disabled="index===list.length-1" @click="index++">下一条<ChevronRight/></button>
      </div>
      <article aria-live="polite">
        <h3><BookOpenText/>{{item.title}}</h3>
        <b>{{item.section}}</b>
        <p v-if="label&&label!==item.section" class="pre context">{{label}}</p>
        <blockquote class="pre">{{item.text}}</blockquote>
      </article>
      <dl>
        <dt>来源</dt><dd>{{item.source}} · {{item.version}}</dd>
        <dt>文档</dt><dd>{{item.doc_id}}</dd>
        <dt>片段</dt><dd>{{item.id}}</dd>
      </dl>
      <small><Info/>演示教材未经专业审核。涉及保护、坠落或伤病时，请向现场教练或专业人士确认。</small>
    </div>
  </Modal>
</template>
<style scoped>
.reading {overflow-wrap:anywhere}
.navigator {margin-top:-10px;color:var(--muted);font-size:13px}
.navigator button {color:var(--teal);gap:3px;min-height:32px}
.navigator svg {width:16px;height:16px}
.reading h3 {display:flex;gap:7px}
.reading b {display:block;font-size:14px;margin:10px 0;color:var(--teal)}
.context {font-size:13px;margin-bottom:7px}
blockquote {line-height:1.9;margin:0;background:#f1f7ef;padding:15px 17px;border-left:3px solid #6ba388;border-radius:0 12px 12px 0}
dl {display:grid;grid-template-columns:auto 1fr;gap:5px 15px;font-size:13px;margin:0;color:var(--muted)}
dd {margin:0;user-select:all}
.reading small {line-height:1.7;border-top:1px solid var(--line);padding-top:12px}
</style>

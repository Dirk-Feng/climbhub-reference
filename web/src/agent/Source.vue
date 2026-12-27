<script setup lang="ts">
import {BookOpenText} from '@lucide/vue'
import Modal from '../Modal.vue'
import type {Citation} from './stream'
defineProps<{source:Citation,claim:string}>()
</script>
<template>
  <Modal :heading="claim?'知识来源':'延伸阅读'">
    <div class="stack reading">
      <section v-if="claim&&claim!==source.section">
        <small>对应建议</small>
        <p>{{claim}}</p>
      </section>
      <article>
        <h3><BookOpenText/>{{source.title}}</h3>
        <b>{{source.section}}</b>
        <p class="pre">{{source.text}}</p>
      </article>
      <small>来源　{{source.source}} · {{source.version}}<br>文档　{{source.doc_id}}<br>片段　{{source.id}}</small>
    </div>
  </Modal>
</template>
<style scoped>
.reading {overflow-wrap:anywhere}
.reading section {padding:12px 15px;background:#eef5eb;border-radius:13px}
.reading p {color:var(--ink);line-height:1.9}
.reading section p {font-size:14px}
.reading b {display:block;color:var(--teal);font-size:14px;margin:10px 0}
.reading svg {margin-right:6px;color:var(--teal)}
.reading small {line-height:1.8}
</style>

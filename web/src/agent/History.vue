<script setup lang="ts">
import {ChartNoAxesColumn,ChevronRight,History,MessageSquare,SlidersHorizontal,Trash2} from '@lucide/vue'
import type {Thread} from './threads'
defineProps<{sessions:Thread[],selected:string,waiting:boolean}>()
defineEmits<{switch:[id:string],remove:[thread:Thread],preferences:[]}>()
</script>
<template>
  <div class="history">
    <header class="row"><History/>最近对话</header>
    <div v-for="(s,i) in sessions" :key="s.key" class="thread row" :class="{selected:s.key===selected}">
      <button class="plain" :aria-pressed="s.key===selected" :disabled="waiting" @click="$emit('switch',s.key)">
        <MessageSquare/><small class="version">V{{s.version}}</small><span>{{s.turns[0]?.question||'新对话 '+(sessions.length-i)}}</span>
      </button>
      <button class="icon" aria-label="删除对话" :disabled="waiting" @click="$emit('remove',s)"><Trash2/></button>
    </div>
    <small>仅本页保留，闲置 20 分钟后清除。切换对话会撤销读卡授权。</small>
    <div class="thread-links">
      <button class="plain" :disabled="waiting" @click="$emit('preferences')"><SlidersHorizontal/>攀岩偏好<ChevronRight/></button>
      <a href="#arena"><ChartNoAxesColumn/>评测看板<ChevronRight/></a>
    </div>
  </div>
</template>
<style scoped>
.history header {font-size:13px;color:var(--muted);margin-bottom:10px;gap:7px}
.history svg {width:17px;height:17px}
.history small {line-height:1.7;display:block;margin-top:14px;font-size:12px}
.thread {padding:4px 6px 4px 11px;border-radius:10px;gap:6px;margin-block:4px}
.thread.selected {background:#e9f4e7;color:#195b47}
.thread .plain {flex:1;font-weight:500;font-size:14px;padding-block:8px;justify-content:flex-start}
.thread .plain .version {margin:0;font-size:11px;color:var(--teal)}
.thread .plain span {overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.thread .icon {height:30px;width:30px;color:var(--muted)}
.thread .icon svg {width:15px}
.thread-links {border-top:1px solid var(--line);padding-top:10px;margin-top:20px}
.thread-links :is(a,button) {display:flex;align-items:center;gap:10px;font-size:14px;font-weight:500;min-height:42px;width:100%;justify-content:flex-start}
.thread-links a:hover {color:var(--teal)}
.thread-links svg {color:var(--teal)}
.thread-links svg:last-child {margin-left:auto;width:15px;color:var(--muted)}
</style>

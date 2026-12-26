<script setup>
import {LoaderCircle, AlertCircle, Inbox} from 'lucide-vue-next'
defineProps({loading:Boolean,error:String,empty:String})
defineEmits(['retry'])
</script>

<template>
  <div v-if="loading" class="blank" role="status"><LoaderCircle class="spin"/> 读取中…</div>
  <div v-else-if="error" class="blank">
    <AlertCircle/>{{ error }} <button class="outline small" @click="$emit('retry')">重试</button>
  </div>
  <div v-else-if="empty" class="blank"><Inbox/>{{ empty }}</div>
</template>

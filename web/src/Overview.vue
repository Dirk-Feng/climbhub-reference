<script setup>
defineProps({items:Array})
</script>
<template>
  <div class="overview">
    <div v-for="([name,value,icon]) in items" :key="name">
      <div class="row spread"><span>{{name}}</span><component :is="icon"/></div>
      <strong>{{value}}</strong>
    </div>
  </div>
</template>

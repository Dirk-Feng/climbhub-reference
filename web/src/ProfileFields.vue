<script setup>
const model=defineModel({required:true})
</script>
<template>
  <label>设施 · 以空格分隔<input v-model="model.facilities" placeholder="淋浴 储物柜 租鞋"></label>
  <label>商家介绍<textarea v-model="model.intro"></textarea></label>
  <label>门店公告<textarea v-model="model.notice"></textarea></label>
  <small>公告用于公开说明。营业状态由日历与临时安排决定。</small>
</template>

<script setup>
defineProps({title:String,sub:String})
</script>
<template>
  <div class="row spread wrapline heading"><div><h1>{{title}}</h1><p>{{sub}}</p></div>
    <div class="row wrapline"><slot/></div>
  </div>
</template>

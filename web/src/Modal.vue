<script setup>
import {onMounted,onUnmounted,ref} from 'vue'
import {X} from 'lucide-vue-next'
import {busy,issue,show} from './hub'
defineProps({heading:String,locked:Boolean})
const el=ref(null)
onMounted(()=>{el.value.showModal(); document.body.classList.add('locked')})
onUnmounted(()=>document.body.classList.remove('locked'))
</script>

<template>
  <dialog ref="el" aria-labelledby="heading" @cancel.prevent="locked||busy||show('')">
    <header class="row spread">
      <h2 id="heading">{{ heading }}</h2>
      <button v-if="!locked" class="icon" aria-label="关闭" :disabled="busy" @click="show('')"><X/></button>
    </header>
    <slot/>
    <p v-if="issue" role="alert" class="error">{{ issue }}</p>
  </dialog>
</template>

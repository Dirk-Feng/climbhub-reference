<script setup>
// Decorative walls only. Palette and composition stay stable for each venue.
import {computed} from 'vue'
const props=defineProps({id:Number})
const variant=computed(() => (props.id-1)%4)
const palette=computed(()=>[
  ['#d0d7d0','#859993','#2c635c','#427c72','#ffa36c','#d4fa61','#1e3433'],
  ['#f7e1bc','#c4a074','#f38349','#b85535','#fbf5e5','#143042','#d6e652'],
  ['#c0d6ee','#6683a7','#416394','#304e74','#f9bc3a','#ed6d63','#f1e9db'],
  ['#ffcea0','#bc6c56','#6c3849','#462538','#ecff86','#ef8954','#eecfbc']
][variant.value])
const holds=[
 [21,90,7,0],[36,55,4,2],[61,16,6,0],[75,93,10,1],[60,145,6,0],[83,131,5,1],
 [113,51,9,1],[112,116,6,1],[130,18,7,2],[165,130,8,2],[155,93,3,2],[143,155,4,1],
 [175,88,7,0],[195,73,9,0],[203,143,5,2],[217,110,6,1],[252,50,7,1],[223,21,4,0],
 [246,98,5,1],[275,131,8,0],[300,52,9,1],[318,19,9,0],[315,100,5,1],[338,136,4,0],
 [365,130,7,1],[357,28,8,1],[364,73,6,1],[389,18,6,1],[256,11,3,2],[17,146,10,2]
]
</script>
<template>
  <svg class="gym-art" aria-hidden="true" viewBox="0 0 400 176" preserveAspectRatio="xMidYMid slice" :style="{background:palette[0]}">
    <g :transform="variant%2?'translate(400 0) scale(-1 1)':null">
      <path :fill="palette[1]" d="M0 0H84L32 112l40 64H0Z"/>
      <path :fill="palette[2]" :d="variant>=2?'M60 0h190l-80 160-65-50Z':'M165 0h235v176H225L141 87Z'"/>
      <path :fill="palette[3]" d="M400 5v171H217l72-87L258 0H370Z"/>
      <path :fill="palette[1]" d="m395 0 5 176h-71l22-71L320 0"/>
      <g opacity=".42" stroke="#121a1d" stroke-width="1.5" stroke-dasharray=".4 12" stroke-linecap="round">
        <path v-for="n in 16" :key="n" :d="'M0 '+n*13+'l420 -30'"/>
      </g>
      <g :transform="'translate('+variant*35+' 0)'">
        <path fill="#0e1d23" d="m60 70 90 24 38-58Z"/>
        <path fill="#293b42" d="m60 70 58-11 70-23-38 58Z"/>
        <path fill="#44565d" d="m60 70 58-11 70-23-58-4Z"/>
        <path fill="#152730" d="m60 70 58-11 32 35Z"/>
        <path :fill="palette[4]" d="m95 57 14-4 13 3-10 8Z"/>
      </g>
      <g :transform="'translate('+ (-variant*47)+' 0)'">
        <path d="m212 158 60-68 77-20-38 68Z" opacity=".24"/>
        <path d="m212 151 60-68 77-20-38 68Z" :fill="palette[5]"/>
        <path d="m212 151 60-68 77-20-60 44Z" fill="#fff" opacity=".25"/>
        <path d="m212 151 77-44 60-44-38 68Z" opacity=".24"/>
      </g>
      <g v-for="([x,y,r,c],i) in holds" :key="i" :transform="'translate('+x+' '+y+') rotate('+((i*251+variant*32)%180)+') scale('+r/7+')'">
        <path d="M-8-3Q-2-9 8-5L7 5-5 7Q-12 7-8-3" transform="translate(1 2)" opacity=".35"/>
        <path d="M-8-3Q-2-9 8-5L7 5-5 7Q-12 7-8-3" :fill="palette[4+c]"/>
        <path d="m-8-3 10-3 5 2-9 2-6 4Z" fill="#fff" opacity=".3"/>
        <path d="M-6 6 3 1l5-4-1 8-12 2" opacity=".15"/>
        <circle r=".9" opacity=".6"/>
      </g>
      <path d="M0 161 200 168 400 153V176H0Z" fill="#243336"/>
      <path d="M0 159 200 166 400 151V156L200 171 0 164Z" fill="#526566"/>
    </g>
  </svg>
</template>

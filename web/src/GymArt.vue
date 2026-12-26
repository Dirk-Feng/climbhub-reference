<script setup lang="ts">
import {computed,useId} from 'vue'

// Decorative wall compositions, never photos or claims about the venue's available routes.
const {id}=defineProps<{id:number}>()
const variant=computed(()=>(id-1)%4)
const colors=computed(()=>[
  ['#efeada','#89b7a6','#1b695f','#185349','#ff8550','#dbfc68','#213337'],
  ['#ffebce','#eda678','#ec733d','#b84a2d','#fffcdf','#173544','#e4f075'],
  ['#d5e6fb','#849fbc','#426297','#263f63','#fbc341','#fe8165','#fff0cc'],
  ['#ffedda','#e3a795','#97465b','#592e41','#cfff65','#e86c44','#f5eee8']
][variant.value])
const bolts=useId()
const grips=[
 [21,90,7,0],[36,55,4,2],[61,16,6,0],[75,93,10,1],[60,145,6,0],[83,131,5,1],
 [113,51,9,1],[112,116,6,1],[130,18,7,2],[165,130,8,2],[155,93,3,2],[143,155,4,1],
 [175,88,7,0],[195,73,9,0],[203,143,5,2],[217,110,6,1],[252,50,7,1],[223,21,4,0],
 [246,98,5,1],[275,131,8,0],[300,52,9,1],[318,19,9,0],[315,100,5,1],[338,136,4,0],
 [365,130,7,1],[357,28,8,1],[364,73,6,1],[389,18,6,1],[256,11,3,2],[17,146,10,2]
]
</script>

<template>
  <svg class="gym-art" aria-hidden="true" viewBox="0 0 400 176" preserveAspectRatio="xMidYMid slice" :style="{background:colors[0]}">
    <defs>
      <pattern :id="bolts" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(-5)">
        <circle r=".85" cx="7" cy="7" fill="#071719" opacity=".34"/>
      </pattern>
    </defs>
    <!-- A sunlit slab and two large faceted volumes. -->
    <g v-if="variant===0">
      <path :fill="colors[1]" d="M0 0H84L32 112l40 64H0Z"/>
      <path :fill="colors[2]" d="M165 0h235v176H225L141 87Z"/>
      <path :fill="colors[3]" d="M400 5v171H217l72-87L258 0H370Z"/>
      <path :fill="colors[1]" d="m395 0 5 176h-71l22-71L320 0"/>
      <path fill="#0e1d23" d="m60 70 90 24 38-58Z"/>
      <path fill="#293b42" d="m60 70 58-11 70-23-38 58Z"/>
      <path fill="#44565d" d="m60 70 58-11 70-23-58-4Z"/>
      <path fill="#152730" d="m60 70 58-11 32 35Z"/>
      <path d="m212 158 60-68 77-20-38 68Z" opacity=".24"/>
      <path d="m212 151 60-68 77-20-38 68Z" :fill="colors[5]"/>
      <path d="m212 151 60-68 77-20-60 44Z" fill="#fff" opacity=".25"/>
      <path d="m212 151 77-20 60-44-38 68Z" opacity=".24"/>
    </g>
    <!-- Curved competition holds against the overhang. -->
    <g v-else-if="variant===1">
      <path :fill="colors[1]" d="M0 130 198 0H0Z"/>
      <path :fill="colors[2]" d="M0 88 235 0h145l20 108L272 176H0Z"/>
      <path :fill="colors[3]" d="m74 60 129 114H-8v-52ZM286 0l22 67 92 63V0Z"/>
      <path fill="#253433" d="m56 155 15-52L222 9l-29 67Z"/>
      <path fill="#34484b" d="M56 155 71 103 222 9l-72 74Z"/>
      <path fill="#142726" d="m150 83 72-74-29 67-137 79Z"/>
      <g v-for="n in 3" :key="n" :transform="'translate('+(193+n*43)+' '+(150-n*29)+') rotate(-27)'">
        <ellipse rx="27" ry="18" cy="5" opacity=".22"/>
        <ellipse rx="26" ry="18" fill="#fff6d7"/>
        <ellipse rx="19" ry="9" cy="-6" fill="#e3b994"/>
        <ellipse rx="9" ry="3" cy="-10" fill="#aa795f"/>
      </g>
    </g>
    <!-- Training wall. -->
    <g v-else-if="variant===2">
      <path :fill="colors[1]" d="M0 0h400v36L144 176H0Z"/>
      <path :fill="colors[2]" d="M0 0h275L130 176H0Z"/>
      <path :fill="colors[3]" d="M143 0H0v176h49zm86 0h108L197 119Z"/>
      <g v-for="n in 6" :key="n" :transform="'translate('+(238+n*15)+' '+(150-n*22)+') rotate(-7)'">
        <rect width="60" height="10" fill="#253840" rx="4"/>
        <rect y="-3" width="60" height="9" fill="#f8c991" rx="4"/>
      </g>
      <path fill="#13293a" d="M33 158 77 34l95 2-59 64Z"/>
      <path fill="#21486c" d="m77 34 95 2-139 122Z"/>
    </g>
    <!-- A vertical wall with rope lanes. -->
    <g v-else>
      <path :fill="colors[1]" d="M0 0h400v176H0z"/>
      <path :fill="colors[0]" d="M95 0h183l-7 176H114Z"/>
      <path :fill="colors[2]" d="m103 176 78-176h77l-76 176ZM330 0h70v176H277Z"/>
      <path :fill="colors[3]" d="m330 0 34 176h-87ZM34 0h66l10 176H0Z"/>
      <path d="M130 69 180 12l-13 65ZM115 90l61-14-44 52ZM265 61l51-19-32 61Z" fill="#ec6546"/>
      <path d="M130 69 167 77l13-65Zm-15 21 61-14-44 52Zm144 7 57-55-32 61Z" fill="#822524" opacity=".29"/>
    </g>
    <path :fill="'url(#'+bolts+')'" d="M0 0h400v176H0z"/>
    <g :transform="variant%2?'translate(400 0) scale(-1 1)':undefined">
      <g v-for="([x,y,r,c],i) in grips" :key="i" :transform="'translate('+x+' '+y+') rotate('+((i*251+variant*32)%180)+') scale('+r/(variant===3?10:7)+')'">
        <path d="M-8-3Q-2-9 8-5L7 5-5 7Q-12 7-8-3" transform="translate(1 2)" opacity=".35"/>
        <path d="M-8-3Q-2-9 8-5L7 5-5 7Q-12 7-8-3" :fill="colors[4+c]"/>
        <path d="m-8-3 10-3 5 2-9 2-6 4Z" fill="#fff" opacity=".3"/>
        <path d="M-6 6 3 1l5-4-1 8-12 2" opacity=".15"/>
        <circle r=".9" opacity=".6"/>
      </g>
    </g>
    <g v-if="variant===3">
      <g v-for="n in 4" :key="n" :transform="'translate('+(n*90-33)+' 0)'">
        <path stroke="#152b30" stroke-width="2" fill="none" d="M2 0 Q6 65 1 169M4 0Q3 107 7 172"/>
        <path stroke="#eac151" stroke-width=".8" fill="none" d="M2 0Q6 65 1 169"/>
        <rect x="-3" width="12" height="13" rx="4" fill="#152b30"/>
      </g>
    </g>
    <path d="M0 161 200 168 400 153V176H0Z" fill="#243336"/>
    <path d="M0 159 200 166 400 151V156L200 171 0 164Z" fill="#526566"/>
    <path d="M323 0h62L133 176H89ZM283 0h28L78 176H50Z" fill="#fffce6" :opacity="variant===0 ? .17 : .07"/>
  </svg>
</template>

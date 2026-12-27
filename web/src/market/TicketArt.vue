<script setup lang="ts">
import type {TicketType} from './types'
defineProps<{type:TicketType}>()
</script>
<template>
  <!-- Original cut-paper motifs: climbing shoe, carabiners, chalk bag. -->
  <svg viewBox="0 0 240 160" class="ticket-art" aria-hidden="true">
    <g v-if="type==='SINGLE'">
      <path fill="#b4d9ff" d="M0 0h240v160H0z"/>
      <path fill="#94bcee" d="M45 160 165 0h75v160z"/>
      <path fill="#306eac" d="M92 160 240 60v100z"/>
      <path fill="#588ac6" d="M182 160h58V36l-42 21z"/>
      <g transform="rotate(14 120 80)">
        <path fill="#153340" opacity=".23" d="M36 132q77 16 170-1l-58 10-90 5z"/>
        <path d="M60 74 35 42l10-5 27 37m-8-10L54 30l14 2 7 32" fill="#243e42"/>
        <path d="M42 61q38 6 64 8l12-35q9-1 19 24l32 21 41 18 9 19q-12 9-59 6L45 96z" fill="#d2fc59"/>
        <path d="m40 61 26 18 36 4 13-48-8 7-10 23-10 3z" fill="#22313c"/>
        <path d="M42 56q17 11 30 12l10 23 23 6 61 7 43-9 13 11q15 27-54 31l-60-9-22-18-37 1-14-24z" fill="#172433"/>
        <path d="M37 78q12 22 34 24l19-2q24 29 119 26l-14 4-36 2-50-9-25-17-33 1z" fill="#3f5053"/>
        <path d="M67 80q42-5 65-33l8 19-38 22-22 2zm28 15q37-6 48-29l11 7-24 27z" fill="#1b2d32"/>
        <path d="M99 90 140 62l-5-11-40 27zM121 98l33-23 8 10-23 19z" fill="#f8fcf3"/>
        <path d="m168 78 39 13-8 4-38 6z" fill="#8ec340"/>
      </g>
    </g>
    <g v-else-if="type==='COUNT'">
      <path fill="#196353" d="M0 0h240v160H0z"/>
      <path fill="#288571" d="m0 0 122 93 118-73v140H0Z"/>
      <path fill="#13483e" d="m24 160 61-59-36-61-49 69v51Z"/>
      <path fill="#1b4136" d="M240 50 133 160h107z"/>
      <g transform="translate(40 -7) rotate(34 86 78) scale(1.15)" fill="none" stroke-linecap="round">
        <path d="M66 90c-2-24 43-26 58-11l14 31c14 39-64 48-67 5z" stroke-width="14" stroke="#112c26"/>
        <path d="M66 87c-2-24 43-26 58-11l14 31c14 39-64 48-67 5z" stroke-width="12" stroke="#ff9466"/>
        <path d="M69 87c0-18 34-18 45-12" stroke-width="3" stroke="#ffda9b"/>
        <path d="M140 111 123 76" stroke-width="12" stroke="#eff2eb"/>
        <path d="M137 101 128 83" stroke-width="14" stroke="#b4c4ba"/>
        <path d="M57 22C78-2 116 17 97 51L75 88c-21 23-57-3-42-27z" stroke-width="16" stroke="#102e27"/>
        <path d="M55 19C76-5 114 14 95 48L73 85c-21 23-57-3-42-27z" stroke-width="14" stroke="#cefa60"/>
        <path d="M56 16c16-17 41-7 41 10" stroke-width="3" stroke="#f6ffdc"/>
        <path d="M32 58 56 18" stroke-width="13" stroke="#e5ede9"/>
        <path d="M37 51 50 29" stroke-width="16" stroke="#5c7771"/>
        <path d="M36 45 47 27" stroke-width="3" stroke="#aecdc5"/>
        <path d="M66 87q1-14 25-20" stroke-width="12" stroke="#ff9466"/>
        <path d="M69 87q1-11 23-16" stroke-width="3" stroke="#ffda9b"/>
      </g>
    </g>
    <g v-else>
      <path fill="#f7d7a6" d="M0 0h240v160H0z"/>
      <path fill="#eea870" d="m0 85 107-49 133 76v48H0Z"/>
      <path fill="#bf634f" d="M90 160 240 54v106z"/>
      <path fill="#704242" d="M157 160 240 91v69z"/>
      <path d="M74 56Q39-17 18 42T62 95l31-19" fill="none" stroke="#312b3e" stroke-width="9"/>
      <path d="M64 45 178 29l-2 86q-7 34-88 25z" fill="#fb6c3a"/>
      <path d="m120 65 53-21 2 74-35 12z" fill="#df4f27"/>
      <path d="m70 51 18 80 59 2-19-79z" fill="#ff9966"/>
      <path d="m61 39 7 21q14 17 110-5l4-22z" fill="#1b3236"/>
      <ellipse cx="122" cy="36" rx="62" ry="17" fill="#35424d" transform="rotate(-4 122 36)"/>
      <ellipse cx="122" cy="36" rx="49" ry="11" fill="#f8fcf3" transform="rotate(-4 122 36)"/>
      <path fill="#263337" d="m85 114 7 24q31 14 84-9l5-22-35 13z"/>
      <path fill="#172d2c" d="m111 91 10-17 7 9 6-5 10 14z"/>
      <g stroke-width="7" stroke="#24423a" fill="none"><path d="m176 46 13 36-18 25"/></g>
      <path fill="#fff" d="m83 14-7-8-2 5zm40 0-4-11 8 2zm24 1 14-8-2 7z"/>
    </g>
  </svg>
</template>
<style scoped>
.ticket-art { display:block; width:100%; height:auto; flex-shrink:0; }
</style>

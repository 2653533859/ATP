<template>
  <svg
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 64 64"
    :width="size"
    :height="size"
    aria-hidden="true"
    style="display: block; flex-shrink: 0;"
  >
    <defs>
      <linearGradient :id="`atp-bg-${uid}`" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#1e293b" />
        <stop offset="100%" stop-color="#0f172a" />
      </linearGradient>
      <linearGradient :id="`atp-a-${uid}`" x1="20%" y1="0%" x2="80%" y2="100%">
        <stop offset="0%" stop-color="#38bdf8" />
        <stop offset="100%" stop-color="#2563eb" />
      </linearGradient>
    </defs>
    <rect x="2" y="2" width="60" height="60" rx="15" :fill="`url(#atp-bg-${uid})`" />
    <path
      d="M17.5 47L29 17C29.8 15 30.9 14.3 32 14.3C33.1 14.3 34.2 15 35 17L43.5 39"
      :stroke="`url(#atp-a-${uid})`"
      stroke-width="6.8"
      stroke-linecap="round"
      stroke-linejoin="round"
      fill="none"
    />
    <polygon points="29,28 39,33.5 29,39" fill="#38bdf8" />
    <circle cx="32" cy="18" r="2.3" fill="#e0f2fe" />
    <circle cx="23.8" cy="33.5" r="2.1" fill="#bae6fd" />
    <path
      d="M39.5 42L44 46.8L52 36.8"
      stroke="#10b981"
      stroke-width="4.6"
      stroke-linecap="round"
      stroke-linejoin="round"
      fill="none"
    />
  </svg>
</template>

<script setup lang="ts">
import { useId } from 'vue'

withDefaults(defineProps<{ size?: number }>(), {
  size: 30,
})

const uid = useId()
</script>

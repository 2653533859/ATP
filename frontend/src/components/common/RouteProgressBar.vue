<template>
  <div class="route-progress-bar" :class="{ 'is-visible': routeProgressVisible }" aria-hidden="true">
    <div class="route-progress-fill" :style="{ width: `${routeProgressPercent}%` }"></div>
  </div>
</template>

<script setup lang="ts">
import { routeProgressPercent, routeProgressVisible } from '@/router/routeProgress'
</script>

<style scoped>
.route-progress-bar {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  height: 2px;
  z-index: 2000;
  pointer-events: none;
  opacity: 0;
  transition: opacity var(--duration-fast) var(--ease-standard);
}

.route-progress-bar.is-visible {
  opacity: 1;
}

.route-progress-fill {
  height: 100%;
  background: var(--c-primary);
  transition: width var(--duration-base) var(--ease-standard);
}
</style>

<template>
  <a-config-provider :theme="themeConfig">
    <RouterView />
  </a-config-provider>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { theme as antdTheme } from 'ant-design-vue'
import { useThemeStore } from '@/stores/theme'

const themeStore = useThemeStore()

const themeConfig = computed(() => {
  const dark = themeStore.mode === 'dark'
  return {
    algorithm: dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
    token: {
      colorPrimary: dark ? '#5b87d9' : '#2d5fbf',
      borderRadius: 6,
      controlHeight: 32,
      fontSize: 14,
      fontFamily: "'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
      colorSuccess: dark ? '#34a87e' : '#15805b',
      colorWarning: dark ? '#d9943b' : '#b96f1c',
      colorError: dark ? '#dc5a5a' : '#b83232',
      colorInfo: dark ? '#4da3d4' : '#1e6f9f',
      wireframe: false,
    },
  }
})
</script>

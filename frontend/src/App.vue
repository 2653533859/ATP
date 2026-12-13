<template>
  <a-config-provider :theme="themeConfig">
    <RouteProgressBar />
    <RouterView />
  </a-config-provider>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { theme as antdTheme } from 'ant-design-vue'
import RouteProgressBar from '@/components/common/RouteProgressBar.vue'
import { useThemeStore } from '@/stores/theme'

const themeStore = useThemeStore()

const themeConfig = computed(() => {
  const dark = themeStore.mode === 'dark'
  return {
    algorithm: dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
    token: {
      colorPrimary: dark ? '#91b9ff' : '#2857ad',
      colorBgLayout: dark ? '#121416' : '#ffffff',
      colorBgContainer: dark ? '#1a1d21' : '#ffffff',
      colorBgElevated: dark ? '#24282e' : '#ffffff',
      colorBorder: dark ? '#333940' : '#dfe3e8',
      colorBorderSecondary: dark ? '#2a3037' : '#e2e5e9',
      colorText: dark ? '#f1f3f6' : '#181b21',
      colorTextSecondary: dark ? '#bbc3cf' : '#47515e',
      colorTextPlaceholder: dark ? '#a0aab7' : '#626b76',
      colorTextTertiary: dark ? '#a0aab7' : '#626b76',
      borderRadius: 6,
      borderRadiusSM: 4,
      borderRadiusLG: 8,
      controlHeight: 32,
      fontSize: 14,
      fontFamily: "'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
      colorSuccess: dark ? '#65c69b' : '#187553',
      colorWarning: dark ? '#f8bc67' : '#915406',
      colorError: dark ? '#ff8980' : '#bc3429',
      colorInfo: dark ? '#80bafb' : '#23639b',
      motionDurationFast: '0.15s',
      motionDurationMid: '0.22s',
      motionDurationSlow: '0.30s',
      wireframe: false,
    },
    components: {
      Card: {
        borderRadiusLG: 8,
        paddingLG: 18,
      },
      Table: {
        borderRadius: 6,
        colorFillAlter: dark ? 'rgba(255, 255, 255, 0.024)' : '#f6f7f9',
        controlItemBgHover: dark ? '#22262b' : '#f7f8f9',
      },
      Modal: {
        borderRadiusLG: 8,
      },
      Drawer: {
        borderRadiusLG: 8,
      },
      Tabs: {
        colorPrimary: dark ? '#91b9ff' : '#2857ad',
      },
      Segmented: {
        borderRadius: 6,
        colorBgLayout: dark ? '#22262b' : '#f7f8f9',
        colorBgElevated: dark ? '#1a1d21' : '#ffffff',
      },
      Button: {
        borderRadius: 6,
      },
      Input: {
        borderRadius: 6,
        controlHeight: 32,
      },
      Select: {
        borderRadius: 6,
        controlHeight: 32,
      },
      Menu: {
        radiusItem: 6,
        radiusSubMenuItem: 6,
        colorItemBgSelected: dark ? 'rgba(145, 185, 255, 0.13)' : 'rgba(40, 87, 173, 0.075)',
        colorItemTextSelected: dark ? '#91b9ff' : '#2857ad',
        colorItemBgHover: dark ? '#22262b' : '#f7f8f9',
      },
    },
  }
})
</script>

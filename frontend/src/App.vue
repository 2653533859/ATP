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
      colorPrimary: dark ? '#5b8cff' : '#2563eb',
      colorBgLayout: dark ? '#090a0f' : '#fafbfc',
      colorBgContainer: dark ? '#11131a' : '#ffffff',
      colorBgElevated: dark ? '#161923' : '#ffffff',
      colorBorder: dark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(15, 23, 42, 0.09)',
      colorBorderSecondary: dark ? 'rgba(255, 255, 255, 0.05)' : 'rgba(15, 23, 42, 0.055)',
      colorText: dark ? '#f4f6fb' : '#0f172a',
      colorTextSecondary: dark ? '#9aa3b2' : '#475569',
      colorTextTertiary: dark ? '#6b7485' : '#8492a6',
      borderRadius: 8,
      borderRadiusSM: 6,
      borderRadiusLG: 12,
      controlHeight: 32,
      fontSize: 14,
      fontFamily: "'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
      colorSuccess: dark ? '#34a87e' : '#15805b',
      colorWarning: dark ? '#d9943b' : '#b96f1c',
      colorError: dark ? '#dc5a5a' : '#b83232',
      colorInfo: dark ? '#4da3d4' : '#1e6f9f',
      motionDurationFast: '0.15s',
      motionDurationMid: '0.22s',
      motionDurationSlow: '0.30s',
      wireframe: false,
    },
    components: {
      Card: {
        borderRadiusLG: 12,
        paddingLG: 18,
      },
      Table: {
        borderRadius: 12,
        colorFillAlter: dark ? 'rgba(255, 255, 255, 0.024)' : 'rgba(15, 23, 42, 0.018)',
        controlItemBgHover: dark ? '#171a24' : '#f5f7fa',
      },
      Modal: {
        borderRadiusLG: 12,
      },
      Drawer: {
        borderRadiusLG: 12,
      },
      Tabs: {
        colorPrimary: dark ? '#5b8cff' : '#2563eb',
      },
      Segmented: {
        borderRadius: 8,
        colorBgLayout: dark ? '#171a24' : '#f5f7fa',
        colorBgElevated: dark ? '#11131a' : '#ffffff',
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
        colorItemBgSelected: dark ? 'rgba(91, 140, 255, 0.13)' : 'rgba(37, 99, 235, 0.075)',
        colorItemTextSelected: dark ? '#5b8cff' : '#2563eb',
        colorItemBgHover: dark ? '#171a24' : '#f5f7fa',
      },
    },
  }
})
</script>

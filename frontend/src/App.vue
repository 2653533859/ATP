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
      colorPrimary: dark ? '#a99aff' : '#5746d9',
      colorBgLayout: dark ? '#10111d' : '#f3f4f9',
      colorBgContainer: dark ? '#191b2c' : '#ffffff',
      colorBgElevated: dark ? '#22253b' : '#ffffff',
      colorBorder: dark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(25, 28, 51, 0.09)',
      colorBorderSecondary: dark ? 'rgba(255, 255, 255, 0.05)' : 'rgba(25, 28, 51, 0.09)',
      colorText: dark ? '#f4f6fb' : '#191c33',
      colorTextSecondary: dark ? '#b6b9d1' : '#505671',
      colorTextPlaceholder: dark ? '#999fbc' : '#686e86',
      colorTextTertiary: dark ? '#999fbc' : '#686e86',
      borderRadius: 8,
      borderRadiusSM: 6,
      borderRadiusLG: 12,
      controlHeight: 32,
      fontSize: 14,
      fontFamily: "'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
      colorSuccess: dark ? '#4ed7ad' : '#08795e',
      colorWarning: dark ? '#f8bc67' : '#995507',
      colorError: dark ? '#ff8195' : '#c13252',
      colorInfo: dark ? '#63ccf2' : '#096e96',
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
        colorFillAlter: dark ? 'rgba(255, 255, 255, 0.024)' : '#f1f2f9',
        controlItemBgHover: dark ? '#212438' : '#f6f6fb',
      },
      Modal: {
        borderRadiusLG: 12,
      },
      Drawer: {
        borderRadiusLG: 12,
      },
      Tabs: {
        colorPrimary: dark ? '#a99aff' : '#5746d9',
      },
      Segmented: {
        borderRadius: 8,
        colorBgLayout: dark ? '#212438' : '#f6f6fb',
        colorBgElevated: dark ? '#191b2c' : '#ffffff',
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
        colorItemBgSelected: dark ? 'rgba(169, 154, 255, 0.13)' : 'rgba(87, 70, 217, 0.075)',
        colorItemTextSelected: dark ? '#a99aff' : '#5746d9',
        colorItemBgHover: dark ? '#212438' : '#f6f6fb',
      },
    },
  }
})
</script>

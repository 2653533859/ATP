<template>
  <a-config-provider :theme="themeConfig" :locale="antLocale">
    <RouteProgressBar />
    <RouterView />
  </a-config-provider>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { theme as antdTheme } from 'ant-design-vue'
import enUS from 'ant-design-vue/es/locale/en_US'
import zhCN from 'ant-design-vue/es/locale/zh_CN'
import { useI18n } from 'vue-i18n'
import RouteProgressBar from '@/components/common/RouteProgressBar.vue'
import { useThemeStore } from '@/stores/theme'

const themeStore = useThemeStore()
const { locale } = useI18n()
const antLocale = computed(() => (locale.value === 'en-US' ? enUS : zhCN))

const themeConfig = computed(() => {
  const dark = themeStore.mode === 'dark'
  return {
    algorithm: dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
    token: {
      colorPrimary: dark ? '#52a8ff' : '#0761d1',
      colorBgLayout: dark ? '#0a0a0a' : '#fafafa',
      colorBgContainer: dark ? '#141414' : '#ffffff',
      colorBgElevated: dark ? '#1c1c1c' : '#ffffff',
      colorBorder: dark ? '#2a2a2a' : '#ebebeb',
      colorBorderSecondary: dark ? '#1f1f1f' : '#f2f2f2',
      colorText: dark ? '#ededed' : '#171717',
      colorTextSecondary: dark ? '#a1a1a1' : '#4d4d4d',
      colorTextPlaceholder: dark ? '#8f8f8f' : '#666666',
      colorTextTertiary: dark ? '#8f8f8f' : '#666666',
      borderRadius: 6,
      borderRadiusSM: 4,
      borderRadiusLG: 8,
      controlHeight: 32,
      fontSize: 14,
      fontFamily: "'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif",
      colorSuccess: dark ? '#46c88a' : '#16794f',
      colorWarning: dark ? '#f5a623' : '#ab570a',
      colorError: dark ? '#ff6166' : '#c50000',
      colorInfo: dark ? '#52a8ff' : '#0761d1',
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
        colorFillAlter: dark ? 'rgba(255, 255, 255, 0.03)' : '#fafafa',
        controlItemBgHover: dark ? '#1c1c1c' : '#f2f2f2',
      },
      Modal: {
        borderRadiusLG: 8,
      },
      Drawer: {
        borderRadiusLG: 8,
      },
      Tabs: {
        colorPrimary: dark ? '#52a8ff' : '#0761d1',
      },
      Segmented: {
        borderRadius: 6,
        colorBgLayout: dark ? '#1c1c1c' : '#f2f2f2',
        colorBgElevated: dark ? '#141414' : '#ffffff',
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
        colorItemBgSelected: dark ? 'rgba(82, 168, 255, 0.13)' : 'rgba(7, 97, 209, 0.08)',
        colorItemTextSelected: dark ? '#52a8ff' : '#0761d1',
        colorItemBgHover: dark ? '#1c1c1c' : '#f2f2f2',
      },
    },
  }
})
</script>

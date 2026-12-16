if (typeof window !== 'undefined') {
  window.addEventListener(
    'error',
    (event) => {
      if (
        typeof event.message === 'string' &&
        (event.message.includes('ResizeObserver loop completed with undelivered notifications') ||
          event.message.includes('ResizeObserver loop limit exceeded'))
      ) {
        event.stopImmediatePropagation()
      }
    },
    true,
  )
}

import { createApp } from 'vue'
import { createPinia } from 'pinia'
// Ant Design 组件经 unplugin-vue-components 按需注册（见 vite.config.ts）；
// 这里只保留全局 reset 样式。message/Modal 等命令式 API 在使用处显式 import。
import 'ant-design-vue/dist/reset.css'
import './styles/design-tokens.css'
import './styles/theme.css'
import './styles/page-shell.css'
// 注意：不要在这里 import '@/utils/chartTheme'——它引用全套 echarts 模块，
// 同步引入会把 echarts chunk 拉进登录首屏。主题/组件注册在图表视图
// import useChartTheme 时（模块求值）自动完成。

import App from './App.vue'
import router from './router'
import { i18n, initI18n } from './locales'
import { verifyRuntimeMode } from './runtimeMode'

void Promise.all([
  verifyRuntimeMode(),
  initI18n().catch((err: unknown) => {
    throw new Error(`语言资源加载失败: ${err instanceof Error ? err.message : String(err)}`)
  }),
]).then(() => {
  const app = createApp(App)
  app.use(createPinia())
  app.use(router)
  app.use(i18n)
  app.mount('#app')
}).catch((error: unknown) => {
  const target = document.getElementById('app')
  if (target) {
    const message = document.createElement('p')
    message.textContent = error instanceof Error ? error.message : '应用初始化失败，请刷新页面或检查服务连接。'
    message.style.cssText = 'margin:3rem auto;max-width:40rem;padding:1.5rem;color:#9f2d20;font:16px sans-serif'
    target.replaceChildren(message)
  }
})

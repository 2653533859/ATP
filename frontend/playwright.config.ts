import { defineConfig, devices } from '@playwright/test'

/**
 * P2.4 E2E 配置：仅 chromium，mock 模式（fixtures 注入 page.route）。
 * 默认跑生产构建（vite build + vite preview），确保 vue-tsc、manualChunks、
 * 按需组件注册等构建期行为与线上一致；本地快速迭代可设 E2E_DEV=1 用 dev server。
 */
const useDevServer = process.env.E2E_DEV === '1'
const baseURL = 'http://127.0.0.1:5173'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 2,
  timeout: 90_000,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',

  use: {
    baseURL,
    locale: 'zh-CN',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    actionTimeout: 10_000,
    navigationTimeout: 60_000,
  },

  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
          ? { launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } }
          : {}),
      },
    },
  ],

  webServer: {
    command: useDevServer
      ? 'npm run dev -- --port 5173 --host 127.0.0.1'
      : 'npm run build && npm run preview -- --host 127.0.0.1 --port 5173 --strictPort',
    url: baseURL,
    // 生产构建必须使用本次构建产物；复用 5173 上的旧 dev server 会掩盖构建问题。
    reuseExistingServer: false,
    timeout: 240_000,
    stdout: 'ignore',
    stderr: 'pipe',
  },
})

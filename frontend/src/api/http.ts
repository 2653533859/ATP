import axios from 'axios'
import { useAuthStore } from '@/stores/auth'
import router from '@/router'
import { getRuntimeMode } from '@/runtimeMode'
import { getClientInfoSnapshot } from '@/composables/useClientApp'

const http = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
  withCredentials: true,
})

const prototypeWriteAllowedPaths = new Set(['/auth/login', '/auth/logout'])
export const prototypeWriteBlockedCode = 'prototype_write_blocked'

export function blocksPrototypeWrite(method?: string, url?: string) {
  if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA !== 'true') return false
  const normalizedMethod = (method || 'get').toLowerCase()
  if (['get', 'head', 'options'].includes(normalizedMethod)) return false
  const normalizedUrl = (url || '').split(/[?#]/, 1)[0]?.replace(/^\/api\/v1/, '') || ''
  return !prototypeWriteAllowedPaths.has(normalizedUrl)
}

export function getBackendOrigin() {
  const configuredOrigin = import.meta.env.VITE_BACKEND_ORIGIN?.trim()
  if (configuredOrigin) {
    return configuredOrigin.replace(/\/+$/, '')
  }

  const baseURL = http.defaults.baseURL ?? ''
  if (/^https?:\/\//.test(baseURL)) {
    return new URL(baseURL).origin
  }

  return import.meta.env.DEV ? 'http://localhost:8000' : window.location.origin
}

// 鉴权走同源 HttpOnly Cookie（withCredentials），请求不带 Authorization 头。
http.interceptors.request.use((config) => {
  if (blocksPrototypeWrite(config.method, config.url)) {
    return Promise.reject({ code: prototypeWriteBlockedCode })
  }
  config.headers['X-Requested-With'] = 'XMLHttpRequest'
  const desktopBridge = typeof window !== 'undefined' ? window.__ATP_DESKTOP__ : undefined
  const clientInfo = getClientInfoSnapshot()
  const currentMode = clientInfo?.is_client || desktopBridge?.isDesktop
    ? 'client'
    : (getRuntimeMode()?.mode || (import.meta.env.VITE_ATP_LOCAL_MODE === 'true' ? 'local' : 'server'))
  config.headers['X-ATP-Client-Mode'] = currentMode
  if (desktopBridge?.localToken) {
    config.headers['X-Local-Token'] = desktopBridge.localToken
  }
  return config
})

// 响应拦截：401 跳转登录
http.interceptors.response.use(
  (res) => res.data,
  async (error) => {
    if (error?.code === prototypeWriteBlockedCode) {
      return Promise.reject(error)
    }
    if (error.response?.status === 409 && typeof error.response?.data?.detail === 'string' && error.response.data.detail.includes('不一致')) {
      return Promise.reject(error.response.data.detail)
    }
    if (error.response?.status === 401) {
      const auth = useAuthStore()
      auth.clearSession()
      if (!error.config?.url?.endsWith('/auth/me')) {
        await router.push({ name: 'login' })
      }
    }
    const rawData = error.response?.data
    if (typeof Blob !== 'undefined' && rawData instanceof Blob && typeof rawData.text === 'function') {
      try {
        const text = await rawData.text()
        const parsed = JSON.parse(text) as { detail?: unknown; message?: unknown }
        if (parsed?.detail != null) {
          return Promise.reject(parsed.detail)
        }
        if (typeof parsed?.message === 'string' && parsed.message) {
          return Promise.reject(parsed.message)
        }
      } catch {
        // fallback to status/message when blob payload is not JSON
      }
    }
    return Promise.reject(rawData?.detail ?? error.message)
  },
)

export default http

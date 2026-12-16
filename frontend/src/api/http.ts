import axios from 'axios'
import type { AxiosRequestConfig, InternalAxiosRequestConfig } from 'axios'
import { useAuthStore } from '@/stores/auth'
import router from '@/router'
import { getClientInfoSnapshot } from '@/composables/useClientApp'
import { extractApiError } from '@/utils/apiError'

const http = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
  withCredentials: true,
})

export interface ApiError extends Error {
  status?: number
  detail?: unknown
  code?: string
  // 保留原始响应，兼容仍读取 error.response.data.detail 的旧调用点。
  response?: unknown
}

function buildApiError(error: unknown, detail: unknown, code?: string): ApiError {
  const source = error as { message?: string; response?: unknown } | undefined
  const apiError = new Error(extractApiError(detail, source?.message || '请求失败')) as ApiError
  apiError.name = 'ApiError'
  apiError.detail = detail
  apiError.code = code
  const response = source?.response as { status?: number } | undefined
  if (response) {
    apiError.status = response.status
    apiError.response = response
  }
  return apiError
}

type RetriableConfig = InternalAxiosRequestConfig & {
  _retried?: boolean
  skipAuthRefresh?: boolean
}

// 访问令牌过期后只发起一次刷新，并发的 401 共用同一个 Promise。
let refreshPromise: Promise<boolean> | null = null
const AUTH_NO_RETRY_PATHS = ['/auth/login', '/auth/refresh', '/auth/logout']

function isAuthEndpoint(url?: string): boolean {
  const path = (url || '').split(/[?#]/, 1)[0]
  return AUTH_NO_RETRY_PATHS.some((endpoint) => path === endpoint || path.endsWith(endpoint))
}

export function refreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = http
      .post('/auth/refresh', null, { skipAuthRefresh: true } as AxiosRequestConfig)
      .then(() => true)
      .catch(() => false)
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

const prototypeWriteAllowedPaths: Record<string, true> = {
  '/auth/login': true,
  '/auth/logout': true,
  '/auth/refresh': true,
}
export const prototypeWriteBlockedCode = 'prototype_write_blocked'

export function blocksPrototypeWrite(method?: string, url?: string) {
  if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA !== 'true') return false
  const normalizedMethod = (method || 'get').toLowerCase()
  if (['get', 'head', 'options'].includes(normalizedMethod)) return false
  const normalizedUrl = (url || '').split(/[?#]/, 1)[0]?.replace(/^\/api\/v1/, '') || ''
  return prototypeWriteAllowedPaths[normalizedUrl] !== true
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
  if (typeof FormData !== 'undefined' && config.data instanceof FormData) {
    // 大文件上传（APK/IPA/数据集中转/导出）远超默认 30s，避免客户端先断开而服务端继续处理。
    config.timeout = 300_000
  }
  config.headers['X-Requested-With'] = 'XMLHttpRequest'
  const desktopBridge = typeof window !== 'undefined' ? window.__ATP_DESKTOP__ : undefined
  const clientInfo = getClientInfoSnapshot()
  config.headers['X-ATP-Client-Mode'] = clientInfo?.is_client || desktopBridge?.isDesktop ? 'client' : 'server'
  if (desktopBridge?.localToken) {
    config.headers['X-Local-Token'] = desktopBridge.localToken
  }
  return config
})

let loginRedirectPromise: Promise<unknown> | null = null

export async function handleUnauthorizedSession(requestUrl?: string): Promise<void> {
  const auth = useAuthStore()
  const currentRoute = router.currentRoute?.value
  if (currentRoute?.name === 'login') {
    return
  }
  const cleanUrl = (requestUrl ?? '').split(/[?#]/, 1)[0]
  if (!loginRedirectPromise) {
    auth.clearSession()
    if (!cleanUrl.endsWith('/auth/me')) {
      const redirect = currentRoute?.fullPath
      const target = redirect && redirect !== '/' && !redirect.startsWith('/login')
        ? { name: 'login', query: { redirect } }
        : { name: 'login' }
      loginRedirectPromise = Promise.resolve(router.push(target))
        .catch(() => {})
        .finally(() => {
          loginRedirectPromise = null
        })
    }
  }
  if (loginRedirectPromise) {
    await loginRedirectPromise
  }
}

// 响应拦截：401 刷新/跳转登录，其余错误统一转成带 status/detail/code 的 Error。
http.interceptors.response.use(
  (res) => res.data,
  async (error) => {
    if (error?.code === prototypeWriteBlockedCode) {
      return Promise.reject(error)
    }
    const config = error.config as RetriableConfig | undefined
    const status = error.response?.status
    if (
      status === 401
      && config
      && !config.skipAuthRefresh
      && !config._retried
      && !isAuthEndpoint(config.url)
    ) {
      if (await refreshSession()) {
        config._retried = true
        return http(config)
      }
    }
    if (status === 401 && !config?.skipAuthRefresh && !isAuthEndpoint(config?.url)) {
      await handleUnauthorizedSession(error.config?.url)
    }
    const rawData = error.response?.data
    let detail: unknown = rawData?.detail ?? rawData?.message
    if (typeof Blob !== 'undefined' && rawData instanceof Blob && typeof rawData.text === 'function') {
      try {
        const text = await rawData.text()
        const parsed = JSON.parse(text) as { detail?: unknown; message?: unknown }
        if (parsed?.detail != null) {
          detail = parsed.detail
        } else if (typeof parsed?.message === 'string' && parsed.message) {
          detail = parsed.message
        }
      } catch {
        // fallback to status/message when blob payload is not JSON
      }
    }
    const code = status === 409 && typeof detail === 'string' && detail.includes('不一致')
      ? 'optimistic_lock_conflict'
      : undefined
    return Promise.reject(buildApiError(error, detail ?? rawData, code))
  },
)

export default http

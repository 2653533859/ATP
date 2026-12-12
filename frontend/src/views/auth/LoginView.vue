<template>
  <div class="login-page">
    <svg class="login-wave" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id="wave" x1="0" y1="0" x2="1" y2="0">
          <stop stop-color="var(--c-sider-accent)" />
          <stop offset=".55" stop-color="var(--c-primary)" />
          <stop offset="1" stop-color="var(--c-info)" />
        </linearGradient>
      </defs>
      <g fill="none" stroke="url(#wave)">
        <path
          v-for="i in 42"
          :key="i"
          :d="`M -10 ${270 + i * 9} C 380 ${-180 + i * 21} 820 ${1260 - i * 24} 1450 ${420 + i * 8}`"
        />
      </g>
    </svg>
    <div class="login-card">
      <div class="login-brand">
        <div class="brand-logo"><BrandLogoMark :size="44" /></div>
        <h1 class="brand-title">{{ t('login.title') }}</h1>
        <p class="brand-subtitle">{{ t('login.subtitle') }}</p>
      </div>
      <a-form ref="formRef" :model="form" @finish="onFinish" @validate="onFieldValidate" layout="vertical" class="login-form">
        <a-form-item name="username" :rules="[{ required: true, message: t('login.required_username') }]">
          <a-input v-model:value="form.username" :aria-label="t('login.username')" :placeholder="t('login.username')" size="large">
            <template #prefix><UserOutlined /></template>
          </a-input>
        </a-form-item>
        <a-form-item name="password" :rules="[{ required: true, message: t('login.required_password') }]">
          <a-input-password v-model:value="form.password" :aria-label="t('login.password')" :placeholder="t('login.password')" size="large">
            <template #prefix><LockOutlined /></template>
          </a-input-password>
        </a-form-item>
        <a-form-item>
          <a-button type="primary" html-type="submit" :loading="loading" block size="large">
            {{ t('login.submit') }}
          </a-button>
        </a-form-item>
      </a-form>
      <div class="lang-switch">
        <a-radio-group
          :value="currentLocale"
          size="small"
          button-style="solid"
          @change="onLocaleRadioChange"
        >
          <a-radio-button value="zh-CN">{{ t('lang.zh') }}</a-radio-button>
          <a-radio-button value="en-US">{{ t('lang.en') }}</a-radio-button>
        </a-radio-group>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, reactive, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { message } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { UserOutlined, LockOutlined } from '@ant-design/icons-vue'
import BrandLogoMark from '@/components/common/BrandLogoMark.vue'
import { useAuthStore } from '@/stores/auth'
import { getLocale, setLocale, type SupportedLocale } from '@/locales'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const { t } = useI18n()

const loading = ref(false)
const form = reactive({ username: '', password: '' })
const formRef = ref<{ validateFields?: (names?: string[]) => Promise<unknown> } | null>(null)
const failedFields = new Set<'username' | 'password'>()

const currentLocale = computed<SupportedLocale>(() => getLocale())

function onFieldValidate(name: unknown, status: boolean) {
  const field = Array.isArray(name) ? name[0] : name
  if (field !== 'username' && field !== 'password') return
  if (status) {
    failedFields.delete(field)
  } else {
    failedFields.add(field)
  }
}

async function onLocaleChange(value: SupportedLocale) {
  setLocale(value)
  await nextTick()
  if (failedFields.size > 0 && formRef.value?.validateFields) {
    await formRef.value.validateFields(Array.from(failedFields)).catch(() => undefined)
  }
}

function onLocaleRadioChange(event: { target?: { value?: unknown } }) {
  const value = event.target?.value
  if (value === 'zh-CN' || value === 'en-US') {
    onLocaleChange(value)
  }
}

function errorMessage(error: unknown, fallback: string) {
  if (typeof error === 'string') return error
  if (error instanceof Error) return error.message
  return fallback
}

async function onFinish() {
  loading.value = true
  try {
    await auth.login(form.username, form.password)
    const redirect = (route.query.redirect as string) || '/'
    await router.push(redirect)
  } catch (e: unknown) {
    message.error(errorMessage(e, t('login.failed')))
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  display: flex;
  justify-content: center;
  align-items: center;
  position: relative;
  min-height: 100dvh;
  padding: 24px;
  background:
    radial-gradient(ellipse at 15% 18%, var(--c-primary-ring), transparent 55%),
    radial-gradient(ellipse at 90% 85%, var(--c-info-soft), transparent 55%),
    var(--c-bg-body);
}
.login-wave {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0.48;
  pointer-events: none;
}
.login-card {
  width: 100%;
  position: relative;
  max-width: 412px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: 20px;
  box-shadow: var(--shadow-lg);
  padding: 40px clamp(20px, 5vw, 40px) 28px;
}
.login-form :deep(.ant-input-affix-wrapper),
.login-form :deep(.ant-btn) {
  min-height: 46px;
  border-radius: 10px;
}
.login-form :deep(.ant-input-prefix) {
  margin-inline-end: 10px;
  color: var(--c-text-tertiary);
}
.login-brand {
  text-align: center;
  margin-bottom: 30px;
}
.brand-logo {
  width: 44px;
  height: 44px;
  margin: 0 auto 14px;
  border-radius: var(--radius-sm);
  display: flex;
  align-items: center;
  justify-content: center;
}
.brand-title {
  margin: 0;
  font-size: 22px;
  font-weight: 600;
  color: var(--c-text);
  letter-spacing: -0.01em;
}
.brand-subtitle {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--c-text-secondary);
}
.lang-switch {
  margin-top: 4px;
  text-align: center;
}
</style>

import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import StartupConfigView from './StartupConfigView.vue'

const { messageSuccess, messageWarning, messageError, dependencyCheck } = vi.hoisted(() => ({
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  messageError: vi.fn(),
  dependencyCheck: vi.fn(),
}))

vi.mock('@/api', () => ({
  healthApi: { dependencies: dependencyCheck },
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) => {
      if (!params) return key
      return `${key}:${JSON.stringify(params)}`
    },
  }),
}))

vi.mock('ant-design-vue', () => ({
  message: { success: messageSuccess, warning: messageWarning, error: messageError },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  emits: ['click'],
  setup: (_props, { attrs, slots, emit }) => () => h(
    'button',
    { ...attrs, type: 'button', onClick: () => emit('click') },
    slots.default?.(),
  ),
})

const selectStub = defineComponent({
  name: 'ASelect',
  props: ['value', 'options'],
  emits: ['update:value'],
  setup: (props, { attrs, emit }) => () => h(
    'select',
    {
      ...attrs,
      value: props.value,
      onChange: (event: Event) => emit('update:value', (event.target as HTMLSelectElement).value),
    },
    (props.options || []).map((opt: { label: string; value: string }) =>
      h('option', { value: opt.value }, opt.label)),
  ),
})

function mountPage() {
  return mount(StartupConfigView, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        AFormItem: passthrough('AFormItem'),
        AInput: passthrough('AInput'),
        AInputNumber: passthrough('AInputNumber'),
        AInputPassword: passthrough('AInputPassword'),
        ASelect: selectStub,
        ASpace: passthrough('ASpace'),
        ASwitch: passthrough('ASwitch'),
        ATabPane: passthrough('ATabPane'),
        ATabs: passthrough('ATabs'),
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
      },
    },
  })
}

describe('StartupConfigView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    dependencyCheck.mockReset()
    localStorage.clear()
  })

  it('exposes the complete startup configuration and generates env content', () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    expect(vm.fieldCount).toBe(144)
    expect(vm.envContent).toContain('POSTGRES_POOL_SIZE=5')
    expect(vm.envContent).toContain('POSTGRES_SYNC_POOL_SIZE=3')
    expect(vm.envContent).toContain('PERFORMANCE_K8S_ENABLED=false')
    expect(vm.envContent).toContain('PERFORMANCE_K8S_NAMESPACE=atp-single-node')
    expect(vm.envContent).toContain('PERFORMANCE_K8S_IMAGE=')
    expect(vm.envContent).toContain('PERFORMANCE_K8S_ENV_SECRET=')
    // 没有任何启动入口读取 CELERY_CONCURRENCY（Worker 固定 solo 单槽位），页面不应再生成它
    expect(vm.envContent).not.toContain('CELERY_CONCURRENCY')
    expect(vm.envContent).toContain('POSTGRES_HOST=postgres')
    expect(vm.envContent).toContain('POSTGRES_CONNECT_TIMEOUT_SECONDS=5')
    expect(vm.envContent).toContain('POSTGRES_MIGRATION_USER=')
    expect(vm.envContent).toContain('POSTGRES_MIGRATION_PASSWORD=')
    expect(vm.envContent).toContain('REDIS_CONNECT_TIMEOUT_SECONDS=5')
    expect(vm.envContent).toContain('REDIS_USERNAME=')
    expect(vm.envContent).toContain('MINIO_CONNECT_TIMEOUT_SECONDS=5')
    expect(vm.envContent).toContain('MINIO_ACCESS_KEY=')
    expect(vm.envContent).toContain('MINIO_SECRET_KEY=')
    expect(vm.envContent).toContain('MINIO_READ_TIMEOUT_SECONDS=60')
    expect(vm.envContent).toContain('MINIO_LIFECYCLE_ABORT_INCOMPLETE_DAYS=1')
    expect(vm.envContent).toContain('MINIO_LIFECYCLE_EXPIRATION_RULES_JSON="[]"')
    expect(vm.envContent).toContain('CELERY_QUEUES=default,android,mobile_special,ios,ai,maintenance,performance')
    expect(vm.envContent).toContain('WEB_EXECUTION_QUEUE=default')
    expect(vm.envContent).toContain('PROTOCOL_EXECUTION_QUEUE=default')
    expect(vm.envContent).toContain('EXECUTION_RUN_LEASE_TTL_SECONDS=90')
    expect(vm.envContent).toContain('EXECUTION_RUN_LEASE_HEARTBEAT_SECONDS=30')
    expect(vm.envContent).toContain('EXECUTION_RUN_LEASE_RECONCILE_INTERVAL_SECONDS=60')
    expect(vm.envContent).toContain('VITE_ENABLE_PROTOTYPE_DATA=false')
    expect(vm.envContent).toContain('ADB_SCAN_MODE=local')
    expect(vm.envContent).toContain('PERFORMANCE_EXECUTORS=k6,locust,grpc')
    expect(vm.envContent).toContain('WEB_RECORDER_MODE=local')
    expect(vm.envContent).toContain('WEB_RECORDER_WORKER_QUEUE_PREFIX=atp:web-recording:commands')
    expect(vm.envContent).toContain('WEB_RECORDER_SESSION_TTL_SECONDS=3600')
    expect(vm.envContent).toContain('NOTIFICATION_DELIVERY_CLEANUP_ENABLED=true')
    expect(vm.envContent).toContain('NOTIFICATION_DELIVERY_RETENTION_DAYS=30')
    expect(vm.envContent).toContain('AUDIT_LOG_CLEANUP_ENABLED=false')
    expect(vm.envContent).toContain('AUDIT_LOG_RETENTION_DAYS=365')
    expect(vm.envContent).toContain('AI_HEALING_APPLY_ENABLED=false')
    expect(vm.envContent).toContain('VITE_BACKEND_ORIGIN=')
    expect(vm.profileOptions).toHaveLength(4)
    expect(vm.isReady).toBe(false)
  })

  it('applies the Windows performance-agent startup profile', () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.applyProfile('performance-agent')

    expect(vm.selectedProfile).toBe('performance-agent')
    expect(vm.config.POSTGRES_USER).toBe('<database-user>')
    expect(vm.config.MINIO_ROOT_USER).toBe('<minio-user>')
    expect(vm.config.CELERY_QUEUES).toBe('performance.worker-a')
    expect(vm.config.PERFORMANCE_NODE_ID).toBe('performance-win-worker-a')
    expect(vm.config.PERFORMANCE_NODE_QUEUE).toBe('performance.worker-a')
    expect(vm.config.PERFORMANCE_EXECUTORS).toBe('jmeter,grpc')
    expect(vm.config.ADB_SCAN_ENABLED).toBe(false)
    expect(vm.envContent).toContain('PERFORMANCE_NODE_ENABLED=true')
  })

  it('applies presets and saves a browser-local draft', () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.applyPreset('remote')
    expect(vm.config.POSTGRES_HOST).toBe('<server-host>')
    expect(vm.config.POSTGRES_USER).toBe('<database-user>')
    expect(vm.config.REDIS_HOST).toBe('<server-host>')
    expect(vm.config.MINIO_HOST).toBe('<server-host>')
    expect(vm.config.MINIO_ROOT_USER).toBe('<minio-user>')
    expect(vm.missingRequired).toEqual(expect.arrayContaining(['POSTGRES_HOST', 'REDIS_HOST', 'MINIO_HOST']))
    expect(vm.missingRequired).toEqual(expect.arrayContaining(['POSTGRES_USER', 'MINIO_ROOT_USER']))
    expect(vm.isDirty).toBe(true)

    vm.saveDraft()
    const saved = JSON.parse(localStorage.getItem('atp-startup-config-draft-v1')!)
    expect(saved).toMatchObject({
      POSTGRES_HOST: '<server-host>',
      POSTGRES_USER: '<database-user>',
      REDIS_HOST: '<server-host>',
      MINIO_HOST: '<server-host>',
      MINIO_ROOT_USER: '<minio-user>',
    })
    expect(saved.POSTGRES_PASSWORD).toBeUndefined()
    expect(saved.POSTGRES_MIGRATION_PASSWORD).toBeUndefined()
    expect(saved.MINIO_SECRET_KEY).toBeUndefined()
    expect(saved.APP_SECRET_KEY).toBeUndefined()
    expect(localStorage.getItem('atp-startup-profile-v1')).toBe('remote-infra')
    expect(vm.isDirty).toBe(false)
    expect(messageSuccess).toHaveBeenCalled()
  })

  it('flags missing required values and restores the example preset', () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.config.POSTGRES_HOST = ''
    vm.config.APP_SECRET_KEY = 'short'
    expect(vm.missingRequired).toContain('POSTGRES_HOST')
    expect(vm.isReady).toBe(false)

    vm.resetDefaults()
    expect(vm.config.POSTGRES_HOST).toBe('postgres')
    expect(vm.config.APP_SECRET_KEY.length).toBeGreaterThanOrEqual(32)
    expect(vm.isReady).toBe(false)
  })

  it('requires optional least-privilege credentials to be configured as pairs', async () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.config.POSTGRES_MIGRATION_USER = 'atp_migrator'
    vm.config.MINIO_ACCESS_KEY = 'atp-app'
    await wrapper.vm.$nextTick()

    expect(vm.missingRequired).toContain('POSTGRES_MIGRATION_USER/POSTGRES_MIGRATION_PASSWORD')
    expect(vm.missingRequired).toContain('MINIO_ACCESS_KEY/MINIO_SECRET_KEY')

    vm.config.POSTGRES_MIGRATION_PASSWORD = 'migration-secret'
    vm.config.MINIO_SECRET_KEY = 'minio-secret'
    await wrapper.vm.$nextTick()

    expect(vm.missingRequired).not.toContain('POSTGRES_MIGRATION_USER/POSTGRES_MIGRATION_PASSWORD')
    expect(vm.missingRequired).not.toContain('MINIO_ACCESS_KEY/MINIO_SECRET_KEY')
  })

  it('removes secrets left by an older browser draft format', () => {
    localStorage.setItem('atp-startup-config-draft-v1', JSON.stringify({
      POSTGRES_HOST: 'db.example.com',
      POSTGRES_PASSWORD: 'old-secret',
      POSTGRES_MIGRATION_PASSWORD: 'old-migration-secret',
      MINIO_SECRET_KEY: 'old-minio-secret',
      APP_SECRET_KEY: 'old-app-secret',
    }))

    const wrapper = mountPage()
    const vm = wrapper.vm as any
    const saved = JSON.parse(localStorage.getItem('atp-startup-config-draft-v1')!)

    expect(vm.config.POSTGRES_HOST).toBe('db.example.com')
    expect(saved.POSTGRES_PASSWORD).toBeUndefined()
    expect(saved.POSTGRES_MIGRATION_PASSWORD).toBeUndefined()
    expect(saved.MINIO_SECRET_KEY).toBeUndefined()
    expect(saved.APP_SECRET_KEY).toBeUndefined()
  })

  it('checks current PostgreSQL, Redis, and MinIO connectivity', async () => {
    dependencyCheck.mockResolvedValue({
      status: 'degraded',
      checked_at: '2026-08-13T10:00:00Z',
      dependencies: {
        postgres: { status: 'ok', latency_ms: 2.1, code: 'ok' },
        redis: { status: 'error', latency_ms: 30, code: 'unreachable' },
        minio: { status: 'error', latency_ms: 30, code: 'timeout' },
      },
    })

    const wrapper = mountPage()
    const vm = wrapper.vm as any

    await vm.checkDependencies()

    expect(dependencyCheck).toHaveBeenCalledOnce()
    expect(vm.dependencyRows).toHaveLength(3)
    expect(vm.dependencyRows.find((item: any) => item.key === 'redis')).toMatchObject({ status: 'error' })
    expect(wrapper.text()).toContain('system_pages.startup_config.dependency_codes.unreachable')
    expect(wrapper.text()).toContain('system_pages.startup_config.dependency_codes.timeout')
    expect(messageWarning).toHaveBeenCalled()
  })

  it('splits the page header from the multi-row toolbar and preserves keyboard control order', async () => {
    const wrapper = mountPage()
    const header = wrapper.find('header.config-header')
    const toolbar = wrapper.find('section.config-toolbar')
    const readiness = wrapper.find('section.readiness-strip')

    expect(header.exists()).toBe(true)
    expect(header.classes()).not.toContain('config-toolbar')
    expect(toolbar.exists()).toBe(true)
    expect(toolbar.find('.toolbar-groups').exists()).toBe(true)
    expect(toolbar.find('.toolbar-actions').exists()).toBe(true)
    expect(readiness.exists()).toBe(true)

    const controls = toolbar.findAll('select, button').map((node) => node.attributes('aria-label') || node.text().trim())
    expect(controls).toEqual([
      'system_pages.startup_config.profile_title',
      'system_pages.startup_config.preset_docker',
      'system_pages.startup_config.preset_remote',
      'system_pages.startup_config.preset_reset',
      'system_pages.startup_config.action.save',
      'system_pages.startup_config.action.copy',
      'system_pages.startup_config.action.download',
    ])

    await toolbar.find('select').setValue('performance-agent')
    expect((wrapper.vm as any).selectedProfile).toBe('performance-agent')
    expect((wrapper.vm as any).config.PERFORMANCE_NODE_ENABLED).toBe(true)

    await toolbar.findAll('button').find((b) => b.text().includes('preset_remote'))!.trigger('click')
    expect((wrapper.vm as any).config.POSTGRES_HOST).toBe('<server-host>')
    expect((wrapper.vm as any).isDirty).toBe(true)
    expect(readiness.text()).toContain('system_pages.startup_config.required_missing')

    await toolbar.findAll('button').find((b) => b.text().includes('action.save'))!.trigger('click')
    expect((wrapper.vm as any).isDirty).toBe(false)
    expect(header.text()).toContain('system_pages.startup_config.draft_saved')
    expect(header.text()).not.toContain('system_pages.startup_config.readiness_warn')
    expect(header.text()).not.toContain('system_pages.startup_config.readiness_ready')
    expect(wrapper.find('.config-alert').text()).not.toContain('system_pages.startup_config.storage_note')
  })
})

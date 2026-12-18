<template>
  <div class="graphite-page env-page">
    <header class="view-heading">
      <div class="env-heading-main">
        <div class="env-heading-title-row">
          <h1>{{ t('system_pages.environment.title') }}</h1>
          <a-tag v-if="selectedProjectId && !canModify" class="env-readonly-tag" data-test="readonly-badge">
            {{ readOnlyLabel }}
          </a-tag>
        </div>
        <p class="view-subtitle" data-test="project-scope-desc">
          <template v-if="currentProject">
            {{ projectScopeLabel(currentProject.name) }}
          </template>
          <template v-else>
            {{ unselectedScopeSubtitle }}
          </template>
        </p>
      </div>

      <div class="view-actions">
        <a-select
          v-model:value="(selectedProjectId as number | undefined)"
          :aria-label="t('mobile_special.select_project')"
          :placeholder="t('mobile_special.select_project')"
          class="env-project-select"
          :options="projectOptions"
          :loading="projectsLoading"
          allow-clear
          data-test="project-select"
          @change="onProjectChange"
        />
        <a-button
          :disabled="!selectedProjectId || projectsLoading"
          :loading="loading"
          data-test="refresh-envs-btn"
          @click="refreshCurrentProject"
        >
          {{ t('common.refresh') }}
        </a-button>
        <a-button
          v-if="canModify"
          type="primary"
          :disabled="!selectedProjectId"
          data-test="create-env-btn"
          @click="openCreateModal"
        >
          <PlusOutlined /> {{ t('system_pages.environment.new') }}
        </a-button>
      </div>
    </header>

    <section class="env-data-area" aria-live="polite">
      <!-- State 1: Loading projects on initial boot -->
      <div v-if="projectsLoading" class="env-state-panel" data-test="loading" data-spinning="true">
        <a-spin :spinning="true" />
        <p class="env-state-desc">{{ loadingProjectsText }}</p>
      </div>

      <!-- State 2: Failed to load project list -->
      <div v-else-if="projectLoadError" class="env-state-panel is-error" role="alert" data-test="project-error-state">
        <strong class="env-state-title">{{ t('system_pages.environment.msg.load_projects_failed') }}</strong>
        <p class="env-state-desc">{{ projectLoadError }}</p>
        <a-button type="primary" data-test="project-retry-btn" @click="loadProjects">
          {{ retryLabel }}
        </a-button>
      </div>

      <!-- State 3: No project selected -->
      <div v-else-if="!selectedProjectId" class="env-state-panel" data-test="unselected-project-state">
        <a-empty :description="t('system_pages.environment.select_project_first')">
          <p class="env-state-desc">{{ unselectedGuidanceText }}</p>
          <a-space wrap>
            <a-button
              v-if="projectOptions.length"
              type="primary"
              data-test="select-first-project-btn"
              @click="selectFirstProject"
            >
              {{ enterProjectLabel(projectOptions[0]?.label || '') }}
            </a-button>
            <a-button data-test="go-projects-btn" @click="goToProjects">
              {{ projectsEntryLabel }}
            </a-button>
          </a-space>
        </a-empty>
      </div>

      <!-- State 4a: Loading environments (when no rows are displayed) -->
      <div
        v-else-if="loading && environments.length === 0"
        class="env-state-panel"
        data-test="loading"
        data-spinning="true"
      >
        <a-spin :spinning="true" />
        <p class="env-state-desc">{{ loadingEnvsText }}</p>
      </div>

      <!-- State 4b: Environment list load failure -->
      <div v-else-if="loadError" class="env-state-panel is-error" role="alert" data-test="env-error-state">
        <strong class="env-state-title">{{ t('system_pages.environment.msg.load_envs_failed') }}</strong>
        <p class="env-state-desc">{{ loadError }}</p>
        <a-button type="primary" data-test="env-retry-btn" @click="loadEnvironments">
          {{ retryLabel }}
        </a-button>
      </div>

      <!-- State 4c: Empty environment list -->
      <div v-else-if="environments.length === 0" class="env-state-panel" data-test="empty">
        <a-empty :description="t('system_pages.environment.no_environments')">
          <p class="env-state-desc">{{ emptyGuidanceText }}</p>
          <a-button
            v-if="canModify"
            type="primary"
            data-test="empty-create-env-btn"
            @click="openCreateModal"
          >
            <PlusOutlined /> {{ t('system_pages.environment.new') }}
          </a-button>
        </a-empty>
      </div>

      <!-- State 4d: Populated environment table -->
      <div v-else class="env-table-wrap">
        <a-table
          class="records-table env-table"
          :columns="envColumns"
          :data-source="environments"
          :loading="loading"
          :pagination="false"
          :scroll="environments.length ? { x: 880 } : undefined"
          row-key="id"
          data-test="env-table"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'name'">
              <div class="env-name-cell">
                <a-tooltip :title="asEnv(record).name">
                  <button
                    type="button"
                    class="env-name-btn"
                    :title="asEnv(record).name"
                    @click="selectEnv(asEnv(record))"
                  >
                    <span class="env-name-text">{{ asEnv(record).name }}</span>
                  </button>
                </a-tooltip>
                <div
                  v-if="asEnv(record).description"
                  class="env-desc-sub"
                  :title="asEnv(record).description || undefined"
                >
                  {{ asEnv(record).description }}
                </div>
              </div>
            </template>

            <template v-else-if="column.key === 'urls'">
              <div v-if="asEnv(record).base_url || asEnv(record).web_base_url" class="env-urls-cell">
                <div v-if="asEnv(record).base_url" class="env-url-line">
                  <span class="env-url-badge">API</span>
                  <a-tooltip :title="asEnv(record).base_url">
                    <span class="env-url-text" :title="asEnv(record).base_url || undefined">
                      {{ asEnv(record).base_url }}
                    </span>
                  </a-tooltip>
                </div>
                <div v-if="asEnv(record).web_base_url" class="env-url-line">
                  <span class="env-url-badge">Web</span>
                  <a-tooltip :title="asEnv(record).web_base_url">
                    <span class="env-url-text" :title="asEnv(record).web_base_url || undefined">
                      {{ asEnv(record).web_base_url }}
                    </span>
                  </a-tooltip>
                </div>
              </div>
              <span v-else class="muted-text">-</span>
            </template>

            <template v-else-if="column.key === 'auth'">
              <div class="env-auth-cell">
                <template v-if="asEnv(record).auth_config?.enabled">
                  <span class="record-state" :data-status="authStatusCode(asEnv(record))">
                    {{ authStatusText(asEnv(record)) }}
                  </span>
                </template>
                <span v-else class="record-state" data-status="neutral">
                  {{ t('common.disabled') }}
                </span>
              </div>
            </template>

            <template v-else-if="column.key === 'updated_at'">
              <a-tooltip :title="formatLocalDateTime(asEnv(record).updated_at)">
                <span class="env-time tabular-nums" :title="formatLocalDateTime(asEnv(record).updated_at)">
                  {{ formatShortTime(asEnv(record).updated_at) }}
                </span>
              </a-tooltip>
            </template>

            <template v-else-if="column.key === 'actions'">
              <div class="atp-row-actions">
                <a-button
                  type="link"
                  size="small"
                  data-test="env-config-btn"
                  @click="selectEnv(asEnv(record))"
                >
                  {{ canModify ? configActionLabel : viewConfigActionLabel }}
                </a-button>
                <template v-if="canModify">
                  <a-button
                    type="link"
                    size="small"
                    data-test="env-edit-btn"
                    @click="openEditModal(asEnv(record))"
                  >
                    {{ t('common.edit') }}
                  </a-button>
                  <a-dropdown
                    :trigger="['click']"
                    placement="bottomRight"
                    overlay-class-name="atp-compact-dropdown"
                  >
                    <a-button
                      size="small"
                      class="env-more-btn"
                      :aria-label="t('common.more')"
                      :title="t('common.more')"
                      data-test="env-more-btn"
                    >
                      <MoreOutlined />
                    </a-button>
                    <template #overlay>
                      <a-menu>
                        <a-menu-item key="variables" @click="selectEnv(asEnv(record), 'variables')">
                          {{ t('system_pages.environment.variables_title') }}
                        </a-menu-item>
                        <a-menu-item key="auth" @click="selectEnv(asEnv(record), 'auth')">
                          {{ authTabLabel }}
                        </a-menu-item>
                        <a-menu-divider />
                        <a-menu-item
                          key="delete"
                          danger
                          data-test="env-delete-menu-item"
                          @click="confirmDeleteEnv(asEnv(record))"
                        >
                          {{ t('common.delete') }}
                        </a-menu-item>
                      </a-menu>
                    </template>
                  </a-dropdown>
                </template>
              </div>
            </template>
          </template>
        </a-table>
      </div>
    </section>

    <!-- Variables & Auto-Login Auth Drawer -->
    <a-drawer
      v-model:open="configDrawerOpen"
      :title="selectedEnv ? t('system_pages.environment.variables_for', { name: selectedEnv.name }) : t('system_pages.environment.variables_title')"
      :width="760"
      :mask-closable="false"
      data-test="env-config-drawer"
      @close="closeConfigDrawer"
    >
      <template v-if="selectedEnv">
        <a-alert
          v-if="!canModify"
          type="info"
          show-icon
          class="env-drawer-notice"
          :message="readOnlyBannerText"
        />

        <a-tabs v-model:activeKey="rightTab" size="small">
          <a-tab-pane key="variables" :tab="t('system_pages.environment.variables_title')">
            <div v-if="selectedEnv.base_url || selectedEnv.web_base_url" class="env-base-url-box">
              <div v-if="selectedEnv.base_url" class="env-base-url-row">
                <b>默认接口地址 (base_url):</b>
                <span class="env-base-url-val">{{ selectedEnv.base_url }}</span>
              </div>
              <div v-if="selectedEnv.web_base_url" class="env-base-url-row">
                <b>WebUI 地址 (web_base_url):</b>
                <span class="env-base-url-val">{{ selectedEnv.web_base_url }}</span>
              </div>
              <div class="env-base-url-tip">
                提示：已配置的测试地址会自动注入为 &#123;&#123;base_url&#125;&#125; / &#123;&#123;web_base_url&#125;&#125;，并支持以 <code>/</code> 开头的相对路径自动拼接。
              </div>
            </div>

            <div v-if="canModify" class="env-vars-toolbar">
              <a-space wrap>
                <a-button type="dashed" data-test="add-var-btn" @click="addVariable">
                  {{ t('system_pages.environment.add_variable') }}
                </a-button>
                <TemplatePickerPopover
                  :items="envPresetPickerItems"
                  :width="360"
                  placement="bottomLeft"
                  :searchable="false"
                  @select="(item) => handleApplyEnvPreset({ key: item.id })"
                >
                  <a-button>{{ t('system_pages.environment.apply_preset') }}</a-button>
                </TemplatePickerPopover>
              </a-space>
            </div>

            <div v-if="varsLoading" class="env-state-panel env-drawer-state" data-test="vars-loading">
              <a-spin :spinning="true" />
            </div>

            <div v-else-if="varsError" class="env-state-panel env-drawer-state is-error" role="alert" data-test="vars-error">
              <strong class="env-state-title">{{ t('system_pages.environment.msg.load_vars_failed') }}</strong>
              <p class="env-state-desc">{{ varsError }}</p>
              <a-button type="primary" size="small" @click="loadVariables">
                {{ retryLabel }}
              </a-button>
            </div>

            <div v-else-if="editingVars.length === 0" class="env-state-panel env-drawer-state" data-test="vars-empty">
              <a-empty :description="emptyVarsText">
                <a-button v-if="canModify" type="dashed" size="small" @click="addVariable">
                  {{ t('system_pages.environment.add_variable') }}
                </a-button>
              </a-empty>
            </div>

            <a-table
              v-else
              class="records-table embedded-table"
              :data-source="editingVars"
              :columns="varColumns"
              :pagination="false"
              :scroll="editingVars.length ? { x: 540 } : undefined"
              row-key="_idx"
              size="small"
            >
              <template #bodyCell="{ column, record, index }">
                <template v-if="column.key === 'key'">
                  <a-input
                    v-model:value="asVar(record).key"
                    :disabled="!canModify"
                    :placeholder="t('system_pages.environment.key_placeholder')"
                  />
                </template>
                <template v-else-if="column.key === 'value'">
                  <a-input-password
                    v-if="asVar(record).is_secret"
                    v-model:value="asVar(record).value"
                    :disabled="!canModify"
                    :placeholder="asVar(record)._wasSecret ? t('system_pages.environment.keep_secret_placeholder') : t('system_pages.environment.value_placeholder')"
                  />
                  <a-input
                    v-else
                    v-model:value="asVar(record).value"
                    :disabled="!canModify"
                    :placeholder="t('system_pages.environment.value_placeholder')"
                  />
                </template>
                <template v-else-if="column.key === 'is_secret'">
                  <a-switch v-model:checked="asVar(record).is_secret" :disabled="!canModify" />
                </template>
                <template v-else-if="column.key === 'action'">
                  <a-button
                    v-if="canModify"
                    type="link"
                    danger
                    size="small"
                    @click="removeVariable(index)"
                  >
                    {{ t('common.delete') }}
                  </a-button>
                  <span v-else class="muted-text">-</span>
                </template>
              </template>
            </a-table>

            <div v-if="canModify && !varsLoading && !varsError" class="env-drawer-footer">
              <a-button type="primary" :loading="saving" data-test="save-vars-btn" @click="handleSaveVars">
                {{ t('system_pages.environment.save_variables') }}
              </a-button>
            </div>
          </a-tab-pane>

          <a-tab-pane key="auth" :tab="authTabLabel">
            <div class="env-auth-pane">
              <div class="env-auth-header">
                <a-space wrap>
                  <a-switch v-model:checked="authForm.enabled" :disabled="!canModify" />
                  <span><b>启用环境级自动登录</b>（单接口调试与执行时自动获取并注入 Token / Cookie）</span>
                </a-space>
                <a-space v-if="selectedEnv.auth_cache_status">
                  <a-tag :color="selectedEnv.auth_cache_status.has_cache && !selectedEnv.auth_cache_status.expired ? 'green' : 'default'">
                    <template v-if="selectedEnv.auth_cache_status.has_cache && !selectedEnv.auth_cache_status.expired">
                      已缓存登录态（变量: {{ (selectedEnv.auth_cache_status.variable_keys || []).join(', ') || 'Cookie' }}）
                    </template>
                    <template v-else-if="selectedEnv.auth_cache_status.has_cache">
                      登录态缓存已过期
                    </template>
                    <template v-else>
                      暂无缓存
                    </template>
                  </a-tag>
                </a-space>
              </div>

              <a-form v-if="authForm.enabled" layout="vertical" size="small">
                <a-form-item label="获取方式">
                  <a-radio-group v-model:value="authForm.mode" :disabled="!canModify" button-style="solid">
                    <a-radio-button value="http">直接配置登录接口</a-radio-button>
                    <a-radio-button value="case">复用已有登录用例</a-radio-button>
                  </a-radio-group>
                </a-form-item>

                <template v-if="authForm.mode === 'case'">
                  <a-form-item label="选择 API 登录用例（将按步骤执行并保留 Cookie 与提取变量）">
                    <a-select
                      v-model:value="(authForm.login_case_id as number | undefined)"
                      :disabled="!canModify"
                      :options="apiLoginCaseOptions"
                      allow-clear
                      show-search
                      option-filter-prop="label"
                      placeholder="请选择项目下的 API 登录用例"
                    />
                  </a-form-item>
                </template>

                <template v-else>
                  <a-row :gutter="12">
                    <a-col :xs="24" :sm="6">
                      <a-form-item label="请求方法">
                        <a-select v-model:value="authForm.method" :disabled="!canModify">
                          <a-select-option value="POST">POST</a-select-option>
                          <a-select-option value="GET">GET</a-select-option>
                          <a-select-option value="PUT">PUT</a-select-option>
                        </a-select>
                      </a-form-item>
                    </a-col>
                    <a-col :xs="24" :sm="18">
                      <a-form-item label="登录接口地址（支持相对路径如 /api/v1/auth/login 或完整 URL）">
                        <a-input v-model:value="authForm.url" :disabled="!canModify" placeholder="/api/v1/auth/login" />
                      </a-form-item>
                    </a-col>
                  </a-row>
                  <a-form-item label="请求体类型与内容（JSON）">
                    <a-radio-group v-model:value="authForm.body_type" :disabled="!canModify" class="env-body-type-group">
                      <a-radio-button value="json">JSON</a-radio-button>
                      <a-radio-button value="form">Form</a-radio-button>
                      <a-radio-button value="none">None</a-radio-button>
                    </a-radio-group>
                    <a-textarea
                      v-if="authForm.body_type !== 'none'"
                      v-model:value="authBodyText"
                      :disabled="!canModify"
                      :rows="4"
                      placeholder='{"username": "{{auth_username}}", "password": "{{auth_password}}"}'
                    />
                    <div class="env-auth-hint">
                      建议将账号密码保存为左侧「环境变量」中的敏感字段（如 <code>auth_password</code>），此处用 <code>&#123;&#123;auth_password&#125;&#125;</code> 引用；直接填写明文密码也会在读取响应中自动脱敏。
                    </div>
                  </a-form-item>
                </template>

                <a-form-item label="提取变量（如 JSONPath $.data.token -> token）">
                  <div v-for="(ext, idx) in authForm.extractions" :key="idx" class="env-auth-extraction-row">
                    <a-input v-model:value="ext.variable" :disabled="!canModify" placeholder="变量名，如 token" class="env-ext-var" />
                    <a-select v-model:value="ext.type" :disabled="!canModify" class="env-ext-type">
                      <a-select-option value="jsonpath">JSONPath</a-select-option>
                      <a-select-option value="regex">Regex</a-select-option>
                      <a-select-option value="xpath">XPath</a-select-option>
                    </a-select>
                    <a-input v-model:value="ext.expression" :disabled="!canModify" placeholder="表达式，如 $.data.access_token" class="env-ext-expr" />
                    <a-button v-if="canModify" danger size="small" @click="removeAuthExtraction(idx)">
                      {{ t('common.delete') }}
                    </a-button>
                  </div>
                  <a-button v-if="canModify" type="dashed" size="small" @click="addAuthExtraction">
                    + 添加提取变量
                  </a-button>
                </a-form-item>

                <a-row :gutter="12">
                  <a-col :xs="24" :sm="8">
                    <a-form-item label="自动注入请求头名">
                      <a-input v-model:value="authForm.inject_header_name" :disabled="!canModify" placeholder="Authorization" />
                    </a-form-item>
                  </a-col>
                  <a-col :xs="24" :sm="16">
                    <a-form-item label="请求头值模板">
                      <a-input v-model:value="authForm.inject_header_template" :disabled="!canModify" placeholder="Bearer {{token}}" />
                    </a-form-item>
                  </a-col>
                </a-row>

                <a-row :gutter="12">
                  <a-col :xs="24" :sm="12">
                    <a-form-item label="自动保留并注入登录 Cookie">
                      <a-switch v-model:checked="authForm.persist_cookies" :disabled="!canModify" />
                    </a-form-item>
                  </a-col>
                  <a-col :xs="24" :sm="12">
                    <a-form-item label="登录态缓存有效期（秒）">
                      <a-input-number v-model:value="authForm.cache_ttl_seconds" :disabled="!canModify" :min="30" :max="86400" style="width: 100%" />
                    </a-form-item>
                  </a-col>
                </a-row>
              </a-form>

              <div v-if="canModify" class="env-drawer-footer env-auth-actions">
                <a-button :disabled="!selectedEnv.auth_cache_status?.has_cache" :loading="authClearing" @click="handleClearAuthCache">
                  清空缓存
                </a-button>
                <a-button :disabled="!authForm.enabled" :loading="authRefreshing" @click="handleRefreshAuth">
                  保存并立即测试刷新登录态
                </a-button>
                <a-button type="primary" :loading="authSaving" @click="handleSaveAuthConfig">
                  保存鉴权配置
                </a-button>
              </div>
            </div>
          </a-tab-pane>
        </a-tabs>
      </template>
    </a-drawer>

    <!-- Create/Edit modal -->
    <a-modal
      v-model:open="showCreateModal"
      :title="editingEnv ? t('system_pages.environment.edit') : t('system_pages.environment.new')"
      :confirm-loading="envSaving"
      :ok-text="t('common.save')"
      :cancel-text="t('common.cancel')"
      width="520px"
      centered
      @ok="handleSaveEnv"
      @cancel="resetEnvForm"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('common.name')" required>
          <a-input v-model:value="envForm.name" :placeholder="t('system_pages.environment.name_placeholder')" />
        </a-form-item>
        <a-form-item label="默认接口地址 (Base URL)">
          <a-input v-model:value="envForm.base_url" placeholder="https://api-staging.example.com" />
        </a-form-item>
        <a-form-item label="WebUI 测试地址（可选，留空默认复用接口地址）">
          <a-input v-model:value="envForm.web_base_url" placeholder="https://web-staging.example.com" />
        </a-form-item>
        <a-form-item :label="t('common.description')">
          <a-textarea v-model:value="envForm.description" :rows="2" :placeholder="t('system_pages.environment.desc_placeholder')" />
        </a-form-item>
        <a-form-item v-if="!editingEnv" :label="t('system_pages.environment.initial_preset')" style="margin-bottom: 0">
          <a-select
            v-model:value="initialPresetId"
            allow-clear
            :placeholder="t('system_pages.environment.initial_preset_placeholder')"
          >
            <a-select-option v-for="preset in ENVIRONMENT_VARIABLE_PRESETS" :key="preset.id" :value="preset.id">
              {{ preset.label }}
            </a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { MoreOutlined, PlusOutlined } from '@ant-design/icons-vue'
import { message, Modal } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import {
  caseApi,
  environmentApi,
  projectApi,
  type CaseSummaryItem,
  type EnvAuthConfig,
  type EnvironmentItem,
  type ProjectItem,
} from '@/api'
import TemplatePickerPopover from '@/components/common/TemplatePickerPopover.vue'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { ENVIRONMENT_VARIABLE_PRESETS } from '@/utils/apiTemplates'
import { formatLocalDateTime } from '@/utils/dateTime'
import { canEditProjectByRole } from '@/utils/permissions'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import { toEnvPresetPickerItems } from '@/utils/templatePickerItems'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

type EditingVariable = {
  key: string
  value: string
  is_secret: boolean
  _idx: number
  _wasSecret: boolean
}

const DEFAULT_AUTH_BODY_TEXT = '{\n  "username": "{{auth_username}}",\n  "password": "{{auth_password}}"\n}'

const asEnv = (record: unknown) => record as EnvironmentItem
const asVar = (record: unknown) => record as EditingVariable

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

// -- Localized copy helpers for states without dedicated i18n keys --
const retryLabel = computed(() => (isEn.value ? 'Retry' : '重试'))
const readOnlyLabel = computed(() => (isEn.value ? 'Read-only' : '只读'))
const readOnlyBannerText = computed(() =>
  isEn.value
    ? 'You have read-only access in this project. Variables and auto-login settings cannot be modified.'
    : '当前项目为只读权限，仅支持查看环境变量与自动登录配置。',
)
const loadingProjectsText = computed(() => (isEn.value ? 'Loading projects...' : '正在加载项目...'))
const loadingEnvsText = computed(() => (isEn.value ? 'Loading environments...' : '正在加载环境列表...'))
const unselectedScopeSubtitle = computed(() =>
  isEn.value
    ? 'Single-project scope · Select a project to manage environments and variables'
    : '单项目作用域 · 请选择项目以管理环境与变量',
)
const unselectedGuidanceText = computed(() =>
  isEn.value
    ? 'Environments, base URLs, variables, and auto-login configs belong to a single project.'
    : '环境、测试地址、密文变量与自动登录配置均归属单个项目。请先在上方选择一个项目。',
)
const emptyGuidanceText = computed(() =>
  isEn.value
    ? 'Create an environment to configure API/Web base URLs, variables, and auto-login auth.'
    : '创建环境后可配置默认接口地址、WebUI 地址、环境变量及接口自动登录。',
)
const emptyVarsText = computed(() =>
  isEn.value ? 'No variables configured for this environment yet' : '当前环境暂未配置自定义变量',
)
const projectsEntryLabel = computed(() => (isEn.value ? 'Projects' : '前往项目中心'))
const configActionLabel = computed(() => (isEn.value ? 'Variables & Auth' : '变量与鉴权'))
const viewConfigActionLabel = computed(() => (isEn.value ? 'View Config' : '查看配置'))
const authTabLabel = computed(() => (isEn.value ? 'Auto-Login Auth' : '接口自动登录'))
const missingNameWarning = computed(() => (isEn.value ? 'Please enter an environment name' : '请输入环境名称'))

function projectScopeLabel(projectName: string) {
  return isEn.value
    ? `Project: ${projectName} · ${t('system_pages.environment.subtitle')}`
    : `当前项目：${projectName} · ${t('system_pages.environment.subtitle')}`
}

function enterProjectLabel(projectName: string) {
  return isEn.value ? `Select ${projectName}` : `进入「${projectName}」`
}

// -- Project selection & permissions --
const projects = ref<ProjectItem[]>([])
const projectOptions = ref<Array<{ label: string; value: number }>>([])
const selectedProjectId = ref<number | null>(null)
const projectsLoading = ref(false)
const projectLoadError = ref<string | null>(null)

const currentProject = computed(
  () => projects.value.find((p) => p.id === selectedProjectId.value) ?? null,
)
const canModify = computed(() =>
  Boolean(
    selectedProjectId.value &&
    canEditProjectByRole(auth.user?.role, currentProject.value?.current_user_role),
  ),
)

const apiCases = ref<CaseSummaryItem[]>([])
const apiLoginCaseOptions = computed(() =>
  apiCases.value
    .filter((c) => c.case_type === 'api')
    .map((c) => ({ label: `${c.name} · ${c.case_code}`, value: c.id })),
)

// -- Environment list & drawer state --
const environments = ref<EnvironmentItem[]>([])
const selectedEnvId = ref<number | null>(null)
const selectedEnv = ref<EnvironmentItem | null>(null)
const configDrawerOpen = ref(false)
const loading = ref(false)
const loadError = ref<string | null>(null)
const rightTab = ref<'variables' | 'auth'>('variables')

// -- Variable & auth editor state --
const editingVars = ref<EditingVariable[]>([])
const varsLoading = ref(false)
const varsError = ref<string | null>(null)
const saving = ref(false)
const envSaving = ref(false)
const authSaving = ref(false)
const authRefreshing = ref(false)
const authClearing = ref(false)
let varIdx = 0

// -- Request sequence counters for stale-response protection --
let projectsLoadSeq = 0
let loadSeq = 0
let casesLoadSeq = 0
let varsLoadSeq = 0

function createDefaultAuthForm(): EnvAuthConfig {
  return {
    enabled: false,
    mode: 'http',
    login_case_id: null,
    method: 'POST',
    url: '/api/v1/auth/login',
    headers: {},
    params: {},
    body_type: 'json',
    body: null,
    extractions: [{ variable: 'token', type: 'jsonpath', expression: '$.data.token' }],
    inject_header_name: 'Authorization',
    inject_header_template: 'Bearer {{token}}',
    persist_cookies: true,
    cache_ttl_seconds: 1800,
    timeout: 15,
  }
}

const authForm = ref<EnvAuthConfig>(createDefaultAuthForm())
const authBodyText = ref(DEFAULT_AUTH_BODY_TEXT)

const envColumns = computed(() => [
  {
    title: t('common.name'),
    dataIndex: 'name',
    key: 'name',
    ellipsis: { showTitle: false },
  },
  {
    title: isEn.value ? 'Base URLs' : '测试地址',
    key: 'urls',
    width: 280,
    ellipsis: { showTitle: false },
  },
  {
    title: authTabLabel.value,
    key: 'auth',
    width: 150,
  },
  {
    title: t('common.updated_at'),
    dataIndex: 'updated_at',
    key: 'updated_at',
    width: 132,
  },
  {
    title: t('common.actions'),
    key: 'actions',
    width: 184,
    fixed: 'right' as const,
  },
])

const varColumns = computed(() => [
  { title: t('system_pages.environment.columns.key'), key: 'key', dataIndex: 'key', width: '30%' },
  { title: t('system_pages.environment.columns.value'), key: 'value', dataIndex: 'value', width: '36%' },
  { title: t('system_pages.environment.columns.secret'), key: 'is_secret', dataIndex: 'is_secret', width: '16%' },
  { title: t('system_pages.environment.columns.action'), key: 'action', width: '18%' },
])

// -- Create/Edit env form --
const showCreateModal = ref(false)
const editingEnv = ref<EnvironmentItem | null>(null)
const envForm = ref({ name: '', base_url: '', web_base_url: '', description: '' })
const initialPresetId = ref<string | undefined>(undefined)
const envPresetPickerItems = toEnvPresetPickerItems(ENVIRONMENT_VARIABLE_PRESETS)

function formatShortTime(value?: string | null): string {
  const formatted = formatLocalDateTime(value, '')
  return formatted ? formatted.slice(5, 16) : '-'
}

function authStatusCode(env: EnvironmentItem): string {
  const cache = env.auth_cache_status
  if (cache?.has_cache && cache.expired) return 'pending'
  return 'passed'
}

function authStatusText(env: EnvironmentItem): string {
  const cache = env.auth_cache_status
  if (cache?.has_cache && !cache.expired) {
    return isEn.value ? 'Enabled · Cached' : '已启用 · 已缓存'
  }
  if (cache?.has_cache && cache.expired) {
    return isEn.value ? 'Enabled · Expired' : '已启用 · 已过期'
  }
  return t('common.enabled')
}

function resetEnvForm() {
  editingEnv.value = null
  envForm.value = { name: '', base_url: '', web_base_url: '', description: '' }
  initialPresetId.value = undefined
}

function closeConfigDrawer() {
  configDrawerOpen.value = false
}

function resetProjectScopedState() {
  // Increment sequences immediately so any in-flight responses for the old project are discarded.
  loadSeq += 1
  casesLoadSeq += 1
  varsLoadSeq += 1

  selectedEnvId.value = null
  selectedEnv.value = null
  configDrawerOpen.value = false
  showCreateModal.value = false
  resetEnvForm()

  environments.value = []
  apiCases.value = []
  editingVars.value = []
  authForm.value = createDefaultAuthForm()
  authBodyText.value = DEFAULT_AUTH_BODY_TEXT

  loading.value = false
  loadError.value = null
  varsLoading.value = false
  varsError.value = null
  rightTab.value = 'variables'
}

async function loadProjects() {
  const seq = ++projectsLoadSeq
  projectsLoading.value = true
  projectLoadError.value = null
  let nextProjectId: number | null = null
  try {
    const list = await projectApi.list()
    if (seq !== projectsLoadSeq) return
    projects.value = list
    projectOptions.value = list.map((p) => ({ label: p.name, value: p.id }))
    nextProjectId = selectAvailableProjectId(projectIdFromQuery(route?.query?.project_id), list) ?? null
  } catch (e: unknown) {
    if (seq !== projectsLoadSeq) return
    projects.value = []
    projectOptions.value = []
    selectedProjectId.value = null
    resetProjectScopedState()
    const errMsg = errorMessage(e, t('system_pages.environment.msg.load_projects_failed'))
    projectLoadError.value = errMsg
    message.error(errMsg)
    return
  } finally {
    if (seq === projectsLoadSeq) {
      projectsLoading.value = false
    }
  }
  await switchProject(nextProjectId, true)
}

onMounted(() => {
  void loadProjects()
})

watch(
  () => route?.query?.project_id,
  (rawQuery) => {
    if (!projects.value.length) return
    const queryPid = projectIdFromQuery(rawQuery)
    if (queryPid === undefined) {
      if (selectedProjectId.value !== null) {
        void switchProject(null, false)
      }
      return
    }
    if (projects.value.some((p) => p.id === queryPid) && queryPid !== selectedProjectId.value) {
      void switchProject(queryPid, false)
    }
  },
)

function syncRouteProjectId(nextProjectId: number | null) {
  if (!router || typeof router.replace !== 'function') return
  const currentQuery = route?.query ?? {}
  const currentQueryId = projectIdFromQuery(currentQuery.project_id)
  if (currentQueryId === (nextProjectId ?? undefined)) return
  const nextQuery = { ...currentQuery }
  if (nextProjectId) {
    nextQuery.project_id = String(nextProjectId)
  } else {
    delete nextQuery.project_id
  }
  void Promise.resolve(
    router.replace({ ...(route?.path ? { path: route.path } : {}), query: nextQuery }),
  ).catch(() => {})
}

async function switchProject(nextProjectId: number | null, syncUrl = true) {
  resetProjectScopedState()
  selectedProjectId.value = nextProjectId

  if (syncUrl) {
    syncRouteProjectId(nextProjectId)
  }

  if (!nextProjectId) return
  await Promise.all([loadEnvironments(), loadProjectApiCases()])
}

function onProjectChange(value: unknown) {
  const nextId = typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null
  void switchProject(nextId, true)
}

function selectFirstProject() {
  const firstId = projects.value[0]?.id ?? null
  if (firstId) {
    void switchProject(firstId, true)
  }
}

function goToProjects() {
  if (router && typeof router.push === 'function') {
    void router.push({ name: 'projects' })
  }
}

async function refreshCurrentProject() {
  if (!selectedProjectId.value) return
  await Promise.all([loadEnvironments(), loadProjectApiCases()])
}

async function loadProjectApiCases() {
  const projectId = selectedProjectId.value
  if (!projectId) {
    apiCases.value = []
    return
  }
  const seq = ++casesLoadSeq
  try {
    const listFn = caseApi?.list
    if (typeof listFn !== 'function') return
    const items = await listFn({ project_id: projectId, case_type: 'api' })
    if (seq !== casesLoadSeq || selectedProjectId.value !== projectId) return
    apiCases.value = items
  } catch {
    if (seq !== casesLoadSeq || selectedProjectId.value !== projectId) return
    apiCases.value = []
  }
}

async function loadEnvironments() {
  const projectId = selectedProjectId.value
  if (!projectId) {
    environments.value = []
    loadError.value = null
    return
  }
  const seq = ++loadSeq
  loading.value = true
  loadError.value = null
  try {
    const list = await environmentApi.list(projectId)
    if (seq !== loadSeq || selectedProjectId.value !== projectId) return
    environments.value = list
    if (selectedEnvId.value) {
      const refreshed = list.find((e) => e.id === selectedEnvId.value) ?? null
      if (refreshed) {
        selectedEnv.value = refreshed
        syncAuthFormFromEnv(refreshed)
      }
    }
  } catch (e: unknown) {
    if (seq !== loadSeq || selectedProjectId.value !== projectId) return
    environments.value = []
    const errMsg = errorMessage(e, t('system_pages.environment.msg.load_envs_failed'))
    loadError.value = errMsg
    message.error(errMsg)
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

function syncAuthFormFromEnv(env: EnvironmentItem | null) {
  const defaults = createDefaultAuthForm()
  const raw = env?.auth_config || {}
  authForm.value = {
    ...defaults,
    ...raw,
    extractions: Array.isArray(raw.extractions) && raw.extractions.length
      ? raw.extractions.map((item) => ({ ...item }))
      : defaults.extractions,
  }
  if (raw.body !== undefined && raw.body !== null) {
    authBodyText.value = typeof raw.body === 'string' ? raw.body : JSON.stringify(raw.body, null, 2)
  } else {
    authBodyText.value = DEFAULT_AUTH_BODY_TEXT
  }
}

async function selectEnv(env: EnvironmentItem, tab: 'variables' | 'auth' = 'variables') {
  selectedEnvId.value = env.id
  selectedEnv.value = env
  rightTab.value = tab
  configDrawerOpen.value = true
  syncAuthFormFromEnv(env)
  await loadVariables()
}

async function loadVariables() {
  const projectId = selectedProjectId.value
  const envId = selectedEnvId.value
  if (!projectId || !envId) {
    editingVars.value = []
    varsError.value = null
    return
  }
  const seq = ++varsLoadSeq
  varsLoading.value = true
  varsError.value = null
  try {
    const vars = await environmentApi.getVariables(envId)
    if (seq !== varsLoadSeq || selectedProjectId.value !== projectId || selectedEnvId.value !== envId) {
      return
    }
    editingVars.value = vars.map((v) => ({
      key: v.key,
      value: v.is_secret ? '' : v.value,
      is_secret: v.is_secret,
      _idx: varIdx++,
      _wasSecret: v.is_secret,
    }))
  } catch (e: unknown) {
    if (seq !== varsLoadSeq || selectedProjectId.value !== projectId || selectedEnvId.value !== envId) {
      return
    }
    editingVars.value = []
    const errMsg = errorMessage(e, t('system_pages.environment.msg.load_vars_failed'))
    varsError.value = errMsg
    message.error(errMsg)
  } finally {
    if (seq === varsLoadSeq) {
      varsLoading.value = false
    }
  }
}

function addVariable() {
  if (!canModify.value) return
  editingVars.value = [
    ...editingVars.value,
    { key: '', value: '', is_secret: false, _idx: varIdx++, _wasSecret: false },
  ]
}

function handleApplyEnvPreset({ key }: { key: string | number }) {
  if (!canModify.value) return
  const preset = ENVIRONMENT_VARIABLE_PRESETS.find((item) => item.id === String(key))
  if (!preset) return

  const existingKeys = new Set(
    editingVars.value.map((v) => v.key.trim().toLowerCase()).filter(Boolean),
  )
  const appended: EditingVariable[] = []
  let skipped = 0

  for (const item of preset.variables) {
    if (existingKeys.has(item.key.toLowerCase())) {
      skipped += 1
      continue
    }
    existingKeys.add(item.key.toLowerCase())
    appended.push({
      key: item.key,
      value: item.value,
      is_secret: item.is_secret,
      _idx: varIdx++,
      _wasSecret: false,
    })
  }

  if (appended.length > 0) {
    editingVars.value = [...editingVars.value, ...appended]
    message.success(t('system_pages.environment.msg.preset_applied', { added: appended.length, skipped }))
  } else {
    message.info(t('system_pages.environment.msg.preset_all_exist'))
  }
}

function removeVariable(index: number) {
  if (!canModify.value) return
  editingVars.value = editingVars.value.filter((_, i) => i !== index)
}

async function handleSaveVars() {
  if (!canModify.value || !selectedEnvId.value) return
  const projectId = selectedProjectId.value
  const envId = selectedEnvId.value
  const variables = editingVars.value
    .filter((v) => v.key.trim() !== '')
    .map((v) => ({ key: v.key.trim(), value: v.value, is_secret: v.is_secret }))

  const keys = variables.map((v) => v.key)
  const duplicates = keys.filter((k, i) => keys.indexOf(k) !== i)
  if (duplicates.length > 0) {
    message.warning(t('system_pages.environment.msg.duplicate_keys', { keys: [...new Set(duplicates)].join(', ') }))
    return
  }

  const emptySecrets = editingVars.value.filter(
    (v) => v.is_secret && v._wasSecret && v.value.trim() === '' && v.key.trim() !== '',
  )
  if (emptySecrets.length > 0) {
    message.warning(t('system_pages.environment.msg.empty_secrets', { count: emptySecrets.length }))
    return
  }

  saving.value = true
  try {
    await environmentApi.saveVariables(envId, { variables })
    if (selectedProjectId.value !== projectId || selectedEnvId.value !== envId) return
    message.success(t('system_pages.environment.msg.variables_saved'))
    await loadVariables()
  } catch (e: unknown) {
    if (selectedProjectId.value !== projectId || selectedEnvId.value !== envId) return
    message.error(errorMessage(e, t('system_pages.environment.msg.save_vars_failed')))
  } finally {
    saving.value = false
  }
}

function addAuthExtraction() {
  if (!canModify.value) return
  authForm.value.extractions.push({ variable: '', type: 'jsonpath', expression: '' })
}

function removeAuthExtraction(idx: number) {
  if (!canModify.value) return
  authForm.value.extractions.splice(idx, 1)
}

function buildAuthConfigPayload(): EnvAuthConfig {
  let parsedBody: unknown = selectedEnv.value?.auth_config?.body ?? null
  if (authForm.value.enabled) {
    if (authForm.value.body_type === 'none') {
      parsedBody = null
    } else if ((authForm.value.body_type === 'json' || authForm.value.body_type === 'form') && authBodyText.value.trim()) {
      parsedBody = JSON.parse(authBodyText.value)
    } else if (authBodyText.value.trim()) {
      parsedBody = authBodyText.value
    } else {
      parsedBody = null
    }
  }
  return {
    ...authForm.value,
    url: authForm.value.url.trim(),
    inject_header_name: authForm.value.inject_header_name.trim(),
    inject_header_template: authForm.value.inject_header_template.trim(),
    body: parsedBody,
    extractions: authForm.value.extractions.filter((e) => e.variable.trim() && e.expression.trim()),
  }
}

async function handleSaveAuthConfig(): Promise<boolean> {
  if (!canModify.value || !selectedEnvId.value) return false
  const projectId = selectedProjectId.value
  const envId = selectedEnvId.value
  let payload: EnvAuthConfig
  try {
    payload = buildAuthConfigPayload()
  } catch {
    message.warning('请求体不是合法的 JSON 格式')
    return false
  }
  authSaving.value = true
  try {
    const updated = await environmentApi.update(envId, { auth_config: payload })
    if (selectedProjectId.value !== projectId || selectedEnvId.value !== envId) return false
    selectedEnv.value = updated
    environments.value = environments.value.map((e) => (e.id === updated.id ? updated : e))
    syncAuthFormFromEnv(updated)
    message.success('环境鉴权配置已保存')
    return true
  } catch (e: unknown) {
    if (selectedProjectId.value !== projectId || selectedEnvId.value !== envId) return false
    message.error(errorMessage(e, '保存环境鉴权配置失败'))
    return false
  } finally {
    authSaving.value = false
  }
}

async function handleRefreshAuth() {
  if (!canModify.value || !selectedEnvId.value) return
  const projectId = selectedProjectId.value
  const envId = selectedEnvId.value
  const saved = await handleSaveAuthConfig()
  if (!saved) return
  authRefreshing.value = true
  try {
    const res = await environmentApi.refreshAuth(envId)
    if (selectedProjectId.value !== projectId || selectedEnvId.value !== envId) return
    if (selectedEnv.value) {
      selectedEnv.value = { ...selectedEnv.value, auth_cache_status: res }
      environments.value = environments.value.map((e) => (e.id === selectedEnv.value!.id ? selectedEnv.value! : e))
    }
    const keys = res.variable_keys?.length ? `（已提取变量: ${res.variable_keys.join(', ')}）` : ''
    message.success(`登录态刷新成功${keys}`)
  } catch (e: unknown) {
    if (selectedProjectId.value !== projectId || selectedEnvId.value !== envId) return
    message.error(errorMessage(e, '测试并刷新登录态失败'))
  } finally {
    authRefreshing.value = false
  }
}

async function handleClearAuthCache() {
  if (!canModify.value || !selectedEnvId.value) return
  const projectId = selectedProjectId.value
  const envId = selectedEnvId.value
  authClearing.value = true
  try {
    await environmentApi.clearAuthCache(envId)
    if (selectedProjectId.value !== projectId) return
    await loadEnvironments()
    if (selectedProjectId.value === projectId && selectedEnvId.value === envId) {
      const updated = environments.value.find((e) => e.id === envId)
      if (updated) selectedEnv.value = updated
    }
    message.success('已清空登录态缓存')
  } catch (e: unknown) {
    if (selectedProjectId.value !== projectId) return
    message.error(errorMessage(e, '清空登录态缓存失败'))
  } finally {
    authClearing.value = false
  }
}

// -- Environment CRUD --
function openCreateModal() {
  if (!canModify.value) return
  resetEnvForm()
  showCreateModal.value = true
}

function openEditModal(env: EnvironmentItem) {
  if (!canModify.value) return
  editingEnv.value = env
  envForm.value = {
    name: env.name,
    base_url: env.base_url || '',
    web_base_url: env.web_base_url || '',
    description: env.description || '',
  }
  showCreateModal.value = true
}

async function handleSaveEnv() {
  if (!canModify.value || !selectedProjectId.value) return
  if (!envForm.value.name.trim()) {
    message.warning(missingNameWarning.value)
    return
  }

  const projectId = selectedProjectId.value
  envSaving.value = true
  try {
    if (editingEnv.value) {
      await environmentApi.update(editingEnv.value.id, {
        name: envForm.value.name.trim(),
        base_url: envForm.value.base_url.trim() || null,
        web_base_url: envForm.value.web_base_url.trim() || null,
        description: envForm.value.description.trim(),
      })
      if (selectedProjectId.value !== projectId) return
      message.success(t('system_pages.environment.msg.env_saved'))
    } else {
      const created = await environmentApi.create({
        name: envForm.value.name.trim(),
        base_url: envForm.value.base_url.trim() || null,
        web_base_url: envForm.value.web_base_url.trim() || null,
        description: envForm.value.description.trim() || undefined,
        project_id: projectId,
      })
      if (selectedProjectId.value !== projectId) return
      if (initialPresetId.value && created?.id) {
        const preset = ENVIRONMENT_VARIABLE_PRESETS.find((item) => item.id === initialPresetId.value)
        if (preset) {
          try {
            await environmentApi.saveVariables(created.id, {
              variables: preset.variables.map((item) => ({
                key: item.key,
                value: item.value,
                is_secret: item.is_secret,
              })),
            })
          } catch {
            if (selectedProjectId.value === projectId) {
              message.warning(t('system_pages.environment.msg.save_vars_failed'))
            }
          }
        }
      }
      if (selectedProjectId.value !== projectId) return
      message.success(t('system_pages.environment.msg.env_saved'))
    }
    showCreateModal.value = false
    resetEnvForm()
    await loadEnvironments()
  } catch (e: unknown) {
    if (selectedProjectId.value !== projectId) return
    message.error(errorMessage(e, t('system_pages.environment.msg.save_env_failed')))
  } finally {
    envSaving.value = false
  }
}

function confirmDeleteEnv(env: EnvironmentItem) {
  if (!canModify.value) return
  Modal.confirm({
    title: t('system_pages.environment.confirm_delete'),
    content: env.name,
    okType: 'danger',
    okText: t('common.delete'),
    cancelText: t('common.cancel'),
    onOk: () => handleDeleteEnv(env.id),
  })
}

async function handleDeleteEnv(id: number) {
  if (!canModify.value) return
  const projectId = selectedProjectId.value
  try {
    await environmentApi.delete(id)
    if (selectedProjectId.value !== projectId) return
    message.success(t('system_pages.environment.msg.env_deleted'))
    if (selectedEnvId.value === id) {
      selectedEnvId.value = null
      selectedEnv.value = null
      editingVars.value = []
      closeConfigDrawer()
    }
    await loadEnvironments()
  } catch (e: unknown) {
    if (selectedProjectId.value !== projectId) return
    message.error(errorMessage(e, t('system_pages.environment.msg.delete_env_failed')))
  }
}
</script>

<style scoped>
.env-heading-main {
  min-width: 0;
  flex: 1 1 320px;
}

.env-heading-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.view-subtitle {
  margin: var(--space-1) 0 0;
  color: var(--c-text-secondary);
  font-size: 13px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.env-readonly-tag {
  margin: 0;
}

.env-project-select {
  width: 220px;
}

.env-data-area {
  min-width: 0;
}

.env-state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-6) var(--space-5);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  text-align: center;
}

.env-state-panel.is-error {
  border-color: var(--c-error);
}

.env-state-title {
  color: var(--c-text);
  font-size: 15px;
  font-weight: 600;
}

.env-state-desc {
  margin: 0;
  max-width: 52ch;
  color: var(--c-text-secondary);
  font-size: 13px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.env-drawer-state {
  padding: var(--space-5) var(--space-4);
}

.env-table-wrap {
  min-width: 0;
}

.env-name-cell {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.env-name-btn {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--c-text);
  font: inherit;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  transition: color var(--duration-fast) var(--ease-standard);
}

.env-name-btn:hover {
  color: var(--c-primary);
}

.env-name-btn:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
  border-radius: var(--radius-xs);
}

.env-name-text {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.env-desc-sub {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.env-urls-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.env-url-line {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.env-url-badge {
  flex-shrink: 0;
  padding: 0 5px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 1.5;
}

.env-url-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--c-text-secondary);
  font-family: var(--font-mono);
  font-size: 12px;
}

.env-auth-cell {
  display: flex;
  align-items: center;
}

.env-time {
  color: var(--c-text-secondary);
  font-size: 12.5px;
  white-space: nowrap;
}

.env-more-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.env-drawer-notice {
  margin-bottom: var(--space-3);
}

.env-base-url-box {
  margin-bottom: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--c-border-subtle);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  font-size: 12px;
}

.env-base-url-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  color: var(--c-text);
  overflow-wrap: anywhere;
}

.env-base-url-val {
  font-family: var(--font-mono);
  color: var(--c-text-secondary);
}

.env-base-url-tip {
  margin-top: var(--space-1);
  color: var(--c-text-tertiary);
}

.env-vars-toolbar {
  margin-bottom: var(--space-3);
}

.env-drawer-footer {
  margin-top: var(--space-3);
  display: flex;
  justify-content: flex-end;
}

.env-auth-header {
  margin-bottom: var(--space-3);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.env-body-type-group {
  margin-bottom: 6px;
}

.env-auth-hint {
  margin-top: 4px;
  font-size: 11px;
  color: var(--c-text-tertiary);
  overflow-wrap: anywhere;
}

.env-auth-extraction-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-bottom: 6px;
}

.env-ext-var {
  width: 150px;
}

.env-ext-type {
  width: 110px;
}

.env-ext-expr {
  flex: 1 1 180px;
  min-width: 0;
}

.env-auth-actions {
  gap: var(--space-2);
  flex-wrap: wrap;
}

@container business (max-width: 680px) {
  .env-project-select {
    width: 100%;
  }

  .env-ext-var,
  .env-ext-type {
    width: 100%;
  }
}

@media (max-width: 640px) {
  .env-project-select {
    width: 100%;
  }
}
</style>

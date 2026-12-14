<template>
  <a-drawer
    :open="open"
    :title="editing ? t('performance.edit_title') : t('performance.create_title')"
    :width="680"
    @update:open="emit('update:open', $event)"
  >
    <a-form layout="vertical">
      <a-form-item :label="t('performance.name')" required>
        <a-input v-model:value="form.name" :placeholder="t('performance.name_placeholder')" />
      </a-form-item>
      <a-form-item :label="t('performance.description')">
        <a-textarea v-model:value="form.description" :rows="2" />
      </a-form-item>
      <a-form-item :label="t('performance.executor')" required>
        <a-select
          :value="form.executor"
          :options="executorOptions"
          :placeholder="t('performance.executor_placeholder')"
          @change="emit('executor-change', $event)"
        />
        <div v-if="selectedExecutor" class="field-hint">{{ selectedExecutor.description }}</div>
      </a-form-item>
      <a-form-item :label="t('performance.dataset')">
        <a-select
          v-model:value="form.dataset_id"
          :options="datasetOptions"
          :disabled="selectedExecutor?.supports_dataset === false"
          allow-clear
          show-search
          option-filter-prop="label"
          :placeholder="t('performance.no_dataset')"
        />
        <div class="field-hint">
          {{ selectedExecutor?.supports_dataset === false ? t('performance.dataset_executor_unsupported') : t('performance.dataset_hint') }}
        </div>
      </a-form-item>
      <a-form-item :label="t('performance.creation_mode')">
        <a-radio-group v-model:value="form.mode" button-style="solid">
          <a-radio-button value="visual" :disabled="form.executor !== 'k6'">{{ t('performance.visual_mode') }}</a-radio-button>
          <a-radio-button value="script">{{ t('performance.script_mode') }}</a-radio-button>
        </a-radio-group>
      </a-form-item>

      <template v-if="form.mode === 'visual' && form.executor === 'k6'">
        <a-alert
          type="info"
          show-icon
          :message="t('performance.visual_hint')"
          class="form-alert"
        />
        <a-form-item :label="t('performance.load_template')">
          <a-select
            v-model:value="form.scenario.loadTemplate"
            :options="loadTemplateOptions"
            @change="applyLoadTemplate"
          />
        </a-form-item>
        <a-row :gutter="12">
          <a-col :xs="24" :sm="7">
            <a-form-item :label="t('performance.request_method')">
              <a-select v-model:value="form.scenario.method" :options="methodOptions" />
            </a-form-item>
          </a-col>
          <a-col :xs="24" :sm="17">
            <a-form-item :label="t('performance.request_url')" required>
              <a-input v-model:value="form.scenario.url" class="mono" placeholder="https://example.test/api/health" />
            </a-form-item>
          </a-col>
        </a-row>
        <a-form-item :label="t('performance.request_headers')">
          <KvEditor v-model:value="form.scenario.headers" />
        </a-form-item>
        <a-form-item :label="t('performance.request_params')">
          <KvEditor v-model:value="form.scenario.params" />
        </a-form-item>
        <a-row :gutter="12">
          <a-col :xs="24" :sm="8">
            <a-form-item :label="t('performance.body_type')">
              <a-select v-model:value="form.scenario.bodyType" :options="bodyTypeOptions" />
            </a-form-item>
          </a-col>
          <a-col :xs="24" :sm="16">
            <a-form-item :label="t('performance.expected_status')">
              <a-input-number v-model:value="form.scenario.expectedStatus" :min="100" :max="599" class="full-width tabular-nums" />
            </a-form-item>
          </a-col>
        </a-row>
        <a-form-item v-if="form.scenario.bodyType !== 'none'" :label="t('performance.request_body')">
          <a-textarea v-model:value="form.scenario.body" :rows="5" class="mono" />
        </a-form-item>
        <a-form-item :label="t('performance.auth_type')">
          <a-select v-model:value="form.scenario.authType" :options="authTypeOptions" />
        </a-form-item>
        <a-row v-if="form.scenario.authType === 'bearer'" :gutter="12">
          <a-col :span="24">
            <a-form-item :label="t('performance.token_variable')">
              <a-input v-model:value="form.scenario.bearerTokenKey" class="mono" placeholder="API_TOKEN" />
            </a-form-item>
          </a-col>
        </a-row>
        <a-row v-if="form.scenario.authType === 'basic'" :gutter="12">
          <a-col :xs="24" :sm="12">
            <a-form-item :label="t('performance.username_variable')">
              <a-input v-model:value="form.scenario.basicUsernameKey" class="mono" placeholder="API_USERNAME" />
            </a-form-item>
          </a-col>
          <a-col :xs="24" :sm="12">
            <a-form-item :label="t('performance.password_variable')">
              <a-input v-model:value="form.scenario.basicPasswordKey" class="mono" placeholder="API_PASSWORD" />
            </a-form-item>
          </a-col>
        </a-row>
        <a-form-item :label="t('performance.body_contains')">
          <a-input v-model:value="form.scenario.bodyContains" :placeholder="t('performance.body_contains_placeholder')" />
        </a-form-item>

        <div class="steps-editor behavior-editor">
          <div class="steps-toolbar">
            <div>
              <div class="section-label">{{ t('performance.behavior_steps') }}</div>
              <div class="field-hint">{{ t('performance.behavior_steps_hint') }}</div>
            </div>
            <a-switch
              :checked="(form.scenario.steps?.length || 0) > 0"
              :checked-children="t('common.enabled')"
              :un-checked-children="t('common.disabled')"
              @change="toggleMultiStep"
            />
          </div>
          <template v-if="(form.scenario.steps?.length || 0) > 0">
            <div v-for="(step, index) in form.scenario.steps || []" :key="index" class="behavior-step">
              <div class="behavior-step-header">
                <strong>{{ t('performance.behavior_step', { value: index + 1 }) }}</strong>
                <a-button type="text" danger @click="removeScenarioStep(index)">{{ t('common.delete') }}</a-button>
              </div>
              <a-row :gutter="12">
                <a-col :xs="24" :sm="8">
                  <a-input v-model:value="step.name" :placeholder="t('performance.behavior_step_name')" />
                </a-col>
                <a-col :xs="12" :sm="5">
                  <a-select v-model:value="step.method" :options="methodOptions" class="full-width" />
                </a-col>
                <a-col :xs="24" :sm="7">
                  <a-input v-model:value="step.url" class="mono" :placeholder="t('performance.request_url')" />
                </a-col>
                <a-col :xs="12" :sm="4">
                  <a-input v-model:value="step.thinkTime" :placeholder="t('performance.behavior_think_time')" class="mono tabular-nums" />
                </a-col>
              </a-row>
              <a-row :gutter="12" class="behavior-step-row">
                <a-col :xs="24" :sm="12">
                  <div class="section-label">{{ t('performance.request_headers') }}</div>
                  <KvEditor v-model:value="step.headers" />
                </a-col>
                <a-col :xs="24" :sm="12">
                  <div class="section-label">{{ t('performance.request_params') }}</div>
                  <KvEditor v-model:value="step.params" />
                </a-col>
              </a-row>
              <a-row :gutter="12" class="behavior-step-row">
                <a-col :xs="24" :sm="8">
                  <a-select v-model:value="step.bodyType" :options="bodyTypeOptions" class="full-width" />
                </a-col>
                <a-col :xs="24" :sm="8">
                  <a-input-number v-model:value="step.expectedStatus" :min="100" :max="599" class="full-width tabular-nums" />
                </a-col>
                <a-col :xs="24" :sm="8">
                  <a-input v-model:value="step.bodyContains" :placeholder="t('performance.body_contains_placeholder')" />
                </a-col>
              </a-row>
              <a-textarea v-if="step.bodyType !== 'none'" v-model:value="step.body" :rows="3" class="mono behavior-step-row" />
            </div>
            <a-button type="dashed" block @click="addScenarioStep">{{ t('performance.add_behavior_step') }}</a-button>
          </template>
        </div>

        <a-row :gutter="12">
          <a-col :xs="24" :sm="12">
            <a-form-item :label="t('performance.p95_threshold')">
              <a-input-number v-model:value="form.scenario.p95ThresholdMs" :min="0" class="full-width tabular-nums" />
            </a-form-item>
          </a-col>
          <a-col :xs="24" :sm="12">
            <a-form-item :label="t('performance.error_threshold')">
              <a-input-number
                v-model:value="form.scenario.errorRateThresholdPercent"
                :min="0"
                :max="100"
                :step="0.1"
                class="full-width tabular-nums"
              />
            </a-form-item>
          </a-col>
        </a-row>

        <div v-if="form.scenario.stages.length" class="stages-editor">
          <div class="section-label">{{ t('performance.stages') }}</div>
          <div v-for="(stage, index) in form.scenario.stages" :key="index" class="stage-row">
            <a-input v-model:value="stage.duration" class="mono tabular-nums" :placeholder="t('performance.stage_duration')" />
            <a-input-number v-model:value="stage.target" :min="0" class="full-width tabular-nums" :placeholder="t('performance.stage_target')" />
            <a-button type="text" danger @click="removeStage(index)">{{ t('common.delete') }}</a-button>
          </div>
          <a-button type="dashed" block @click="addStage">{{ t('performance.add_stage') }}</a-button>
        </div>
      </template>

      <template v-else>
        <a-alert
          v-if="form.executor === 'grpc'"
          type="info"
          show-icon
          :message="t('performance.grpc_options_title')"
          :description="t('performance.grpc_options_hint')"
          class="form-alert"
        />
        <a-form-item :label="t('performance.script_object_name')" required>
          <a-space-compact class="script-input">
            <a-input v-model:value="form.script_object_name" class="mono" :placeholder="t('performance.script_placeholder')" />
            <a-upload
              :accept="scriptAccept"
              :before-upload="handleBeforeUpload"
              :show-upload-list="false"
            >
              <a-button :loading="scriptUploading">
                <template #icon><UploadOutlined /></template>
                {{ t('performance.upload_script') }}
              </a-button>
            </a-upload>
          </a-space-compact>
        </a-form-item>
        <a-form-item :label="t('performance.default_options')">
          <PerformanceOptionsEditor
            v-model:value="form.defaultOptionsText"
            :executor="form.executor"
            :rows="8"
          />
        </a-form-item>
      </template>

      <div class="target-metrics-editor">
        <div class="target-metrics-header">
          <div>
            <div class="section-label">{{ t('performance.target_metrics') }}</div>
            <div class="field-hint">{{ t('performance.target_metrics_hint') }}</div>
          </div>
          <a-switch
            v-model:checked="form.targetMetrics.enabled"
            :checked-children="t('common.enabled')"
            :un-checked-children="t('common.disabled')"
          />
        </div>
        <template v-if="form.targetMetrics.enabled">
          <a-form-item :label="t('performance.target_metrics_source')">
            <a-radio-group v-model:value="form.targetMetrics.source" button-style="solid">
              <a-radio-button value="url">{{ t('performance.target_metrics_source_url') }}</a-radio-button>
              <a-radio-button value="env">{{ t('performance.target_metrics_source_env') }}</a-radio-button>
            </a-radio-group>
          </a-form-item>
          <a-form-item
            v-if="form.targetMetrics.source === 'url'"
            :label="t('performance.prometheus_url')"
            required
          >
            <a-input v-model:value="form.targetMetrics.prometheus_url" class="mono" placeholder="http://127.0.0.1:9090" />
          </a-form-item>
          <a-form-item
            v-else
            :label="t('performance.prometheus_url_env')"
            required
          >
            <a-input v-model:value="form.targetMetrics.url_env" class="mono" placeholder="PROMETHEUS_URL" />
          </a-form-item>
          <a-form-item :label="t('performance.target_metrics_timeout')">
            <a-input-number
              v-model:value="form.targetMetrics.timeout_seconds"
              :min="0.2"
              :max="10"
              :step="0.1"
              class="full-width tabular-nums"
            />
            <div class="field-hint">{{ t('performance.target_metrics_timeout_hint') }}</div>
          </a-form-item>
          <div class="target-metrics-queries">
            <div class="section-label">{{ t('performance.target_metrics_queries') }}</div>
            <div v-for="(query, index) in form.targetMetrics.queries" :key="index" class="target-metric-row">
              <a-input v-model:value="query.name" :placeholder="t('performance.target_metrics_name')" />
              <a-input v-model:value="query.query" class="mono" :placeholder="t('performance.target_metrics_query')" />
              <a-button
                type="text"
                danger
                :disabled="form.targetMetrics.queries.length <= 1"
                @click="removeTargetMetricQuery(index)"
              >
                {{ t('common.delete') }}
              </a-button>
            </div>
            <a-button
              type="dashed"
              block
              :disabled="form.targetMetrics.queries.length >= 8"
              @click="addTargetMetricQuery"
            >
              {{ t('performance.add_target_metric_query') }}
            </a-button>
          </div>
        </template>
      </div>
    </a-form>

    <template #footer>
      <div class="drawer-footer-actions">
        <a-space>
          <a-button @click="emit('update:open', false)">{{ t('common.cancel') }}</a-button>
          <a-button
            type="primary"
            data-test="performance-save-btn"
            :loading="saving || scriptUploading"
            @click="emit('save')"
          >
            {{ t('common.save') }}
          </a-button>
        </a-space>
      </div>
    </template>
  </a-drawer>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { UploadOutlined } from '@ant-design/icons-vue'
import type { PerformanceExecutorItem, PerformanceTestItem } from '@/api'
import KvEditor from '@/components/common/KvEditor.vue'
import PerformanceOptionsEditor from '@/components/common/PerformanceOptionsEditor.vue'
import {
  applyPerformanceLoadTemplate,
  createDefaultPerformanceStep,
  type PerformanceLoadTemplate,
} from '@/utils/performanceScriptGenerator'
import type { PerformanceTestForm, SelectOption } from './performanceCenterTypes'

const props = defineProps<{
  open: boolean
  editing: PerformanceTestItem | null
  form: PerformanceTestForm
  executorOptions: SelectOption<string>[]
  selectedExecutor?: PerformanceExecutorItem
  datasetOptions: SelectOption<number>[]
  scriptAccept: string
  scriptUploading: boolean
  saving: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  'executor-change': [value: unknown]
  'upload-script': [file: File]
  save: []
}>()

const { t } = useI18n()

const methodOptions = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map((value) => ({ label: value, value }))

const loadTemplateOptions = computed(() => [
  { label: t('performance.template_smoke'), value: 'smoke' },
  { label: t('performance.template_load'), value: 'load' },
  { label: t('performance.template_stress'), value: 'stress' },
  { label: t('performance.template_spike'), value: 'spike' },
  { label: t('performance.template_soak'), value: 'soak' },
])

const bodyTypeOptions = computed(() => [
  { label: t('performance.body_none'), value: 'none' },
  { label: t('performance.body_json'), value: 'json' },
  { label: t('performance.body_text'), value: 'text' },
])

const authTypeOptions = computed(() => [
  { label: t('performance.auth_none'), value: 'none' },
  { label: t('performance.auth_bearer'), value: 'bearer' },
  { label: t('performance.auth_basic'), value: 'basic' },
])

function handleBeforeUpload(file: File) {
  emit('upload-script', file)
  return false
}

function toggleMultiStep(enabled: boolean | string | number) {
  const shouldEnable = Boolean(enabled)
  if (shouldEnable && !props.form.scenario.steps?.length) {
    props.form.scenario.steps = [createDefaultPerformanceStep(props.form.scenario)]
  } else if (!shouldEnable) {
    props.form.scenario.steps = []
  }
}

function addScenarioStep() {
  if (!props.form.scenario.steps) props.form.scenario.steps = []
  props.form.scenario.steps.push(createDefaultPerformanceStep({ url: props.form.scenario.url }))
}

function removeScenarioStep(index: number) {
  props.form.scenario.steps?.splice(index, 1)
}

function applyLoadTemplate(value: unknown) {
  const template = String(value) as PerformanceLoadTemplate
  props.form.scenario = applyPerformanceLoadTemplate(props.form.scenario, template)
}

function addStage() {
  props.form.scenario.stages.push({ duration: '30s', target: 10 })
}

function removeStage(index: number) {
  props.form.scenario.stages.splice(index, 1)
}

function addTargetMetricQuery() {
  if (props.form.targetMetrics.queries.length >= 8) return
  props.form.targetMetrics.queries.push({ name: '', query: '' })
}

function removeTargetMetricQuery(index: number) {
  if (props.form.targetMetrics.queries.length <= 1) return
  props.form.targetMetrics.queries.splice(index, 1)
}
</script>

<style scoped>
.drawer-footer-actions {
  display: flex;
  justify-content: flex-end;
}

.full-width {
  width: 100%;
}

.mono {
  font-family: var(--font-mono);
}

.script-input {
  display: flex;
  width: 100%;
}

.script-input :deep(.ant-input) {
  flex: 1;
}

.form-alert {
  margin-bottom: var(--space-4);
}

.field-hint {
  margin-top: var(--space-1);
  color: var(--c-text-tertiary);
  font-size: 12px;
  line-height: 1.45;
}

.section-label {
  margin-bottom: var(--space-1);
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.target-metrics-editor {
  margin-top: var(--space-4);
  padding: var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}

.target-metrics-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.target-metrics-queries {
  padding-top: var(--space-1);
}

.target-metric-row {
  display: grid;
  grid-template-columns: minmax(110px, 0.7fr) minmax(180px, 1.8fr) auto;
  gap: var(--space-2);
  align-items: center;
  margin: var(--space-2) 0;
}

.stages-editor {
  padding: var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
}

.behavior-editor {
  margin: var(--space-3) 0 var(--space-4);
}

.steps-toolbar {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.behavior-step {
  margin-bottom: var(--space-3);
  padding: var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
}

.behavior-step-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: var(--space-2);
}

.behavior-step-row {
  margin-top: var(--space-2);
}

.stage-row {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: var(--space-2);
  align-items: center;
  margin-bottom: var(--space-2);
}

@media (max-width: 720px) {
  .target-metric-row,
  .stage-row {
    grid-template-columns: 1fr;
  }
}
</style>

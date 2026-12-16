<template>
  <a-divider orientation="left">{{ t('case_form.sections.graphql_config') }}</a-divider>

  <a-form-item :label="t('case_form.graphql.endpoint_label')" :required="true">
    <a-input-group compact>
      <a-input v-model:value="config.endpoint" placeholder="https://api.example.com/graphql" style="width: calc(100% - 132px)" />
      <a-button :loading="gqlIntrospectionLoading" @click="loadGraphqlSchema">{{ t('case_form.graphql.introspect') }}</a-button>
    </a-input-group>
  </a-form-item>

  <a-row :gutter="16">
    <a-col :span="8">
      <a-form-item :label="t('case_form.graphql.operation_type_label')">
        <a-select v-model:value="config.operation_type">
          <a-select-option value="query">{{ t('case_form.graphql.operation_types.query') }}</a-select-option>
          <a-select-option value="mutation">{{ t('case_form.graphql.operation_types.mutation') }}</a-select-option>
          <a-select-option value="subscription">{{ t('case_form.graphql.operation_types.subscription') }}</a-select-option>
        </a-select>
      </a-form-item>
    </a-col>
    <a-col :span="16">
      <a-form-item :label="t('case_form.graphql.operation_name_label')">
        <a-input v-model:value="config.operation_name" :placeholder="t('case_form.graphql.operation_name_placeholder')" />
      </a-form-item>
    </a-col>
  </a-row>

  <a-form-item v-if="gqlSchemaFieldOptions.length" :label="t('case_form.graphql.schema_field_label')">
    <a-select
      show-search
      :options="gqlSchemaFieldOptions"
      :placeholder="t('case_form.graphql.schema_field_placeholder')"
      @select="applyGraphqlField"
    />
  </a-form-item>

  <a-form-item :label="t('case_form.graphql.query_label')" :required="true">
    <a-textarea
      v-model:value="config.query"
      :rows="8"
      placeholder="query GetUser($id: ID!) {&#10;  user(id: $id) {&#10;    name&#10;    email&#10;  }&#10;}"
      style="font-family: var(--font-mono); font-size: 13px"
    />
  </a-form-item>

  <a-form-item :label="t('case_form.graphql.variables_label')">
    <SmartJsonEditor
      v-model:value="config.variables_text"
      compact
      allow-templates
      show-dynamic-vars
      :rows="4"
      placeholder='{"id": "123"}'
    />
  </a-form-item>

  <template v-if="config.operation_type === 'subscription'">
    <a-form-item :label="t('case_form.graphql.subscription_url_label')">
      <a-input v-model:value="config.subscription_url" placeholder="wss://api.example.com/graphql" />
    </a-form-item>
    <a-form-item :label="t('case_form.graphql.connection_payload_label')">
      <SmartJsonEditor
        v-model:value="config.connection_payload_text"
        compact
        allow-templates
        show-dynamic-vars
        :rows="3"
        placeholder='{"authToken":"{{token}}"}'
      />
    </a-form-item>
    <a-row :gutter="16">
      <a-col :span="8"><a-form-item :label="t('case_form.graphql.max_messages_label')"><a-input-number v-model:value="config.max_messages" :min="1" :max="100" /></a-form-item></a-col>
      <a-col :span="8"><a-form-item :label="t('case_form.websocket.reconnect_attempts_label')"><a-input-number v-model:value="config.reconnect_attempts" :min="0" :max="5" /></a-form-item></a-col>
      <a-col :span="8"><a-form-item :label="t('case_form.websocket.reconnect_delay_label')"><a-input-number v-model:value="config.reconnect_delay_ms" :min="0" :max="30000" /></a-form-item></a-col>
    </a-row>
  </template>

  <a-tabs v-model:activeKey="gqlActiveTab" size="small">
    <a-tab-pane key="headers" :tab="t('case_form.tabs.headers')">
      <KvEditor v-model:value="config.headers" />
    </a-tab-pane>
    <a-tab-pane key="auth" :tab="t('case_form.tabs.auth')">
      <CaseAuthFields :auth="config.auth" />
    </a-tab-pane>
  </a-tabs>

  <a-form-item :label="t('case_form.api.timeout_label')" style="margin-top: var(--space-4)">
    <a-input-number v-model:value="config.timeout" :min="1" :max="300" style="width: 120px" />
  </a-form-item>

  <a-divider orientation="left">{{ t('case_form.sections.assertions') }}</a-divider>
  <div v-for="(a, i) in config.assertions" :key="i" class="assertion-row">
    <a-select v-model:value="a.target" style="width: 150px" :placeholder="t('case_form.assertion.target_placeholder')">
      <a-select-option value="status_code">{{ t('case_form.assertion.targets.status_code') }}</a-select-option>
      <a-select-option value="body">{{ t('case_form.assertion.targets.body_data') }}</a-select-option>
      <a-select-option value="header">{{ t('case_form.assertion.targets.header') }}</a-select-option>
      <a-select-option value="duration">{{ t('case_form.assertion.targets.duration') }}</a-select-option>
      <a-select-option value="graphql_errors">{{ t('case_form.assertion.targets.graphql_errors') }}</a-select-option>
    </a-select>
    <a-input
      v-if="a.target === 'body' || a.target === 'header'"
      v-model:value="a.expression"
      :placeholder="t('case_form.assertion.expression_placeholder')"
      style="width: 160px"
    />
    <a-select v-model:value="a.operator" style="width: 110px" :placeholder="t('case_form.assertion.operator_placeholder')">
      <a-select-option value="eq">{{ t('case_form.assertion.operators.eq') }}</a-select-option>
      <a-select-option value="contains">{{ t('case_form.assertion.operators.contains') }}</a-select-option>
      <a-select-option value="gt">{{ t('case_form.assertion.operators.gt') }}</a-select-option>
      <a-select-option value="lt">{{ t('case_form.assertion.operators.lt') }}</a-select-option>
      <a-select-option value="exists">{{ t('case_form.assertion.operators.exists') }}</a-select-option>
      <a-select-option v-if="a.target === 'graphql_errors'" value="not_exists">{{ t('case_form.assertion.operators.not_exists') }}</a-select-option>
    </a-select>
    <a-input
      v-if="a.operator !== 'exists' && a.operator !== 'not_exists'"
      v-model:value="a.expected"
      :placeholder="t('case_form.assertion.expected_placeholder')"
      style="flex: 1"
    />
    <MinusCircleOutlined class="remove-btn" @click="config.assertions.splice(i, 1)" />
  </div>
  <a-button type="dashed" size="small" @click="addGqlAssertion">
    <PlusOutlined /> {{ t('case_form.assertion.add') }}
  </a-button>

  <a-divider orientation="left">{{ t('case_form.sections.extractions') }}</a-divider>
  <div v-for="(e, i) in config.extractions" :key="i" class="assertion-row">
    <a-input v-model:value="e.variable" :placeholder="t('case_form.extraction.variable_placeholder')" style="width: 140px" />
    <span style="padding: 0 var(--space-2); color: var(--c-text-tertiary)">=</span>
    <a-input v-model:value="e.expression" :placeholder="t('case_form.extraction.expression_placeholder_user')" style="flex: 1" />
    <MinusCircleOutlined class="remove-btn" @click="config.extractions.splice(i, 1)" />
  </div>
  <a-button type="dashed" size="small" @click="config.extractions.push({ variable: '', expression: '' })">
    <PlusOutlined /> {{ t('case_form.extraction.add') }}
  </a-button>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { message } from 'ant-design-vue'
import { apiSchemaAssetApi, type GraphqlIntrospectionField } from '@/api'
import { extractApiError } from '@/utils/apiError'
import { useI18n } from 'vue-i18n'
import { MinusCircleOutlined, PlusOutlined } from '@ant-design/icons-vue'
import KvEditor from '../KvEditor.vue'
import SmartJsonEditor from '../SmartJsonEditor.vue'
import CaseAuthFields from './CaseAuthFields.vue'
import type { GraphqlForm } from './protocolForms'

const props = defineProps<{ config: GraphqlForm; projectId?: number | null }>()
const { t } = useI18n()

const gqlActiveTab = ref('headers')
const gqlIntrospectionLoading = ref(false)
const gqlSchemaFields = ref<GraphqlIntrospectionField[]>([])
let introspectSeq = 0
let unmounted = false

onBeforeUnmount(() => {
  unmounted = true
})

const gqlSchemaFieldOptions = computed(() => gqlSchemaFields.value
  .filter((item) => item.operation_type === props.config.operation_type)
  .map((item) => ({ label: `${item.name}${item.arguments.length ? `(${item.arguments.join(', ')})` : ''}`, value: item.name })))

async function loadGraphqlSchema() {
  const endpoint = props.config.endpoint.trim()
  if (!props.projectId || !endpoint) {
    message.warning(t('case_form.graphql.introspect_endpoint_required'))
    return
  }
  const seq = ++introspectSeq
  gqlIntrospectionLoading.value = true
  try {
    const result = await apiSchemaAssetApi.introspectGraphql(props.projectId, {
      endpoint,
      headers: props.config.headers,
      timeout: props.config.timeout,
    })
    if (unmounted || seq !== introspectSeq || props.config.endpoint.trim() !== endpoint) return
    gqlSchemaFields.value = result.fields
    message.success(t('case_form.graphql.introspect_success', { count: result.fields.length }))
  } catch (error: unknown) {
    if (!unmounted && seq === introspectSeq) {
      message.error(extractApiError(error, t('case_form.graphql.introspect_failed')))
    }
  } finally {
    if (!unmounted && seq === introspectSeq) {
      gqlIntrospectionLoading.value = false
    }
  }
}

function applyGraphqlField(selected: unknown) {
  const fieldName = String(selected)
  const field = gqlSchemaFields.value.find((item) => item.operation_type === props.config.operation_type && item.name === fieldName)
  if (!field) return
  const operationName = props.config.operation_name.trim() ? ` ${props.config.operation_name.trim()}` : ''
  const argumentHint = field.arguments.length ? `(${field.arguments.map((name) => `${name}: $${name}`).join(', ')})` : ''
  props.config.query = `${props.config.operation_type}${operationName} {\n  ${field.name}${argumentHint}\n}`
}

function addGqlAssertion() {
  props.config.assertions.push({ target: 'status_code', operator: 'eq', expected: '200', expression: '' })
}
</script>

<style scoped src="./case-fields.css"></style>

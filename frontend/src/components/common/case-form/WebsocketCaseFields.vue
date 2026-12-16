<template>
  <a-divider orientation="left">{{ t('case_form.sections.websocket_config') }}</a-divider>

  <a-form-item :label="t('case_form.websocket.url_label')" :required="true">
    <a-input v-model:value="config.url" placeholder="wss://echo.example.com/ws" />
  </a-form-item>

  <a-tabs v-model:activeKey="wsActiveTab" size="small">
    <a-tab-pane key="headers" :tab="t('case_form.tabs.headers')">
      <KvEditor v-model:value="config.headers" />
    </a-tab-pane>
    <a-tab-pane key="auth" :tab="t('case_form.tabs.auth')">
      <CaseAuthFields :auth="config.auth" websocket />
    </a-tab-pane>
  </a-tabs>

  <a-form-item :label="t('case_form.websocket.timeout_label')" style="margin-top: var(--space-4)">
    <a-input-number v-model:value="config.timeout" :min="1" :max="300" style="width: 120px" />
  </a-form-item>
  <a-row :gutter="16">
    <a-col :span="12"><a-form-item :label="t('case_form.websocket.reconnect_attempts_label')"><a-input-number v-model:value="config.reconnect_attempts" :min="0" :max="5" /></a-form-item></a-col>
    <a-col :span="12"><a-form-item :label="t('case_form.websocket.reconnect_delay_label')"><a-input-number v-model:value="config.reconnect_delay_ms" :min="0" :max="30000" /></a-form-item></a-col>
  </a-row>

  <a-divider orientation="left">{{ t('case_form.sections.message_sequence') }}</a-divider>
  <div v-for="(m, mi) in config.messages" :key="mi" class="ws-message-block">
    <div class="ws-message-header">
      <a-tag :color="m.action === 'send' ? 'blue' : m.action === 'receive' ? 'green' : 'default'">
        #{{ mi + 1 }}
      </a-tag>
      <a-select
        v-model:value="m.action"
        style="width: 120px"
        size="small"
        @change="(val: unknown) => { if (val === 'receive' && m.timeout == null) m.timeout = 10 }"
      >
        <a-select-option value="send">{{ t('case_form.websocket.actions.send') }}</a-select-option>
        <a-select-option value="receive">{{ t('case_form.websocket.actions.receive') }}</a-select-option>
        <a-select-option value="disconnect">{{ t('case_form.websocket.actions.disconnect') }}</a-select-option>
      </a-select>
      <MinusCircleOutlined class="remove-btn" @click="config.messages.splice(mi, 1)" />
    </div>

    <template v-if="m.action === 'send'">
      <a-row :gutter="8" style="margin-top: var(--space-2)">
        <a-col :span="6">
          <a-select v-model:value="m.data_type" size="small" style="width: 100%">
            <a-select-option value="text">{{ t('case_form.websocket.data_types.text') }}</a-select-option>
            <a-select-option value="json">JSON</a-select-option>
          </a-select>
        </a-col>
        <a-col :span="18">
          <SmartJsonEditor
            v-if="m.data_type === 'json'"
            v-model:value="m.data"
            compact
            allow-templates
            show-dynamic-vars
            :rows="3"
            :placeholder="t('case_form.websocket.data_placeholder', { variable: '{{variable}}' })"
          />
          <a-textarea
            v-else
            v-model:value="m.data"
            :rows="2"
            :placeholder="t('case_form.websocket.data_placeholder', { variable: '{{variable}}' })"
            style="font-family: var(--font-mono); font-size: var(--ds-text-body-sm)"
          />
        </a-col>
      </a-row>
    </template>

    <template v-if="m.action === 'receive'">
      <a-form-item :label="t('case_form.websocket.receive_timeout_label')" style="margin-top: var(--space-2); margin-bottom: var(--space-2)">
        <a-input-number v-model:value="m.timeout" :min="1" :max="120" size="small" style="width: 100px" />
      </a-form-item>

      <div style="margin-bottom: var(--space-1); font-weight: 500; font-size: var(--ds-text-body-sm); color: var(--c-text-tertiary)">{{ t('case_form.sections.assertions') }}</div>
      <div v-for="(a, ai) in m.assertions" :key="ai" class="assertion-row">
        <a-select v-model:value="a.target" style="width: 100px" size="small">
          <a-select-option value="body">{{ t('case_form.assertion.targets.message_body') }}</a-select-option>
          <a-select-option value="raw">{{ t('case_form.assertion.targets.raw_text') }}</a-select-option>
        </a-select>
        <a-input
          v-if="a.target === 'body'"
          v-model:value="a.expression"
          :placeholder="t('case_form.assertion.expression_jsonpath')"
          size="small"
          style="width: 130px"
        />
        <a-select v-model:value="a.operator" style="width: 90px" size="small">
          <a-select-option value="eq">{{ t('case_form.assertion.operators.eq') }}</a-select-option>
          <a-select-option value="contains">{{ t('case_form.assertion.operators.contains') }}</a-select-option>
          <a-select-option value="exists">{{ t('case_form.assertion.operators.exists') }}</a-select-option>
        </a-select>
        <a-input
          v-if="a.operator !== 'exists'"
          v-model:value="a.expected"
          :placeholder="t('case_form.assertion.expected_placeholder')"
          size="small"
          style="flex: 1"
        />
        <MinusCircleOutlined class="remove-btn" @click="m.assertions.splice(ai, 1)" />
      </div>
      <a-button type="dashed" size="small" @click="m.assertions.push({ target: 'body', operator: 'eq', expected: '', expression: '' })" style="margin-bottom: var(--space-2)">
        <PlusOutlined /> {{ t('case_form.assertion.add_short') }}
      </a-button>

      <div style="margin-bottom: var(--space-1); font-weight: 500; font-size: var(--ds-text-body-sm); color: var(--c-text-tertiary)">{{ t('case_form.sections.extractions') }}</div>
      <div v-for="(e, ei) in m.extractions" :key="ei" class="assertion-row">
        <a-input v-model:value="e.variable" :placeholder="t('case_form.extraction.variable_placeholder')" size="small" style="width: 120px" />
        <span style="padding: 0 var(--space-1); color: var(--c-text-tertiary)">=</span>
        <a-input v-model:value="e.expression" :placeholder="t('case_form.extraction.expression_placeholder_jsonpath')" size="small" style="flex: 1" />
        <MinusCircleOutlined class="remove-btn" @click="m.extractions.splice(ei, 1)" />
      </div>
      <a-button type="dashed" size="small" @click="m.extractions.push({ variable: '', expression: '' })">
        <PlusOutlined /> {{ t('case_form.extraction.add_short') }}
      </a-button>
    </template>
  </div>
  <a-space style="margin-top: var(--space-2)">
    <a-button type="dashed" size="small" @click="addWsMessage('send')">
      <PlusOutlined /> {{ t('case_form.websocket.add_send') }}
    </a-button>
    <a-button type="dashed" size="small" @click="addWsMessage('receive')">
      <PlusOutlined /> {{ t('case_form.websocket.add_receive') }}
    </a-button>
  </a-space>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { MinusCircleOutlined, PlusOutlined } from '@ant-design/icons-vue'
import KvEditor from '../KvEditor.vue'
import SmartJsonEditor from '../SmartJsonEditor.vue'
import CaseAuthFields from './CaseAuthFields.vue'
import type { WebsocketForm } from './protocolForms'

const props = defineProps<{ config: WebsocketForm }>()
const { t } = useI18n()

const wsActiveTab = ref('headers')

function addWsMessage(action: 'send' | 'receive') {
  if (action === 'send') {
    props.config.messages.push({ action: 'send', data: '', data_type: 'text', assertions: [], extractions: [] })
  } else {
    props.config.messages.push({ action: 'receive', timeout: 10, assertions: [], extractions: [] })
  }
}
</script>

<style scoped src="./case-fields.css"></style>
<style scoped>
.ws-message-block {
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  padding: var(--space-3);
  margin-bottom: 10px;
  background: var(--c-bg-subtle);
}
.ws-message-header {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}
</style>

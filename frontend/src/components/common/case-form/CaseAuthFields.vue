<template>
  <a-form-item :label="t('case_form.auth.label')">
    <a-select v-model:value="auth.type" style="width: 160px">
      <a-select-option value="none">{{ t('case_form.auth.none') }}</a-select-option>
      <a-select-option value="bearer">{{ t('case_form.auth.bearer') }}</a-select-option>
      <a-select-option value="basic">{{ t('case_form.auth.basic') }}</a-select-option>
      <a-select-option value="apikey">{{ t('case_form.auth.apikey') }}</a-select-option>
      <a-select-option v-if="!websocket" value="digest">{{ t('case_form.auth.digest') }}</a-select-option>
      <a-select-option v-if="!websocket" value="oauth2_client_credentials">{{ t('case_form.auth.oauth2_client_credentials') }}</a-select-option>
    </a-select>
  </a-form-item>
  <template v-if="auth.type === 'bearer'">
    <a-form-item :label="t('case_form.auth.token_label')">
      <a-input v-model:value="auth.token" :placeholder="t('case_form.auth.token_placeholder', { variable: '{{variable}}' })" />
    </a-form-item>
  </template>
  <template v-if="auth.type === 'basic' || (!websocket && auth.type === 'digest')">
    <a-form-item :label="t('case_form.auth.username_label')">
      <a-input v-model:value="auth.username" />
    </a-form-item>
    <a-form-item :label="t('case_form.auth.password_label')">
      <a-input-password v-model:value="auth.password" />
    </a-form-item>
  </template>
  <template v-if="auth.type === 'apikey'">
    <a-form-item :label="t('case_form.auth.header_label')">
      <a-input v-model:value="auth.header" placeholder="X-API-Key" />
    </a-form-item>
    <a-form-item :label="t('case_form.auth.value_label')">
      <a-input v-model:value="auth.value" />
    </a-form-item>
  </template>
  <template v-if="!websocket && auth.type === 'oauth2_client_credentials'">
    <a-form-item :label="t('case_form.auth.token_url_label')">
      <a-input v-model:value="auth.token_url" :placeholder="t('case_form.auth.token_url_placeholder')" />
    </a-form-item>
    <a-form-item :label="t('case_form.auth.client_id_label')">
      <a-input v-model:value="auth.client_id" />
    </a-form-item>
    <a-form-item :label="t('case_form.auth.client_secret_label')">
      <a-input-password v-model:value="auth.client_secret" />
    </a-form-item>
    <a-form-item :label="t('case_form.auth.token_endpoint_auth_method_label')">
      <a-select v-model:value="auth.token_endpoint_auth_method" style="width: 220px">
        <a-select-option value="client_secret_basic">{{ t('case_form.auth.client_secret_basic') }}</a-select-option>
        <a-select-option value="client_secret_post">{{ t('case_form.auth.client_secret_post') }}</a-select-option>
      </a-select>
    </a-form-item>
    <a-form-item :label="t('case_form.auth.scope_label')">
      <a-input v-model:value="auth.scope" :placeholder="t('case_form.auth.scope_placeholder')" />
    </a-form-item>
    <a-form-item :label="t('case_form.auth.audience_label')">
      <a-input v-model:value="auth.audience" :placeholder="t('case_form.auth.audience_placeholder')" />
    </a-form-item>
  </template>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { AuthConfig } from './protocolForms'

defineProps<{ auth: AuthConfig; websocket?: boolean }>()
const { t } = useI18n()
</script>

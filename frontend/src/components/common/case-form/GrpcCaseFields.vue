<template>
  <a-divider orientation="left">{{ t('case_form.sections.grpc_config') }}</a-divider>

  <a-row :gutter="16">
    <a-col :span="16">
      <a-form-item :label="t('case_form.grpc.target_label')" :required="true">
        <a-input v-model:value="config.target" placeholder="localhost:50051" />
      </a-form-item>
    </a-col>
    <a-col :span="8">
      <a-form-item :label="t('case_form.grpc.tls_label')">
        <a-switch v-model:checked="config.use_tls" :checked-children="t('case_form.grpc.tls_on')" :un-checked-children="t('case_form.grpc.tls_off')" />
      </a-form-item>
    </a-col>
  </a-row>

  <div v-if="config.use_tls" class="tls-options-panel">
    <a-row :gutter="16">
      <a-col :span="12">
        <a-form-item :label="t('case_form.grpc.tls_server_name_label')">
          <a-input v-model:value="config.tls_server_name" placeholder="grpc.example.com" />
          <div class="field-hint">{{ t('case_form.grpc.tls_server_name_hint') }}</div>
        </a-form-item>
      </a-col>
      <a-col :span="12">
        <a-form-item :label="t('case_form.grpc.tls_root_certificates_label')">
          <a-textarea
            v-model:value="config.tls_root_certificates"
            :rows="4"
            :placeholder="t('case_form.grpc.tls_root_certificates_placeholder')"
            style="font-family: var(--font-mono); font-size: var(--ds-text-body-sm)"
          />
          <div class="field-hint">{{ t('case_form.grpc.tls_root_certificates_hint') }}</div>
        </a-form-item>
      </a-col>
    </a-row>
  </div>

  <a-row :gutter="16">
    <a-col :span="12">
      <a-form-item :label="t('case_form.grpc.service_label')" :required="true">
        <a-input v-model:value="config.service" placeholder="package.ServiceName" />
      </a-form-item>
    </a-col>
    <a-col :span="12">
      <a-form-item :label="t('case_form.grpc.method_label')" :required="true">
        <a-input v-model:value="config.method" placeholder="MethodName" />
      </a-form-item>
    </a-col>
  </a-row>

  <a-form-item :label="t('case_form.grpc.proto_label')" :required="true">
    <a-space>
      <a-upload
        :show-upload-list="false"
        accept=".proto,text/plain"
        :before-upload="(file: File) => loadGrpcProtoFile(file, true)"
      >
        <a-button size="small">{{ t('case_form.grpc.choose_main_proto') }}</a-button>
      </a-upload>
      <a-upload
        :show-upload-list="false"
        :multiple="true"
        accept=".proto,text/plain"
        :before-upload="(file: File) => loadGrpcProtoFile(file, false)"
      >
        <a-button size="small">{{ t('case_form.grpc.add_import_proto') }}</a-button>
      </a-upload>
      <span v-if="config.protoMainFileName" class="file-name">
        {{ t('case_form.grpc.main_proto_selected', { name: config.protoMainFileName }) }}
      </span>
    </a-space>
    <div v-if="grpcProtoImportFileNames.length" class="field-hint">
      {{ t('case_form.grpc.import_proto_selected', { count: grpcProtoImportFileNames.length, names: grpcProtoImportFileNames.join(', ') }) }}
    </div>
    <a-textarea
      v-model:value="config.proto_content"
      :rows="10"
      placeholder='syntax = "proto3";&#10;package user;&#10;&#10;service UserService {&#10;  rpc GetUser(GetUserRequest) returns (GetUserResponse);&#10;}&#10;&#10;message GetUserRequest {&#10;  string user_id = 1;&#10;}&#10;&#10;message GetUserResponse {&#10;  string name = 1;&#10;  string email = 2;&#10;}'
      style="font-family: var(--font-mono); font-size: var(--ds-text-body-sm)"
    />
  </a-form-item>

  <a-form-item :label="t('case_form.grpc.request_json_label')">
    <SmartJsonEditor
      v-model:value="config.request_json"
      allow-templates
      show-dynamic-vars
      :rows="5"
      placeholder='{"user_id": "123"}'
    />
    <div class="field-hint">{{ t('case_form.grpc.request_json_hint') }}</div>
  </a-form-item>

  <a-form-item :label="t('case_form.grpc.metadata_label')">
    <KvEditor v-model:value="config.metadata" />
  </a-form-item>

  <a-form-item :label="t('case_form.api.timeout_label')">
    <a-input-number v-model:value="config.timeout" :min="1" :max="300" style="width: 120px" />
  </a-form-item>

  <a-divider orientation="left">{{ t('case_form.sections.assertions') }}</a-divider>
  <div v-for="(a, i) in config.assertions" :key="i" class="assertion-row">
    <a-select v-model:value="a.target" style="width: 140px" :placeholder="t('case_form.assertion.target_placeholder')">
      <a-select-option value="body">{{ t('case_form.assertion.targets.body') }}</a-select-option>
      <a-select-option value="grpc_status">{{ t('case_form.assertion.targets.grpc_status') }}</a-select-option>
      <a-select-option value="duration">{{ t('case_form.assertion.targets.duration') }}</a-select-option>
    </a-select>
    <a-input
      v-if="a.target === 'body'"
      v-model:value="a.expression"
      :placeholder="t('case_form.assertion.expression_jsonpath')"
      style="width: 150px"
    />
    <a-select v-model:value="a.operator" style="width: 110px" :placeholder="t('case_form.assertion.operator_placeholder')">
      <a-select-option value="eq">{{ t('case_form.assertion.operators.eq') }}</a-select-option>
      <a-select-option value="contains">{{ t('case_form.assertion.operators.contains') }}</a-select-option>
      <a-select-option value="gt">{{ t('case_form.assertion.operators.gt') }}</a-select-option>
      <a-select-option value="lt">{{ t('case_form.assertion.operators.lt') }}</a-select-option>
      <a-select-option value="exists">{{ t('case_form.assertion.operators.exists') }}</a-select-option>
    </a-select>
    <a-input
      v-if="a.operator !== 'exists'"
      v-model:value="a.expected"
      :placeholder="a.target === 'grpc_status' ? t('case_form.assertion.grpc_status_placeholder') : t('case_form.assertion.expected_placeholder')"
      style="flex: 1"
    />
    <MinusCircleOutlined class="remove-btn" @click="config.assertions.splice(i, 1)" />
  </div>
  <a-button type="dashed" size="small" @click="addGrpcAssertion">
    <PlusOutlined /> {{ t('case_form.assertion.add') }}
  </a-button>

  <a-divider orientation="left">{{ t('case_form.sections.extractions') }}</a-divider>
  <div v-for="(e, i) in config.extractions" :key="i" class="assertion-row">
    <a-input v-model:value="e.variable" :placeholder="t('case_form.extraction.variable_placeholder')" style="width: 140px" />
    <span style="padding: 0 var(--space-2); color: var(--c-text-tertiary)">=</span>
    <a-input v-model:value="e.expression" :placeholder="t('case_form.extraction.expression_placeholder_name')" style="flex: 1" />
    <MinusCircleOutlined class="remove-btn" @click="config.extractions.splice(i, 1)" />
  </div>
  <a-button type="dashed" size="small" @click="config.extractions.push({ variable: '', expression: '' })">
    <PlusOutlined /> {{ t('case_form.extraction.add') }}
  </a-button>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { message } from 'ant-design-vue'
import { GrpcProtoFileError, readGrpcProtoFile, validateGrpcProtoBundle } from '@/utils/grpcProtoFile'
import { useI18n } from 'vue-i18n'
import { MinusCircleOutlined, PlusOutlined } from '@ant-design/icons-vue'
import KvEditor from '../KvEditor.vue'
import SmartJsonEditor from '../SmartJsonEditor.vue'
import type { GrpcForm } from './protocolForms'

const props = defineProps<{ config: GrpcForm }>()
const { t } = useI18n()

const grpcProtoImportFileNames = computed(() => Object.keys(props.config.proto_files).filter((name) => name !== props.config.protoMainFileName))

async function loadGrpcProtoFile(file: File, asMain: boolean) {
  try {
    if (!asMain && !props.config.proto_content.trim()) {
      message.warning(t('case_form.grpc.main_proto_required'))
      return false
    }
    const content = await readGrpcProtoFile(file)
    const nextFiles = asMain ? { ...props.config.proto_files } : { ...props.config.proto_files, [file.name]: content }
    if (asMain) {
      delete nextFiles[file.name]
    }
    validateGrpcProtoBundle(nextFiles, asMain ? content : props.config.proto_content)
    props.config.proto_files = nextFiles
    if (asMain) {
      props.config.proto_content = content
      props.config.protoMainFileName = file.name
    }
    message.success(t(asMain ? 'case_form.grpc.proto_file_loaded' : 'case_form.grpc.import_proto_file_loaded'))
  } catch (error) {
    if (error instanceof GrpcProtoFileError) {
      const key = {
        extension: 'case_form.grpc.proto_file_extension',
        size: 'case_form.grpc.proto_file_too_large',
        empty: 'case_form.grpc.proto_file_empty',
        bundle_size: 'case_form.grpc.proto_bundle_too_large',
      }[error.reason]
      message.warning(t(key))
    } else {
      message.error(t('case_form.grpc.proto_file_read_failed'))
    }
  }
  return false
}

function addGrpcAssertion() {
  props.config.assertions.push({ target: 'grpc_status', operator: 'eq', expected: 'OK', expression: '' })
}
</script>

<style scoped src="./case-fields.css"></style>

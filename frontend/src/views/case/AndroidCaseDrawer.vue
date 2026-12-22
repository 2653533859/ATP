<template>
  <a-drawer
    :open="open"
    :title="isEdit ? t('case.drawer.android.edit_title') : t('case.drawer.android.new_title')"
    :width="fullScreen ? '100vw' : 'min(1120px, 100vw)'"
    :body-style="{ padding: '0' }"
    root-class-name="case-studio"
    :mask-closable="false"
    :destroy-on-close="true"
    @close="handleClose"
  >
    <template #extra>
      <a-button type="text" data-testid="studio-expand" @click="fullScreen = !fullScreen">
        {{ t(fullScreen ? 'case.studio.normal' : 'case.studio.fullscreen') }}
      </a-button>
    </template>
    <a-form :model="form" layout="vertical" ref="formRef" class="case-drawer-form studio-form">
      <section v-if="pendingDraft" class="studio-recovery" role="status">
        <span>{{ t('case.editing.recover') }} {{ t('case.editing.last', { time: new Date(pendingDraft.updated).toLocaleString() }) }}
          <small v-if="pendingDraft.filtered">{{ t('case.editing.filtered') }}</small>
        </span>
        <a-button size="small" type="primary" data-testid="recover-editor" @click="recovery.restore">{{ t('case.editing.restore') }}</a-button>
        <a-button size="small" @click="recovery.discard">{{ t('case.editing.discard') }}</a-button>
      </section>
      <div v-else-if="editMode === 'lowcode'" class="studio-cache-note" role="status">
        <span v-if="draftNote" data-testid="draft-status">{{ draftNote }}</span>
      </div>
      <div class="drawer-core-panel" :inert="!!pendingDraft">
        <a-row :gutter="12" class="case-identity">
          <a-col :span="16">
            <a-form-item :label="t('case.drawer.case_name')" name="name" :rules="[{ required: true, message: t('case.drawer.msg.name_required') }]">
              <a-input v-model:value="form.name" :placeholder="t('case.drawer.case_name')" />
            </a-form-item>
          </a-col>
          <a-col :span="8">
            <a-form-item :label="t('case.detail.module')">
              <a-select
                v-model:value="targetModuleId"
                :options="moduleSelectOptions"
                :loading="modulesLoading"
                :placeholder="t('case.drawer.module_placeholder')"
              />
            </a-form-item>
          </a-col>
        </a-row>

        <a-row :gutter="12" class="case-target">
          <a-col :span="10">
            <a-form-item :label="t('case.drawer.android.target_device')">
              <a-select
                :value="selectedDeviceOptionValue"
                :disabled="debugActive"
                :placeholder="t('case.drawer.android.select_device')"
                allow-clear
                style="width: 100%"
                :loading="devicesLoading"
                @change="handleTargetDeviceChange"
              >
                <a-select-option v-for="device in devices" :key="device.id" :value="`id:${device.id}`">
                  <a-badge :status="device.status === 'online' ? 'success' : 'default'" />
                  {{ device.brand }} {{ device.model }} ({{ device.serial }})
                  <span v-if="device.worker_hostname || device.worker_id" class="muted">
                    · {{ device.worker_hostname || device.worker_id }}
                  </span>
                </a-select-option>
              </a-select>
            </a-form-item>
          </a-col>
          <a-col :span="7">
            <a-form-item :label="t('case.drawer.android.install_apk')">
              <a-select
                v-model:value="cfg.apk_id"
                :placeholder="t('case.drawer.android.no_apk')"
                allow-clear
                style="width: 100%"
                :loading="apksLoading"
              >
                <a-select-option v-for="apk in apks" :key="apk.id" :value="apk.id">
                  {{ apk.filename }}
                  <span v-if="apk.version_name" class="muted"> v{{ apk.version_name }}</span>
                  <span v-if="apk.package_name" class="muted"> · {{ apk.package_name }}</span>
                </a-select-option>
              </a-select>
            </a-form-item>
          </a-col>
          <a-col :span="7">
            <a-form-item :label="t('case.drawer.edit_mode')">
              <a-radio-group v-model:value="editMode" button-style="solid" style="width: 100%">
                <a-radio-button value="lowcode">{{ t('case.drawer.lowcode') }}</a-radio-button>
                <a-radio-button value="script">{{ t('case.drawer.script') }}</a-radio-button>
              </a-radio-group>
            </a-form-item>
          </a-col>
        </a-row>
      </div>

      <a-tabs v-model:activeKey="activeTab" class="drawer-tabs" :inert="!!pendingDraft">
        <template #rightExtra>
          <a-dropdown v-if="editMode === 'lowcode'" :trigger="['click']">
            <a-button type="text" data-testid="studio-tools">{{ t('case.studio.tools') }} ▾</a-button>
            <template #overlay>
              <a-menu>
                  <a-menu-item v-if="resolvedProjectId" key="ai" class="ai-steps-btn" @click="aiStepsModalOpen = true">
                    {{ t('case.drawer.android.ai_steps_btn') }}
                  </a-menu-item>
                  <a-menu-item key="script" :disabled="!lowcodeSteps.length" @click="openGeneratedScriptPreview">
                    <CodeOutlined /> {{ t('case.drawer.generate_script') }}
                  </a-menu-item>
                  <a-menu-item v-if="localCaseId && lowcodeSteps.length" key="ios" class="ios-autofill-btn" @click="openIosAutofillModal">
                    {{ t('case.drawer.android.ios_autofill_btn') }}
                  </a-menu-item>
                  <a-menu-item v-if="localCaseId && lowcodeSteps.length" key="export" :disabled="exportingAutojs" @click="handleExportAutojs">
                    {{ t('case.drawer.android.export_autojs_btn') }}
                  </a-menu-item>
              </a-menu>
            </template>
          </a-dropdown>
        </template>
        <a-tab-pane key="automation" force-render>
          <template #tab>
            <span>
              {{ t('case.drawer.automation_content') }}
              <span v-if="editMode === 'lowcode'" class="step-total">{{ lowcodeSteps.length }}</span>
            </span>
          </template>

          <template v-if="editMode === 'lowcode'">
            <a-alert
              v-if="selectedDeviceId && editorLeaseLoading"
              :message="t('case.android_editor.lease_acquiring')"
              type="info"
              show-icon
              style="margin-bottom: 12px"
            />
            <a-alert
              v-else-if="selectedDeviceId && !editorLease"
              :message="t('case.android_editor.lease_required')"
              type="warning"
              show-icon
              style="margin-bottom: 12px"
            />
            <AndroidStepEditor
              ref="stepEditor"
              studio
              v-model="lowcodeSteps"
              :device-id="editorLease?.device_id === selectedDeviceId && editorLease.lease_token ? selectedDeviceId : null"
              :project-id="resolvedProjectId"
              :lease-token="editorLease?.lease_token"
              :apk-options="apks"
              :strict-replay="cfg.strict_replay"
              @visual-recorded="handleVisualRecorded"
              @debug-change="debugActive = $event"
            >
              <template #actions>
                <a-button v-if="resolvedProjectId" @click="historyDrawerOpen = true">
                  <HistoryOutlined /> {{ t('recording_history.import_button') }}
                </a-button>
              </template>
            </AndroidStepEditor>
            <div v-if="!selectedDeviceId" class="studio-note">
              <a-button
                v-if="suggestedDevice && !cfg.device_serial"
                type="link"
                size="small"
                @click="handleTargetDeviceChange('id:' + suggestedDevice.id)"
              >
                {{ t('case.studio.choose_device') }} · {{ suggestedDevice.name || suggestedDevice.model || suggestedDevice.serial }}
              </a-button>
              {{ t('case.studio.offline') }}
            </div>
          </template>

          <template v-else>
            <a-alert
              v-if="!localCaseId"
              :message="t('case.drawer.android.save_before_script')"
              type="info"
              show-icon
              style="margin-bottom: 0"
            />

            <template v-else>
              <div class="script-toolbar">
                <a-upload :before-upload="handleUpload" :show-upload-list="false" accept=".py">
                  <a-button :loading="uploading" size="small">
                    <UploadOutlined /> {{ t('case.drawer.upload_script') }}
                  </a-button>
                </a-upload>
                <span v-if="scriptPath" class="script-path-ok">
                  <CheckCircleOutlined /> {{ scriptPath }}
                </span>
                <span v-else class="script-path-empty">{{ t('case.drawer.no_script') }}</span>
                <a-tag color="green" class="script-tag">uiautomator2 + pytest</a-tag>
              </div>

              <a-spin :spinning="loadingScript">
                <MonacoEditor v-model="scriptContent" height="420px" language="python" />
              </a-spin>

              <a-collapse style="margin-top: 12px">
                <a-collapse-panel key="requirements" :header="t('case.drawer.script_requirements')">
                  <a-alert :message="t('case.drawer.script_requirements_hint')" type="info" show-icon style="margin-bottom: 8px" />
                  <a-textarea v-model:value="requirementsContent" :rows="5" placeholder="requests==2.32.3" />
                  <a-button :loading="savingRequirements" style="margin-top: 8px" @click="handleSaveRequirements">
                    {{ t('case.drawer.save_requirements') }}
                  </a-button>
                </a-collapse-panel>
              </a-collapse>

              <div class="script-actions">
                <a-button :loading="savingScript" :disabled="!scriptContent.trim()" @click="handleSaveScript">
                  {{ t('case.drawer.save_script') }}
                </a-button>
              </div>
            </template>
          </template>
        </a-tab-pane>

        <a-tab-pane key="strategy" :tab="t('case.studio.strategy')" force-render>
          <div class="switch-card-grid">
            <div class="switch-card">
              <div class="switch-card-head">
                <span class="switch-card-title">{{ t('case.drawer.android.record_video') }}</span>
                <a-switch v-model:checked="cfg.record_video" size="small" />
              </div>
              <div class="switch-card-desc">{{ t('case.drawer.android.record_video_hint') }}</div>
            </div>

            <div v-if="editMode === 'lowcode'" class="switch-card">
              <div class="switch-card-head">
                <span class="switch-card-title">{{ t('case.drawer.android.strict_replay') }}</span>
                <a-switch v-model:checked="cfg.strict_replay" size="small" data-testid="android-strict-replay" />
              </div>
              <div class="switch-card-desc">{{ t('case.drawer.android.strict_replay_hint') }}</div>
            </div>

            <div class="switch-card">
              <div class="switch-card-head">
                <span class="switch-card-title">{{ t('case.drawer.android.device_matrix') }}</span>
                <a-switch v-model:checked="deviceMatrixEnabled" size="small" />
              </div>
              <div class="switch-card-desc">{{ t('case.drawer.android.device_matrix_hint') }}</div>
            </div>
          </div>

          <div v-if="deviceMatrixEnabled" class="device-matrix-card">
            <a-form-item :label="t('case.drawer.android.device_group')">
              <a-select v-model:value="cfg.device_group_id" allow-clear :placeholder="t('case.drawer.android.device_group_placeholder')" @change="applyDeviceGroup">
                <a-select-option v-for="group in deviceGroups" :key="group.id" :value="group.id">
                  {{ group.name }}（{{ group.devices.length }}）
                </a-select-option>
              </a-select>
            </a-form-item>
            <div class="device-matrix">
              <a-space v-for="(variant, index) in cfg.device_matrix" :key="index" style="display: flex; margin-bottom: 8px">
                <a-select v-model:value="variant.serial" :placeholder="t('case.drawer.android.select_device')" style="min-width: 360px">
                  <a-select-option v-for="device in devices" :key="device.serial" :value="device.serial">
                    {{ device.brand }} {{ device.model }} · Android {{ device.os_version || '-' }} ({{ device.serial }})
                  </a-select-option>
                </a-select>
                <a-button danger @click="removeDeviceVariant(index)">{{ t('common.delete') }}</a-button>
              </a-space>
              <a-button size="small" @click="addDeviceVariant">{{ t('case.drawer.android.device_matrix_add') }}</a-button>
            </div>
          </div>

          <a-row :gutter="16" style="margin-top: 12px">
            <a-col :span="8">
              <a-form-item :label="t('case.drawer.timeout_seconds')">
                <a-input-number v-model:value="cfg.timeout" :min="10" :max="600" style="width: 100%" />
              </a-form-item>
            </a-col>
          </a-row>

          <CaseDatasetBinding
            v-model="datasetBinding"
            :project-id="projectId"
          />
        </a-tab-pane>

        <a-tab-pane key="details" :tab="t('case.studio.properties')" force-render>
          <a-row :gutter="12">
            <a-col :span="12">
              <a-form-item :label="t('case.filters.priority')">
                <a-select v-model:value="form.priority">
                  <a-select-option value="P0">P0</a-select-option>
                  <a-select-option value="P1">P1</a-select-option>
                  <a-select-option value="P2">P2</a-select-option>
                  <a-select-option value="P3">P3</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
            <a-col :span="12">
              <a-form-item :label="t('case.drawer.case_level')">
                <a-select v-model:value="form.case_level">
                  <a-select-option value="smoke">{{ t('case.levels.smoke') }}</a-select-option>
                  <a-select-option value="core">{{ t('case.levels.core') }}</a-select-option>
                  <a-select-option value="regression">{{ t('case.levels.regression') }}</a-select-option>
                  <a-select-option value="extended">{{ t('case.levels.extended') }}</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
          </a-row>
          <a-row :gutter="16">
            <a-col :span="16">
              <a-form-item :label="t('case.detail.tags')">
                <a-select v-model:value="form.tags" mode="tags" :placeholder="t('case.drawer.tags_placeholder_simple')" :token-separators="[',']" />
              </a-form-item>
            </a-col>
            <a-col :span="8">
              <a-form-item :label="t('case.filters.automation_status')">
                <a-select v-model:value="form.automation_status">
                  <a-select-option value="manual">{{ t('case.automation_statuses.manual') }}</a-select-option>
                  <a-select-option value="semi_auto">{{ t('case.automation_statuses.semi_auto') }}</a-select-option>
                  <a-select-option value="auto">{{ t('case.automation_statuses.auto') }}</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
          </a-row>

          <a-row :gutter="16">
            <a-col :span="12">
              <a-form-item :label="t('case.drawer.scenario_summary')">
                <a-textarea v-model:value="form.summary" :auto-size="{ minRows: 1, maxRows: 3 }" :placeholder="t('case.drawer.scenario_summary_placeholder')" />
              </a-form-item>
            </a-col>
            <a-col :span="12">
              <a-form-item :label="t('common.description')">
                <a-textarea v-model:value="form.description" :auto-size="{ minRows: 1, maxRows: 3 }" :placeholder="t('case.drawer.optional')" />
              </a-form-item>
            </a-col>
          </a-row>

          <a-row :gutter="16">
            <a-col :span="12">
              <a-form-item :label="t('case.detail.preconditions')">
                <a-select v-model:value="form.preconditions" mode="tags" :placeholder="t('case.drawer.conditions_placeholder')" />
              </a-form-item>
            </a-col>
            <a-col :span="12">
              <a-form-item :label="t('case.detail.postconditions')">
                <a-select v-model:value="form.postconditions" mode="tags" :placeholder="t('case.drawer.conditions_placeholder')" />
              </a-form-item>
            </a-col>
          </a-row>

          <div class="standard-step-heading">
            <span class="section-subtitle">{{ t('case.detail.standard_steps') }}</span>
            <a-button
              v-if="editMode === 'lowcode' && lowcodeSteps.length"
              size="small"
              @click="regenerateStandardSteps"
            >
              {{ t('case.android_standard_steps.regenerate') }}
            </a-button>
          </div>
          <a-alert
            v-if="editMode === 'lowcode' && lowcodeSteps.length"
            :message="standardStepsDirty
              ? t('case.android_standard_steps.manual_hint')
              : t('case.android_standard_steps.auto_hint')"
            type="info"
            show-icon
            closable
            style="margin-bottom: 12px"
          />
          <CaseStepEditor
            :model-value="managementSteps"
            @update:modelValue="handleManagementStepsUpdate"
          />
        </a-tab-pane>
      </a-tabs>
    </a-form>

    <GeneratedScriptModal
      :open="scriptPreviewOpen"
      :content="generatedScriptContent"
      kind="android"
      :saving="savingGeneratedScript"
      @close="scriptPreviewOpen = false"
      @save="handleSaveGeneratedScript"
    />
    <RecordingHistoryDrawer
      v-model:open="historyDrawerOpen"
      :project-id="resolvedProjectId"
      kind="android"
      mode="pick"
      @restore="handleImportHistoryRecord"
    />
    <a-modal
      v-model:open="aiStepsModalOpen"
      :title="t('case.drawer.android.ai_steps_title')"
      :confirm-loading="aiStepsGenerating"
      width="560px"
      @ok="handleGenerateAiSteps"
    >
      <a-form layout="vertical">
        <a-form-item>
          <a-textarea
            v-model:value="aiStepsPrompt"
            :rows="4"
            :placeholder="t('case.drawer.android.ai_steps_placeholder')"
          />
          <div class="ai-example-chips">
            <span class="ai-example-label">示例场景:</span>
            <a-tag
              v-for="example in AI_STEP_EXAMPLES"
              :key="example"
              color="blue"
              class="ai-example-tag"
              @click="aiStepsPrompt = example"
            >
              {{ example }}
            </a-tag>
          </div>
        </a-form-item>
        <a-radio-group v-model:value="aiStepsMode" size="small">
          <a-radio-button value="append">{{ t('case.drawer.android.ai_steps_mode_append') }}</a-radio-button>
          <a-radio-button value="replace">{{ t('case.drawer.android.ai_steps_mode_replace') }}</a-radio-button>
        </a-radio-group>
      </a-form>
    </a-modal>
    <a-modal
      v-model:open="iosAutofillModalOpen"
      :title="t('case.drawer.android.ios_autofill_title')"
      :confirm-loading="iosAutofillCreating"
      :ok-text="t('case.drawer.android.ios_autofill_create')"
      :ok-button-props="{ disabled: iosAutofillLoading || !iosAutofillPreview || !iosAutofillPreview.ios_steps.length }"
      width="620px"
      @ok="handleCreateIosCaseFromAutofill"
    >
      <a-space style="margin-bottom: 12px; width: 100%" direction="vertical">
        <a-input-search
          v-model:value="iosBundleId"
          :placeholder="t('case.drawer.android.ios_bundle_placeholder')"
          :enter-button="t('case.drawer.android.ios_autofill_preview')"
          :loading="iosAutofillLoading"
          @search="loadIosAutofillPreview"
        />
        <div v-if="iosAutofillPreview" style="font-size: 13px">
          <a-space wrap style="margin-bottom: 8px">
            <a-tag color="blue">{{ t('case.drawer.android.ios_preview_total', { count: iosAutofillPreview.summary.total }) }}</a-tag>
            <a-tag color="green">{{ t('case.drawer.android.ios_preview_ready', { count: iosAutofillPreview.summary.ready_count }) }}</a-tag>
            <a-tag color="orange">{{ t('case.drawer.android.ios_preview_android_only', { count: iosAutofillPreview.summary.excluded_count }) }}</a-tag>
            <a-tag :color="iosAutofillPreview.summary.blocker_count > 0 ? 'red' : 'default'">
              {{ t('case.drawer.android.ios_preview_blockers', { count: iosAutofillPreview.summary.blocker_count }) }}
            </a-tag>
          </a-space>
          <a-alert
            v-for="blocker in iosAutofillPreview.blockers"
            :key="`${blocker.step_index}-${blocker.action}`"
            type="warning"
            show-icon
            style="margin-bottom: 6px"
            :message="`#${blocker.step_index} ${blocker.step_name}: ${blocker.reason}`"
          />
          <a-alert
            v-for="(warn, wIdx) in iosAutofillPreview.warnings"
            :key="`warn-${wIdx}`"
            type="info"
            show-icon
            style="margin-bottom: 6px"
            :message="warn"
          />
          <div v-if="iosAutofillPreview.ios_steps.length" style="max-height: 180px; overflow-y: auto; border: 1px solid var(--c-border); border-radius: 6px; padding: 6px 10px; margin-top: 6px">
            <div v-for="(s, sIdx) in iosAutofillPreview.ios_steps" :key="`ios-${sIdx}`" style="font-size: 12px; padding: 2px 0">
              <span>#{{ sIdx + 1 }} {{ s.name }}</span>
              <a-tag size="small" style="margin-left: 6px">{{ s.action }}</a-tag>
            </div>
          </div>
        </div>
      </a-space>
    </a-modal>
    <a-modal
      v-model:open="precheckModalVisible"
      :title="t('case.drawer.android.precheck_title')"
      :footer="null"
      width="720px"
    >
      <div v-if="precheckResult" class="precheck-result-container">
        <a-alert
          :type="precheckResult.ok ? 'success' : 'error'"
          show-icon
          style="margin-bottom: 16px"
        >
          <template #message>
            <strong>{{ precheckResult.ok ? t('case.drawer.android.precheck_passed') : t('case.drawer.android.precheck_failed') }}</strong>
          </template>
          <template #description>
            <div>
              {{ t('case.drawer.android.precheck_summary', {
                total: precheckResult.summary.total_steps,
                passed: precheckResult.summary.passed_steps,
                failed: precheckResult.summary.failed_steps,
                warnings: precheckResult.summary.warning_steps
              }) }}
            </div>
          </template>
        </a-alert>

        <a-list
          v-if="precheckResult.items && precheckResult.items.length > 0"
          :data-source="precheckResult.items"
          size="small"
          bordered
        >
          <template #renderItem="{ item }">
            <a-list-item>
              <a-list-item-meta>
                <template #title>
                  <a-space>
                    <a-tag :color="item.status === 'FAIL' ? 'error' : item.status === 'WARNING' ? 'warning' : 'success'">
                      {{ item.code }}
                    </a-tag>
                    <span v-if="item.step_index">
                      {{ t('case.drawer.android.step_tag', { index: item.step_index }) }}
                      <span v-if="item.step_action">({{ item.step_action }})</span>
                    </span>
                    <span>{{ item.message }}</span>
                  </a-space>
                </template>
                <template #description>
                  <div style="color: var(--c-text-secondary); font-size: 13px">
                    {{ t('case.drawer.android.suggestion_label') }}: {{ item.suggestion }}
                  </div>
                </template>
              </a-list-item-meta>
            </a-list-item>
          </template>
        </a-list>
        <div v-else style="text-align: center; padding: 16px 0; color: var(--c-text-tertiary)">
          {{ t('case.drawer.android.no_issues') }}
        </div>
      </div>
    </a-modal>

    <template #footer>
      <div class="drawer-footer-bar">
        <div class="drawer-footer-status">
          <span
            class="footer-status-dot"
            :class="{
              'is-ready': editMode === 'lowcode' ? lowcodeSteps.length > 0 : Boolean(scriptPath || scriptContent.trim()),
            }"
          />
          <span v-if="editMode === 'lowcode'">
            {{ lowcodeSteps.length ? `${lowcodeSteps.length} 个步骤 · 配置就绪` : '请添加至少 1 个低代码步骤' }}
          </span>
          <span v-else>
            {{ scriptPath || scriptContent.trim() ? '脚本模式 · 已就绪' : '请上传或编写 Python 脚本' }}
          </span>
        </div>
        <a-space class="studio-footer" wrap>
          <a-button :loading="prechecking" @click="handlePrecheck">
            {{ t('case.drawer.android.precheck_btn') }}
          </a-button>
          <a-button :loading="closing" @click="handleClose">
            {{ t(canStashSteps ? 'case.studio.stash' : 'common.cancel') }}
          </a-button>
          <a-button
            v-if="allowRun && editMode === 'lowcode' && !deviceMatrixEnabled && selectedDeviceId"
            :disabled="!!pendingDraft || !editorLease || closing || saving || debugActive"
            data-testid="studio-save-run"
            @click="handleSave(true)"
          >{{ t('case.studio.save_run') }}</a-button>
          <a-button type="primary" :disabled="!!pendingDraft || closing || debugActive" :loading="saving" @click="handleSave()">
            {{ localCaseId ? t('case.drawer.save_config') : t('case.drawer.create_case') }}
          </a-button>
        </a-space>
      </div>
    </template>
  </a-drawer>
</template>

<script setup lang="ts">
import './case-studio.css'
import { useStepRecovery } from './useStepRecovery'
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { getActivePinia } from 'pinia'
import { useRoute } from 'vue-router'
import { message } from 'ant-design-vue'
import { CheckCircleOutlined, CodeOutlined, HistoryOutlined, UploadOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { apkApi, aiCaseGenerationApi, caseApi, deviceApi, type DeviceGroupItem, type DeviceItem, type DeviceLeaseItem, type ModuleTreeItem, projectApi, recordingRecordApi, scriptApi, type CaseStepItem, type AndroidPrecheckResponse, type RecordingRecordItem } from '@/api'
import CaseStepEditor from '@/components/case/CaseStepEditor.vue'
import { buildAndroidStandardSteps } from '@/utils/androidStandardSteps'
import type { AndroidRecordedStepDraft } from '@/utils/androidRecording'
import AndroidStepEditor from '@/components/common/AndroidStepEditor.vue'
import RecordingHistoryDrawer from '@/components/common/RecordingHistoryDrawer.vue'
import MonacoEditor from '@/components/common/MonacoEditor.vue'
import GeneratedScriptModal from '@/components/common/GeneratedScriptModal.vue'
import { generateAndroidPythonScript } from '@/utils/pythonScriptGenerator'
import { clearLocalRecordingDraft, loadLocalRecordingDraft, saveLocalRecordingDraft } from '@/utils/recordingDraft'
import { extractApiError } from '@/utils/apiError'
import { downloadBlob } from '@/utils/download'
import { filterCompatibleModuleTree } from '@/utils/moduleTree'
import CaseDatasetBinding from '@/components/common/CaseDatasetBinding.vue'
import {
  buildCaseDatasetConfig,
  createCaseDatasetBinding,
  type CaseDatasetBinding as CaseDatasetBindingState,
  type DatasetExecutionStrategy,
} from '@/types/caseDataset'

interface AndroidStepDef {
  action: string
  name: string
  params: Record<string, unknown>
  disabled?: boolean
  error_strategy?: 'abort' | 'continue' | 'ignore'
  retry_count?: number
  execute_on?: string[]
  platform_overrides?: Record<string, unknown>
}

const AI_STEP_EXAMPLES = [
  '打开应用，点击登录按钮，输入用户名 admin 和密码 123456，断言页面包含首页',
  '上滑列表查找商品，点击进入详情页，断言页面包含加入购物车',
  '等待 2 秒后按系统返回键，断言页面包含个人中心',
] as const

const route = useRoute()
const { t } = useI18n()
const debugActive = ref(false)
const fullScreen = ref(false)
const closing = ref(false)
const stepEditor = ref<{ selectStep: (index: number) => void }>()
const auth = getActivePinia() ? useAuthStore() : null

const props = defineProps<{
  open: boolean
  moduleId: number | null
  projectId?: number | null
  editCase?: { id: number } | null
  initialSteps?: AndroidRecordedStepDraft[] | null
  initialName?: string
  allowRun?: boolean
  initialDeviceSerial?: string | null
  suggestedDevice?: { id: number; serial: string; name?: string | null; model?: string | null } | null
  recordingRecordId?: number | null
  externalLeaseToken?: string | null
  externalLeaseDeviceId?: number | null
}>()

const emit = defineEmits<{
  close: []
  saved: [caseId?: number, runTarget?: { deviceId: number; projectId: number }]
}>()

const resolvedProjectId = computed(() => {
  const raw = Number(props.projectId || route.params.projectId || route.params.id || route.query.project_id || 0)
  return Number.isInteger(raw) && raw > 0 ? raw : null
})

const isEdit = ref(false)
const saving = ref(false)
const formRef = ref()
const localCaseId = ref<number | null>(null)
const editMode = ref<'lowcode' | 'script'>('lowcode')

const form = reactive({
  name: '',
  summary: '',
  description: '',
  tags: [] as string[],
  priority: 'P2' as 'P0' | 'P1' | 'P2' | 'P3',
  case_level: 'regression' as 'smoke' | 'core' | 'regression' | 'extended',
  automation_status: 'auto' as 'manual' | 'semi_auto' | 'auto',
  preconditions: [] as string[],
  postconditions: [] as string[],
})
const datasetBinding = ref<CaseDatasetBindingState>(createCaseDatasetBinding())

const cfg = reactive({
  device_id: undefined as number | undefined,
  device_serial: undefined as string | undefined,
  apk_id: undefined as number | undefined,
  timeout: 120,
  device_group_id: undefined as number | undefined,
  device_matrix: [] as Array<{ device_id?: number; serial: string }>,
  record_video: false,
  strict_replay: false,
})
const deviceMatrixEnabled = ref(false)

const devices = ref<DeviceItem[]>([])
const deviceGroups = ref<DeviceGroupItem[]>([])
const devicesLoading = ref(false)
const editorLease = ref<DeviceLeaseItem | null>(null)
const editorLeaseLoading = ref(false)
const ownsEditorLease = ref(false)
const projectModules = ref<ModuleTreeItem[]>([])
const fallbackModuleOption = ref<{ label: string; value: number } | null>(null)
const modulesLoading = ref(false)
const targetModuleId = ref<number | undefined>(undefined)
const moduleSelectOptions = computed(() => {
  const flatten = (nodes: ModuleTreeItem[], prefix = ''): Array<{ label: string; value: number }> =>
    nodes.flatMap((node) => [
      { label: prefix ? `${prefix}${node.name}` : node.name, value: node.id },
      ...flatten(node.children ?? [], `${prefix}${node.name} / `),
    ])
  const base = flatten(projectModules.value)
  if (fallbackModuleOption.value && !base.some((o) => o.value === fallbackModuleOption.value!.value)) {
    return [...base, fallbackModuleOption.value]
  }
  return base
})

watch(
  [targetModuleId, projectModules],
  async ([nextId, tree]) => {
    if (!nextId) {
      fallbackModuleOption.value = null
      return
    }
    const findInTree = (nodes: ModuleTreeItem[], prefix = ''): string | null => {
      for (const n of nodes) {
        if (n.id === nextId) return `${prefix}${n.name}`
        if (n.children?.length) {
          const hit = findInTree(n.children, `${prefix}${n.name} / `)
          if (hit) return hit
        }
      }
      return null
    }
    if (findInTree(tree)) {
      fallbackModuleOption.value = null
      return
    }
    if (fallbackModuleOption.value?.value === nextId) return
    if (!resolvedProjectId.value || typeof projectApi?.getModules !== 'function') return
    try {
      const fullTree = await projectApi.getModules(resolvedProjectId.value)
      const label = findInTree(Array.isArray(fullTree) ? fullTree : [])
      fallbackModuleOption.value = label ? { value: nextId, label } : null
    } catch {
      // keep silent if lookup fails
    }
  },
  { immediate: true },
)
let editorLeaseSeq = 0
let editorLeaseHeartbeatTimer: ReturnType<typeof setInterval> | null = null
const apks = ref<Array<{ id: number; filename: string; package_name?: string | null; version_name?: string; object_name?: string }>>([])
const apksLoading = ref(false)
const apkMap = ref<Record<number, string>>({})

const lowcodeSteps = ref<AndroidStepDef[]>([])
const managementSteps = ref<CaseStepItem[]>([])
const standardStepsDirty = ref(false)
const syncingStandardSteps = ref(false)
const historyDrawerOpen = ref(false)
const activeRecordingRecordId = ref<number | null>(null)
const hasVisualRecordingActivity = ref(false)
const visualSessionId = ref('')
const initialStepSignature = ref('')
const scriptPreviewOpen = ref(false)
const generatedScriptContent = ref('')
const pendingGeneratedScript = ref('')
const savingGeneratedScript = ref(false)
const aiStepsModalOpen = ref(false)
const aiStepsPrompt = ref('')
const aiStepsMode = ref<'append' | 'replace'>('append')
const aiStepsGenerating = ref(false)
const iosAutofillModalOpen = ref(false)
const iosBundleId = ref('')
const iosAutofillLoading = ref(false)
const iosAutofillCreating = ref(false)
const exportingAutojs = ref(false)
const iosAutofillPreview = ref<{
  summary: { total: number; ready_count: number; converted_count: number; excluded_count: number; blocker_count: number }
  blockers: Array<{ step_index: number; step_name: string; action: string; reason: string }>
  warnings: string[]
  ios_steps: Array<{ action: string; name: string; params: Record<string, unknown> }>
} | null>(null)

const scriptContent = ref('')
const scriptPath = ref<string | null>(null)
const uploading = ref(false)
const savingScript = ref(false)
const loadingScript = ref(false)
const requirementsContent = ref('')
const savingRequirements = ref(false)
const initSeq = ref(0)

const selectedDeviceId = computed(() => {
  if (typeof cfg.device_id === 'number' && cfg.device_id > 0) {
    return cfg.device_id
  }
  const matches = devices.value.filter((device) => device.serial === cfg.device_serial)
  return matches.length === 1 ? matches[0].id : null
})

const selectedDeviceOptionValue = computed(() => {
  if (selectedDeviceId.value) {
    return `id:${selectedDeviceId.value}`
  }
  return cfg.device_serial
})

function handleTargetDeviceChange(value: unknown) {
  if (!value || typeof value !== 'string') {
    cfg.device_id = undefined
    cfg.device_serial = undefined
    return
  }
  if (value.startsWith('id:')) {
    const id = Number(value.slice(3))
    const matched = devices.value.find((item) => item.id === id)
    cfg.device_id = Number.isFinite(id) && id > 0 ? id : undefined
    cfg.device_serial = matched?.serial
    return
  }
  cfg.device_serial = value
  const matches = devices.value.filter((item) => item.serial === value)
  cfg.device_id = matches.length === 1 ? matches[0].id : undefined
}

function resolveEditMode(config: Record<string, unknown>) {
  if (Array.isArray(config.steps)) {
    return 'lowcode' as const
  }
  if (typeof config.script_path === 'string' && config.script_path) {
    return 'script' as const
  }
  return 'lowcode' as const
}

function resolveDatasetStrategy(value: unknown): DatasetExecutionStrategy {
  return value === 'random' || value === 'fixed_count' || value === 'cartesian' || value === 'pairwise'
    ? value
    : 'sequential'
}

const activeTab = ref<'automation' | 'details' | 'strategy'>('automation')

function resetDrawerState() {
  debugActive.value = false
  fullScreen.value = false
  activeTab.value = 'automation'
  isEdit.value = false
  localCaseId.value = null
  editMode.value = 'lowcode'
  form.name = ''
  form.summary = ''
  form.description = ''
  form.tags = []
  form.priority = 'P2'
  form.case_level = 'regression'
  form.automation_status = 'auto'
  form.preconditions = []
  form.postconditions = []
  datasetBinding.value = createCaseDatasetBinding()
  cfg.device_id = undefined
  cfg.device_serial = undefined
  cfg.device_group_id = undefined
  cfg.apk_id = undefined
  cfg.timeout = 120
  cfg.device_matrix = []
  deviceMatrixEnabled.value = false
  cfg.record_video = false
  cfg.strict_replay = false
  targetModuleId.value = props.moduleId ?? undefined
  lowcodeSteps.value = []
  managementSteps.value = []
  standardStepsDirty.value = false
  syncingStandardSteps.value = false
  historyDrawerOpen.value = false
  activeRecordingRecordId.value = null
  hasVisualRecordingActivity.value = false
  visualSessionId.value = ''
  initialStepSignature.value = ''
  scriptPreviewOpen.value = false
  generatedScriptContent.value = ''
  pendingGeneratedScript.value = ''
  savingGeneratedScript.value = false
  scriptContent.value = ''
  scriptPath.value = null
  aiStepsModalOpen.value = false
  aiStepsPrompt.value = ''
  aiStepsMode.value = 'append'
  aiStepsGenerating.value = false
  iosAutofillModalOpen.value = false
  iosBundleId.value = ''
  iosAutofillLoading.value = false
  iosAutofillCreating.value = false
  iosAutofillPreview.value = null
  exportingAutojs.value = false
}

async function loadDevices() {
  devicesLoading.value = true
  try {
    const [deviceItems, groupItems] = await Promise.all([deviceApi.list(), deviceApi.groups()])
    devices.value = deviceItems
    deviceGroups.value = groupItems
  } catch {
    devices.value = []
    deviceGroups.value = []
  } finally {
    devicesLoading.value = false
  }
}

let moduleLoadSeq = 0

async function loadProjectModules() {
  const projectId = resolvedProjectId.value
  const seq = ++moduleLoadSeq
  if (!projectId) {
    projectModules.value = []
    if (!targetModuleId.value && props.moduleId) {
      targetModuleId.value = props.moduleId
    }
    modulesLoading.value = false
    return
  }
  modulesLoading.value = true
  try {
    const getModulesFn = projectApi?.getModules
    if (typeof getModulesFn !== 'function') {
      if (seq !== moduleLoadSeq) return
      projectModules.value = []
      if (!targetModuleId.value && props.moduleId) {
        targetModuleId.value = props.moduleId
      }
      return
    }
    const fullTree = await getModulesFn(projectId)
    if (seq !== moduleLoadSeq || !props.open || resolvedProjectId.value !== projectId) return
    projectModules.value = filterCompatibleModuleTree(Array.isArray(fullTree) ? fullTree : [], 'app')
    if (!targetModuleId.value) {
      targetModuleId.value = props.moduleId ?? moduleSelectOptions.value[0]?.value
      recovery.defaultModule(targetModuleId.value)
    }
  } catch {
    if (seq !== moduleLoadSeq || !props.open || resolvedProjectId.value !== projectId) return
    projectModules.value = []
    if (!targetModuleId.value && props.moduleId) {
      targetModuleId.value = props.moduleId
    }
  } finally {
    if (seq === moduleLoadSeq) {
      modulesLoading.value = false
    }
  }
}

async function loadApks() {
  apksLoading.value = true
  try {
    const routeProjectId = Number(route.params.projectId || route.query.project_id)
    const projectId = props.projectId ?? (Number.isFinite(routeProjectId) ? routeProjectId : undefined)
    apks.value = await apkApi.list(projectId ? { project_id: projectId } : undefined) as Array<{ id: number; filename: string; package_name?: string | null; version_name?: string; object_name?: string }>
    apkMap.value = apks.value.reduce<Record<number, string>>((acc, item) => {
      if (item.object_name) {
        acc[item.id] = item.object_name
      }
      return acc
    }, {})
  } catch {
    apks.value = []
    apkMap.value = {}
  } finally {
    apksLoading.value = false
  }
}

async function loadScript() {
  if (!localCaseId.value) {
    return
  }
  loadingScript.value = true
  try {
    const response = await scriptApi.get(localCaseId.value)
    scriptContent.value = response.exists ? response.content : ''
    const requirements = await scriptApi.getRequirements(localCaseId.value)
    requirementsContent.value = requirements.exists ? requirements.content : ''
  } catch {
    scriptContent.value = ''
  } finally {
    loadingScript.value = false
  }
}

async function handleSaveRequirements() {
  if (!localCaseId.value) return
  savingRequirements.value = true
  try {
    const result = await scriptApi.saveRequirements(localCaseId.value, requirementsContent.value)
    requirementsContent.value = result.content
    message.success(t('case.drawer.msg.requirements_saved'))
  } catch (error: unknown) {
    message.error(String(error ?? t('case.drawer.msg.save_failed')))
  } finally {
    savingRequirements.value = false
  }
}

async function releaseEditorLease() {
  const current = editorLease.value
  const shouldRelease = ownsEditorLease.value
  editorLease.value = null
  editorLeaseLoading.value = false
  ownsEditorLease.value = false
  stopEditorLeaseHeartbeat()
  if (!shouldRelease || !current?.lease_token) return
  try {
    await deviceApi.releaseLease(current.device_id, current.lease_token)
  } catch {
    // 关闭抽屉时租约释放失败由后台过期回收，不阻塞表单关闭。
  }
}

function stopEditorLeaseHeartbeat() {
  if (editorLeaseHeartbeatTimer !== null) {
    clearInterval(editorLeaseHeartbeatTimer)
    editorLeaseHeartbeatTimer = null
  }
}

function startEditorLeaseHeartbeat() {
  stopEditorLeaseHeartbeat()
  editorLeaseHeartbeatTimer = setInterval(() => { void heartbeatEditorLease() }, 30000)
}

async function heartbeatEditorLease() {
  const current = editorLease.value
  if (!ownsEditorLease.value || !current?.lease_token) return
  try {
    const refreshed = await deviceApi.heartbeatLease(current.device_id, current.lease_token, 120)
    if (editorLease.value !== current) return
    editorLease.value = { ...refreshed, lease_token: current.lease_token }
  } catch {
    if (editorLease.value !== current) return
    stopEditorLeaseHeartbeat()
    ownsEditorLease.value = false
    editorLease.value = null
    message.warning(t('case.android_editor.lease_expired'))
  }
}

async function syncEditorLease(deviceId: number | null) {
  const seq = ++editorLeaseSeq
  await releaseEditorLease()
  if (!props.open || !deviceId || seq !== editorLeaseSeq) return

  if (props.externalLeaseToken && props.externalLeaseDeviceId === deviceId) {
    ownsEditorLease.value = false
    editorLease.value = {
      device_id: deviceId,
      owner_label: 'app-workbench',
      acquired_at: '',
      heartbeat_at: '',
      expires_at: '',
      lease_token: props.externalLeaseToken,
    }
    return
  }

  editorLeaseLoading.value = true
  try {
    const lease = await deviceApi.acquireLease(deviceId, {
      ttl_seconds: 120,
      owner_label: 'android-case-editor',
    })
    if (seq !== editorLeaseSeq || !props.open) {
      if (lease.lease_token) await deviceApi.releaseLease(lease.device_id, lease.lease_token)
      return
    }
    ownsEditorLease.value = true
    editorLease.value = lease
    startEditorLeaseHeartbeat()
  } catch (error) {
    if (seq === editorLeaseSeq) {
      ownsEditorLease.value = false
      editorLease.value = null
      message.warning(String(error ?? t('case.android_editor.lease_failed')))
    }
  } finally {
    if (seq === editorLeaseSeq) editorLeaseLoading.value = false
  }
}

function persistLocalAndroidDraft() {
  if (!resolvedProjectId.value || !lowcodeSteps.value.length) return
  return saveLocalRecordingDraft({
    kind: 'android',
    projectId: resolvedProjectId.value,
    moduleId: targetModuleId.value ?? props.moduleId,
    recordId: activeRecordingRecordId.value,
    title: form.name.trim() || undefined,
    deviceSerial: cfg.device_serial ?? null,
    steps: lowcodeSteps.value.map((step) => ({
      action: step.action,
      name: step.name,
      params: { ...(step.params || {}) },
    })),
  }, auth?.user?.id)
}

const canStashSteps = computed(() =>
  editMode.value === 'lowcode' && lowcodeSteps.value.length > 0 &&
  (hasVisualRecordingActivity.value || (!isEdit.value && JSON.stringify(lowcodeSteps.value) !== initialStepSignature.value)),
)

async function persistDraftBeforeClose(): Promise<boolean> {
  if (!resolvedProjectId.value || editMode.value !== 'lowcode' || !lowcodeSteps.value.length) return false
  if (!canStashSteps.value) return false

  const local = persistLocalAndroidDraft()
  try {
    if (activeRecordingRecordId.value) {
      await recordingRecordApi.update(activeRecordingRecordId.value, {
        title: form.name.trim() || undefined,
        device_serial: cfg.device_serial ?? undefined,
        steps: lowcodeSteps.value,
      })
    } else {
      if (!visualSessionId.value) {
        visualSessionId.value = `android-drawer-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      }
      const created = await recordingRecordApi.create({
        project_id: resolvedProjectId.value,
        kind: 'android',
        source: 'visual_editor',
        session_id: visualSessionId.value,
        title: form.name.trim() || undefined,
        device_serial: cfg.device_serial ?? undefined,
        case_id: localCaseId.value ?? undefined,
        status: 'draft',
        steps: lowcodeSteps.value,
      })
      activeRecordingRecordId.value = created.id
      persistLocalAndroidDraft()
    }
    return true
  } catch {
    // 服务不可用时，确认本地副本确已落盘，避免提示已保存却丢失编辑。
    if (!local || local.steps.length !== lowcodeSteps.value.length) return false
    try {
      const stored = loadLocalRecordingDraft(local.projectId, local.kind, auth?.user?.id)
      return stored?.updatedAt === local.updatedAt
    } catch {
      return false
    }
  }
}

function handleVisualRecorded() {
  hasVisualRecordingActivity.value = true
  persistLocalAndroidDraft()
}

function handleImportHistoryRecord(record: RecordingRecordItem) {
  historyDrawerOpen.value = false
  if (!record.steps.length) return
  const wasEmpty = lowcodeSteps.value.length === 0
  const canLinkRecord = record.status !== 'saved' && !record.case_id && !isEdit.value
  const imported = record.steps.map((step) => ({
    action: step.action,
    name: step.name,
    params: { ...(step.params || {}) },
  }))
  if (wasEmpty) {
    lowcodeSteps.value = imported
    if (!isEdit.value && !form.name.trim() && record.title) {
      form.name = record.title
    }
    if (!isEdit.value && !form.summary.trim() && record.title) {
      form.summary = record.title
    }
    initialStepSignature.value = JSON.stringify(lowcodeSteps.value)
    activeRecordingRecordId.value = canLinkRecord ? record.id : null
    hasVisualRecordingActivity.value = false
  } else {
    lowcodeSteps.value = [...lowcodeSteps.value, ...imported]
    if (!canLinkRecord && activeRecordingRecordId.value === record.id) {
      activeRecordingRecordId.value = null
    }
  }
  if (record.device_id && !cfg.device_id) {
    cfg.device_id = record.device_id
  }
  if (record.device_serial && !cfg.device_serial) {
    cfg.device_serial = record.device_serial
  }
  if (canLinkRecord || !wasEmpty) {
    persistLocalAndroidDraft()
  }
  message.success(t('recording_history.imported_msg', { count: imported.length }))
}

async function handleClose() {
  if (closing.value || saving.value) return
  if (!canStashSteps.value && !recovery.leave()) return
  recovery.flush()
  closing.value = true
  try {
    const stashing = canStashSteps.value
    const savedDraft = await persistDraftBeforeClose()
    if (stashing && !savedDraft) {
      message.error(t('case.editing.cannot_save'))
      return
    }
    if (savedDraft) {
      recovery.saved()
      message.info(t('recording_history.draft_saved_on_close', { count: lowcodeSteps.value.length }))
    }
    ++editorLeaseSeq
    await releaseEditorLease()
    emit('close')
  } finally {
    closing.value = false
  }
}

const recovery = useStepRecovery({
  platform: 'android',
  scope: () => ({
    user: auth?.user?.id, project: resolvedProjectId.value,
    id: props.editCase?.id, recording: props.recordingRecordId,
  }),
  active: () => props.open && editMode.value === 'lowcode',
  content: () => ({ name: form.name, moduleId: targetModuleId.value, steps: lowcodeSteps.value }),
  apply: snapshot => {
    form.name = snapshot.name
    targetModuleId.value = snapshot.moduleId ?? undefined
    lowcodeSteps.value = snapshot.steps
    activeTab.value = 'automation'
  },
})
const { pending: pendingDraft, note: draftNote } = recovery

watch(
  () => props.open,
  async (opened) => {
    recovery.stop()
    if (!opened) {
      return
    }

    const seq = ++initSeq.value
    resetDrawerState()
    void loadDevices()
    void loadApks()
    void loadProjectModules()

    if (!props.editCase?.id) {
      if (props.recordingRecordId) {
        activeRecordingRecordId.value = props.recordingRecordId
      }
      form.name = props.initialName || ''
      cfg.device_serial = props.initialDeviceSerial || undefined
      if (props.initialSteps?.length) {
        lowcodeSteps.value = props.initialSteps.map((step) => ({ ...step, params: { ...step.params } }))
      }
      initialStepSignature.value = JSON.stringify(lowcodeSteps.value)
      recovery.begin()
      return
    }

    try {
      const detail = await caseApi.get(props.editCase.id)
      if (seq !== initSeq.value || !props.open) {
        return
      }
      isEdit.value = true
      localCaseId.value = detail.id
      form.name = detail.name
      form.summary = detail.summary ?? detail.name
      form.description = detail.description ?? ''
      form.tags = detail.tags ?? []
      targetModuleId.value = detail.module_id ?? props.moduleId ?? undefined
      form.priority = detail.priority ?? 'P2'
      form.case_level = detail.case_level ?? 'regression'
      form.automation_status = detail.automation_status ?? 'auto'
      form.preconditions = detail.preconditions ?? []
      form.postconditions = detail.postconditions ?? []
      const config = detail.config ?? {}
      datasetBinding.value = {
        ...createCaseDatasetBinding(),
        datasetId: detail.dataset_id ?? null,
        datasetVersion: detail.dataset_version ?? null,
        strictSchema: config.dataset_strict_schema === true,
        strategy: resolveDatasetStrategy(config.dataset_strategy),
        fixedCount: config.dataset_fixed_count == null ? null : Number(config.dataset_fixed_count),
        seed: config.dataset_seed == null ? null : Number(config.dataset_seed),
        maxIterations: Number(config.dataset_max_iterations ?? 1000),
        combinationFields: Array.isArray(config.dataset_combination_fields) ? config.dataset_combination_fields.map(String) : [],
        redactFields: Array.isArray(config.dataset_redact_fields) ? config.dataset_redact_fields.map(String) : [],
      }
      managementSteps.value = detail.steps ?? []
      standardStepsDirty.value = managementSteps.value.length > 0

      cfg.device_id = typeof config.device_id === 'number' ? config.device_id : undefined
      cfg.device_serial = typeof config.device_serial === 'string' ? config.device_serial : undefined
      cfg.device_group_id = typeof config.device_group_id === 'number' ? config.device_group_id : undefined
      cfg.apk_id = typeof config.apk_id === 'number' ? config.apk_id : undefined
      cfg.timeout = typeof config.timeout === 'number' ? config.timeout : 120
      cfg.record_video = config.record_video === true
      cfg.strict_replay = config.strict_replay === true
      cfg.device_matrix = Array.isArray(config.device_matrix)
        ? config.device_matrix
          .filter((item): item is { device_id?: number; serial: string } => Boolean(item && typeof item === 'object' && typeof (item as Record<string, unknown>).serial === 'string'))
          .map((item) => ({
            ...(typeof item.device_id === 'number' ? { device_id: item.device_id } : {}),
            serial: item.serial,
          }))
        : []
      deviceMatrixEnabled.value = cfg.device_matrix.length > 0
      scriptPath.value = typeof config.script_path === 'string' ? config.script_path : null
      lowcodeSteps.value = Array.isArray(config.steps) ? (config.steps as AndroidStepDef[]) : []
      initialStepSignature.value = JSON.stringify(lowcodeSteps.value)
      editMode.value = resolveEditMode(config)
      recovery.begin(String(detail.updated_at || ''))
    } catch {
      if (seq !== initSeq.value || !props.open) {
        return
      }
      message.error(t('case.detail.msg.load_failed'))
      emit('close')
    }
  },
  { immediate: true },
)

watch(
  [selectedDeviceId, () => props.open, editMode],
  ([deviceId, opened, mode]) => {
    if (!opened || mode !== 'lowcode' || !deviceId) {
      debugActive.value = false
      ++editorLeaseSeq
      editorLeaseLoading.value = false
      void releaseEditorLease()
      return
    }
    void syncEditorLease(deviceId)
  },
  { immediate: true },
)

watch(
  lowcodeSteps,
  () => {
    if (!props.open || editMode.value !== 'lowcode' || standardStepsDirty.value || !lowcodeSteps.value.length) {
      return
    }
    regenerateStandardSteps()
  },
  { deep: true },
)

function regenerateStandardSteps() {
  syncingStandardSteps.value = true
  managementSteps.value = buildAndroidStandardSteps(lowcodeSteps.value, t)
  standardStepsDirty.value = false
  syncingStandardSteps.value = false
}

function handleManagementStepsUpdate(steps: CaseStepItem[]) {
  managementSteps.value = steps
  if (!syncingStandardSteps.value) {
    standardStepsDirty.value = true
  }
}

watch(editMode, async (mode) => {
  if (!props.open) {
    return
  }
  if (mode === 'script') {
    await loadScript()
  } else {
    scriptContent.value = ''
  }
})

async function handleUpload(file: File) {
  if (!localCaseId.value) {
    return false
  }
  uploading.value = true
  try {
    const response = await scriptApi.upload(localCaseId.value, file) as { script_path?: string }
    scriptPath.value = response.script_path ?? null
    message.success(t('case.drawer.msg.script_uploaded'))
    await loadScript()
  } catch (error) {
    message.error(String(error ?? t('case.drawer.msg.upload_failed')))
  } finally {
    uploading.value = false
  }
  return false
}

async function handleSaveScript() {
  if (!localCaseId.value || !scriptContent.value.trim()) {
    return
  }
  savingScript.value = true
  try {
    const response = await scriptApi.saveContent(localCaseId.value, scriptContent.value) as { script_path?: string }
    scriptPath.value = response.script_path ?? null
    message.success(t('case.drawer.msg.script_saved'))
  } catch (error) {
    message.error(String(error ?? t('case.drawer.msg.save_failed')))
  } finally {
    savingScript.value = false
  }
}

function openGeneratedScriptPreview() {
  if (!lowcodeSteps.value.length) {
    activeTab.value = 'automation'
    message.warning(t('case.drawer.android.msg.automation_step_required'))
    return
  }
  generatedScriptContent.value = generateAndroidPythonScript(lowcodeSteps.value)
  scriptPreviewOpen.value = true
}

async function handleGenerateAiSteps() {
  if (!resolvedProjectId.value) return
  const prompt = aiStepsPrompt.value.trim()
  if (!prompt) {
    message.warning(t('case.drawer.android.ai_steps_empty_warn'))
    return
  }
  aiStepsGenerating.value = true
  try {
    const firstStartApp = lowcodeSteps.value.find((s) => s.action === 'start_app')
    const defaultPkg =
      (firstStartApp?.params?.package as string | undefined) ||
      (cfg.apk_id ? apks.value.find((a) => a.id === cfg.apk_id)?.package_name || undefined : undefined)
    const res = await aiCaseGenerationApi.generateAndroidSteps({
      project_id: resolvedProjectId.value,
      prompt,
      app_package: defaultPkg,
      strict_replay: cfg.strict_replay,
    })
    const mapped: AndroidStepDef[] = res.steps.map((item) => ({
      action: item.action,
      name: item.name,
      params: { ...(item.params || {}) },
      ...(item.error_strategy && item.error_strategy !== 'abort' ? { error_strategy: item.error_strategy } : {}),
      ...(item.retry_count && item.retry_count > 0 ? { retry_count: item.retry_count } : {}),
    }))
    lowcodeSteps.value = aiStepsMode.value === 'replace' ? mapped : [...lowcodeSteps.value, ...mapped]
    if (!standardStepsDirty.value) {
      regenerateStandardSteps()
    }
    aiStepsModalOpen.value = false
    aiStepsPrompt.value = ''
    message.success(t('case.drawer.android.ai_steps_success', { count: mapped.length, source: res.source }))
    if (Array.isArray(res.warnings) && res.warnings.length > 0) {
      message.warning(t('case.drawer.android.ai_steps_warnings', { warnings: res.warnings.join('；') }))
    }
  } catch (error: unknown) {
    message.error(extractApiError(error, t('case.drawer.android.ai_steps_failed')))
  } finally {
    aiStepsGenerating.value = false
  }
}

async function openIosAutofillModal() {
  iosAutofillModalOpen.value = true
  await loadIosAutofillPreview()
}

function warnIfUnsavedSteps() {
  if (localCaseId.value && initialStepSignature.value && JSON.stringify(lowcodeSteps.value) !== initialStepSignature.value) {
    message.warning(t('case.drawer.android.unsaved_export_warn'))
  }
}

async function loadIosAutofillPreview() {
  if (!localCaseId.value) return
  warnIfUnsavedSteps()
  iosAutofillLoading.value = true
  try {
    const res = await caseApi.autofillIos(localCaseId.value, {
      ...(iosBundleId.value.trim() ? { ios_bundle_id: iosBundleId.value.trim() } : {}),
      create_ios_case: false,
    })
    iosAutofillPreview.value = {
      summary: res.summary,
      blockers: res.blockers || [],
      warnings: res.warnings || [],
      ios_steps: res.ios_steps || [],
    }
  } catch (error: unknown) {
    message.error(extractApiError(error, t('case.drawer.android.ios_autofill_failed')))
  } finally {
    iosAutofillLoading.value = false
  }
}

async function handleCreateIosCaseFromAutofill() {
  if (!localCaseId.value) return
  if (iosAutofillPreview.value && !iosAutofillPreview.value.ios_steps.length) {
    message.warning(t('case.drawer.android.ios_autofill_no_steps'))
    return
  }
  warnIfUnsavedSteps()
  iosAutofillCreating.value = true
  try {
    const res = await caseApi.autofillIos(localCaseId.value, {
      ...(iosBundleId.value.trim() ? { ios_bundle_id: iosBundleId.value.trim() } : {}),
      create_ios_case: true,
    })
    const code = res.created_case?.case_code || String(res.created_case?.id || '')
    message.success(t('case.drawer.android.ios_autofill_created', { code }))
    iosAutofillModalOpen.value = false
    emit('saved', res.created_case?.id)
  } catch (error: unknown) {
    message.error(extractApiError(error, t('case.drawer.android.ios_autofill_failed')))
  } finally {
    iosAutofillCreating.value = false
  }
}

async function handleExportAutojs() {
  if (!localCaseId.value) return
  warnIfUnsavedSteps()
  exportingAutojs.value = true
  try {
    const blob = await caseApi.exportAutojs(localCaseId.value)
    const safeName = (form.name || `case_${localCaseId.value}`).replace(/[^A-Za-z0-9._\-\u4e00-\u9fff]/g, '_')
    downloadBlob(blob, `${safeName}_autojs.zip`)
    message.success(t('case.drawer.android.export_autojs_success'))
  } catch (error: unknown) {
    message.error(extractApiError(error, t('case.drawer.android.export_autojs_failed')))
  } finally {
    exportingAutojs.value = false
  }
}

async function handleSaveGeneratedScript(content: string) {
  if (!content.trim()) return
  generatedScriptContent.value = content
  savingGeneratedScript.value = true
  try {
    if (!localCaseId.value) {
      pendingGeneratedScript.value = content
      scriptPreviewOpen.value = false
      message.info(t('case.drawer.script_preview.save_note'))
      return
    }

    const response = await scriptApi.saveContent(localCaseId.value, content) as { script_path?: string }
    scriptPath.value = response.script_path ?? null
    scriptContent.value = content
    scriptPreviewOpen.value = false
    message.success(t('case.drawer.msg.script_saved'))
  } catch (error) {
    message.error(String(error ?? t('case.drawer.msg.save_failed')))
  } finally {
    savingGeneratedScript.value = false
  }
}

function buildConfig() {
  const config: Record<string, unknown> = { ...buildCaseDatasetConfig(datasetBinding.value), timeout: cfg.timeout }
  if (cfg.record_video) {
    config.record_video = true
  }
  if (deviceMatrixEnabled.value && cfg.device_matrix.length) {
    config.device_matrix = cfg.device_matrix.filter((item) => item.serial.trim())
    if (cfg.device_group_id) config.device_group_id = cfg.device_group_id
  } else {
    const resolvedId = cfg.device_id ?? selectedDeviceId.value ?? undefined
    if (resolvedId) {
      config.device_id = resolvedId
    }
    if (cfg.device_serial) {
      config.device_serial = cfg.device_serial
    }
  }
  if (cfg.apk_id) {
    config.apk_id = cfg.apk_id
    config.apk_object_name = apkMap.value[cfg.apk_id]
  }
  if (editMode.value === 'lowcode') {
    config.steps = lowcodeSteps.value
    if (cfg.strict_replay) config.strict_replay = true
  } else if (scriptPath.value) {
    config.script_path = scriptPath.value
  }
  return config
}

function addDeviceVariant() {
  const defaultDev = (selectedDeviceId.value ? devices.value.find((d) => d.id === selectedDeviceId.value) : undefined) || devices.value[0]
  cfg.device_matrix.push({
    ...(defaultDev?.id ? { device_id: defaultDev.id } : {}),
    serial: cfg.device_serial || defaultDev?.serial || '',
  })
}

function applyDeviceGroup(groupId: unknown) {
  const group = deviceGroups.value.find((item) => item.id === Number(groupId))
  if (!group) return
  cfg.device_matrix = group.devices.map((device) => ({ device_id: device.id, serial: device.serial }))
}

function removeDeviceVariant(index: number) {
  cfg.device_matrix.splice(index, 1)
  if (!cfg.device_matrix.length) deviceMatrixEnabled.value = false
}

async function markLinkedRecordingSaved(savedCaseId: number) {
  if (activeRecordingRecordId.value) {
    try {
      await recordingRecordApi.update(activeRecordingRecordId.value, {
        status: 'saved',
        case_id: savedCaseId,
      })
    } catch {
      // ignore non-blocking history status sync failure
    }
  }
  hasVisualRecordingActivity.value = false
  activeRecordingRecordId.value = null
  initialStepSignature.value = JSON.stringify(lowcodeSteps.value)
  clearLocalRecordingDraft(resolvedProjectId.value, 'android', auth?.user?.id)
}

async function handleSave(runAfter = false) {
  if (pendingDraft.value) return
  if (closing.value || saving.value || debugActive.value) return
  try {
    await formRef.value?.validate()
  } catch {
    return
  }

  if (editMode.value === 'lowcode' && lowcodeSteps.value.length === 0) {
    activeTab.value = 'automation'
    message.warning(t('case.drawer.android.msg.automation_step_required'))
    return
  }

  if (editMode.value === 'lowcode') {
    const missing = lowcodeSteps.value.findIndex(step =>
      !step.disabled && step.action === 'assert_text' && !String(step.params?.text ?? '').trim(),
    )
    if (missing >= 0) {
      activeTab.value = 'automation'
      await nextTick()
      stepEditor.value?.selectStep?.(missing)
      message.warning(t('case.drawer.web.msg.assert_text_required', { index: missing + 1 }))
      return
    }
  }

  if (managementSteps.value.length === 0) {
    activeTab.value = 'details'
    message.warning(t('case.drawer.android.msg.standard_step_required'))
    return
  }

  if (closing.value || saving.value || !props.open) return
  const resolvedModuleId = isEdit.value
    ? targetModuleId.value
    : (targetModuleId.value || props.moduleId || projectModules.value[0]?.id)
  if (!resolvedModuleId) {
    message.warning(t('case.drawer.msg.module_required'))
    return
  }
  const runTarget = runAfter && props.allowRun && !deviceMatrixEnabled.value && editMode.value === 'lowcode'
    && resolvedProjectId.value && selectedDeviceId.value && editorLease.value?.device_id === selectedDeviceId.value
    ? { deviceId: selectedDeviceId.value, projectId: resolvedProjectId.value }
    : undefined
  if (runAfter && !runTarget) {
    message.warning(t('case.android_editor.lease_required'))
    return
  }
  saving.value = true
  async function saved(caseId: number) {
    recovery.saved()
    ++editorLeaseSeq
    await releaseEditorLease()
    if (runTarget && props.open && !pendingGeneratedScript.value) {
      emit('saved', caseId, runTarget)
    } else {
      emit('saved', caseId)
    }
  }
  try {
    const payload = {
      name: form.name,
      summary: form.summary || form.name,
      description: form.description,
      case_type: 'android' as const,
      tags: form.tags,
      priority: form.priority,
      case_level: form.case_level,
      automation_status: form.automation_status,
      preconditions: form.preconditions,
      postconditions: form.postconditions,
      steps: managementSteps.value,
      module_id: resolvedModuleId,
      dataset_id: datasetBinding.value.datasetId,
      dataset_version: datasetBinding.value.datasetVersion,
      config: buildConfig(),
    }

    if (isEdit.value && localCaseId.value) {
      await caseApi.update(localCaseId.value, {
        ...payload,
        preserve_script_files: editMode.value === 'script',
      })
      await markLinkedRecordingSaved(localCaseId.value)
      message.success(t('common.success'))
      await saved(localCaseId.value)
      emit('close')
      return
    }

    const newCase = await caseApi.create(payload)
    localCaseId.value = newCase.id
    isEdit.value = true
    if (pendingGeneratedScript.value) {
      try {
        const response = await scriptApi.saveContent(newCase.id, pendingGeneratedScript.value) as { script_path?: string }
        scriptPath.value = response.script_path ?? null
        scriptContent.value = pendingGeneratedScript.value
        pendingGeneratedScript.value = ''
        message.success(t('case.drawer.msg.script_saved'))
      } catch (error) {
        message.error(String(error ?? t('case.drawer.msg.save_failed')))
      }
    }
    await markLinkedRecordingSaved(newCase.id)
    message.success(t('case.drawer.msg.case_created'))
    await saved(newCase.id)
    if (editMode.value === 'lowcode') {
      emit('close')
    }
  } catch (error) {
    message.error(String(error ?? t('case.drawer.msg.save_failed')))
  } finally {
    saving.value = false
  }
}


const prechecking = ref(false)
const precheckModalVisible = ref(false)
const precheckResult = ref<AndroidPrecheckResponse | null>(null)

async function handlePrecheck() {
  prechecking.value = true
  try {
    const config = buildConfig()
    const projectId = resolvedProjectId.value ?? 0
    const resolvedId = cfg.device_id ?? selectedDeviceId.value ?? undefined
    const activeLeaseToken = editorLease.value?.lease_token
    let res: AndroidPrecheckResponse
    if (localCaseId.value) {
      res = await caseApi.precheck(localCaseId.value, {
        ...(resolvedId ? { device_id: resolvedId } : {}),
        ...(activeLeaseToken ? { lease_token: activeLeaseToken } : {}),
        device_serial: cfg.device_serial,
        steps: lowcodeSteps.value,
        config,
      })
    } else {
      res = await caseApi.precheckAndroidDraft({
        project_id: projectId,
        ...(resolvedId ? { device_id: resolvedId } : {}),
        ...(activeLeaseToken ? { lease_token: activeLeaseToken } : {}),
        device_serial: cfg.device_serial,
        steps: lowcodeSteps.value,
        config,
      })
    }
    precheckResult.value = res
    precheckModalVisible.value = true
    if (res.ok) {
      message.success(t('case.drawer.android.precheck_passed'))
    } else {
      message.warning(t('case.drawer.android.precheck_warning'))
    }
  } catch (error: unknown) {
    message.error(extractApiError(error, t('case.drawer.android.precheck_error')))
  } finally {
    prechecking.value = false
  }
}
onBeforeUnmount(() => {
  ++editorLeaseSeq
  void releaseEditorLease()
})
</script>

<style scoped>
.muted {
  color: var(--c-text-tertiary);
}

.case-drawer-form :deep(.ant-form-item) {
  margin-bottom: 12px;
}

.drawer-tabs :deep(.ant-tabs-nav) {
  margin-bottom: 14px;
}

.standard-step-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 4px 0 10px;
}

.section-subtitle {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-primary);
}

.switch-card-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.switch-card {
  background: var(--c-bg-surface);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 12px 14px;
}

.switch-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}

.switch-card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-primary);
}

.switch-card-desc {
  font-size: 12px;
  line-height: 1.45;
  color: var(--c-text-tertiary);
}

.device-matrix-card {
  background: var(--c-bg-surface);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 12px 14px;
  margin-bottom: 12px;
}


.script-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.script-path-ok {
  color: #52c41a;
  font-size: 13px;
}

.script-path-empty {
  color: #999;
  font-size: 13px;
}

.script-tag {
  cursor: default;
  margin-left: auto;
}

.script-actions {
  margin-top: 8px;
  display: flex;
  justify-content: flex-end;
}

.ai-example-chips {
  margin-top: 10px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.ai-example-label {
  font-size: 12px;
  color: var(--c-text-secondary);
}

.ai-example-tag {
  cursor: pointer;
  margin-inline-end: 0;
}
.drawer-core-panel {
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border-subtle);
  border-radius: var(--radius-md);
  padding: 12px 14px 4px;
  margin-bottom: 12px;
}
.drawer-core-panel :deep(.ant-form-item) {
  margin-bottom: 10px;
}
.drawer-footer-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
}
.drawer-footer-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--c-text-secondary);
}
.footer-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--c-warning);
}
.footer-status-dot.is-ready {
  background: var(--c-success);
}
</style>

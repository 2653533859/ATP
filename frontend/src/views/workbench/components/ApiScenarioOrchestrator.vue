<template>
  <div class="scenario-orchestrator">
    <!-- 顶部场景控制栏 (参考 AutoDroid ScenarioEditor Header) -->
    <header class="scenario-header">
      <div class="scenario-header-left">
        <a-button type="text" size="small" class="back-btn" @click="emit('exit')">{{ t('api_scenario.ui_back') }}</a-button>
        <a-input
          v-model:value="scenarioName"
          class="scenario-name-input"
          @change="markDirty"
          :placeholder="t('api_scenario.ui_enter_a_scenario_name_e_g_login_regression')"
          :maxlength="160"
        />
        <span class="save-state-badge" :class="{ 'is-dirty': isDirty }">
          {{ saving ? t('api_scenario.ui_saving_state') : isDirty ? t('api_scenario.ui_unsaved') : editingCaseId ? t('api_scenario.ui_saved_state') : t('api_scenario.ui_new_scenario_state') }}
        </span>
        <a-select
          v-model:value="selectedEnvId"
          allow-clear
          size="small"
          :placeholder="t('api_scenario.ui_default_environment')"
          class="env-select"
          :options="envOptions"
          @change="markDirty"
        />
        <a-button type="link" size="small" class="env-var-btn" @click="envModalOpen = true">{{ t('api_scenario.ui_environment_variables') }}</a-button>
      </div>

      <div class="scenario-header-right">
        <a-button size="small" :disabled="!steps.length" :loading="precheckingScenario" @click="handlePrecheckScenario">{{ t('api_scenario.ui_precheck') }}</a-button>
        <a-button size="small" :disabled="!steps.length || !canModify" :loading="batchSuggestLoading" @click="handleBatchAiSuggest">{{ t('api_scenario.ui_ai_batch_check') }}</a-button>
        <a-button size="small" :disabled="!steps.length" :loading="validatingDag" @click="handleValidateDagAndDataflow">{{ t('api_scenario.ui_validate_topology') }}</a-button>
        <a-button size="small" :disabled="!steps.length || !canModify" @click="openDebugSessionDrawer">{{ t('api_scenario.ui_breakpoint_debugging') }}</a-button>
        <a-button size="small" :disabled="!canModify || runningScenario || debugging" :loading="saving" @click="handleSaveScenario(false)">{{ t('api_scenario.ui_save') }}</a-button>
        <a-button
          type="primary"
          size="small"
          :disabled="!steps.length || !canModify || executionBusy"
          :loading="runningScenario"
          @click="handleRunScenario"
        >
          <PlayCircleOutlined />{{ t('api_scenario.ui_run_scenario') }}</a-button>
        <a-dropdown :trigger="['click']" overlay-class-name="atp-compact-dropdown">
          <a-button size="small">{{ t('api_scenario.ui_more') }}<DownOutlined />
          </a-button>
          <template #overlay>
            <a-menu @click="handleMoreMenu">
              <a-menu-item key="load_scenario">{{ t('api_scenario.ui_open_existing_scenario') }}</a-menu-item>
              <a-menu-item key="new_scenario">{{ t('api_scenario.ui_new_blank_scenario') }}</a-menu-item>
              <a-menu-divider />
              <a-menu-item v-for="scTpl in SCENARIO_TEMPLATES" :key="`tpl:${scTpl.id}`">
                {{ t('api_scenario.ui_scenario_template', { label: scTpl.label }) }}
              </a-menu-item>
              <a-menu-divider />
              <a-menu-item key="clear_debug">{{ t('api_scenario.ui_clear_debug_results') }}</a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
      </div>
    </header>

    <!-- 场景说明栏 -->
    <div class="scenario-note-bar">
      <input
        v-model="scenarioDescription"
        @input="markDirty"
        type="text"
        class="scenario-note-input"
        :placeholder="t('api_scenario.ui_add_a_note_so_the_next_owner_understands_what_th')"
      />
    </div>

    <!-- 预检发现的问题横幅（点击直接定位到步骤与面板） -->
    <div v-if="precheckIssues.length" class="precheck-issues-banner" data-test="precheck-issues-banner">
      <div class="precheck-issues-head">
        <strong>{{ t('api_scenario.ui_precheck_issue_banner', { count: precheckIssues.length }) }}</strong>
        <a-button type="link" size="small" @click="precheckIssues = []">{{ t('api_scenario.ui_collapse') }}</a-button>
      </div>
      <div class="precheck-issues-list">
        <button
          v-for="(issue, idx) in precheckIssues"
          :key="idx"
          type="button"
          class="precheck-issue-link"
          @click="locatePrecheckIssue(issue)"
        >
          <span>{{ issue.step_name }} · {{ issue.section }}：{{ issue.message }}</span>
          <span class="issue-locate-arrow">{{ t('api_scenario.ui_locate') }}</span>
        </button>
      </div>
    </div>

    <!-- 三栏核心工作区：左(步骤流) + 中(请求与校验配置) + 右/下(响应与字段点选) -->
    <div class="scenario-workspace" :class="{ 'is-response-collapsed': responsePaneCollapsed }">
      <!-- 第一栏：步骤流 (Steps Flow) -->
      <aside class="steps-flow-pane">
        <div class="flow-heading">
          <span class="flow-title">{{ t('api_scenario.ui_steps_title', { count: steps.length }) }}</span>
          <a-button type="link" size="small" class="add-step-btn" :disabled="!canModify" @click="openAddStepDrawer">
            <PlusOutlined />{{ t('api_scenario.ui_add_step') }}</a-button>
        </div>

        <draggable
          :model-value="steps"
          item-key="uid"
          handle=".step-drag-handle"
          :animation="160"
          class="steps-list"
          @update:model-value="applyStepOrder"
        >
          <template #item="{ element: step, index }">
            <article
              class="step-card"
              :class="{ 'is-selected': selectedStepUid === step.uid }"
              tabindex="0"
              role="button"
              @click="selectStep(step.uid)"
              @keydown.enter.self="selectStep(step.uid)"
              @keydown.space.self.prevent="selectStep(step.uid)"
            >
              <div class="step-card-top">
                <span class="step-drag-handle" :title="t('api_scenario.ui_drag_reorder_title')">⋮⋮</span>
                <span class="step-card-title" :title="step.name">
                  {{ index + 1 }}. {{ step.name || t('api_scenario.ui_unnamed_step') }}
                </span>
                <a-dropdown :trigger="['click']" @click.stop>
                  <button type="button" class="step-more-btn" @click.stop>···</button>
                  <template #overlay>
                    <a-menu @click="({ key }) => handleStepAction(String(key), index)">
                      <a-menu-item key="duplicate" :disabled="!canModify">{{ t('api_scenario.ui_duplicate_step') }}</a-menu-item>
                      <a-menu-item key="up" :disabled="index === 0 || !canModify">{{ t('api_scenario.ui_move_up') }}</a-menu-item>
                      <a-menu-item key="down" :disabled="index === steps.length - 1 || !canModify">{{ t('api_scenario.ui_move_down') }}</a-menu-item>
                      <a-menu-divider />
                      <a-menu-item key="remove" danger :disabled="!canModify">{{ t('api_scenario.ui_delete_step') }}</a-menu-item>
                    </a-menu>
                  </template>
                </a-dropdown>
              </div>
              <div class="step-card-meta">
                <span>{{ (step.method || 'GET').toUpperCase() }} · {{ t('api_scenario.ui_assertions_count', { count: (step.assertions || []).length }) }}</span>
                <span v-if="(step.extractions || []).length" class="meta-extract">
                  · {{ t('api_scenario.ui_extractions_count', { count: step.extractions.length }) }}
                </span>
              </div>
              <div v-if="step.disabled || (stepDebugResults[step.uid] && !stepDebugResults[step.uid].stale)" class="step-card-status">
                <a-tag v-if="step.disabled" size="small">{{ t('api_scenario.ui_step_disabled') }}</a-tag>
                <a-tag
                  v-else-if="stepDebugResults[step.uid]?.skipped"
                  size="small"
                  :title="t('api_scenario.ui_dependency_skipped')"
                >
                  {{ t('api_workbench.run_status.skipped') }}
                </a-tag>
                <a-tag
                  v-else
                  :color="stepDebugResults[step.uid]?.passed ? 'success' : 'error'"
                  size="small"
                >
                  {{ stepDebugResults[step.uid]?.status_code || 'ERR' }}
                  · {{ stepDebugResults[step.uid]?.passed ? t('api_scenario.ui_verify_passed') : t('api_scenario.ui_verify_failed') }}
                </a-tag>
              </div>
              <div v-if="isStepSyncStale(step.uid)" class="step-card-sync">
                <a-tag
                  color="orange"
                  size="small"
                  class="sync-stale-tag"
                  data-test="step-sync-stale-tag"
                  @click.stop="openStepSyncModal(step)"
                >
                  {{ stepSyncDiffs[step.uid]?.sync_status === 'conflict' ? t('api_scenario.ui_sync_conflict_update') : t('api_scenario.ui_sync_has_update') }}
                </a-tag>
              </div>
            </article>
          </template>
        </draggable>

        <div v-if="!steps.length" class="steps-empty">
          <p>{{ t('api_scenario.ui_add_api_steps_in_business_order') }}</p>
          <a-space direction="vertical" style="width: 100%">
            <a-button type="primary" size="small" block :disabled="!canModify" @click="openAddStepDrawer">
              <PlusOutlined />{{ t('api_scenario.ui_choose_from_library') }}</a-button>
            <a-button size="small" block :disabled="!canModify" @click="addBlankStep">{{ t('api_scenario.ui_new_blank_request') }}</a-button>
          </a-space>
        </div>
      </aside>

      <!-- 第二栏：当前步骤配置器 (Step Request & Assertion Inspector) -->
      <section v-if="currentStep" class="step-inspector-pane">
        <div class="inspector-scroll">
          <!-- 步骤名称行 -->
          <div class="step-title-bar">
            <a-input
              v-model:value="currentStep.name"
              :placeholder="t('api_scenario.ui_enter_a_step_name')"
              class="step-name-input"
              @change="markDirty"
            />
            <span class="step-origin-tag">
              {{ currentStep.sourceCaseId ? t('api_scenario.ui_from_library') : t('api_scenario.ui_scenario_step') }}
            </span>
            <a-button
              v-if="currentStep.sourceCaseId"
              size="small"
              type="link"
              data-test="open-step-sync-btn"
              @click="openStepSyncModal(currentStep)"
            >
              {{ isStepSyncStale(currentStep.uid) ? t('api_scenario.ui_sync_changes') : t('api_scenario.ui_compare_source') }}
            </a-button>
          </div>

          <!-- 请求方法与地址主行 + 次级工具栏 -->
          <div class="request-address-bar" data-test="request-address-bar">
            <div class="request-address-label-row">
              <label class="field-label">{{ t('api_scenario.ui_method') }} / {{ t('api_scenario.ui_request_url') }}</label>
            </div>
            <div class="request-address-primary" data-test="request-primary-row">
              <a-select
                v-model:value="currentStep.method"
                class="method-select"
                data-test="step-method-select"
                @change="markDirty"
              >
                <a-select-option v-for="m in HTTP_METHODS" :key="m" :value="m">{{ m }}</a-select-option>
              </a-select>
              <a-input
                v-model:value="currentStep.url"
                :placeholder="t('api_scenario.ui_https_example_com_api_v1_resource_or_api_path')"
                class="url-input"
                data-test="step-url-input"
                @change="markDirty"
              />
            </div>

            <div class="request-action-toolbar" data-test="request-secondary-toolbar">
              <div class="request-action-left">
                <a-button
                  size="small"
                  class="var-picker-btn"
                  data-test="url-ref-picker-btn"
                  @click="openReferencePicker({ kind: 'url' }, true)"
                >{{ t('api_scenario.ui_value_2') }}</a-button>
                <TemplatePickerPopover
                  :items="stepParamPickerItems"
                  :width="350"
                  @select="(item) => applyStepParamPreset(item.id)"
                >
                  <a-button size="small" data-test="quick-param-preset-btn">
                    {{ t('api_scenario.ui_common_params') }}<DownOutlined />
                  </a-button>
                </TemplatePickerPopover>
                <TemplatePickerPopover
                  :items="stepHeaderPickerItems"
                  :width="350"
                  @select="(item) => applyStepHeaderPreset(item.id)"
                >
                  <a-button size="small" data-test="quick-header-preset-btn">
                    {{ t('api_scenario.ui_common_headers') }}<DownOutlined />
                  </a-button>
                </TemplatePickerPopover>
                <label class="timeout-inline" :title="t('api_scenario.ui_timeout_seconds_1_60')">
                  <span class="timeout-inline-label">{{ timeoutShortLabel }}</span>
                  <a-input-number
                    v-model:value="currentStep.timeout"
                    :min="1"
                    :max="60"
                    size="small"
                    class="timeout-inline-input"
                    data-test="step-timeout-input"
                    @change="markDirty"
                  />
                </label>
              </div>

              <div class="request-action-right">
                <a-button
                  size="small"
                  class="response-toggle-btn"
                  data-test="toggle-response-pane-btn"
                  @click="responsePaneCollapsed = !responsePaneCollapsed"
                >
                  {{ responsePaneCollapsed ? expandResponseLabel : collapseResponseLabel }}
                </a-button>
                <a-dropdown-button
                  type="primary"
                  size="small"
                  :disabled="!canModify || executionBusy"
                  :loading="debugging"
                  data-test="debug-step-btn"
                  @click="debugCurrentStep('single')"
                >{{ t('api_scenario.ui_debug_step') }}<template #overlay>
                    <a-menu @click="({ key }) => debugCurrentStep(key as 'single' | 'through')">
                      <a-menu-item key="single">{{ t('api_scenario.ui_debug_current_step_only') }}</a-menu-item>
                      <a-menu-item key="through">{{ t('api_scenario.ui_run_from_step_1_to_here') }}</a-menu-item>
                    </a-menu>
                  </template>
                </a-dropdown-button>
              </div>
            </div>
          </div>

          <!-- 一级 Tab：请求 | 校验 (N) | 提取变量 (N) -->
          <a-tabs v-model:activeKey="inspectorMainTab" class="inspector-main-tabs" size="small">
            <a-tab-pane key="request" :tab="t('api_scenario.ui_request')">
              <!-- 二级 Tab：参数 | 请求体 | 请求头 | 鉴权 | 高级 -->
              <a-tabs v-model:activeKey="requestSubTab" class="inspector-sub-tabs" size="small">
                <a-tab-pane key="params" :tab="t('api_scenario.ui_tab_params_count', { count: queryParamRows.length })">
                  <div class="kv-section">
                    <div class="kv-header">
                      <span>{{ t('api_scenario.ui_query_params') }}</span>
                      <a-space size="small">
                        <TemplatePickerPopover
                          :items="stepParamPickerItems"
                          :width="350"
                          @select="(item) => applyStepParamPreset(item.id)"
                        >
                          <a-button type="link" size="small">{{ t('api_scenario.ui_common_params') }}<DownOutlined /></a-button>
                        </TemplatePickerPopover>
                        <a-button type="link" size="small" @click="addQueryParamRow">{{ t('api_scenario.ui_add_param') }}</a-button>
                      </a-space>
                    </div>
                    <div v-if="!queryParamRows.length" class="kv-empty">{{ t('api_scenario.ui_no_query_params') }}</div>
                    <div v-for="(row, idx) in queryParamRows" :key="idx" class="kv-row">
                      <a-input v-model:value="row.key" :placeholder="t('api_scenario.ui_param_name')" size="small" @change="syncQueryParamsToStep" />
                      <a-input v-model:value="row.value" :placeholder="t('api_scenario.ui_param_value_supports_var')" size="small" @change="syncQueryParamsToStep" />
                      <a-button size="small" @click="openReferencePicker({ kind: 'query', index: idx }, true)">{{ t('api_scenario.ui_value_2') }}</a-button>
                      <a-button type="text" danger size="small" @click="removeQueryParamRow(idx)">
                        <MinusCircleOutlined />
                      </a-button>
                    </div>
                  </div>
                </a-tab-pane>

                <a-tab-pane key="body" :tab="t('api_scenario.ui_body')">
                  <div class="body-type-bar">
                    <a-radio-group
                      v-model:value="currentBodyType"
                      size="small"
                      button-style="solid"
                      @change="handleBodyTypeChange"
                    >
                      <a-radio-button value="none">{{ t('api_scenario.ui_none') }}</a-radio-button>
                      <a-radio-button value="json">JSON</a-radio-button>
                      <a-radio-button value="form">{{ t('api_scenario.ui_form') }}</a-radio-button>
                      <a-radio-button value="raw">{{ t('api_scenario.ui_text') }}</a-radio-button>
                    </a-radio-group>
                  </div>

                  <div v-if="currentBodyType === 'json'" class="json-body-box">
                    <div class="json-sub-toolbar">
                      <div class="json-mode-pills">
                        <button
                          type="button"
                          class="sub-pill"
                          :class="{ active: jsonEditMode === 'raw' }"
                          @click="jsonEditMode = 'raw'"
                        >
                          JSON
                        </button>
                        <button
                          type="button"
                          class="sub-pill"
                          :class="{ active: jsonEditMode === 'fields' }"
                          @click="switchToJsonFieldsMode"
                        >{{ t('api_scenario.ui_fields_references') }}</button>
                        <button
                          type="button"
                          class="sub-pill"
                          :class="{ active: jsonEditMode === 'preview' }"
                          @click="jsonEditMode = 'preview'"
                        >{{ t('api_scenario.ui_request_preview') }}</button>
                      </div>
                      <a-space size="small">
                        <TemplatePickerPopover
                          :items="stepBodyPickerItems"
                          :width="380"
                          searchable
                          @select="(item) => applyStepJsonBodyTemplate(item.id)"
                        >
                          <a-button type="link" size="small">{{ t('api_scenario.ui_body_template') }}<DownOutlined /></a-button>
                        </TemplatePickerPopover>
                        <a-button type="link" size="small" @click="formatCurrentJsonBody">{{ t('api_scenario.ui_format') }}</a-button>
                      </a-space>
                    </div>

                    <template v-if="jsonEditMode === 'raw'">
                      <a-textarea
                        v-model:value="jsonBodyText"
                        :rows="10"
                        class="json-textarea"
                        placeholder='{\n  "key": "value"\n}'
                        @change="syncJsonTextToStep"
                      />
                      <div v-if="jsonError" class="json-error-tip">{{ jsonError }}</div>
                      <div class="json-helper-note">
                        {{ t('api_scenario.ui_body_helper', { token: formatVarToken(t('api_scenario.ui_var_name')) }) }}
                      </div>
                    </template>

                    <template v-else-if="jsonEditMode === 'fields'">
                      <div class="json-fields-table">
                        <div v-for="(fRow, fIdx) in jsonFieldRows" :key="fIdx" class="json-field-row">
                          <a-input v-model:value="fRow.key" :placeholder="t('api_scenario.ui_field_name')" size="small" @change="syncJsonFieldsToStep" />
                          <a-input v-model:value="fRow.value" :placeholder="t('api_scenario.ui_field_value_or_var')" size="small" @change="syncJsonFieldsToStep" />
                          <a-button size="small" @click="openReferencePicker({ kind: 'json_field', index: fIdx }, false)">{{ t('api_scenario.ui_value_2') }}</a-button>
                          <a-button type="text" danger size="small" @click="removeJsonFieldRow(fIdx)">
                            <MinusCircleOutlined />
                          </a-button>
                        </div>
                        <a-button type="dashed" size="small" block style="margin-top: 8px" @click="addJsonFieldRow">{{ t('api_scenario.ui_add_json_field') }}</a-button>
                      </div>
                    </template>

                    <template v-else>
                      <pre class="json-preview-box">{{ previewInterpolatedBody }}</pre>
                    </template>
                  </div>

                  <div v-else-if="currentBodyType === 'form'" class="kv-section">
                    <div class="kv-header">
                      <span>{{ t('api_scenario.ui_form_fields_application_x_www_form_urlencoded') }}</span>
                      <a-button type="link" size="small" @click="addFormBodyRow">{{ t('api_scenario.ui_add_field') }}</a-button>
                    </div>
                    <div v-for="(row, idx) in formBodyRows" :key="idx" class="kv-row">
                      <a-input v-model:value="row.key" :placeholder="t('api_scenario.ui_field_name')" size="small" @change="syncFormBodyToStep" />
                      <a-input v-model:value="row.value" :placeholder="t('api_scenario.ui_field_value')" size="small" @change="syncFormBodyToStep" />
                      <a-button type="text" danger size="small" @click="removeFormBodyRow(idx)">
                        <MinusCircleOutlined />
                      </a-button>
                    </div>
                  </div>

                  <div v-else-if="currentBodyType === 'raw'" class="json-body-box">
                    <a-textarea
                      v-model:value="rawBodyText"
                      :rows="8"
                      class="json-textarea"
                      :placeholder="t('api_scenario.ui_enter_the_raw_request_body')"
                      @change="syncRawBodyToStep"
                    />
                  </div>

                  <div v-else class="kv-empty">{{ t('api_scenario.ui_this_request_has_no_body_none') }}</div>
                </a-tab-pane>

                <a-tab-pane key="headers" :tab="t('api_scenario.ui_tab_headers_count', { count: headerRows.length })">
                  <div class="kv-section">
                    <div class="kv-header">
                      <span>{{ t('api_scenario.ui_http_headers') }}</span>
                      <a-space size="small">
                        <TemplatePickerPopover
                          :items="stepHeaderPickerItems"
                          :width="350"
                          @select="(item) => applyStepHeaderPreset(item.id)"
                        >
                          <a-button type="link" size="small">{{ t('api_scenario.ui_common_headers') }}<DownOutlined /></a-button>
                        </TemplatePickerPopover>
                        <a-button type="link" size="small" @click="addHeaderRow">{{ t('api_scenario.ui_add_header') }}</a-button>
                      </a-space>
                    </div>
                    <div v-if="!headerRows.length" class="kv-empty">{{ t('api_scenario.ui_no_custom_headers') }}</div>
                    <div v-for="(row, idx) in headerRows" :key="idx" class="kv-row">
                      <a-input v-model:value="row.key" :placeholder="t('api_scenario.ui_header_name_e_g_authorization')" size="small" @change="syncHeadersToStep" />
                      <a-input v-model:value="row.value" :placeholder="t('api_scenario.ui_header_value_supports_token')" size="small" @change="syncHeadersToStep" />
                      <a-button size="small" @click="openReferencePicker({ kind: 'header', index: idx }, true)">{{ t('api_scenario.ui_value_2') }}</a-button>
                      <a-button type="text" danger size="small" @click="removeHeaderRow(idx)">
                        <MinusCircleOutlined />
                      </a-button>
                    </div>
                  </div>
                </a-tab-pane>

                <a-tab-pane key="auth" :tab="t('api_scenario.ui_auth')">
                  <div class="auth-section">
                    <label class="field-label">{{ t('api_scenario.ui_quick_inject_bearer_token_header') }}</label>
                    <div class="url-input-group">
                      <a-input
                        v-model:value="bearerTokenInput"
                        :placeholder="t('api_scenario.ui_enter_a_token_or_token_reference')"
                        size="small"
                      />
                      <a-button size="small" @click="openReferencePicker({ kind: 'auth_bearer' }, true)">{{ t('api_scenario.ui_value_2') }}</a-button>
                      <a-button size="small" type="primary" @click="applyBearerTokenToHeader">{{ t('api_scenario.ui_apply_to_authorization_header') }}</a-button>
                    </div>
                    <p class="json-helper-note" style="margin-top: 8px">{{ t('api_scenario.ui_you_can_use_sensitive_env_vars_or_outputs_extrac') }}<code>Bearer {{ formatVarToken('token') }}</code>）。
                    </p>
                  </div>
                </a-tab-pane>

                <a-tab-pane key="advanced" :tab="t('api_scenario.ui_advanced')">
                  <div class="auth-section">
                    <a-checkbox v-model:checked="currentStep.disabled" :disabled="!canModify" @change="markDirty">
                      {{ t('api_scenario.ui_disable_step') }}
                    </a-checkbox>
                    <label class="field-label">{{ t('api_scenario.ui_dependencies') }}</label>
                    <a-select
                      v-model:value="currentStep.depends_on"
                      mode="multiple"
                      size="small"
                      allow-clear
                      :disabled="!canModify || currentStepIndex === 0"
                      :options="steps.slice(0, currentStepIndex).map((step, index) => ({ label: (index + 1) + '. ' + step.name, value: index }))"
                      @change="markDirty"
                    />
                    <label class="field-label">{{ t('api_scenario.ui_timeout_seconds_1_60') }}</label>
                    <a-input-number v-model:value="currentStep.timeout" :min="1" :max="60" size="small" @change="markDirty" />
                  </div>
                </a-tab-pane>
              </a-tabs>
            </a-tab-pane>

            <!-- 校验 (Assertions) Tab -->
            <a-tab-pane key="assertions" :tab="t('api_scenario.ui_tab_assertions_count', { count: (currentStep.assertions || []).length })">
              <div class="assertions-section">
                <div class="kv-header">
                  <span>{{ t('api_scenario.ui_response_assertion_rules') }}</span>
                  <a-space size="small">
                    <TemplatePickerPopover
                      :items="stepAssertionPickerItems"
                      :width="340"
                      :searchable="false"
                      @select="(item) => applyStepAssertionPreset(item.id)"
                    >
                      <a-button size="small">{{ t('api_scenario.ui_assertion_templates') }}<DownOutlined /></a-button>
                    </TemplatePickerPopover>
                    <a-button size="small" @click="addStatus200Assertion">{{ t('api_scenario.ui_status_200') }}</a-button>
                    <a-button type="primary" size="small" @click="addAssertionRow">{{ t('api_scenario.ui_add_assertion') }}</a-button>
                  </a-space>
                </div>

                <div v-if="!(currentStep.assertions || []).length" class="kv-empty">{{ t('api_scenario.ui_no_assertions_yet_use_the_buttons_above_or_pick_') }}</div>

                <div
                  v-for="(assertItem, aIdx) in currentStep.assertions"
                  :key="aIdx"
                  class="assertion-row"
                >
                  <a-select v-model:value="assertItem.target" size="small" style="width: 120px" @change="markDirty">
                    <a-select-option value="status_code">{{ t('api_scenario.ui_status_code') }}</a-select-option>
                    <a-select-option value="jsonpath">JSONPath</a-select-option>
                    <a-select-option value="body_contains">{{ t('api_scenario.ui_response_text') }}</a-select-option>
                    <a-select-option value="response_header">{{ t('api_scenario.ui_response_headers') }}</a-select-option>
                  </a-select>
                  <a-input
                    v-if="assertItem.target === 'jsonpath' || assertItem.target === 'response_header'"
                    v-model:value="assertItem.expression"
                    :placeholder="assertItem.target === 'jsonpath' ? t('api_scenario.ui_placeholder_jsonpath') : 'Content-Type'"
                    size="small"
                    style="width: 160px"
                    @change="markDirty"
                  />
                  <a-select v-model:value="assertItem.operator" size="small" style="width: 110px" @change="markDirty">
                    <a-select-option value="eq">{{ t('api_scenario.ui_equals') }}</a-select-option>
                    <a-select-option value="ne">{{ t('api_scenario.ui_not_equal') }}</a-select-option>
                    <a-select-option value="contains">{{ t('api_scenario.ui_contains') }}</a-select-option>
                    <a-select-option value="not_empty">{{ t('api_scenario.ui_not_empty') }}</a-select-option>
                    <a-select-option
                      v-if="assertItem.operator && !['eq', 'ne', 'contains', 'not_empty'].includes(assertItem.operator)"
                      :value="assertItem.operator"
                    >{{ assertItem.operator }}</a-select-option>
                  </a-select>
                  <a-input
                    v-if="assertItem.operator !== 'not_empty'"
                    v-model:value="assertItem.expected"
                    :placeholder="t('api_scenario.ui_expected_value')"
                    size="small"
                    style="flex: 1"
                    @change="markDirty"
                  />
                  <a-button
                    v-if="assertItem.operator !== 'not_empty'"
                    size="small"
                    @click="openReferencePicker({ kind: 'assertion_expected', index: aIdx }, true)"
                  >{{ t('api_scenario.ui_value_2') }}</a-button>
                  <a-button type="text" danger size="small" @click="removeAssertionRow(aIdx)">
                    <MinusCircleOutlined />
                  </a-button>
                  <div v-if="isDynamicAssertionItem(assertItem)" class="dynamic-assertion-warn">
                    <span>{{ t('api_scenario.ui_fixed_values_on_dynamic_fields_often_cause_false') }}</span>
                    <a-button type="link" size="small" @click="convertAssertionToNotEmpty(assertItem)">{{ t('api_scenario.ui_make_not_empty') }}</a-button>
                  </div>
                </div>
              </div>
            </a-tab-pane>

            <!-- 提取变量 (Extractions) Tab -->
            <a-tab-pane key="extractions" :tab="t('api_scenario.ui_tab_extractions_count', { count: (currentStep.extractions || []).length })">
              <div class="assertions-section">
                <div class="kv-header">
                  <span>{{ t('api_scenario.ui_extract_response_fields_for_later_steps') }}</span>
                  <a-button type="primary" size="small" @click="addExtractionRow">{{ t('api_scenario.ui_add_extraction') }}</a-button>
                </div>
                <div v-if="!(currentStep.extractions || []).length" class="kv-empty">{{ t('api_scenario.ui_no_extractions_yet_pick_a_field_in_the_debug_res') }}</div>
                <div
                  v-for="(extItem, eIdx) in currentStep.extractions"
                  :key="eIdx"
                  class="assertion-row"
                >
                  <a-input
                    v-model:value="extItem.variable"
                    :placeholder="t('api_scenario.ui_variable_name_e_g_token')"
                    size="small"
                    style="width: 140px"
                    @change="markDirty"
                  />
                  <a-select v-model:value="extItem.type" size="small" style="width: 110px" @change="markDirty">
                    <a-select-option value="jsonpath">JSONPath</a-select-option>
                    <a-select-option value="header">{{ t('api_scenario.ui_response_headers') }}</a-select-option>
                    <a-select-option value="regex">{{ t('api_scenario.ui_regex') }}</a-select-option>
                  </a-select>
                  <a-input
                    v-model:value="extItem.expression"
                    :placeholder="t('api_scenario.ui_expression_e_g_data_token')"
                    size="small"
                    style="flex: 1"
                    @change="markDirty"
                  />
                  <a-button type="text" danger size="small" @click="removeExtractionRow(eIdx)">
                    <MinusCircleOutlined />
                  </a-button>
                </div>
              </div>
            </a-tab-pane>
          </a-tabs>

          <!-- 底部环境说明与配置统计 -->
          <div class="inspector-footer-meta">
            <div class="config-override-note">
              ▸ {{ t('api_scenario.ui_step_summary_headers', { headers: Object.keys(currentStep.headers || {}).length, assertions: (currentStep.assertions || []).length }) }}
              <span class="retry-inline">{{ t('api_scenario.ui_retries') }}<a-select
                  :value="currentStep.retry_count ?? 0"
                  size="small"
                  style="width: 78px"
                  :title="t('api_scenario.ui_retry_hint')"
                  @change="(val: unknown) => { currentStep!.retry_count = Number(val ?? 0); markDirty() }"
                >
                  <a-select-option :value="0">{{ t('api_scenario.ui_0_times') }}</a-select-option>
                  <a-select-option :value="1">{{ t('api_scenario.ui_1_time') }}</a-select-option>
                  <a-select-option :value="2">{{ t('api_scenario.ui_2_times') }}</a-select-option>
                  <a-select-option :value="3">{{ t('api_scenario.ui_3_times') }}</a-select-option>
                </a-select>
              </span>
            </div>
            <div class="env-execution-note">
              {{ currentEnvName || t('api_scenario.ui_env_unselected') }} · {{ t('api_scenario.ui_debug_real_request') }}
            </div>
          </div>
        </div>
      </section>

      <section v-else class="step-inspector-empty">
        <h3>{{ t('api_scenario.ui_start_from_the_first_api_step') }}</h3>
        <p>{{ t('api_scenario.ui_pick_existing_apis_or_create_requests_then_order') }}</p>
        <a-space>
          <a-button type="primary" :disabled="!canModify" @click="openAddStepDrawer">{{ t('api_scenario.ui_choose_from_library') }}</a-button>
          <a-button :disabled="!canModify" @click="addBlankStep">{{ t('api_scenario.ui_new_blank_request') }}</a-button>
        </a-space>
      </section>

      <!-- 第三栏：实时响应与字段快速点选面板 (Response & Field Picker) -->
      <aside
        class="step-response-pane"
        :class="{ 'is-collapsed': responsePaneCollapsed }"
        data-test="step-response-pane"
      >
        <div class="response-pane-bar">
          <div class="response-pane-bar-left">
            <span class="response-pane-title">{{ t(currentDebugResult?.stale ? 'api_scenario.ui_previous_response' : 'api_workbench.console.response') }}</span>
            <span v-if="currentDebugResult?.skipped && responsePaneCollapsed">{{ t(currentStep?.disabled ? 'api_scenario.ui_step_disabled' : 'api_scenario.ui_dependency_skipped') }}</span>
            <template v-else-if="currentDebugResult && responsePaneCollapsed">
              <a-tag :color="currentDebugResult?.status_code && currentDebugResult.status_code < 400 ? 'success' : 'error'">
                HTTP {{ currentDebugResult?.status_code || 'ERR' }}
              </a-tag>
              <span class="elapsed-tag">{{ currentDebugResult?.elapsed_ms ?? 0 }} ms</span>
            </template>
          </div>
          <a-button
            size="small"
            type="link"
            data-test="response-pane-collapse-btn"
            @click="responsePaneCollapsed = !responsePaneCollapsed"
          >
            {{ responsePaneCollapsed ? expandResponseLabel : t('api_scenario.ui_collapse') }}
          </a-button>
        </div>

        <div v-show="!responsePaneCollapsed" class="response-pane-body" data-test="response-pane-body">
          <a-alert v-if="currentDebugResult?.skipped" type="info" show-icon :message="t(currentStep?.disabled ? 'api_scenario.ui_step_disabled' : 'api_scenario.ui_dependency_skipped')" />
        <template v-else-if="currentStep && stepDebugResults[currentStep.uid]">
            <div class="response-status-header">
              <div class="status-badges">
                <a-tag :color="currentDebugResult?.status_code && currentDebugResult.status_code < 400 ? 'success' : 'error'">
                  HTTP {{ currentDebugResult?.status_code || 'ERR' }}
                </a-tag>
                <span class="elapsed-tag">{{ currentDebugResult?.elapsed_ms ?? 0 }} ms</span>
                <a-tag v-if="!(currentStep.assertions || []).length" color="orange">{{ t('api_scenario.ui_unchecked') }}</a-tag>
                <a-tag v-else :color="currentDebugResult?.passed ? 'green' : 'red'">
                  {{ currentDebugResult?.passed ? t('api_scenario.ui_verify_passed') : t('api_scenario.ui_failed_assertions_exist') }}
                </a-tag>
              </div>
              <a-space size="small" wrap>
                <a-button size="small" :loading="recheckingAssertions" @click="recheckCurrentStepAssertions">{{ t('api_scenario.ui_offline_re_check') }}</a-button>
                <a-button size="small" type="primary" ghost :disabled="!canModify" :loading="suggestionLoading" data-test="open-single-ai-suggest" @click="openSingleAiSuggestModal">{{ t('api_scenario.ui_ai_assertions') }}</a-button>
                <a-button
                  v-if="hasUndoableSingleAiForCurrentStep"
                  size="small"
                  type="link"
                  danger
                  data-test="undo-single-ai-btn"
                  @click="undoLastSingleAiSuggestions"
                >{{ t('api_scenario.ui_undo_ai_suggestions') }}</a-button>
              </a-space>
            </div>

            <a-tabs v-model:activeKey="responseTab" size="small" class="response-tabs">
              <a-tab-pane key="fields" :tab="t('api_scenario.ui_pick_fields_assert_extract')">
                <div v-if="flattenedResponseFields.length" class="response-fields-list">
                  <div
                    v-for="field in flattenedResponseFields"
                    :key="field.path"
                    class="response-field-item"
                  >
                    <div class="field-main">
                      <code class="field-path">{{ field.path }}</code>
                      <span class="field-val" :title="field.displayValue">{{ field.displayValue }}</span>
                    </div>
                    <div class="field-actions">
                      <a-button type="link" size="small" @click="quickAddAssertionFromField(field)">{{ t('api_scenario.ui_assertion') }}</a-button>
                      <a-button type="link" size="small" @click="quickAddExtractionFromField(field)">{{ t('api_scenario.ui_value') }}</a-button>
                      <a-button
                        v-if="field.valueType === 'string' || field.valueType === 'number'"
                        :type="isAuthCandidatePath(field.path) ? 'primary' : 'link'"
                        :ghost="isAuthCandidatePath(field.path)"
                        size="small"
                        data-test="use-for-auth-btn"
                        @click="openApplyAuthModal(field)"
                      >{{ t('api_scenario.ui_use_for_auth') }}</a-button>
                    </div>
                  </div>
                </div>
                <pre v-else class="response-raw-pre">{{ currentDebugResult?.body || t('api_scenario.ui_empty_response_body') }}</pre>
              </a-tab-pane>

              <a-tab-pane key="raw" :tab="t('api_scenario.ui_raw_response')">
                <pre class="response-raw-pre">{{ formattedResponseBody }}</pre>
              </a-tab-pane>

              <a-tab-pane key="assertions" :tab="t('api_scenario.ui_tab_assertion_results_count', { count: (currentDebugResult?.assertionDetails || []).length })">
                <div v-if="!(currentDebugResult?.assertionDetails || []).length" class="kv-empty">{{ t('api_scenario.ui_no_assertions_configured_for_this_step') }}</div>
                <div
                  v-for="(ar, idx) in currentDebugResult?.assertionDetails || []"
                  :key="idx"
                  class="assertion-result-item"
                  :class="ar.passed ? 'is-pass' : 'is-fail'"
                >
                  <span class="ar-badge">{{ ar.passed ? 'PASS' : 'FAIL' }}</span>
                  <span class="ar-text">{{ ar.label }}（{{ t('api_scenario.ui_actual_value') }}: <code>{{ ar.actual }}</code>）</span>
                </div>
              </a-tab-pane>
            </a-tabs>
          </template>

          <div v-else class="response-empty-hint">{{ t('api_scenario.ui_send_a_request_inspect_the_response_here_and_pic') }}</div>
        </div>
      </aside>
    </div>

    <!-- 添加步骤抽屉 (从接口库选择 / 新建空白请求) -->
    <a-drawer
      v-model:open="addStepDrawerOpen"
      :title="t('api_scenario.ui_add_step')"
      :width="620"
    >
      <div class="add-step-toolbar">
        <a-input-search
          v-model:value="librarySearchKeyword"
          :placeholder="t('api_scenario.ui_search_api_name_or_code')"
          allow-clear
          style="flex: 1"
        />
        <a-button @click="addBlankStepFromDrawer">{{ t('api_scenario.ui_blank_request') }}</a-button>
      </div>

      <a-table
        :data-source="filteredLibraryCases"
        :columns="libraryColumns"
        row-key="id"
        size="small"
        :pagination="{ pageSize: 12 }"
        :row-selection="{
          selectedRowKeys: selectedLibraryIds,
          onChange: (keys: (string | number)[]) => (selectedLibraryIds = keys as number[]),
        }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'name'">
            <div>
              <strong>{{ record.name }}</strong>
              <div class="library-sub-meta">
                <code>{{ record.case_code }}</code>
              </div>
            </div>
          </template>
        </template>
      </a-table>

      <template #footer>
        <div class="drawer-footer-bar">
          <span>{{ t('api_scenario.ui_selected_apis', { count: selectedLibraryIds.length }) }}</span>
          <a-space>
            <a-button @click="addStepDrawerOpen = false">{{ t('api_scenario.ui_cancel') }}</a-button>
            <a-button
              type="primary"
              :disabled="!selectedLibraryIds.length"
              :loading="addingLibrarySteps"
              @click="confirmAddSelectedLibraryCases"
            >
              {{ t('api_scenario.ui_add_api_steps', { count: selectedLibraryIds.length || '' }) }}
            </a-button>
          </a-space>
        </div>
      </template>
    </a-drawer>

    <!-- 打开已有场景用例弹窗 -->
    <a-modal
      v-model:open="loadScenarioModalOpen"
      :title="t('api_scenario.ui_open_existing_scenario')"
      :footer="null"
      :width="560"
    >
      <div v-if="!scenarioRecordsList.length" class="kv-empty">
        {{ t('api_scenario.ui_no_saved_scenarios') }}
      </div>
      <div v-else class="scenario-Load-list">
        <div
          v-for="sc in scenarioRecordsList"
          :key="sc.id"
          class="scenario-load-row"
          @click="loadScenarioRecord(sc)"
        >
          <div>
            <strong>{{ sc.name }}</strong>
            <small style="margin-left: 8px; color: var(--c-text-tertiary)">{{ sc.scenario_code }} · {{ t('api_scenario.ui_steps_count', { count: sc.step_count }) }}</small>
          </div>
          <a-button type="link" size="small">{{ t('api_scenario.ui_load_orchestration') }}</a-button>
        </div>
      </div>
    </a-modal>

    <!-- 环境变量预览弹窗 -->
    <a-modal
      v-model:open="envModalOpen"
      :title="t('api_scenario.ui_env_modal_title', { name: currentEnvName || t('api_scenario.ui_env_unselected') })"
      :footer="null"
      :width="520"
    >
      <div v-if="!selectedEnv" class="kv-empty">{{ t('api_scenario.ui_select_a_runtime_environment_from_the_top_dropdo') }}</div>
      <div v-else class="env-vars-preview">
        <div class="env-base-url">
          <strong>{{ t('api_scenario.ui_base_url') }}</strong>
          <code>{{ selectedEnvBaseUrl || t('api_scenario.ui_not_set') }}</code>
        </div>
        <div v-if="!currentEnvVariables.length" class="kv-empty">{{ t('api_scenario.ui_this_environment_has_no_custom_variables') }}</div>
        <div v-for="ev in currentEnvVariables" :key="ev.key" class="env-var-row">
          <code>{{ formatVarToken(ev.key) }}</code>
          <span>{{ ev.is_secret ? (isEn ? 'Secret (decrypted at runtime)' : '敏感变量（执行时解密注入）') : ev.value }}</span>
        </div>
      </div>
    </a-modal>

    <!-- DAG 拓扑与数据流校验抽屉 -->
    <a-drawer
      v-model:open="dagDrawerOpen"
      :title="t('api_scenario.ui_topology_check_title')"
      :width="640"
    >
      <a-spin :spinning="validatingDag">
        <a-alert
          v-if="dagValidationError"
          type="error"
          show-icon
          :message="dagValidationError"
          style="margin-bottom: 12px"
        />
        <template v-if="dagResult">
          <a-alert
            :type="dagResult.valid ? 'success' : 'error'"
            show-icon
            :message="dagResult.valid ? t('api_scenario.ui_dag_valid', { count: dagResult.total_nodes }) : t('api_scenario.ui_dag_invalid')"
            style="margin-bottom: 12px"
          />
          <div class="dag-block">
            <div class="dag-block-title">{{ t('api_scenario.ui_topological_execution_order') }}</div>
            <a-space wrap>
              <a-tag v-for="nid in dagResult.execution_order" :key="nid" color="blue">{{ nid }}</a-tag>
            </a-space>
          </div>
        </template>
        <template v-if="dataflowResult">
          <div class="dag-block">
            <div class="dag-block-title">{{ t('api_scenario.ui_variable_data_flow_check') }}<a-tag :color="dataflowResult.valid ? 'green' : 'orange'" style="margin-left: 8px">
                {{ dataflowResult.valid ? t('api_scenario.ui_dataflow_ok') : t('api_scenario.ui_dataflow_risk') }}
              </a-tag>
            </div>
            <p class="dag-meta">
              {{ t('api_scenario.ui_dataflow_stats', { total: dataflowResult.total_variables, missing: dataflowResult.missing_variable_count, reverse: dataflowResult.reverse_reference_count, unused: dataflowResult.unused_variable_count }) }}
            </p>
            <a-alert
              v-for="(item, idx) in [...dataflowResult.reverse_references, ...dataflowResult.missing_variables]"
              :key="`err-${idx}`"
              type="warning"
              show-icon
              :message="String(item.error || '')"
              style="margin-bottom: 8px"
            />
            <a-alert
              v-for="(item, idx) in dataflowResult.unused_variables"
              :key="`warn-${idx}`"
              type="info"
              show-icon
              :message="String(item.note || '')"
              style="margin-bottom: 8px"
            />
          </div>
        </template>
      </a-spin>
    </a-drawer>

    <!-- 断点单步调试抽屉 -->
    <a-drawer
      v-model:open="debugDrawerOpen"
      :title="t('api_scenario.ui_debug_drawer_title')"
      :width="720"
    >
      <a-form layout="vertical" style="margin-bottom: 12px">
        <a-form-item :label="t('api_scenario.ui_breakpoint_nodes')">
          <a-checkbox-group v-model:value="debugBreakpoints" :options="debugNodeOptions" />
        </a-form-item>
        <a-form-item :label="t('api_scenario.ui_variable_watcher_comma_separated')">
          <a-input v-model:value="debugWatchersText" :placeholder="t('api_scenario.ui_e_g_token_user_id')" />
        </a-form-item>
        <a-space wrap>
          <a-button type="primary" size="small" :loading="debugBusy" @click="handleStartDebug">{{ t('api_scenario.ui_start_debugging') }}</a-button>
          <a-button size="small" :disabled="!debugSession || debugSession.state !== 'paused'" :loading="debugBusy" @click="handleStepDebug">{{ t('api_scenario.ui_step_over') }}</a-button>
          <a-button size="small" :disabled="!debugSession || debugSession.state !== 'paused'" :loading="debugBusy" @click="handleResumeDebug">{{ t('api_scenario.ui_resume') }}</a-button>
          <a-button size="small" danger :disabled="!debugSession" :loading="debugBusy" @click="handleStopDebug">{{ t('api_scenario.ui_stop_debugging') }}</a-button>
        </a-space>
      </a-form>

      <template v-if="debugSession">
        <a-descriptions :column="2" size="small" bordered style="margin-bottom: 12px">
          <a-descriptions-item :label="t('api_scenario.ui_session_id')"><code>{{ debugSession.session_id }}</code></a-descriptions-item>
          <a-descriptions-item :label="t('api_scenario.ui_current_state')">
            <a-tag :color="debugSession.state === 'completed' ? 'green' : debugSession.state === 'error' ? 'red' : 'blue'">
              {{ debugSession.state }}
            </a-tag>
          </a-descriptions-item>
          <a-descriptions-item :label="t('api_scenario.ui_node_progress')">{{ debugSession.current_node_index }} / {{ debugSession.total_nodes }}</a-descriptions-item>
          <a-descriptions-item :label="t('api_scenario.ui_current_paused_node')">{{ debugSession.current_node?.name || '-' }}</a-descriptions-item>
        </a-descriptions>
        <a-alert v-if="debugSession.error" type="error" show-icon :message="debugSession.error" style="margin-bottom: 12px" />
        <div class="dag-block">
          <div class="dag-block-title">{{ t('api_scenario.ui_variable_watcher_context_diff') }}</div>
          <pre class="dag-pre">{{ JSON.stringify({ watchers: debugSession.watchers, context_diff: debugSession.context_diff, context: debugSession.context }, null, 2) }}</pre>
        </div>
        <div class="dag-block">
          <div class="dag-block-title">{{ t('api_scenario.ui_history_count', { count: debugSession.history.length }) }}</div>
          <pre class="dag-pre">{{ JSON.stringify(debugSession.history, null, 2) }}</pre>
        </div>
      </template>
    </a-drawer>

    <!-- 零表达式结构化引用选择器 -->
    <ApiReferencePickerModal
      v-model:open="refPickerOpen"
      :upstream-sources="upstreamReferenceSources"
      :env-variables="currentEnvVariables"
      :dynamic-presets="DYNAMIC_VARIABLE_PRESETS"
      :text-only="refPickerTextOnly"
      @select="handleReferencePicked"
      @manage-env="envModalOpen = true"
    />

    <!-- 一键将响应 Token 用于后续步骤鉴权弹窗 -->
    <a-modal
      v-model:open="applyAuthModalOpen"
      :title="t('api_scenario.ui_apply_auth_title')"
      width="620px"
      @ok="confirmApplyAuthToDownstream"
    >
      <div v-if="applyAuthField" class="apply-auth-body">
        <div class="apply-auth-source">
          <strong>{{ t('api_scenario.ui_source_field') }}</strong>
          <span>{{ currentStep?.name }} → <code>{{ applyAuthField.path }}</code></span>
        </div>
        <div class="apply-auth-mode">
          <a-radio-group v-model:value="applyAuthMode" size="small">
            <a-radio-button value="bearer">Bearer Token</a-radio-button>
            <a-radio-button value="header">{{ t('api_scenario.ui_custom_headers') }}</a-radio-button>
          </a-radio-group>
          <a-input
            v-if="applyAuthMode === 'header'"
            v-model:value="applyAuthHeaderName"
            size="small"
            :placeholder="t('api_scenario.ui_e_g_x_auth_token_at')"
            style="width: 220px"
          />
        </div>
        <div class="apply-auth-targets">
          <div class="apply-auth-label">{{ t('api_scenario.ui_choose_later_steps_to_auto_inject_auth') }}</div>
          <div v-if="!downstreamAuthCandidates.length" class="kv-empty">{{ t('api_scenario.ui_no_later_api_steps') }}</div>
          <div v-for="cand in downstreamAuthCandidates" :key="cand.uid" class="auth-target-row">
            <a-checkbox
              :checked="applyAuthTargetUids.includes(cand.uid)"
              @change="(e: any) => toggleAuthTargetUid(cand.uid, Boolean(e?.target?.checked))"
            >
              {{ cand.index + 1 }}. {{ cand.name }}
            </a-checkbox>
            <a-select
              v-if="applyAuthTargetUids.includes(cand.uid) && hasStepAuthConflict(cand.step)"
              v-model:value="applyAuthConflicts[cand.uid]"
              size="small"
              :placeholder="t('api_scenario.ui_existing_auth_detected_choose_how_to_handle_it')"
              style="width: 210px"
            >
              <a-select-option value="keep">{{ t('api_scenario.ui_keep_existing_config') }}</a-select-option>
              <a-select-option value="replace">{{ t('api_scenario.ui_replace_with_current_reference') }}</a-select-option>
            </a-select>
          </div>
        </div>
      </div>
    </a-modal>

    <!-- 步骤源接口变更对比与同步弹窗 -->
    <a-modal
      v-model:open="stepSyncModalOpen"
      :title="t('api_scenario.ui_sync_source_title')"
      width="740px"
      :confirm-loading="stepSyncApplying"
      @ok="confirmStepSync"
    >
      <template v-if="stepSyncPreview">
        <p class="json-helper-note" style="margin-top: 0">{{ t('api_scenario.ui_sync_status', { status: stepSyncPreview.sync_status === 'up_to_date' ? t('api_scenario.ui_sync_up_to_date') : stepSyncPreview.sync_status === 'conflict' ? t('api_scenario.ui_sync_local_conflict') : t('api_scenario.ui_sync_auto_available') }) }}</p>
        <div v-if="!stepSyncPreview.auto_updates.length && !stepSyncPreview.conflicts.length" class="kv-empty">{{ t('api_scenario.ui_this_step_already_matches_the_source_api_no_sync') }}</div>
        <div v-for="upd in stepSyncPreview.auto_updates" :key="`upd-${upd.field}`" class="sync-diff-block">
          <div class="sync-diff-title">{{ t('api_scenario.ui_sync_updatable', { field: upd.field }) }}</div>
          <div class="sync-diff-cols">
            <div><span class="diff-col-label">{{ t('api_scenario.ui_current_baseline') }}</span><pre>{{ formatDiffVal(upd.base) }}</pre></div>
            <div><span class="diff-col-label">{{ t('api_scenario.ui_latest_source_api') }}</span><pre>{{ formatDiffVal(upd.latest) }}</pre></div>
          </div>
        </div>
        <div v-for="conf in stepSyncPreview.conflicts" :key="`conf-${conf.field}`" class="sync-diff-block is-conflict">
          <div class="sync-diff-title">
            <span>{{ t('api_scenario.ui_sync_overridden', { field: conf.field }) }}</span>
            <a-select
              v-model:value="stepSyncChoices[conf.field]"
              size="small"
              :placeholder="t('api_scenario.ui_choose_a_strategy')"
              style="width: 190px"
            >
              <a-select-option value="keep_local">{{ t('api_scenario.ui_keep_local_change') }}</a-select-option>
              <a-select-option value="use_latest">{{ t('api_scenario.ui_use_latest_source_api') }}</a-select-option>
            </a-select>
          </div>
          <div class="sync-diff-cols">
            <div><span class="diff-col-label">{{ t('api_scenario.ui_current_local_value') }}</span><pre>{{ formatDiffVal(conf.local) }}</pre></div>
            <div><span class="diff-col-label">{{ t('api_scenario.ui_latest_source_api') }}</span><pre>{{ formatDiffVal(conf.latest) }}</pre></div>
          </div>
        </div>
      </template>
    </a-modal>

    <!-- 单步 AI 校验与取值建议弹窗 -->
    <a-modal
      v-model:open="aiSuggestModalOpen"
      :title="t('api_scenario.ui_ai_suggest_title')"
      width="700px"
    >
      <p class="json-helper-note" style="margin-top: 0">{{ t('api_scenario.ui_generated_from_the_real_response_shape_and_downs') }}</p>
      <a-textarea
        v-model:value="aiBusinessGoal"
        :rows="2"
        :placeholder="t('api_scenario.ui_optional_extra_business_rules_e_g_order_id_not_e')"
        style="margin-bottom: 10px"
      />
      <div class="single-ai-actions-row">
        <a-button type="primary" size="small" :loading="suggestionLoading" @click="requestSuggestions">
          {{ pendingSuggestions ? t('api_scenario.ui_regen_suggestions') : t('api_scenario.ui_generate_suggestions') }}
        </a-button>
        <template v-if="pendingSuggestions">
          <a-tag color="blue">{{ pendingSuggestions.result.source === 'llm' ? t('api_scenario.ui_source_llm') : t('api_scenario.ui_source_rules') }}</a-tag>
          <a-tag v-if="pendingSuggestions.result.filtered_count" color="orange">
            {{ t('api_scenario.ui_filtered_count', { count: pendingSuggestions.result.filtered_count }) }}
          </a-tag>
          <a-tag v-if="pendingSuggestions.result.already_exists_count">
            {{ t('api_scenario.ui_skipped_existing', { count: pendingSuggestions.result.already_exists_count }) }}
          </a-tag>
        </template>
      </div>
      <a-alert
        v-if="pendingSuggestions && !suggestionsCurrent"
        type="warning"
        show-icon
        :message="t('api_scenario.ui_suggestions_changed')"
        style="margin-top: 10px"
      />
      <template v-if="pendingSuggestions && suggestionsCurrent">
        <div v-if="pendingSuggestions.result.assertions.length" class="ai-check-section">
          <div class="ai-check-title">{{ t('api_scenario.ui_recommended_assertions', { selected: selectedSingleAssertionIdxs.length, total: pendingSuggestions.result.assertions.length }) }}</div>
          <label
            v-for="(item, idx) in pendingSuggestions.result.assertions"
            :key="`sa-${idx}`"
            class="ai-check-item"
          >
            <a-checkbox
              :checked="selectedSingleAssertionIdxs.includes(idx)"
              @change="(e: any) => toggleIdxSelection(selectedSingleAssertionIdxs, idx, Boolean(e?.target?.checked))"
            />
            <code>{{ item.expression || item.target }}</code>
            <span>{{ item.operator }}</span>
            <code>{{ item.expected || t('api_scenario.ui_not_empty') }}</code>
            <small v-if="item.description">{{ item.description }}</small>
          </label>
        </div>
        <div v-if="pendingSuggestions.result.extractions.length" class="ai-check-section">
          <div class="ai-check-title">{{ t('api_scenario.ui_recommended_extractions', { selected: selectedSingleExtractionIdxs.length, total: pendingSuggestions.result.extractions.length }) }}</div>
          <label
            v-for="(item, idx) in pendingSuggestions.result.extractions"
            :key="`se-${idx}`"
            class="ai-check-item"
          >
            <a-checkbox
              :checked="selectedSingleExtractionIdxs.includes(idx)"
              @change="(e: any) => toggleIdxSelection(selectedSingleExtractionIdxs, idx, Boolean(e?.target?.checked))"
            />
            <code>{{ item.variable }}</code>
            <span>←</span>
            <code>{{ item.expression }}</code>
            <small v-if="item.description">{{ item.description }}</small>
          </label>
        </div>
        <div v-if="!pendingSuggestions.result.assertions.length && !pendingSuggestions.result.extractions.length" class="kv-empty" style="margin-top: 10px">{{ t('api_scenario.ui_no_high_value_assertions_were_found_for_the_curr') }}</div>
      </template>
      <template #footer>
        <a-space>
          <a-button @click="aiSuggestModalOpen = false">{{ t('api_scenario.ui_close') }}</a-button>
          <a-button
            type="primary"
            :disabled="!suggestionsCurrent || (!selectedSingleAssertionIdxs.length && !selectedSingleExtractionIdxs.length)"
            @click="applySuggestions"
          >
            {{ t('api_scenario.ui_apply_selected', { count: selectedSingleAssertionIdxs.length + selectedSingleExtractionIdxs.length }) }}
          </a-button>
        </a-space>
      </template>
    </a-modal>

    <!-- 全场景 AI 批量校验分组审阅抽屉 -->
    <a-drawer
      v-model:open="batchAiDrawerOpen"
      :title="t('api_scenario.ui_batch_ai_title')"
      :width="720"
    >
      <p class="json-helper-note" style="margin-top: 0">{{ t('api_scenario.ui_run_the_scenario_in_collect_mode_to_capture_real') }}</p>
      <div v-if="batchAiPhase === 'running' || batchAiPhase === 'generating'" class="batch-ai-loading">
        <a-spin :tip="batchAiPhase === 'running' ? t('api_scenario.ui_batch_tip_running') : t('api_scenario.ui_batch_tip_generating')" />
      </div>
      <template v-else-if="batchAiPhase === 'review' || batchAiPhase === 'done'">
        <a-alert
          v-if="batchAiPhase === 'done' && batchApplyOutcome"
          :type="batchApplyOutcome.failedStepName ? 'warning' : 'success'"
          show-icon
          style="margin-bottom: 12px"
          :message="batchApplyOutcome.failedStepName
            ? t('api_scenario.ui_batch_applied_failed', { applied: batchApplyOutcome.addedTotal, step: batchApplyOutcome.failedStepName })
            : t('api_scenario.ui_batch_applied_ok', { applied: batchApplyOutcome.addedTotal, rechecked: batchApplyOutcome.recheckedSteps })"
        />
        <div v-for="item in batchAiItems" :key="item.step_uid" class="batch-step-block">
          <div class="batch-step-head">
            <strong>{{ item.step_index + 1 }}. {{ item.step_name }}</strong>
            <a-tag :color="item.failure_kind === 'response_error' || item.failure_kind === 'not_executed' ? 'default' : item.failure_kind === 'assertion_mismatch' ? 'orange' : 'green'">
              {{ item.failure_kind === 'response_error' ? t('api_scenario.ui_response_error') : item.failure_kind === 'not_executed' ? t('api_scenario.ui_not_executed') : item.failure_kind === 'assertion_mismatch' ? t('api_scenario.ui_assertion_mismatch') : t('api_scenario.ui_response_ok') }}
            </a-tag>
            <span v-if="item.note" class="batch-step-note">{{ item.note }}</span>
            <a-button
              v-if="batchAiPhase === 'review' && (item.assertions.length || item.extractions.length)"
              type="link"
              size="small"
              @click="toggleAllBatchForStep(item)"
            >
              {{ isBatchStepAllSelected(item) ? t('api_scenario.ui_clear_selection') : t('api_scenario.ui_select_all') }}
            </a-button>
          </div>
          <template v-if="item.assertions.length || item.extractions.length">
            <label v-for="(a, aIdx) in item.assertions" :key="`ba-${item.step_uid}-${aIdx}`" class="ai-check-item">
              <a-checkbox
                :disabled="batchAiPhase !== 'review'"
                :checked="(batchChosenAssertions[item.step_uid] || []).includes(aIdx)"
                @change="(e: any) => toggleBatchChoice(batchChosenAssertions, item.step_uid, aIdx, Boolean(e?.target?.checked))"
              />
              <code>{{ t('api_scenario.ui_assertion_prefix') }} {{ a.expression || a.target }} {{ a.operator }} {{ a.expected || t('api_scenario.ui_not_empty') }}</code>
              <small v-if="a.description">{{ a.description }}</small>
            </label>
            <label v-for="(ex, eIdx) in item.extractions" :key="`be-${item.step_uid}-${eIdx}`" class="ai-check-item">
              <a-checkbox
                :disabled="batchAiPhase !== 'review'"
                :checked="(batchChosenExtractions[item.step_uid] || []).includes(eIdx)"
                @change="(e: any) => toggleBatchChoice(batchChosenExtractions, item.step_uid, eIdx, Boolean(e?.target?.checked))"
              />
              <code>{{ t('api_scenario.ui_extraction_prefix') }} {{ ex.variable }} ← {{ ex.expression }}</code>
              <small v-if="ex.description">{{ ex.description }}</small>
            </label>
          </template>
          <div v-else class="batch-step-empty">{{ t('api_scenario.ui_no_new_suggestions_for_this_step') }}</div>
        </div>
      </template>
      <template #footer>
        <div class="drawer-footer-bar">
          <a-button
            v-if="lastBatchAppliedSnapshot"
            danger
            size="small"
            data-test="undo-batch-ai-btn"
            @click="undoLastBatchAiSuggestions"
          >{{ t('api_scenario.ui_undo_this_batch_application') }}</a-button>
          <span v-else />
          <a-space>
            <a-button @click="batchAiDrawerOpen = false">{{ t('api_scenario.ui_close') }}</a-button>
            <a-button
              v-if="batchAiPhase === 'review'"
              type="primary"
              :disabled="batchSelectedTotal === 0"
              :loading="batchSuggestLoading"
              data-test="confirm-batch-ai-apply"
              @click="applyBatchReviewedSuggestions"
            >
              {{ t('api_scenario.ui_apply_selected', { count: batchSelectedTotal }) }}
            </a-button>
          </a-space>
        </div>
      </template>
    </a-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import draggable from 'vuedraggable'
import { message, Modal } from 'ant-design-vue'
import {
  DownOutlined,
  MinusCircleOutlined,
  PlayCircleOutlined,
  PlusOutlined,
} from '@ant-design/icons-vue'
import {
  apiScenarioApi,
  caseApi,
  environmentApi,
  type AIScenarioBatchStepSuggestion,
  type ApiContractAssetItem,
  type ApiScenarioRecord,
  type ApiSchemaAssetItem,
  type CaseDetailItem,
  type CaseSummaryItem,
  type EnvVariableItem,
  type EnvironmentItem,
  type AIAssertionSuggestResult,
  type WorkflowDebugSnapshot,
} from '@/api'
import { extractApiError } from '@/utils/apiError'
import TemplatePickerPopover from '@/components/common/TemplatePickerPopover.vue'
import ApiReferencePickerModal, {
  type RefPickPayload,
  type UpstreamFieldItem,
  type UpstreamStepSource,
} from '@/components/common/ApiReferencePickerModal.vue'
import {
  ASSERTION_PRESETS,
  DYNAMIC_VARIABLE_PRESETS,
  SCENARIO_TEMPLATES,
} from '@/utils/apiTemplates'
import {
  parseStepFromCase,
  type ApiAssertionItem,
  type ApiScenarioStep,
} from '@/types/apiScenario'
import {
  createOrchestratorStep,
  hasValidDependencies,
  remapScenarioSteps,
  validRequestStep,
  normalizeAssertionForOrchestrator,
  type OrchestratorStep,
} from './orchestratorStep'

import { useScenarioDraft } from './useScenarioDraft'
import { useScenarioRequestEditor } from './useScenarioRequestEditor'

export type { OrchestratorStep } from './orchestratorStep'

interface StepDebugResult {
  skipped?: boolean
  stale?: boolean
  revision?: number
  status_code: number
  elapsed_ms: number
  body: string
  body_json: unknown
  headers: Record<string, string>
  passed: boolean
  assertionDetails: Array<{ label: string; passed: boolean; actual: string }>
}

const props = withDefaults(
  defineProps<{
    projectId: number | null
    moduleId: number | null
    canModify: boolean
    cases: CaseSummaryItem[]
    scenarios?: ApiScenarioRecord[]
    environments: EnvironmentItem[]
    schemaAssets?: ApiSchemaAssetItem[]
    contractAssets?: ApiContractAssetItem[]
    initialSteps?: ApiScenarioStep[] | null
    initialScenario?: ApiScenarioRecord | null
    initialStepIndex?: number | null
    initialCase?: CaseDetailItem | null
  }>(),
  {
    schemaAssets: () => [],
    contractAssets: () => [],
  },
)

const stepAssertionPickerItems = ASSERTION_PRESETS.map((ap) => ({
  id: ap.id,
  label: ap.label,
  preview: ap.preview,
}))

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const timeoutShortLabel = computed(() => (isEn.value ? 'Timeout (s)' : '超时(秒)'))
const collapseResponseLabel = computed(() => (isEn.value ? 'Collapse response' : '收起响应'))
const expandResponseLabel = computed(() => (isEn.value ? 'Expand response' : '展开响应'))

const emit = defineEmits<{
  exit: []
  saved: [caseId: number, stillCurrent: () => boolean]
  refreshScenarios: []
  runCreated: [runId: number]
}>()

const HTTP_METHODS = ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS']

let uidCounter = 1
function nextUid() {
  return `step_${Date.now()}_${uidCounter++}`
}

function formatVarToken(name: string) {
  return `{{${name}}}`
}

const {
  scenarioName, scenarioDescription, editingCaseId, editingScenarioVersion, selectedEnvId,
  steps, selectedStepUid, isDirty, saveDraftToStorage, restoreDraftFromStorage,
} = useScenarioDraft(() => props.projectId)
const saving = ref(false)
const runningScenario = ref(false)
const debugging = ref(false)

const inspectorMainTab = ref<'request' | 'assertions' | 'extractions'>('request')
const responseTab = ref<'fields' | 'raw' | 'assertions'>('fields')
const responsePaneCollapsed = ref(false)

const stepDebugResults = ref<Record<string, StepDebugResult>>({})
const suggestionLoading = ref(false)
const pendingSuggestions = ref<{
  stepUid: string
  response: StepDebugResult
  signature: string
  result: AIAssertionSuggestResult
} | null>(null)
const runtimeVariables = ref<Record<string, string>>({})

const addStepDrawerOpen = ref(false)
const librarySearchKeyword = ref('')
const selectedLibraryIds = ref<number[]>([])
const addingLibrarySteps = ref(false)
const loadScenarioModalOpen = ref(false)
const envModalOpen = ref(false)
const precheckIssues = ref<Array<{
  step_uid?: string | null
  step_index?: number | null
  step_name: string
  section: string
  field: string
  message: string
}>>([])
type StepSyncPreviewOut = {
  case_id: number
  latest_fingerprint: string
  sync_status: 'up_to_date' | 'stale_auto_syncable' | 'conflict'
  auto_updates: Array<{ field: string; base: unknown; latest: unknown }>
  conflicts: Array<{ field: string; base: unknown; local: unknown; latest: unknown }>
  overridden_fields: string[]
}
const stepSyncDiffs = ref<Record<string, StepSyncPreviewOut>>({})
const stepSyncModalOpen = ref(false)
const stepSyncTargetUid = ref<string | null>(null)
const stepSyncPreview = ref<StepSyncPreviewOut | null>(null)
const stepSyncChoices = ref<Record<string, 'keep_local' | 'use_latest'>>({})
const stepSyncApplying = ref(false)
let stepSyncSeq = 0
const lastAppliedAiSnapshot = ref<{
  stepUid: string
  addedAssertionFingerprints: string[]
  addedExtractionKeys: string[]
} | null>(null)
const lastBatchAppliedSnapshot = ref<Array<{
  stepUid: string
  addedAssertionFingerprints: string[]
  addedExtractionKeys: string[]
}> | null>(null)

const envOptions = computed(() =>
  props.environments.map((env) => ({ label: env.name, value: env.id })),
)

const selectedEnv = computed(() =>
  props.environments.find((env) => env.id === selectedEnvId.value) ?? null,
)
const loadedEnvVariables = ref<EnvVariableItem[]>([])
const loadingEnvVariables = ref(false)
const executionBusy = computed(() => saving.value || runningScenario.value || debugging.value || loadingEnvVariables.value)
let envVarsLoadSeq = 0
// 项目切换或卸载后停止派发。切换编辑对象只隔离显示，已开始的请求仍归原场景。
let projectEpoch = 0
let editorEpoch = 0
let editRevision = 0
let consumedInitialStepIndex = false

watch(() => props.canModify, (allowed) => {
  if (!allowed) {
    projectEpoch++
    editorEpoch++
  }
}, { flush: 'sync' })

watch(
  selectedEnvId,
  async (envId) => {
    const seq = ++envVarsLoadSeq
    editRevision++
    loadedEnvVariables.value = []
    clearDebugResults()
    loadingEnvVariables.value = false
    if (!envId || typeof environmentApi?.getVariables !== 'function') return
    loadingEnvVariables.value = true
    try {
      const vars = await environmentApi.getVariables(envId)
      if (seq !== envVarsLoadSeq) return
      loadedEnvVariables.value = Array.isArray(vars) ? vars : []
    } catch {
      if (seq === envVarsLoadSeq) loadedEnvVariables.value = []
    } finally {
      if (seq === envVarsLoadSeq) loadingEnvVariables.value = false
    }
  },
  { immediate: true, flush: 'sync' },
)

const currentEnvName = computed(() => selectedEnv.value?.name ?? '')

const currentEnvVariables = computed(() => {
  if (loadedEnvVariables.value.length) {
    return loadedEnvVariables.value.map((v) => ({
      key: v.key,
      value: String(v.value ?? ''),
      is_secret: Boolean(v.is_secret),
    }))
  }
  const vars = (selectedEnv.value as Record<string, unknown> | null)?.variables
  if (!vars || typeof vars !== 'object') return []
  return Object.entries(vars as Record<string, unknown>).map(([key, value]) => ({
    key,
    value: String(value ?? ''),
    is_secret: false,
  }))
})

const nonSecretEnvVariables = computed(() =>
  currentEnvVariables.value.filter((ev) => !ev.is_secret),
)

const selectedEnvBaseUrl = computed(() => {
  const fromVars = nonSecretEnvVariables.value.find(
    (item) => item.key.trim().toLowerCase() === 'base_url',
  )?.value
  if (typeof fromVars === 'string' && fromVars.trim() && !fromVars.includes('*')) {
    return fromVars.trim()
  }
  const raw = (selectedEnv.value as Record<string, unknown> | null)?.base_url
  return typeof raw === 'string' ? raw : ''
})

const currentStepIndex = computed(() =>
  steps.value.findIndex((s) => s.uid === selectedStepUid.value),
)

const currentStep = computed<OrchestratorStep | null>(() =>
  currentStepIndex.value >= 0 ? steps.value[currentStepIndex.value] : null,
)

const {
  stepBodyPickerItems, stepParamPickerItems, stepHeaderPickerItems,
  requestSubTab, jsonEditMode, queryParamRows, headerRows, formBodyRows, jsonFieldRows,
  currentBodyType, jsonBodyText, rawBodyText, jsonError, bearerTokenInput, loadStepIntoEditor,
  addQueryParamRow, removeQueryParamRow, syncQueryParamsToStep, addHeaderRow, removeHeaderRow,
  syncHeadersToStep, handleBodyTypeChange, syncJsonTextToStep, formatCurrentJsonBody,
  switchToJsonFieldsMode, addJsonFieldRow, removeJsonFieldRow, setJsonFieldVar, syncJsonFieldsToStep,
  addFormBodyRow, removeFormBodyRow, syncFormBodyToStep, syncRawBodyToStep, applyBearerTokenToHeader,
  insertVariableIntoUrl, applyStepParamPreset, applyStepHeaderPreset, applyStepJsonBodyTemplate,
} = useScenarioRequestEditor(currentStep, props, markDirty)

const currentDebugResult = computed<StepDebugResult | null>(() =>
  currentStep.value ? stepDebugResults.value[currentStep.value.uid] ?? null : null,
)

function suggestionSignature(step: OrchestratorStep): string {
  return JSON.stringify({ step, envId: selectedEnvId.value, envVariables: currentEnvVariables.value })
}

const suggestionsCurrent = computed(() => {
  const pending = pendingSuggestions.value
  const step = currentStep.value
  return !!pending && !!step && pending.stepUid === step.uid
    && pending.response === currentDebugResult.value
    && pending.signature === suggestionSignature(step)
})

const availableUpstreamVars = computed(() => {
  const list: Array<{ name: string; stepName: string }> = []
  const idx = currentStepIndex.value
  if (idx <= 0) return list
  for (let i = 0; i < idx; i++) {
    const s = steps.value[i]
    for (const ext of s.extractions || []) {
      if (ext.variable?.trim()) {
        list.push({ name: ext.variable.trim(), stepName: s.name || t('api_scenario.ui_step_n', { index: i + 1 }) })
      }
    }
  }
  return list
})

const filteredLibraryCases = computed(() => {
  const kw = librarySearchKeyword.value.trim().toLowerCase()
  return props.cases.filter((c) => {
    if (c.case_type !== 'api') return false
    if (!kw) return true
    return c.name.toLowerCase().includes(kw) || c.case_code.toLowerCase().includes(kw)
  })
})

const scenarioRecordsList = computed(() => props.scenarios || [])

const libraryColumns = [
  { title: t('api_scenario.ui_api_name_column'), key: 'name', dataIndex: 'name' },
]

function markDirty() {
  editRevision++
  isDirty.value = true
  // 草稿仍可从旧响应提取字段和离线复核，步骤卡片只显示本次编辑后的执行结果。
  for (const result of Object.values(stepDebugResults.value)) result.stale = true
  precheckIssues.value = []
  saveDraftToStorage()
}

function toOrchestratorStep(raw: ApiScenarioStep, sourceCaseId?: number): OrchestratorStep {
  return createOrchestratorStep(raw, nextUid(), t('api_scenario.ui_unnamed_step'), sourceCaseId)
}

function selectStep(uid: string) {
  selectedStepUid.value = uid
  loadStepIntoEditor(steps.value.find((s) => s.uid === uid) ?? null)
}

function clearDebugResults() {
  runtimeVariables.value = {}
  stepDebugResults.value = {}
  pendingSuggestions.value = null
}

function resetExecutionState() {
  editorEpoch++
  stepSyncSeq += 1
  clearDebugResults()
  precheckIssues.value = []
  stepSyncDiffs.value = {}
  lastAppliedAiSnapshot.value = null
  lastBatchAppliedSnapshot.value = null
}

function loadScenarioRecord(sc: ApiScenarioRecord) {
  resetExecutionState()
  editingCaseId.value = sc.id
  editingScenarioVersion.value = sc.version ?? 1
  scenarioName.value = sc.name
  scenarioDescription.value = sc.description || ''
  selectedEnvId.value = sc.env_id ?? undefined
  const rawSteps = Array.isArray(sc.steps) ? (sc.steps as unknown as ApiScenarioStep[]) : []
  steps.value = rawSteps.map((s) => toOrchestratorStep(s))
  const useInitialStep = !consumedInitialStepIndex && props.initialStepIndex != null && props.initialStepIndex < steps.value.length
  const targetIndex = useInitialStep ? (props.initialStepIndex as number) : 0
  consumedInitialStepIndex = true
  selectedStepUid.value = steps.value[targetIndex]?.uid ?? null
  loadStepIntoEditor(steps.value[targetIndex] ?? null)
  isDirty.value = false
  loadScenarioModalOpen.value = false
  saveDraftToStorage()
  void refreshStepSyncStatuses()
}

watch(
  () => props.projectId,
  (nextProjectId, prevProjectId) => {
    if (nextProjectId === prevProjectId || prevProjectId === undefined) return
    projectEpoch++
    resetExecutionState()
    editingCaseId.value = null
    editingScenarioVersion.value = undefined
    scenarioName.value = t('api_scenario.ui_default_scenario_name')
    scenarioDescription.value = ''
    selectedEnvId.value = undefined
    loadedEnvVariables.value = []
    steps.value = []
    selectedStepUid.value = null
    isDirty.value = false
    consumedInitialStepIndex = false
  },
)

watch(
  () => [props.initialSteps, props.initialScenario, props.initialCase, props.projectId] as const,
  ([initSteps, initScenario, initCase, nextPid], prev) => {
    const projectChanged = Boolean(prev && prev[3] !== undefined && prev[3] !== nextPid)
    const initChanged = Boolean(
      prev && (initSteps !== prev[0] || initScenario !== prev[1] || initCase !== prev[2]),
    )
    if (projectChanged && !initChanged) {
      if (!steps.value.length) {
        if (restoreDraftFromStorage()) {
          loadStepIntoEditor(currentStep.value)
          void refreshStepSyncStatuses()
        } else if (props.scenarios && props.scenarios.length) {
          loadScenarioRecord(props.scenarios[0])
        } else {
          addBlankStep()
          isDirty.value = false
          saveDraftToStorage()
        }
      }
      return
    }
    if (initScenario) {
      loadScenarioRecord(initScenario)
      return
    }
    if (initCase) {
      resetExecutionState()
      editingCaseId.value = null
      scenarioName.value = initCase.name
      scenarioDescription.value = initCase.description || ''
      const rawSteps = Array.isArray((initCase.config as any)?.steps)
        ? ((initCase.config as any).steps as ApiScenarioStep[])
        : [parseStepFromCase(initCase)]
      steps.value = rawSteps.map((s) => toOrchestratorStep(s, initCase.id))
      selectedStepUid.value = steps.value[0]?.uid ?? null
      loadStepIntoEditor(steps.value[0] ?? null)
      isDirty.value = true
      saveDraftToStorage()
      void refreshStepSyncStatuses()
      return
    }
    if (initSteps && initSteps.length) {
      resetExecutionState()
      editingCaseId.value = null
      steps.value = initSteps.map((s) => toOrchestratorStep(s))
      const names = steps.value.map((s) => s.name).filter(Boolean)
      scenarioName.value = t('api_scenario.ui_scenario_from_flow', { names: names.slice(0, 2).join(' → '), suffix: names.length > 2 ? t('api_scenario.ui_flow_suffix_etc', { count: names.length }) : '' })
      selectedStepUid.value = steps.value[0]?.uid ?? null
      loadStepIntoEditor(steps.value[0] ?? null)
      isDirty.value = true
      saveDraftToStorage()
      void refreshStepSyncStatuses()
    } else if (!steps.value.length) {
      if (restoreDraftFromStorage()) {
        loadStepIntoEditor(currentStep.value)
        void refreshStepSyncStatuses()
        return
      }
      if (props.scenarios && props.scenarios.length) {
        loadScenarioRecord(props.scenarios[0])
      } else {
        addBlankStep()
        isDirty.value = false
        saveDraftToStorage()
      }
    }
  },
  { immediate: true },
)

watch(
  [scenarioName, scenarioDescription, selectedStepUid, selectedEnvId],
  () => {
    if (steps.value.length) {
      saveDraftToStorage()
    }
  },
)

watch(
  () => props.environments,
  (envs) => {
    // 已保存场景的空环境也有含义，不能在环境列表刷新时替换成其他环境。
    if (!envs.length || editingCaseId.value != null) return
    if (!selectedEnvId.value || !envs.some((env) => env.id === selectedEnvId.value)) {
      selectedEnvId.value = envs[0].id
    }
  },
  { immediate: true },
)

// 新增请求默认串联。加载或编辑既有场景时保留显式的独立分支。
function appendRequest(step: OrchestratorStep) {
  step.depends_on = steps.value.length ? [steps.value.length - 1] : []
  steps.value.push(step)
}

function addBlankStep() {
  const newStep = toOrchestratorStep({
    name: t('api_scenario.ui_request_step_n', { index: steps.value.length + 1 }),
    method: 'POST',
    url: '',
    headers: { 'Content-Type': 'application/json' },
    params: {},
    body_type: 'json',
    body: { pageNo: 1, pageSize: 10 },
    assertions: [{ target: 'status_code', operator: 'eq', expected: '200' }],
    extractions: [],
  })
  appendRequest(newStep)
  selectStep(newStep.uid)
  markDirty()
}

function addBlankStepFromDrawer() {
  addStepDrawerOpen.value = false
  addBlankStep()
}

function openAddStepDrawer() {
  selectedLibraryIds.value = []
  librarySearchKeyword.value = ''
  addStepDrawerOpen.value = true
}

async function confirmAddSelectedLibraryCases() {
  if (!selectedLibraryIds.value.length) return
  const expectedProjectId = props.projectId
  addingLibrarySteps.value = true
  try {
    let lastUid: string | null = null
    for (const id of selectedLibraryIds.value) {
      try {
        const detail = await caseApi.get(id)
        if (props.projectId !== expectedProjectId) return
        const parsed = parseStepFromCase(detail)
        const step = toOrchestratorStep(parsed, id)
        appendRequest(step)
        lastUid = step.uid
      } catch {
        if (props.projectId !== expectedProjectId) return
        const summary = props.cases.find((c) => c.id === id)
        if (summary) {
          const step = toOrchestratorStep({ name: summary.name, method: 'GET', url: '' }, id)
          appendRequest(step)
          lastUid = step.uid
        }
      }
    }
    if (props.projectId !== expectedProjectId) return
    if (lastUid) {
      selectStep(lastUid)
    }
    addStepDrawerOpen.value = false
    markDirty()
  } finally {
    addingLibrarySteps.value = false
  }
}

function applyStepOrder(next: OrchestratorStep[]) {
  const remapped = remapScenarioSteps(steps.value, next)
  if (!remapped) {
    message.warning(t('api_scenario.ui_dependency_in_use'))
    // 拒绝拖动时让列表控件恢复受控顺序。
    steps.value = [...steps.value]
    return false
  }
  steps.value = remapped
  markDirty()
  return true
}

function handleStepAction(action: string, index: number) {
  const target = steps.value[index]
  if (!target) return
  const next = [...steps.value]
  if (action === 'duplicate') {
    const clone: OrchestratorStep = JSON.parse(JSON.stringify(target))
    clone.uid = nextUid()
    clone.name = t('api_scenario.ui_step_copy', { name: target.name })
    next.splice(index + 1, 0, clone)
    if (applyStepOrder(next)) selectStep(clone.uid)
  } else if (action === 'remove') {
    next.splice(index, 1)
    if (applyStepOrder(next) && selectedStepUid.value === target.uid) selectStep(steps.value[0]?.uid ?? '')
  } else if (action === 'up' || action === 'down') {
    const dest = index + (action === 'up' ? -1 : 1)
    if (dest < 0 || dest >= next.length) return
    next.splice(index, 1)
    next.splice(dest, 0, target)
    applyStepOrder(next)
  }
}

function applyStepAssertionPreset(presetId: string) {
  const preset = ASSERTION_PRESETS.find((item) => item.id === presetId)
  if (!preset || !currentStep.value) return
  if (!currentStep.value.assertions) currentStep.value.assertions = []
  currentStep.value.assertions.push({
    target: preset.target,
    expression: preset.expression,
    operator: preset.operator,
    expected: preset.expected,
  })
  markDirty()
}

function applyScenarioTemplate(templateId: string) {
  const tpl = SCENARIO_TEMPLATES.find((item) => item.id === templateId)
  if (!tpl) return
  resetExecutionState()
  editingCaseId.value = null
  scenarioName.value = tpl.label
  scenarioDescription.value = tpl.description
  steps.value = tpl.steps.map((s) => toOrchestratorStep(s as ApiScenarioStep))
  selectedStepUid.value = steps.value[0]?.uid ?? null
  loadStepIntoEditor(steps.value[0] ?? null)
  isDirty.value = true
  saveDraftToStorage()
  message.success(t('api_scenario.ui_scenario_template_loaded', { label: tpl.label }))
}

function addStatus200Assertion() {
  if (!currentStep.value) return
  if (!currentStep.value.assertions) currentStep.value.assertions = []
  currentStep.value.assertions.push({ target: 'status_code', operator: 'eq', expected: '200' })
  markDirty()
}

function addAssertionRow() {
  if (!currentStep.value) return
  if (!currentStep.value.assertions) currentStep.value.assertions = []
  currentStep.value.assertions.push({
    target: 'jsonpath',
    expression: '$.code',
    operator: 'eq',
    expected: '200',
  })
  markDirty()
}

function removeAssertionRow(idx: number) {
  currentStep.value?.assertions?.splice(idx, 1)
  markDirty()
}

function addExtractionRow() {
  if (!currentStep.value) return
  if (!currentStep.value.extractions) currentStep.value.extractions = []
  currentStep.value.extractions.push({
    variable: '',
    type: 'jsonpath',
    expression: '$.data.token',
  })
  markDirty()
}

function removeExtractionRow(idx: number) {
  currentStep.value?.extractions?.splice(idx, 1)
  markDirty()
}

function interpolateString(input: string, vars: Record<string, string>): string {
  return input.replace(/\{\{([a-zA-Z0-9_\-\.]+)\}\}/g, (_match, key) => {
    if (key in vars) return vars[key]
    return _match
  })
}

function buildEffectiveVarMap(runtime = runtimeVariables.value): Record<string, string> {
  const map: Record<string, string> = {}
  for (const ev of nonSecretEnvVariables.value) {
    map[ev.key] = ev.value
  }
  if (!map.base_url && selectedEnvBaseUrl.value) {
    map.base_url = selectedEnvBaseUrl.value
  }
  Object.assign(map, runtime)
  return map
}

const previewInterpolatedBody = computed(() => {
  const vars = buildEffectiveVarMap()
  return interpolateString(jsonBodyText.value, vars)
})

function resolveJsonPathValue(obj: unknown, expr: string): unknown {
  if (!obj || typeof obj !== 'object') return undefined
  const clean = expr.replace(/^\$\.?/, '')
  if (!clean) return obj
  const parts = clean.split('.')
  let cur: any = obj
  for (const p of parts) {
    if (cur == null) return undefined
    const arrMatch = p.match(/^([^\[]+)\[(\d+)\]$/)
    const rootArrMatch = p.match(/^\[(\d+)\]$/)
    if (arrMatch) {
      cur = cur[arrMatch[1]]?.[Number(arrMatch[2])]
    } else if (rootArrMatch) {
      cur = cur[Number(rootArrMatch[1])]
    } else {
      cur = cur[p]
    }
  }
  return cur
}

function evaluateStepAssertions(
  step: OrchestratorStep,
  res: { status_code: number; body: string; body_json: unknown; headers: Record<string, string>; duration_ms?: number },
) {
  const details: Array<{ label: string; passed: boolean; actual: string }> = []
  let allPassed = true
  for (const a of step.assertions || []) {
    let actualVal = ''
    let passed = false
    const expected = String(a.expected ?? '')
    if (a.target === 'status_code') {
      actualVal = String(res.status_code)
    } else if (a.target === 'duration') {
      actualVal = String(res.duration_ms)
    } else if (a.target === 'jsonpath') {
      const v = resolveJsonPathValue(res.body_json, a.expression || '')
      actualVal = v === undefined ? 'undefined' : typeof v === 'object' ? JSON.stringify(v) : String(v)
    } else if (a.target === 'response_header') {
      const hk = (a.expression || '').toLowerCase()
      const found = Object.entries(res.headers || {}).find(([k]) => k.toLowerCase() === hk)
      actualVal = found ? String(found[1]) : ''
    } else {
      actualVal = res.body || ''
    }

    if (a.operator === 'eq') passed = actualVal === expected
    else if (a.operator === 'ne' || a.operator === 'neq') passed = actualVal !== expected
    else if (a.operator === 'gt') passed = Number(actualVal) > Number(expected)
    else if (a.operator === 'lt') passed = Number(actualVal) < Number(expected)
    else if (a.operator === 'not_exists') passed = actualVal === 'undefined' || actualVal === 'null' || actualVal === ''
    else if (a.operator === 'contains') passed = actualVal.includes(expected)
    else if (a.operator === 'not_empty') passed = actualVal !== '' && actualVal !== 'undefined' && actualVal !== 'null'
    else passed = actualVal === expected

    if (!passed) allPassed = false
    details.push({
      label: `${a.target}${a.expression ? ` (${a.expression})` : ''} ${a.operator} ${expected}`,
      passed,
      actual: a.target === 'body_contains' ? actualVal.slice(0, 120) : actualVal,
    })
  }
  return { allPassed, details }
}

function extractStepVariables(
  runtime: Record<string, string>,
  step: OrchestratorStep,
  res: { body: string; body_json: unknown; headers: Record<string, string> },
) {
  for (const ext of step.extractions || []) {
    const varName = ext.variable?.trim()
    const expr = ext.expression?.trim()
    if (!varName || !expr) continue
    if (ext.type === 'header') {
      const hk = expr.toLowerCase()
      const found = Object.entries(res.headers || {}).find(([k]) => k.toLowerCase() === hk)
      if (found) runtime[varName] = String(found[1])
    } else if (ext.type === 'regex') {
      try {
        const reg = new RegExp(expr)
        const textSource = res.body || (res.body_json ? JSON.stringify(res.body_json) : '')
        const matched = reg.exec(textSource)
        if (matched) {
          runtime[varName] = matched[1] !== undefined ? String(matched[1]) : String(matched[0])
        }
      } catch {
        // 无效正则忽略
      }
    } else {
      const val = resolveJsonPathValue(res.body_json, expr)
      if (val !== undefined && val !== null) {
        runtime[varName] = typeof val === 'object' ? JSON.stringify(val) : String(val)
      }
    }
  }
}

function captureExecution(projectId: number, single = false) {
  // 编排步骤中有嵌套的请求体、断言和提取规则，不能与可编辑的响应式对象共享引用。
  const owner = projectEpoch
  const editor = editorEpoch
  const revision = editRevision
  const active = () => owner === projectEpoch && props.projectId === projectId && props.canModify
  return {
    projectId,
    revision,
    steps: JSON.parse(JSON.stringify(steps.value)) as OrchestratorStep[],
    envId: selectedEnvId.value ?? null,
    baseUrl: selectedEnvBaseUrl.value,
    variables: buildEffectiveVarMap({}),
    runtime: single ? { ...runtimeVariables.value } : {} as Record<string, string>,
    active,
    visible: () => active() && editor === editorEpoch && revision === editRevision,
  }
}

type ScenarioExecution = ReturnType<typeof captureExecution>

async function executeSingleStepDebug(run: ScenarioExecution, step: OrchestratorStep): Promise<boolean> {
  if (!run.active()) return false
  const vars = { ...run.variables, ...run.runtime }
  let rawUrl = interpolateString(step.url || '', vars).trim()
  if (!rawUrl) {
    if (run.visible()) message.warning(t('api_scenario.ui_step_missing_url', { name: step.name }))
    return false
  }
  if (rawUrl.startsWith('/') && run.baseUrl) {
    rawUrl = `${run.baseUrl.replace(/\/+$/, '')}${rawUrl}`
  }

  const headers: Record<string, string> = {}
  for (const [k, v] of Object.entries(step.headers || {})) {
    headers[k] = interpolateString(String(v), vars)
  }
  const params: Record<string, string> = {}
  for (const [k, v] of Object.entries(step.params || {})) {
    params[k] = interpolateString(String(v), vars)
  }
  const cookies: Record<string, string> = {}
  for (const [k, v] of Object.entries(step.cookies || {})) {
    cookies[k] = interpolateString(String(v), vars)
  }

  let bodyPayload: unknown = step.body
  if (typeof step.body === 'string') {
    bodyPayload = interpolateString(step.body, vars)
  } else if (step.body && typeof step.body === 'object') {
    const interpolatedJson = interpolateString(JSON.stringify(step.body), vars)
    try {
      bodyPayload = JSON.parse(interpolatedJson)
    } catch {
      bodyPayload = interpolatedJson
    }
  }

  const res = await caseApi.previewRequest(run.projectId, {
    method: (step.method || 'GET').toUpperCase(),
    url: rawUrl,
    headers,
    params,
    cookies,
    body_type: String(step.body_type || 'none'),
    body: bodyPayload,
    multipart: [],
    auth: { type: 'none' },
    timeout: Math.min(Math.max(Number(step.timeout || 30), 1), 60),
    env_id: run.envId,
  })
  if (!run.active()) return false

  let parsedBodyJson: unknown = null
  if (res.body) {
    try {
      parsedBodyJson = JSON.parse(res.body)
    } catch {
      parsedBodyJson = null
    }
  }

  const evalPayload = {
    duration_ms: res.duration_ms,
    status_code: res.status_code,
    body: res.body,
    body_json: parsedBodyJson,
    headers: res.headers || {},
  }

  const { allPassed, details } = evaluateStepAssertions(step, evalPayload)
  extractStepVariables(run.runtime, step, evalPayload)
  const hasExplicitAssertions = (step.assertions || []).length > 0
  const passed = hasExplicitAssertions ? allPassed : (res.status_code > 0 && res.status_code < 400)

  if (!run.visible()) return passed
  runtimeVariables.value = { ...run.runtime }
  stepDebugResults.value[step.uid] = {
    revision: run.revision,
    status_code: res.status_code,
    elapsed_ms: res.duration_ms,
    body: res.body,
    body_json: parsedBodyJson,
    headers: res.headers || {},
    passed,
    assertionDetails: details,
  }
  return passed
}

function validateExecution(run: ScenarioExecution, end: number, strict: boolean) {
  if (!hasValidDependencies(run.steps)) {
    message.warning(t('api_scenario.ui_invalid_dependencies'))
    return false
  }
  const invalid = run.steps.slice(0, end + 1).findIndex(step => !validRequestStep(step, strict))
  if (invalid < 0) return true
  message.warning(t('api_scenario.ui_invalid_plan_step', { index: invalid + 1 }))
  return false
}

async function executeScenarioSteps(run: ScenarioExecution, end: number, single = false) {
  let passedCount = 0
  let executedCount = 0
  let executionError: unknown
  const passed = new Set<number>()
  if (single) {
    // 单步调试不自动重放有副作用的前置请求，也不信任编辑前的结果。
    for (let i = 0; i < end; i++) {
      const step = run.steps[i]
      const prior = stepDebugResults.value[step.uid]
      if (prior?.passed && prior.revision === run.revision && (step.depends_on ?? []).every(d => passed.has(d))) {
        passed.add(i)
      }
    }
  }
  if (run.visible()) {
    for (const step of run.steps.slice(single ? end : 0)) delete stepDebugResults.value[step.uid]
  }
  for (let i = single ? end : 0; i <= end; i++) {
    if (!run.active()) break
    const step = run.steps[i]
    if (run.visible()) selectStep(step.uid)
    const blocked = step.disabled || (step.depends_on ?? []).some(d => !passed.has(d))
    let error = ''
    if (blocked) {
      error = t(step.disabled ? 'api_scenario.ui_step_disabled' : 'api_scenario.ui_dependency_skipped')
      if (single && run.visible()) message.warning(error)
    } else {
      executedCount++
      try {
        if (await executeSingleStepDebug(run, step)) {
          passed.add(i)
          passedCount++
        }
      } catch (err: unknown) {
        executionError ??= err
        error = extractApiError(err, t('api_scenario.ui_check_url_or_network'))
      }
    }
    if (error && run.visible()) {
      stepDebugResults.value[step.uid] = {
        revision: run.revision, skipped: blocked, passed: false, status_code: 0, elapsed_ms: 0,
        headers: {}, body: error, body_json: null, assertionDetails: [],
      }
    }
  }
  return { passedCount, executedCount, executionError }
}

async function debugCurrentStep(mode: 'single' | 'through') {
  if (!currentStep.value || !props.canModify || executionBusy.value) return
  if (!props.projectId) {
    message.warning(t('api_scenario.ui_select_project_first'))
    return
  }
  const run = captureExecution(props.projectId, mode === 'single')
  const targetIdx = currentStepIndex.value
  if (!validateExecution(run, targetIdx, false)) return
  debugging.value = true
  responsePaneCollapsed.value = false
  try {
    if (mode === 'through') {
      runtimeVariables.value = {}
      pendingSuggestions.value = null
    }
    const { passedCount, executionError } = await executeScenarioSteps(run, targetIdx, mode === 'single')
    if (executionError) throw executionError
    if (mode === 'through' && run.visible()) {
      if (passedCount === targetIdx + 1) message.success(t('api_scenario.ui_ran_to_step', { step: targetIdx + 1 }))
      else message.warning(t('api_scenario.ui_debug_incomplete'))
    }
  } catch (err: unknown) {
    if (run.visible()) {
      message.error(t('api_scenario.ui_debug_request_failed', { detail: extractApiError(err, t('api_scenario.ui_check_url_or_network')) }))
    }
  } finally {
    debugging.value = false
  }
}

function detectFieldValueType(val: unknown): UpstreamFieldItem['valueType'] {
  if (val === null) return 'null'
  if (Array.isArray(val)) return 'array'
  if (typeof val === 'object') return 'object'
  if (typeof val === 'number') return 'number'
  if (typeof val === 'boolean') return 'boolean'
  return 'string'
}

function flattenDebugJsonFields(json: unknown): Array<UpstreamFieldItem & { rawValue: unknown }> {
  if (!json || typeof json !== 'object') return []
  const result: Array<UpstreamFieldItem & { rawValue: unknown }> = []

  function walk(node: unknown, prefix: string, depth: number) {
    if (depth > 4 || result.length >= 60) return
    if (node === null || typeof node !== 'object') {
      result.push({
        path: prefix,
        rawValue: node,
        valueType: detectFieldValueType(node),
        displayValue: JSON.stringify(node),
      })
      return
    }
    if (Array.isArray(node)) {
      result.push({
        path: prefix,
        rawValue: node.length,
        valueType: 'array',
        displayValue: `Array(${node.length})`,
      })
      if (node.length > 0) {
        walk(node[0], `${prefix}[0]`, depth + 1)
      }
      return
    }
    for (const [k, v] of Object.entries(node as Record<string, unknown>)) {
      const nextPath = prefix ? `${prefix}.${k}` : `$.${k}`
      if (v !== null && typeof v === 'object') {
        result.push({
          path: nextPath,
          rawValue: v,
          valueType: Array.isArray(v) ? 'array' : 'object',
          displayValue: Array.isArray(v) ? `Array(${v.length})` : t('api_scenario.ui_object_value'),
        })
        walk(v, nextPath, depth + 1)
      } else {
        result.push({
          path: nextPath,
          rawValue: v,
          valueType: detectFieldValueType(v),
          displayValue: typeof v === 'string' ? `"${v}"` : String(v),
        })
      }
    }
  }

  walk(json, '$', 0)
  return result.filter((item) => item.path !== '$')
}

const flattenedResponseFields = computed(() => {
  return flattenDebugJsonFields(currentDebugResult.value?.body_json)
})

const upstreamReferenceSources = computed<UpstreamStepSource[]>(() => {
  const idx = currentStepIndex.value
  if (idx <= 0) return []
  return steps.value.slice(0, idx).map((s, stepIndex) => ({
    stepUid: s.uid,
    stepIndex,
    stepName: s.name || t('api_scenario.ui_step_n', { index: stepIndex + 1 }),
    fields: flattenDebugJsonFields(stepDebugResults.value[s.uid]?.body_json),
    extractions: (s.extractions || []).map((ex) => ({
      variable: String(ex.variable || ''),
      expression: String(ex.expression || ''),
    })),
  }))
})

type RefPickerTarget =
  | { kind: 'url' }
  | { kind: 'query'; index: number }
  | { kind: 'header'; index: number }
  | { kind: 'auth_bearer' }
  | { kind: 'json_field'; index: number }
  | { kind: 'assertion_expected'; index: number }

const refPickerOpen = ref(false)
const refPickerTextOnly = ref(true)
const refPickerTarget = ref<RefPickerTarget | null>(null)

function openReferencePicker(target: RefPickerTarget, textOnly = true) {
  refPickerTarget.value = target
  refPickerTextOnly.value = textOnly
  refPickerOpen.value = true
}

function handleReferencePicked(payload: RefPickPayload) {
  let token = payload.token
  if (payload.kind === 'step_field' && payload.stepUid && payload.path && payload.suggestedVarName) {
    const srcStep = steps.value.find((s) => s.uid === payload.stepUid)
    if (srcStep) {
      if (!srcStep.extractions) srcStep.extractions = []
      const existing = srcStep.extractions.find((ex) => ex.expression === payload.path)
      if (existing && existing.variable) {
        token = `{{${existing.variable}}}`
      } else {
        const varName = payload.suggestedVarName
        srcStep.extractions.push({
          variable: varName,
          type: 'jsonpath',
          expression: payload.path,
          description: t('api_scenario.ui_extract_ref_description', { name: srcStep.name }),
        })
        const rawVal = flattenDebugJsonFields(stepDebugResults.value[srcStep.uid]?.body_json)
          .find((f) => f.path === payload.path)?.rawValue
        if (rawVal !== undefined && rawVal !== null) {
          runtimeVariables.value[varName] = String(rawVal)
        }
        token = `{{${varName}}}`
        message.success(t('api_scenario.ui_extracted_token', { name: srcStep.name, token }))
      }
    }
  }

  const target = refPickerTarget.value
  if (!target || !currentStep.value) return
  if (target.kind === 'url') {
    currentStep.value.url = `${currentStep.value.url || ''}${token}`
    markDirty()
  } else if (target.kind === 'query' && queryParamRows.value[target.index]) {
    queryParamRows.value[target.index].value = `${queryParamRows.value[target.index].value || ''}${token}`
    syncQueryParamsToStep()
  } else if (target.kind === 'header' && headerRows.value[target.index]) {
    headerRows.value[target.index].value = `${headerRows.value[target.index].value || ''}${token}`
    syncHeadersToStep()
  } else if (target.kind === 'auth_bearer') {
    bearerTokenInput.value = token
  } else if (target.kind === 'json_field' && jsonFieldRows.value[target.index]) {
    jsonFieldRows.value[target.index].value = token
    syncJsonFieldsToStep()
  } else if (target.kind === 'assertion_expected' && currentStep.value.assertions?.[target.index]) {
    currentStep.value.assertions[target.index].expected = token
    markDirty()
  }
}

// 一键将响应 Token 注入后续步骤鉴权
const applyAuthModalOpen = ref(false)
const applyAuthField = ref<{ path: string; rawValue: unknown } | null>(null)
const applyAuthMode = ref<'bearer' | 'header'>('bearer')
const applyAuthHeaderName = ref('X-Auth-Token')
const applyAuthTargetUids = ref<string[]>([])
const applyAuthConflicts = ref<Record<string, 'keep' | 'replace'>>({})

function isAuthCandidatePath(path: string): boolean {
  return /(token|jwt|auth|ticket|session|access_token|secret)/i.test(path)
}

const downstreamAuthCandidates = computed(() => {
  const idx = currentStepIndex.value
  if (idx < 0) return []
  return steps.value.slice(idx + 1).map((step, offset) => ({
    uid: step.uid,
    index: idx + 1 + offset,
    name: step.name || t('api_scenario.ui_step_n', { index: idx + 2 + offset }),
    step,
  }))
})

function hasStepAuthConflict(step: OrchestratorStep): boolean {
  const headers = step.headers || {}
  const targetKey = applyAuthMode.value === 'bearer'
    ? 'authorization'
    : applyAuthHeaderName.value.trim().toLowerCase()
  return Object.keys(headers).some((k) => k.toLowerCase() === targetKey && String(headers[k] || '').trim() !== '')
}

function toggleAuthTargetUid(uid: string, checked: boolean) {
  if (checked) {
    if (!applyAuthTargetUids.value.includes(uid)) {
      applyAuthTargetUids.value = [...applyAuthTargetUids.value, uid]
    }
  } else {
    applyAuthTargetUids.value = applyAuthTargetUids.value.filter((item) => item !== uid)
  }
}

function openApplyAuthModal(field: { path: string; rawValue: unknown }) {
  applyAuthField.value = field
  applyAuthMode.value = 'bearer'
  applyAuthHeaderName.value = 'X-Auth-Token'
  applyAuthTargetUids.value = downstreamAuthCandidates.value.map((c) => c.uid)
  applyAuthConflicts.value = {}
  applyAuthModalOpen.value = true
}

function confirmApplyAuthToDownstream() {
  if (!currentStep.value || !applyAuthField.value) return
  if (!applyAuthTargetUids.value.length) {
    message.warning(t('api_scenario.ui_choose_later_steps'))
    return
  }
  if (applyAuthMode.value === 'header' && !applyAuthHeaderName.value.trim()) {
    message.warning(t('api_scenario.ui_enter_custom_header_name'))
    return
  }

  const targets = downstreamAuthCandidates.value.filter((c) => applyAuthTargetUids.value.includes(c.uid))
  if (targets.some((c) => hasStepAuthConflict(c.step) && !applyAuthConflicts.value[c.uid])) {
    message.warning(t('api_scenario.ui_auth_conflict_choose'))
    return
  }

  if (!currentStep.value.extractions) currentStep.value.extractions = []
  let varName = currentStep.value.extractions.find((ex) => ex.expression === applyAuthField.value?.path)?.variable || ''
  if (!varName) {
    varName = applyAuthField.value.path.split('.').pop()?.replace(/\[\d+\]/g, '') || 'auth_token'
    currentStep.value.extractions.push({
      variable: varName,
      type: 'jsonpath',
      expression: applyAuthField.value.path,
      description: t('api_scenario.ui_auto_extract_credential'),
    })
  }
  if (applyAuthField.value.rawValue !== undefined && applyAuthField.value.rawValue !== null) {
    runtimeVariables.value[varName] = String(applyAuthField.value.rawValue)
  }

  const headerName = applyAuthMode.value === 'bearer' ? 'Authorization' : applyAuthHeaderName.value.trim()
  const headerValue = applyAuthMode.value === 'bearer' ? `Bearer {{${varName}}}` : `{{${varName}}}`
  let appliedCount = 0

  for (const cand of targets) {
    if (hasStepAuthConflict(cand.step) && applyAuthConflicts.value[cand.uid] === 'keep') {
      continue
    }
    const nextHeaders = { ...(cand.step.headers || {}) }
    for (const k of Object.keys(nextHeaders)) {
      if (k.toLowerCase() === headerName.toLowerCase()) delete nextHeaders[k]
    }
    nextHeaders[headerName] = headerValue
    cand.step.headers = nextHeaders
    appliedCount += 1
  }

  markDirty()
  applyAuthModalOpen.value = false
  message.success(t('api_scenario.ui_injected_auth', { count: appliedCount, header: headerName, var: varName }))
}

const formattedResponseBody = computed(() => {
  const res = currentDebugResult.value
  if (!res) return ''
  if (res.body_json && typeof res.body_json === 'object') {
    return JSON.stringify(res.body_json, null, 2)
  }
  return res.body || ''
})

// 单步 AI 校验建议弹窗 + 复选审阅 + 一键撤销
const aiSuggestModalOpen = ref(false)
const aiBusinessGoal = ref('')
const selectedSingleAssertionIdxs = ref<number[]>([])
const selectedSingleExtractionIdxs = ref<number[]>([])

const hasUndoableSingleAiForCurrentStep = computed(
  () => Boolean(currentStep.value && lastAppliedAiSnapshot.value?.stepUid === currentStep.value.uid),
)

function toggleIdxSelection(list: number[], idx: number, checked: boolean) {
  const pos = list.indexOf(idx)
  if (checked && pos < 0) list.push(idx)
  if (!checked && pos >= 0) list.splice(pos, 1)
}

function openSingleAiSuggestModal() {
  if (!currentStep.value || !currentDebugResult.value) return
  aiSuggestModalOpen.value = true
  void requestSuggestions()
}

async function requestSuggestions() {
  const step = currentStep.value
  const response = currentDebugResult.value
  if (!step || !response) return
  const signature = suggestionSignature(step)
  suggestionLoading.value = true
  pendingSuggestions.value = null
  try {
    const stepIdx = currentStepIndex.value
    const downstreamPaths = collectDownstreamReferencedPaths(step, stepIdx)
    const result = await caseApi.suggestAssertions({
      project_id: props.projectId,
      method: (step.method || 'GET').toUpperCase(),
      url: step.url || '',
      status_code: response.status_code,
      response_body: response.body_json ?? response.body,
      response_headers: response.headers,
      existing_assertions: (step.assertions || []) as Array<Record<string, unknown>>,
      existing_extractions: (step.extractions || []) as Array<Record<string, unknown>>,
      business_goal: aiBusinessGoal.value.trim() || undefined,
      downstream_referenced_paths: downstreamPaths,
    })
    if (currentStep.value?.uid !== step.uid || currentDebugResult.value !== response
      || suggestionSignature(step) !== signature) return
    pendingSuggestions.value = { stepUid: step.uid, response, signature, result }
    selectedSingleAssertionIdxs.value = result.assertions.map((_, i) => i)
    selectedSingleExtractionIdxs.value = result.extractions.map((_, i) => i)
    if (result.filtered_count && result.filtered_reasons?.length) {
      message.info(t('api_scenario.ui_filtered_invalid_suggestions', { count: result.filtered_count }))
    }
  } catch (error: unknown) {
    message.error(t('api_scenario.ui_generate_failed', { detail: extractApiError(error, t('api_scenario.ui_try_later')) }))
  } finally {
    suggestionLoading.value = false
  }
}

function assertionItemFingerprint(a: { target: string; expression?: string; operator: string; expected?: unknown }): string {
  return JSON.stringify([a.target, a.expression || '', a.operator, String(a.expected ?? '')])
}

async function applySuggestions() {
  const step = currentStep.value
  const response = currentDebugResult.value
  const pending = pendingSuggestions.value
  if (!step || !response || !pending || !suggestionsCurrent.value) return

  if (!step.assertions) step.assertions = []
  if (!step.extractions) step.extractions = []
  const addedAssertions: string[] = []
  const addedExtractions: string[] = []

  const assertionIndices = selectedSingleAssertionIdxs.value.length
    ? selectedSingleAssertionIdxs.value
    : pending.result.assertions.map((_, i) => i)
  for (const idx of assertionIndices) {
    const item = pending.result.assertions[idx]
    if (!item) continue
    const operator = item.operator === 'exists' ? 'not_empty' : item.operator
    if (!['eq', 'ne', 'contains', 'not_empty'].includes(operator)) continue
    const target = item.target === 'status_code' ? 'status_code'
      : item.target === 'header' ? 'response_header'
        : item.target === 'body' && item.expression ? 'jsonpath'
          : item.target === 'body' && operator === 'contains' ? 'body_contains' : null
    if (!target) continue
    const expression = target === 'status_code' || target === 'body_contains' ? '' : item.expression
    const candidate = { target, operator, expression, expected: item.expected, description: item.description }
    const fp = assertionItemFingerprint(candidate)
    if (step.assertions.some((existing) => assertionItemFingerprint(existing) === fp)) continue
    step.assertions.push(candidate)
    addedAssertions.push(fp)
  }

  const extractionIndices = selectedSingleExtractionIdxs.value.length
    ? selectedSingleExtractionIdxs.value
    : pending.result.extractions.map((_, i) => i)
  for (const idx of extractionIndices) {
    const item = pending.result.extractions[idx]
    if (!item || (item.type !== 'jsonpath' && item.type !== 'header' && item.type !== 'regex')) continue
    if (step.extractions.some((existing) => existing.variable === item.variable
      || (existing.type === item.type && existing.expression === item.expression))) continue
    step.extractions.push({ variable: item.variable, type: item.type, expression: item.expression, description: item.description })
    addedExtractions.push(`${item.variable}::${item.expression}`)
  }

  pendingSuggestions.value = null
  aiSuggestModalOpen.value = false
  if (!addedAssertions.length && !addedExtractions.length) {
    message.info(t('api_scenario.ui_suggestions_exist'))
    return
  }
  lastAppliedAiSnapshot.value = {
    stepUid: step.uid,
    addedAssertionFingerprints: addedAssertions,
    addedExtractionKeys: addedExtractions,
  }
  markDirty()
  await recheckCurrentStepAssertions()
  inspectorMainTab.value = 'assertions'
}

async function undoLastSingleAiSuggestions() {
  const snap = lastAppliedAiSnapshot.value
  const step = currentStep.value
  if (!snap || !step || snap.stepUid !== step.uid) return
  const fpSet = new Set(snap.addedAssertionFingerprints)
  const extSet = new Set(snap.addedExtractionKeys)
  step.assertions = (step.assertions || []).filter((a) => !fpSet.has(assertionItemFingerprint(a)))
  step.extractions = (step.extractions || []).filter((ex) => !extSet.has(`${ex.variable}::${ex.expression}`))
  lastAppliedAiSnapshot.value = null
  markDirty()
  if (currentDebugResult.value) {
    await recheckCurrentStepAssertions()
  }
  message.success(t('api_scenario.ui_undo_ai'))
}

function quickAddAssertionFromField(field: { path: string; rawValue: unknown }) {
  if (!currentStep.value) return
  if (!currentStep.value.assertions) currentStep.value.assertions = []
  currentStep.value.assertions.push({
    target: 'jsonpath',
    expression: field.path,
    operator: 'eq',
    expected: field.rawValue === null || field.rawValue === undefined ? '' : String(field.rawValue),
  })
  inspectorMainTab.value = 'assertions'
  markDirty()
  message.success(t('api_scenario.ui_assertion_added', { path: field.path }))
}

function quickAddExtractionFromField(field: { path: string; rawValue: unknown }) {
  if (!currentStep.value) return
  if (!currentStep.value.extractions) currentStep.value.extractions = []
  const varName = field.path.split('.').pop()?.replace(/\[\d+\]/g, '') || 'extracted_var'
  currentStep.value.extractions.push({
    variable: varName,
    type: 'jsonpath',
    expression: field.path,
  })
  if (field.rawValue !== undefined && field.rawValue !== null) {
    runtimeVariables.value[varName] = String(field.rawValue)
  }
  inspectorMainTab.value = 'extractions'
  markDirty()
  message.success(t('api_scenario.ui_extracted_variable', { var: varName, path: field.path }))
}

async function handleSaveScenario(silent = false): Promise<number | null> {
  if (saving.value || !props.canModify || (!silent && (runningScenario.value || debugging.value))) return null
  const expectedProjectId = props.projectId
  const editor = editorEpoch
  const revision = editRevision
  const current = () => props.projectId === expectedProjectId && editor === editorEpoch && props.canModify
  if (!expectedProjectId) {
    message.warning(t('api_scenario.ui_select_project'))
    return null
  }
  if (!scenarioName.value.trim()) {
    message.warning(t('api_scenario.ui_enter_scenario_name'))
    return null
  }
  if (!steps.value.length) {
    message.warning(t('api_scenario.ui_add_one_step'))
    return null
  }

  if (!hasValidDependencies(steps.value)) {
    message.warning(t('api_scenario.ui_invalid_dependencies'))
    return null
  }
  saving.value = true
  try {
    const savedSteps: OrchestratorStep[] = JSON.parse(JSON.stringify(steps.value))
    const serializedSteps = savedSteps.map((s, idx) => ({
      uid: s.uid,
      name: s.name || t('api_scenario.ui_step_n', { index: idx + 1 }),
      method: (s.method || 'GET').toUpperCase(),
      url: s.url || '/',
      headers: s.headers || {},
      params: s.params || {},
      cookies: s.cookies || {},
      body_type: s.body_type || 'none',
      body: s.body ?? '',
      assertions: s.assertions || [],
      extractions: s.extractions || [],
      depends_on: s.depends_on ?? [],
      ...(s.disabled ? { disabled: true } : {}),
      ...(s.require_assertions ? { require_assertions: true } : {}),
      timeout: Math.min(Math.max(Number(s.timeout || 30), 1), 60),
      retry_count: s.retry_count ?? 0,
      sourceCaseId: s.sourceCaseId,
      sourceCaseFingerprint: s.sourceCaseFingerprint,
      ...(s.sourceSnapshot ? { sourceSnapshot: s.sourceSnapshot } : {}),
      ...(s.overriddenFields ? { overriddenFields: s.overriddenFields } : {}),
    }))

    const payload = {
      project_id: expectedProjectId,
      module_id: props.moduleId,
      name: scenarioName.value.trim(),
      description: scenarioDescription.value.trim(),
      env_id: selectedEnvId.value ?? null,
      ...(editingCaseId.value && editingScenarioVersion.value ? { version: editingScenarioVersion.value } : {}),
      steps: serializedSteps,
    }

    const id = editingCaseId.value
    const saved = id ? await apiScenarioApi.update(id, payload) : await apiScenarioApi.create(payload)
    if (!current()) {
      if (props.projectId === expectedProjectId) emit('refreshScenarios')
      return null
    }
    editingCaseId.value = saved.id
    editingScenarioVersion.value = saved.version ?? (id ? editingScenarioVersion.value : 1)
    isDirty.value = revision !== editRevision
    saveDraftToStorage()
    if (isDirty.value) {
      emit('refreshScenarios')
      return null
    }
    // 已保存的版本尚未执行。不能重置 editorEpoch，否则运行前自动保存会取消本次执行。
    clearDebugResults()
    if (!silent) {
      message.success(id ? t('api_scenario.ui_saved_scenarios') : t('api_scenario.ui_saved_scenarios_code', { code: saved.scenario_code }))
    }
    emit('saved', saved.id, () => current() && revision === editRevision)
    return saved.id
  } catch (err: unknown) {
    if (current()) {
      message.error(t('api_scenario.ui_save_failed', { detail: extractApiError(err, t('api_scenario.ui_check_input')) }))
    }
    return null
  } finally {
    saving.value = false
  }
}

async function handleRunScenario() {
  if (!steps.value.length || !props.canModify || executionBusy.value) return
  if (!props.projectId) {
    message.warning(t('api_scenario.ui_select_project_first'))
    return
  }

  resetExecutionState()
  const run = captureExecution(props.projectId)
  if (!validateExecution(run, run.steps.length - 1, true)) return
  runningScenario.value = true
  const startedAt = performance.now()
  try {
    let scenarioId = editingCaseId.value
    if (!scenarioId || isDirty.value) {
      scenarioId = await handleSaveScenario(true)
      // 等待保存时若已经换了编辑对象，尚未开始的执行直接取消。
      if (!scenarioId || !run.visible()) return
    }
    const version = editingScenarioVersion.value
    const { passedCount, executedCount, executionError } = await executeScenarioSteps(run, run.steps.length - 1)

    if (!run.active()) return
    const durationMs = Math.round(performance.now() - startedAt)
    const allPassed = executedCount > 0 && passedCount === executedCount
    // 只回写一次。版本冲突等持久化异常不能把原本通过的执行改报为失败。
    await apiScenarioApi.recordRun(scenarioId, {
      status: !executedCount ? 'skipped' : allPassed ? 'passed' : 'failed',
      duration_ms: durationMs,
      version,
    })
    if (!run.active()) return
    emit('refreshScenarios')
    if (!run.visible()) return
    if (executionError) throw executionError
    const summary = { passed: passedCount, total: executedCount, duration: durationMs }
    if (!executedCount) {
      message.info(t('api_scenario.ui_all_steps_skipped'))
    } else if (allPassed) {
      message.success(t('api_scenario.ui_run_all_passed', summary))
    } else {
      message.warning(t('api_scenario.ui_run_completed', summary))
    }
  } catch (err: unknown) {
    if (run.visible()) message.error(t('api_scenario.ui_run_failed', { detail: extractApiError(err, t('api_scenario.ui_try_later')) }))
  } finally {
    runningScenario.value = false
  }
}

function handleMoreMenu({ key }: { key: string | number }) {
  const keyStr = String(key)
  if (keyStr.startsWith('tpl:')) {
    applyScenarioTemplate(keyStr.slice(4))
    return
  }
  if (key === 'load_scenario') {
    loadScenarioModalOpen.value = true
  } else if (key === 'new_scenario') {
    resetExecutionState()
    editingCaseId.value = null
    editingScenarioVersion.value = undefined
    scenarioName.value = t('api_scenario.ui_new_api_scenario')
    scenarioDescription.value = ''
    steps.value = []
    addBlankStep()
    isDirty.value = false
    saveDraftToStorage()
    message.success(t('api_scenario.ui_new_blank_scenario_done'))
  } else if (key === 'clear_debug') {
    editRevision++
    clearDebugResults()
    message.info(t('api_scenario.ui_debug_cleared'))
  }
}

const dagDrawerOpen = ref(false)
const validatingDag = ref(false)
const dagValidationError = ref('')
const dagResult = ref<{ valid: boolean; total_nodes: number; execution_order: string[] } | null>(null)
const dataflowResult = ref<{
  valid: boolean
  total_variables: number
  missing_variable_count: number
  reverse_reference_count: number
  unused_variable_count: number
  missing_variables: Array<Record<string, unknown>>
  reverse_references: Array<Record<string, unknown>>
  unused_variables: Array<Record<string, unknown>>
} | null>(null)

const debugDrawerOpen = ref(false)
const debugBusy = ref(false)
const debugSession = ref<WorkflowDebugSnapshot | null>(null)
const debugBreakpoints = ref<string[]>([])
const debugWatchersText = ref('')

const debugNodeOptions = computed(() =>
  steps.value.map((step, idx) => ({
    label: `${idx + 1}. ${step.name || t('api_scenario.ui_step_n', { index: idx + 1 })}`,
    value: `step_${idx + 1}`,
  })),
)

function normalizeScenarioNodeUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim()
  if (!trimmed) return ''
  if (/^https?:\/\//i.test(trimmed) || trimmed.includes('{{base_url}}')) {
    return trimmed
  }
  const base = selectedEnvBaseUrl.value.trim().replace(/\/+$/, '')
  if (base && trimmed.startsWith('/')) {
    return `${base}${trimmed}`
  }
  return trimmed
}

function normalizeScenarioNodeBody(step: OrchestratorStep): unknown {
  if (step.body === undefined || step.body === null) return null
  if (step.body_type === 'json' && typeof step.body === 'string') {
    const trimmed = step.body.trim()
    if (!trimmed) return null
    try {
      return JSON.parse(trimmed)
    } catch {
      return step.body
    }
  }
  return step.body
}

function buildScenarioDagNodes() {
  if (!hasValidDependencies(steps.value)) throw new Error(t('api_scenario.ui_invalid_dependencies'))
  return steps.value.map((step, idx) => {
    const id = `step_${idx + 1}`
    const dependsOn = (step.depends_on ?? []).map(d => 'step_' + (d + 1))
    const extractions: Record<string, string> = {}
    for (const ex of step.extractions || []) {
      const varName = ex.variable?.trim()
      if (varName) {
        extractions[varName] = ex.expression?.trim() || '$'
      }
    }
    return {
      id,
      name: step.name || t('api_scenario.ui_step_n', { index: idx + 1 }),
      type: 'http',
      depends_on: dependsOn,
      config: {
        method: step.method || 'GET',
        url: normalizeScenarioNodeUrl(step.url || ''),
        headers: step.headers || {},
        params: step.params || {},
        body: normalizeScenarioNodeBody(step),
        extractions,
        assertions: step.assertions || [],
      },
    }
  })
}

function buildInitialScenarioContext() {
  const ctx: Record<string, unknown> = {}
  for (const ev of nonSecretEnvVariables.value) {
    if (ev.key) ctx[ev.key] = ev.value
  }
  if (!ctx.base_url && selectedEnvBaseUrl.value) {
    ctx.base_url = selectedEnvBaseUrl.value
  }
  Object.assign(ctx, runtimeVariables.value)
  return ctx
}

async function releaseActiveDebugSession(silent = true) {
  const sid = debugSession.value?.session_id
  debugSession.value = null
  if (!sid) return
  try {
    await apiScenarioApi.stopDebug(sid)
  } catch (err: unknown) {
    if (!silent) {
      message.error(extractApiError(err, t('api_scenario.ui_stop_debug_failed')))
    }
  }
}

watch(debugDrawerOpen, (open) => {
  if (!open && debugSession.value) {
    void releaseActiveDebugSession(true)
  }
})

watch(
  () => [props.projectId, props.scenarios?.length ?? 0] as const,
  ([nextProjectId], [prevProjectId]) => {
    if (nextProjectId !== prevProjectId && debugSession.value) {
      void releaseActiveDebugSession(true)
    }
  },
)

const precheckingScenario = ref(false)
const recheckingAssertions = ref(false)
const batchSuggestLoading = ref(false)
const apiDebugSessionId = ref<string | null>(null)

function isStepSyncStale(uid: string): boolean {
  const status = stepSyncDiffs.value[uid]?.sync_status
  return status === 'stale_auto_syncable' || status === 'conflict'
}

async function refreshStepSyncStatuses() {
  if (typeof apiScenarioApi?.previewSourceCaseSync !== 'function') return
  const linkedSteps = steps.value.filter((s) => typeof s.sourceCaseId === 'number')
  if (!linkedSteps.length) {
    stepSyncDiffs.value = {}
    return
  }
  const seq = ++stepSyncSeq
  const nextDiffs: Record<string, StepSyncPreviewOut> = {}
  await Promise.all(
    linkedSteps.map(async (step) => {
      try {
        const diff = await apiScenarioApi.previewSourceCaseSync(step.sourceCaseId as number, { step })
        nextDiffs[step.uid] = diff
      } catch {
        // Skip silently when source case is deleted or inaccessible
      }
    }),
  )
  if (seq === stepSyncSeq) {
    stepSyncDiffs.value = nextDiffs
  }
}

async function openStepSyncModal(step: OrchestratorStep) {
  if (!step.sourceCaseId || typeof apiScenarioApi?.previewSourceCaseSync !== 'function') return
  try {
    const diff = await apiScenarioApi.previewSourceCaseSync(step.sourceCaseId, { step })
    stepSyncDiffs.value = { ...stepSyncDiffs.value, [step.uid]: diff }
    stepSyncTargetUid.value = step.uid
    stepSyncPreview.value = diff
    stepSyncChoices.value = {}
    stepSyncModalOpen.value = true
  } catch (err: unknown) {
    message.error(extractApiError(err, t('api_scenario.ui_sync_compare_failed')))
  }
}

function formatDiffVal(val: unknown): string {
  if (val === undefined || val === null || val === '') return t('api_scenario.ui_empty_value')
  if (typeof val === 'string') return val
  return JSON.stringify(val, null, 2)
}

function applyFieldToStep(step: OrchestratorStep, field: string, value: unknown) {
  if (field === 'method') step.method = String(value || 'GET').toUpperCase()
  else if (field === 'url') step.url = String(value || '')
  else if (field === 'headers' && value && typeof value === 'object') step.headers = { ...(value as Record<string, string>) }
  else if (field === 'params' && value && typeof value === 'object') step.params = { ...(value as Record<string, string>) }
  else if (field === 'body_type') step.body_type = String(value || 'none') as OrchestratorStep['body_type']
  else if (field === 'body') step.body = value
  else if (field === 'assertions' && Array.isArray(value)) step.assertions = value.map((a) => normalizeAssertionForOrchestrator(a as Record<string, unknown>))
  else if (field === 'extractions' && Array.isArray(value)) step.extractions = [...value]
}

function confirmStepSync() {
  const preview = stepSyncPreview.value
  const targetStep = steps.value.find((s) => s.uid === stepSyncTargetUid.value)
  if (!preview || !targetStep) return
  if (preview.conflicts.some((c) => !stepSyncChoices.value[c.field])) {
    message.warning(t('api_scenario.ui_sync_conflict_fields'))
    return
  }
  stepSyncApplying.value = true
  try {
    for (const upd of preview.auto_updates) {
      applyFieldToStep(targetStep, upd.field, upd.latest)
    }
    const nextOverridden = new Set(targetStep.overriddenFields || preview.overridden_fields || [])
    for (const conf of preview.conflicts) {
      if (stepSyncChoices.value[conf.field] === 'use_latest') {
        applyFieldToStep(targetStep, conf.field, conf.latest)
        nextOverridden.delete(conf.field)
      } else {
        nextOverridden.add(conf.field)
      }
    }
    targetStep.sourceCaseFingerprint = preview.latest_fingerprint
    targetStep.overriddenFields = [...nextOverridden]
    if (currentStep.value?.uid === targetStep.uid) {
      loadStepIntoEditor(targetStep)
    }
    stepSyncDiffs.value = {
      ...stepSyncDiffs.value,
      [targetStep.uid]: {
        ...preview,
        sync_status: 'up_to_date',
        auto_updates: [],
        conflicts: [],
        overridden_fields: targetStep.overriddenFields,
      },
    }
    markDirty()
    stepSyncModalOpen.value = false
    message.success(t('api_scenario.ui_sync_applied'))
  } finally {
    stepSyncApplying.value = false
  }
}

function locatePrecheckIssue(issue: {
  step_uid?: string | null
  step_index?: number | null
  section: string
}) {
  const target = issue.step_uid
    ? steps.value.find((s) => s.uid === issue.step_uid)
    : issue.step_index != null
      ? steps.value[issue.step_index]
      : null
  if (target) {
    selectStep(target.uid)
  }
  if (issue.section === 'assertions') inspectorMainTab.value = 'assertions'
  else if (issue.section === 'extractions') inspectorMainTab.value = 'extractions'
  else {
    inspectorMainTab.value = 'request'
    if (['params', 'body', 'headers', 'auth', 'advanced'].includes(issue.section)) {
      requestSubTab.value = issue.section as 'params' | 'body' | 'headers' | 'auth' | 'advanced'
    }
  }
}
const DYNAMIC_FIELD_WARN_RE = /(?:^|[._-])(?:id|uuid|guid|token|jwt|nonce|timestamp|ts|created.?at|updated.?at|expire|trace.?id|request.?id|order.?no|trade.?no)$|(?:Id|ID|Token|Timestamp)$/

function isDynamicAssertionItem(item: ApiAssertionItem): boolean {
  if (item.target !== 'jsonpath' || (item.operator !== 'eq' && item.operator !== 'contains')) return false
  const expr = String(item.expression || '').replace(/\[\d+\]$/, '')
  const leaf = expr.split('.').pop()?.replace(/^\$/, '') || ''
  return Boolean(leaf && DYNAMIC_FIELD_WARN_RE.test(leaf))
}

function convertAssertionToNotEmpty(item: ApiAssertionItem) {
  item.operator = 'not_empty'
  item.expected = ''
  markDirty()
}

function collectDownstreamReferencedPaths(step: OrchestratorStep, stepIdx: number): string[] {
  if (stepIdx < 0) return []
  const laterBlob = JSON.stringify(steps.value.slice(stepIdx + 1))
  return (step.extractions || [])
    .filter((ex) => ex.variable && ex.expression && laterBlob.includes(`{{${ex.variable}}}`))
    .map((ex) => ex.expression)
}

function buildScenarioDebugStepsPayload(): Array<Record<string, unknown>> {
  return steps.value.map((step, idx) => ({
    depends_on: step.depends_on ?? [],
    require_assertions: Boolean(step.require_assertions),
    ...(step.disabled ? { disabled: true } : {}),
    uid: step.uid,
    name: step.name || t('api_scenario.ui_step_n', { index: idx + 1 }),
    method: step.method || 'GET',
    url: normalizeScenarioNodeUrl(step.url || ''),
    headers: step.headers || {},
    params: step.params || {},
    cookies: step.cookies || {},
    body_type: step.body_type || 'none',
    body: normalizeScenarioNodeBody(step),
    assertions: step.assertions || [],
    extractions: step.extractions || [],
    timeout: step.timeout ?? 30,
    retry_count: step.retry_count ?? 0,
  }))
}

async function handlePrecheckScenario() {
  if (!steps.value.length || !props.projectId) return
  precheckingScenario.value = true
  try {
    const res = await apiScenarioApi.precheck({
      project_id: props.projectId,
      env_id: selectedEnvId.value,
      mode: 'run',
      steps: buildScenarioDebugStepsPayload(),
      extra_vars: buildInitialScenarioContext(),
    })
    if (res.valid) {
      precheckIssues.value = []
      message.success(t('api_scenario.ui_precheck_passed'))
    } else {
      precheckIssues.value = res.issues || []
      const first = res.issues[0]
      if (first) locatePrecheckIssue(first)
      message.warning(t('api_scenario.ui_precheck_issues', { count: res.issues.length, first: first?.message || t('api_scenario.ui_check_step_config') }))
    }
  } catch (err: unknown) {
    message.error(extractApiError(err, t('api_scenario.ui_precheck_failed')))
  } finally {
    precheckingScenario.value = false
  }
}

async function recheckCurrentStepAssertions() {
  const step = currentStep.value
  const response = currentDebugResult.value
  if (!step || !response) return
  recheckingAssertions.value = true
  try {
    if (apiDebugSessionId.value && typeof apiScenarioApi.recheckDebugAssertions === 'function') {
      const res = await apiScenarioApi.recheckDebugAssertions(apiDebugSessionId.value, {
        steps: buildScenarioDebugStepsPayload(),
        target_step_uid: step.uid,
        extra_vars: buildInitialScenarioContext(),
      })
      const stepRes = res.step_result as { status?: string; assertions?: Array<{ passed: boolean; message?: string }> }
      response.passed = stepRes.status === 'passed'
      if (Array.isArray(stepRes.assertions)) {
        response.assertionDetails = stepRes.assertions.map((a) => ({
          label: a.message || 'assertion',
          passed: Boolean(a.passed),
          actual: a.message || '',
        }))
      }
      message.success(stepRes.status === 'unchecked' ? t('api_scenario.ui_recheck_unchecked') : t('api_scenario.ui_recheck_done_cached'))
      return
    }
    const { allPassed, details } = evaluateStepAssertions(step, response)
    response.assertionDetails = details
    response.passed = (step.assertions || []).length > 0 ? allPassed : false
    message.success((step.assertions || []).length > 0 ? t('api_scenario.ui_recheck_done_current_cached') : t('api_scenario.ui_step_unchecked'))
  } catch (err: unknown) {
    message.error(extractApiError(err, t('api_scenario.ui_recheck_failed')))
  } finally {
    recheckingAssertions.value = false
  }
}

// AI 批量校验分组审阅抽屉状态
const batchAiDrawerOpen = ref(false)
const batchAiPhase = ref<'idle' | 'running' | 'generating' | 'review' | 'done'>('idle')
const batchAiItems = ref<AIScenarioBatchStepSuggestion[]>([])
const batchChosenAssertions = ref<Record<string, number[]>>({})
const batchChosenExtractions = ref<Record<string, number[]>>({})
const batchApplyOutcome = ref<{ addedTotal: number; recheckedSteps: number; failedStepName?: string } | null>(null)

const batchSelectedTotal = computed(() =>
  batchAiItems.value.reduce(
    (sum, item) =>
      sum
      + (batchChosenAssertions.value[item.step_uid]?.length || 0)
      + (batchChosenExtractions.value[item.step_uid]?.length || 0),
    0,
  ),
)

function isBatchStepAllSelected(item: AIScenarioBatchStepSuggestion): boolean {
  const aLen = batchChosenAssertions.value[item.step_uid]?.length || 0
  const eLen = batchChosenExtractions.value[item.step_uid]?.length || 0
  return aLen === item.assertions.length && eLen === item.extractions.length && aLen + eLen > 0
}

function toggleAllBatchForStep(item: AIScenarioBatchStepSuggestion) {
  const uid = item.step_uid
  if (isBatchStepAllSelected(item)) {
    batchChosenAssertions.value = { ...batchChosenAssertions.value, [uid]: [] }
    batchChosenExtractions.value = { ...batchChosenExtractions.value, [uid]: [] }
  } else {
    batchChosenAssertions.value = { ...batchChosenAssertions.value, [uid]: item.assertions.map((_, i) => i) }
    batchChosenExtractions.value = { ...batchChosenExtractions.value, [uid]: item.extractions.map((_, i) => i) }
  }
}

function toggleBatchChoice(mapObj: Record<string, number[]>, uid: string, idx: number, checked: boolean) {
  const cur = [...(mapObj[uid] || [])]
  const pos = cur.indexOf(idx)
  if (checked && pos < 0) cur.push(idx)
  if (!checked && pos >= 0) cur.splice(pos, 1)
  mapObj[uid] = cur
}

async function runBatchAiSuggest() {
  const expectedProjectId = props.projectId
  if (!steps.value.length || !props.canModify || !expectedProjectId || batchSuggestLoading.value) return
  const editor = editorEpoch
  const revision = editRevision
  const results = stepDebugResults.value
  const current = () => props.projectId === expectedProjectId && props.canModify && editor === editorEpoch
    && revision === editRevision && results === stepDebugResults.value
  batchSuggestLoading.value = true
  batchAiDrawerOpen.value = true
  batchAiPhase.value = 'running'
  batchAiItems.value = []
  batchApplyOutcome.value = null
  try {
    if (apiDebugSessionId.value && typeof apiScenarioApi.deleteDebugSession === 'function') {
      await apiScenarioApi.deleteDebugSession(apiDebugSessionId.value).catch(() => undefined)
      if (!current()) return
      apiDebugSessionId.value = null
    }
    const created = await apiScenarioApi.createDebugSession({
      project_id: expectedProjectId,
      editor_id: `scenario-${editingCaseId.value ?? 'draft'}`,
      env_id: selectedEnvId.value,
    })
    if (!current()) {
      if (typeof apiScenarioApi.deleteDebugSession === 'function') {
        void apiScenarioApi.deleteDebugSession(created.session_id).catch(() => undefined)
      }
      return
    }
    apiDebugSessionId.value = created.session_id
    const debugSteps = buildScenarioDebugStepsPayload()
    const execRes = await apiScenarioApi.executeDebugSession(created.session_id, {
      steps: debugSteps,
      mode: 'collect',
      extra_vars: buildInitialScenarioContext(),
    })
    if (!current()) return
    for (const stepRes of execRes.executed || []) {
      const uid = String(stepRes.step_uid || '')
      const resp = stepRes.response as Record<string, unknown> | null | undefined
      if (uid && resp) {
        const bodyVal = resp.body
        stepDebugResults.value[uid] = {
          status_code: Number(resp.status_code || 0),
          elapsed_ms: Number(resp.duration_ms || 0),
          body: typeof bodyVal === 'string' ? bodyVal : JSON.stringify(bodyVal ?? '', null, 2),
          body_json: typeof bodyVal === 'object' ? bodyVal : null,
          headers: (resp.headers as Record<string, string>) || {},
          passed: stepRes.status === 'passed',
          assertionDetails: [],
        }
      }
    }
    batchAiPhase.value = 'generating'
    const batch = await caseApi.suggestScenarioAssertions({
      project_id: expectedProjectId,
      debug_session_id: created.session_id,
      steps: debugSteps,
    })
    if (!current()) return
    batchAiItems.value = batch.items || []
    const nextA: Record<string, number[]> = {}
    const nextE: Record<string, number[]> = {}
    for (const item of batchAiItems.value) {
      nextA[item.step_uid] = item.assertions.map((_, i) => i)
      nextE[item.step_uid] = item.extractions.map((_, i) => i)
    }
    batchChosenAssertions.value = nextA
    batchChosenExtractions.value = nextE
    batchAiPhase.value = 'review'
  } catch (err: unknown) {
    if (!current()) return
    batchAiPhase.value = 'review'
    message.error(extractApiError(err, t('api_scenario.ui_batch_generate_failed')))
  } finally {
    if (!current()) batchAiDrawerOpen.value = false
    batchSuggestLoading.value = false
  }
}

async function applyBatchReviewedSuggestions() {
  if (!batchAiItems.value.length) return
  batchSuggestLoading.value = true
  try {
    let addedTotal = 0
    const snapshotList: Array<{
      stepUid: string
      addedAssertionFingerprints: string[]
      addedExtractionKeys: string[]
    }> = []

    for (const item of batchAiItems.value) {
      const targetStep = steps.value.find((s) => s.uid === item.step_uid)
      if (!targetStep) continue
      if (!targetStep.assertions) targetStep.assertions = []
      if (!targetStep.extractions) targetStep.extractions = []
      const addedAssertions: string[] = []
      const addedExtractions: string[] = []

      for (const aIdx of batchChosenAssertions.value[item.step_uid] || []) {
        const a = item.assertions[aIdx]
        if (!a) continue
        const operator = a.operator === 'exists' ? 'not_empty' : a.operator
        const target = a.target === 'status_code'
          ? 'status_code'
          : a.target === 'header'
            ? 'response_header'
            : a.target === 'body' && a.expression
              ? 'jsonpath'
              : a.target === 'body' && operator === 'contains'
                ? 'body_contains'
                : null
        if (!target) continue
        const expression = target === 'status_code' || target === 'body_contains' ? '' : a.expression
        const candidate = { target, operator, expression, expected: a.expected, description: a.description }
        const fp = assertionItemFingerprint(candidate)
        if (targetStep.assertions.some((ex) => assertionItemFingerprint(ex) === fp)) continue
        targetStep.assertions.push(candidate)
        addedAssertions.push(fp)
        addedTotal += 1
      }

      for (const eIdx of batchChosenExtractions.value[item.step_uid] || []) {
        const ex = item.extractions[eIdx]
        if (!ex || (ex.type !== 'jsonpath' && ex.type !== 'header' && ex.type !== 'regex')) continue
        if (targetStep.extractions.some((cur) => cur.variable === ex.variable || (cur.type === ex.type && cur.expression === ex.expression))) continue
        targetStep.extractions.push({ variable: ex.variable, type: ex.type, expression: ex.expression, description: ex.description })
        addedExtractions.push(`${ex.variable}::${ex.expression}`)
        addedTotal += 1
      }

      if (addedAssertions.length || addedExtractions.length) {
        snapshotList.push({
          stepUid: targetStep.uid,
          addedAssertionFingerprints: addedAssertions,
          addedExtractionKeys: addedExtractions,
        })
      }
    }

    let recheckedSteps = 0
    let failedStepName: string | undefined
    if (addedTotal > 0) {
      markDirty()
      lastBatchAppliedSnapshot.value = snapshotList
      const refreshedSteps = buildScenarioDebugStepsPayload()
      for (const snap of snapshotList) {
        if (apiDebugSessionId.value && typeof apiScenarioApi.recheckDebugAssertions === 'function') {
          try {
            const recheckRes = await apiScenarioApi.recheckDebugAssertions(apiDebugSessionId.value, {
              steps: refreshedSteps,
              target_step_uid: snap.stepUid,
              extra_vars: buildInitialScenarioContext(),
            })
            recheckedSteps += 1
            const st = (recheckRes.step_result as { status?: string } | undefined)?.status
            if (st === 'failed' && !failedStepName) {
              failedStepName = steps.value.find((s) => s.uid === snap.stepUid)?.name
            }
          } catch {
            // Best-effort offline recheck
          }
        }
      }
      message.success(t('api_scenario.ui_batch_done', { applied: addedTotal, rechecked: recheckedSteps }))
    } else {
      message.info(t('api_scenario.ui_batch_nothing_selected'))
    }
    batchApplyOutcome.value = { addedTotal, recheckedSteps, failedStepName }
    batchAiPhase.value = 'done'
  } finally {
    batchSuggestLoading.value = false
  }
}

function undoLastBatchAiSuggestions() {
  const snaps = lastBatchAppliedSnapshot.value
  if (!snaps?.length) return
  for (const snap of snaps) {
    const step = steps.value.find((s) => s.uid === snap.stepUid)
    if (!step) continue
    const fpSet = new Set(snap.addedAssertionFingerprints)
    const extSet = new Set(snap.addedExtractionKeys)
    step.assertions = (step.assertions || []).filter((a) => !fpSet.has(assertionItemFingerprint(a)))
    step.extractions = (step.extractions || []).filter((ex) => !extSet.has(`${ex.variable}::${ex.expression}`))
  }
  lastBatchAppliedSnapshot.value = null
  batchAiPhase.value = 'review'
  batchApplyOutcome.value = null
  markDirty()
  message.success(t('api_scenario.ui_batch_undo'))
}

function handleBatchAiSuggest() {
  if (!steps.value.length || !props.canModify || !props.projectId) return
  Modal.confirm({
    title: t('api_scenario.ui_batch_confirm_title'),
    content: t('api_scenario.ui_batch_confirm_content'),
    okText: t('api_scenario.ui_continue'),
    cancelText: t('api_scenario.ui_cancel'),
    onOk: () => runBatchAiSuggest(),
  })
}

onBeforeUnmount(() => {
  projectEpoch++
  editorEpoch++
  void releaseActiveDebugSession(true)
  if (apiDebugSessionId.value && typeof apiScenarioApi.deleteDebugSession === 'function') {
    void apiScenarioApi.deleteDebugSession(apiDebugSessionId.value).catch(() => undefined)
    apiDebugSessionId.value = null
  }
})

async function handleValidateDagAndDataflow() {
  if (!steps.value.length) return
  dagDrawerOpen.value = true
  validatingDag.value = true
  dagValidationError.value = ''
  dagResult.value = null
  dataflowResult.value = null
  try {
    const nodes = buildScenarioDagNodes()
    const [dagRes, dfRes] = await Promise.all([
      apiScenarioApi.validateDag(nodes),
      apiScenarioApi.validateDataflow({ nodes, initial_context: buildInitialScenarioContext(), strict: false }),
    ])
    dagResult.value = dagRes
    dataflowResult.value = dfRes
  } catch (err: unknown) {
    dagValidationError.value = extractApiError(err, t('api_scenario.ui_topology_failed'))
  } finally {
    validatingDag.value = false
  }
}

function openDebugSessionDrawer() {
  debugDrawerOpen.value = true
}

async function handleStartDebug() {
  if (!steps.value.length) return
  debugBusy.value = true
  try {
    if (debugSession.value) {
      await releaseActiveDebugSession(true)
    }
    const watchers = debugWatchersText.value
      .split(',')
      .map((w) => w.trim())
      .filter(Boolean)
    debugSession.value = await apiScenarioApi.startDebug({
      nodes: buildScenarioDagNodes(),
      breakpoints: debugBreakpoints.value,
      initial_context: buildInitialScenarioContext(),
      watchers,
    })
  } catch (err: unknown) {
    message.error(extractApiError(err, t('api_scenario.ui_start_debug_failed')))
  } finally {
    debugBusy.value = false
  }
}

async function handleStepDebug() {
  if (!debugSession.value) return
  debugBusy.value = true
  try {
    debugSession.value = await apiScenarioApi.stepDebug(debugSession.value.session_id)
  } catch (err: unknown) {
    message.error(extractApiError(err, t('api_scenario.ui_step_over_failed')))
  } finally {
    debugBusy.value = false
  }
}

async function handleResumeDebug() {
  if (!debugSession.value) return
  debugBusy.value = true
  try {
    debugSession.value = await apiScenarioApi.resumeDebug(debugSession.value.session_id)
  } catch (err: unknown) {
    message.error(extractApiError(err, t('api_scenario.ui_resume_failed')))
  } finally {
    debugBusy.value = false
  }
}

async function handleStopDebug() {
  if (!debugSession.value) return
  debugBusy.value = true
  try {
    await releaseActiveDebugSession(false)
    message.info(t('api_scenario.ui_debug_stopped'))
  } finally {
    debugBusy.value = false
  }
}

defineExpose({
  availableUpstreamVars,
  setJsonFieldVar,
  insertVariableIntoUrl,
})
</script>

<style scoped>
.dag-block {
  margin-top: 14px;
}
.dag-block-title {
  font-weight: 600;
  margin-bottom: 8px;
}
.dag-meta {
  color: var(--c-text-secondary);
  font-size: 12px;
  margin-bottom: 8px;
}
.dag-pre {
  margin: 0;
  max-height: 220px;
  overflow: auto;
  padding: 10px;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  background: var(--c-bg-subtle);
  font-size: 12px;
  white-space: pre-wrap;
}
.scenario-orchestrator {
  container: scenario / inline-size;
  display: flex;
  flex-direction: column;
  background: var(--c-bg-elevated);
  min-width: 0;
  min-height: 580px;
}

/* 顶部场景控制栏 */
.scenario-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
  background: var(--c-bg-elevated);
  border-bottom: 1px solid var(--c-border);
  flex-wrap: wrap;
}

.scenario-header-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  flex: 1;
  min-width: 0;
}

.back-btn {
  color: var(--c-text-secondary);
  font-weight: 500;
}

.scenario-name-input {
  width: 240px;
  font-weight: 600;
}

.save-state-badge {
  font-size: 12px;
  color: var(--c-text-tertiary);
  white-space: nowrap;
}
.save-state-badge.is-dirty {
  color: var(--c-warning);
  font-weight: 600;
}

.env-select {
  width: 150px;
}

.env-var-btn {
  padding: 0 4px;
  font-size: 12px;
}

.scenario-header-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

/* 场景说明栏 */
.scenario-note-bar {
  padding: 6px 16px;
  background: var(--c-bg-subtle);
  border-bottom: 1px solid var(--c-border);
}

.scenario-note-input {
  width: 100%;
  border: none;
  background: transparent;
  color: var(--c-text-secondary);
  font-size: 12px;
  outline: none;
}
.scenario-note-input::placeholder {
  color: var(--c-text-tertiary);
  font-style: italic;
}

/* 三栏工作区 */
.scenario-workspace {
  display: grid;
  grid-template-columns: 230px minmax(0, 1fr) 390px;
  flex: 1;
  min-height: 620px;
}

/* 第一栏：步骤流 */
.steps-flow-pane {
  padding: 12px;
  background: var(--c-bg-subtle);
  border-right: 1px solid var(--c-border);
  overflow-y: auto;
}

.flow-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.flow-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
}

.add-step-btn {
  padding: 0;
  font-size: 12px;
}

.steps-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.step-card {
  padding: 9px 10px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}
.step-card:hover {
  border-color: var(--c-primary);
}
.step-card.is-selected {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
}

.step-card-top {
  display: flex;
  align-items: center;
  gap: 6px;
}

.step-drag-handle {
  cursor: grab;
  color: var(--c-text-tertiary);
  font-size: 12px;
  user-select: none;
}

.step-card-title {
  flex: 1;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.step-card.is-selected .step-card-title {
  color: var(--c-primary);
}

.step-more-btn {
  border: none;
  background: transparent;
  color: var(--c-text-tertiary);
  cursor: pointer;
  padding: 0 4px;
  font-weight: 600;
}

.step-card-meta {
  margin-top: 4px;
  padding-left: 16px;
  font-size: 11px;
  color: var(--c-text-tertiary);
}

.step-card-status {
  margin-top: 6px;
  padding-left: 16px;
}

.steps-empty {
  margin-top: 32px;
  text-align: center;
  color: var(--c-text-tertiary);
  font-size: 12px;
}

/* 第二栏：配置器 */
.step-inspector-pane {
  padding: var(--space-4) 18px;
  border-right: 1px solid var(--c-border);
  overflow-y: auto;
  min-width: 0;
}

.step-title-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.step-name-input {
  flex: 1 1 220px;
  max-width: 340px;
  font-weight: 600;
}

.step-origin-tag {
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.request-address-bar {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin-bottom: 14px;
}

.request-address-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.field-label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text-secondary);
  margin-bottom: 0;
}

.request-address-primary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
}

.method-select {
  flex: 0 0 108px;
  width: 108px;
}

.url-input {
  flex: 1 1 320px;
  min-width: 280px;
}

.url-input-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.url-input-group > :first-child {
  flex: 1 1 200px;
  min-width: 0;
}

.request-action-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 6px 10px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border-subtle);
  border-radius: var(--radius-md);
}

.request-action-left,
.request-action-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.timeout-inline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--c-text-secondary);
}

.timeout-inline-label {
  white-space: nowrap;
}

.timeout-inline-input {
  width: 68px;
}

.var-menu-sub {
  margin-left: 6px;
  font-size: 11px;
  color: var(--c-text-tertiary);
}

.body-type-bar {
  margin-bottom: 12px;
}

.json-sub-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.json-mode-pills {
  display: inline-flex;
  gap: 4px;
  background: var(--c-bg-subtle);
  padding: 2px;
  border-radius: 6px;
  border: 1px solid var(--c-border);
}

.sub-pill {
  border: none;
  background: transparent;
  padding: 3px 10px;
  font-size: 12px;
  border-radius: 4px;
  cursor: pointer;
  color: var(--c-text-secondary);
}
.sub-pill.active {
  background: var(--c-primary);
  color: #fff;
  font-weight: 600;
}

.json-textarea {
  font-family: 'Fira Code', 'JetBrains Mono', monospace;
  font-size: 12.5px;
}

.json-error-tip {
  margin-top: 6px;
  color: var(--c-error);
  font-size: 12px;
}

.json-helper-note {
  margin-top: 8px;
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.json-preview-box {
  padding: 12px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  font-family: 'Fira Code', monospace;
  font-size: 12px;
  max-height: 280px;
  overflow: auto;
}

.kv-section,
.assertions-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.kv-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text-secondary);
}

.kv-row,
.assertion-row,
.json-field-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.kv-empty {
  padding: 24px 12px;
  text-align: center;
  color: var(--c-text-tertiary);
  font-size: 12px;
  background: var(--c-bg-subtle);
  border-radius: 6px;
}

.inspector-footer-meta {
  margin-top: 20px;
  padding-top: 12px;
  border-top: 1px solid var(--c-border-subtle);
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.step-inspector-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 48px 24px;
  border-right: 1px solid var(--c-border);
  text-align: center;
}

/* 第三栏：实时响应与字段点选 */
.step-response-pane {
  padding: 14px;
  background: var(--c-bg-elevated);
  overflow-y: auto;
  min-width: 0;
}

.step-response-pane.is-collapsed {
  padding: 8px 16px;
  overflow: visible;
}

.response-pane-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding-bottom: 8px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--c-border-subtle);
}

.step-response-pane.is-collapsed .response-pane-bar {
  padding-bottom: 0;
  margin-bottom: 0;
  border-bottom: 0;
}

.response-pane-bar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.response-pane-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--c-text);
}

.response-empty-hint {
  padding: 24px 8px;
  color: var(--c-text-tertiary);
  font-size: 12.5px;
}

.response-status-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.elapsed-tag {
  font-size: 12px;
  color: var(--c-text-tertiary);
  margin-right: 6px;
}

.response-fields-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 520px;
  overflow-y: auto;
}

.response-field-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid var(--c-border-subtle);
  border-radius: 6px;
  background: var(--c-bg-subtle);
}

.field-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
}

.field-path {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-primary);
}

.field-val {
  font-size: 11.5px;
  color: var(--c-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.field-actions {
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

.response-raw-pre {
  padding: 10px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  font-family: 'Fira Code', monospace;
  font-size: 12px;
  max-height: 520px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}

.assertion-result-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  margin-bottom: 6px;
  font-size: 12px;
}
.assertion-result-item.is-pass {
  background: var(--c-success-soft);
}
.assertion-result-item.is-fail {
  background: var(--c-error-soft);
}
.ar-badge {
  font-weight: 600;
  font-size: 11px;
}

.add-step-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.drawer-footer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.scenario-load-row,
.env-var-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-bottom: 1px solid var(--c-border-subtle);
  cursor: pointer;
}
.scenario-load-row:hover {
  background: var(--c-bg-subtle);
}

.precheck-issues-banner {
  padding: 8px 16px;
  background: var(--c-error-soft);
  border-bottom: 1px solid var(--c-border);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.precheck-issues-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--c-error);
}
.precheck-issues-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 96px;
  overflow-y: auto;
}
.precheck-issue-link {
  border: 0;
  background: transparent;
  padding: 2px 4px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  font-size: 12px;
  color: var(--c-text);
  cursor: pointer;
  border-radius: var(--radius-xs);
}
.precheck-issue-link:hover {
  background: var(--c-bg-elevated);
}
.issue-locate-arrow {
  color: var(--c-primary);
  font-weight: 600;
  flex-shrink: 0;
}

.step-card-sync {
  margin-top: 4px;
  padding-left: 16px;
}
.sync-stale-tag {
  cursor: pointer;
}

.apply-auth-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.apply-auth-source {
  font-size: 13px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
}
.apply-auth-mode {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.apply-auth-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text-secondary);
  margin-bottom: 6px;
}
.auth-target-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 0;
  border-bottom: 1px solid var(--c-border-subtle);
}

.sync-diff-block {
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
}
.sync-diff-block.is-conflict {
  border-color: var(--c-warning);
}
.sync-diff-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  margin-bottom: 8px;
}
.sync-diff-cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.sync-diff-cols pre {
  margin: 4px 0 0;
  padding: 8px;
  max-height: 150px;
  overflow: auto;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  font-size: 11.5px;
  white-space: pre-wrap;
  word-break: break-all;
}
.diff-col-label {
  font-size: 11px;
  color: var(--c-text-tertiary);
}

.single-ai-actions-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.ai-check-section {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.ai-check-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text-secondary);
}
.ai-check-item {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid var(--c-border-subtle);
  border-radius: var(--radius-xs);
  background: var(--c-bg-subtle);
  font-size: 12px;
  cursor: pointer;
}
.ai-check-item small {
  color: var(--c-text-tertiary);
}

.batch-ai-loading {
  min-height: 140px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.batch-step-block {
  padding: 10px 0;
  border-bottom: 1px solid var(--c-border);
}
.batch-step-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 6px;
}
.batch-step-note,
.batch-step-empty {
  font-size: 12px;
  color: var(--c-text-tertiary);
}

@container scenario (min-width: 1140px) {
  .scenario-workspace {
    max-height: max(580px, 66dvh);
    grid-template-columns: 216px minmax(480px, 1.35fr) minmax(300px, 0.9fr);
    min-height: 0;
    overflow: hidden;
  }
  .scenario-workspace.is-response-collapsed {
    grid-template-columns: 216px minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) auto;
  }
  .scenario-workspace.is-response-collapsed .step-inspector-pane {
    border-right: 0;
  }
  .scenario-workspace.is-response-collapsed .step-response-pane {
    grid-column: 1 / -1;
    height: auto;
    border-top: 1px solid var(--c-border);
  }
  .steps-flow-pane,
  .step-inspector-pane,
  .step-response-pane {
    height: 100%;
    min-height: 0;
    overflow-y: auto;
  }
}

@container scenario (max-width: 1139px) {
  .scenario-workspace {
    grid-template-columns: 205px minmax(0, 1fr);
  }
  .step-inspector-pane {
    border-right: 0;
  }
  .step-response-pane {
    grid-column: 1 / -1;
    border-top: 1px solid var(--c-border);
  }
}
@container scenario (max-width: 720px) {
  .scenario-workspace { grid-template-columns: minmax(0, 1fr); }
  .steps-flow-pane { border-right: 0; border-bottom: 1px solid var(--c-border); }
  .scenario-header-left { flex-basis: 100%; }
  .url-input { flex: 1 1 200px; min-width: 0; }
  .steps-flow-pane, .step-inspector-pane, .step-response-pane { overflow: auto; }
}
</style>

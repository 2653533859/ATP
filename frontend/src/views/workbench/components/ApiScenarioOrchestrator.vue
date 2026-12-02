<template>
  <div class="scenario-orchestrator">
    <!-- 顶部场景控制栏 (参考 AutoDroid ScenarioEditor Header) -->
    <header class="scenario-header">
      <div class="scenario-header-left">
        <a-button type="text" size="small" class="back-btn" @click="emit('exit')">
          ‹ 返回
        </a-button>
        <a-input
          v-model:value="scenarioName"
          class="scenario-name-input"
          placeholder="输入场景名称（如：登录场景回归）"
          :maxlength="160"
        />
        <span class="save-state-badge" :class="{ 'is-dirty': isDirty }">
          {{ saving ? '保存中…' : isDirty ? '未保存' : editingCaseId ? '已保存' : '新场景' }}
        </span>
        <a-select
          v-model:value="selectedEnvId"
          allow-clear
          size="small"
          placeholder="默认环境"
          class="env-select"
          :options="envOptions"
        />
        <a-button type="link" size="small" class="env-var-btn" @click="envModalOpen = true">
          环境变量
        </a-button>
      </div>

      <div class="scenario-header-right">
        <a-button size="small" :disabled="!steps.length" :loading="precheckingScenario" @click="handlePrecheckScenario">
          运行预检
        </a-button>
        <a-button size="small" :disabled="!steps.length || !canModify" :loading="batchSuggestLoading" @click="handleBatchAiSuggest">
          AI 批量校验
        </a-button>
        <a-button size="small" :disabled="!steps.length" :loading="validatingDag" @click="handleValidateDagAndDataflow">
          校验拓扑
        </a-button>
        <a-button size="small" :disabled="!steps.length || !canModify" @click="openDebugSessionDrawer">
          断点调试
        </a-button>
        <a-button size="small" :disabled="!canModify" :loading="saving" @click="handleSaveScenario(false)">
          保存
        </a-button>
        <a-button
          type="primary"
          size="small"
          :disabled="!steps.length || !canModify"
          :loading="runningScenario"
          @click="handleRunScenario"
        >
          <PlayCircleOutlined /> 运行场景
        </a-button>
        <a-dropdown :trigger="['click']" overlay-class-name="atp-compact-dropdown">
          <a-button size="small">
            更多 <DownOutlined />
          </a-button>
          <template #overlay>
            <a-menu @click="handleMoreMenu">
              <a-menu-item key="load_scenario">打开已有场景用例</a-menu-item>
              <a-menu-item key="new_scenario">新建空白场景</a-menu-item>
              <a-menu-divider />
              <a-menu-item v-for="scTpl in SCENARIO_TEMPLATES" :key="`tpl:${scTpl.id}`">
                场景模板：{{ scTpl.label }}
              </a-menu-item>
              <a-menu-divider />
              <a-menu-item key="clear_debug">清空调试结果</a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
      </div>
    </header>

    <!-- 场景说明栏 -->
    <div class="scenario-note-bar">
      <input
        v-model="scenarioDescription"
        type="text"
        class="scenario-note-input"
        placeholder="添加说明，帮助接手的人理解这个场景在测什么"
      />
    </div>

    <!-- 预检发现的问题横幅（点击直接定位到步骤与面板） -->
    <div v-if="precheckIssues.length" class="precheck-issues-banner" data-test="precheck-issues-banner">
      <div class="precheck-issues-head">
        <strong>运行前预检发现 {{ precheckIssues.length }} 项问题</strong>
        <a-button type="link" size="small" @click="precheckIssues = []">收起</a-button>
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
          <span class="issue-locate-arrow">→ 定位</span>
        </button>
      </div>
    </div>

    <!-- 三栏核心工作区：左(步骤流) + 中(请求与校验配置) + 右(响应与字段点选) -->
    <div class="scenario-workspace">
      <!-- 第一栏：步骤流 (Steps Flow) -->
      <aside class="steps-flow-pane">
        <div class="flow-heading">
          <span class="flow-title">步骤 ({{ steps.length }})</span>
          <a-button type="link" size="small" class="add-step-btn" :disabled="!canModify" @click="openAddStepDrawer">
            <PlusOutlined /> 添加步骤
          </a-button>
        </div>

        <draggable
          v-model="steps"
          item-key="uid"
          handle=".step-drag-handle"
          :animation="160"
          class="steps-list"
          @end="markDirty"
        >
          <template #item="{ element: step, index }">
            <article
              class="step-card"
              :class="{ 'is-selected': selectedStepUid === step.uid }"
              tabindex="0"
              role="button"
              @click="selectStep(step.uid)"
            >
              <div class="step-card-top">
                <span class="step-drag-handle" title="拖拽调整顺序">⋮⋮</span>
                <span class="step-card-title" :title="step.name">
                  {{ index + 1 }}. {{ step.name || '未命名步骤' }}
                </span>
                <a-dropdown :trigger="['click']" @click.stop>
                  <button type="button" class="step-more-btn" @click.stop>···</button>
                  <template #overlay>
                    <a-menu @click="({ key }) => handleStepAction(String(key), index)">
                      <a-menu-item key="duplicate" :disabled="!canModify">复制步骤</a-menu-item>
                      <a-menu-item key="up" :disabled="index === 0 || !canModify">上移一步</a-menu-item>
                      <a-menu-item key="down" :disabled="index === steps.length - 1 || !canModify">下移一步</a-menu-item>
                      <a-menu-divider />
                      <a-menu-item key="remove" danger :disabled="!canModify">删除步骤</a-menu-item>
                    </a-menu>
                  </template>
                </a-dropdown>
              </div>
              <div class="step-card-meta">
                <span>{{ (step.method || 'GET').toUpperCase() }} · {{ (step.assertions || []).length }} 条校验</span>
                <span v-if="(step.extractions || []).length" class="meta-extract">
                  · {{ step.extractions.length }} 项取值
                </span>
              </div>
              <div v-if="stepDebugResults[step.uid]" class="step-card-status">
                <a-tag
                  :color="stepDebugResults[step.uid]?.passed ? 'success' : 'error'"
                  size="small"
                >
                  {{ stepDebugResults[step.uid]?.status_code || 'ERR' }}
                  · {{ stepDebugResults[step.uid]?.passed ? '校验通过' : '校验未通过' }}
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
                  {{ stepSyncDiffs[step.uid]?.sync_status === 'conflict' ? '接口有冲突更新' : '接口有更新' }}
                </a-tag>
              </div>
            </article>
          </template>
        </draggable>

        <div v-if="!steps.length" class="steps-empty">
          <p>按业务操作顺序添加接口步骤</p>
          <a-space direction="vertical" style="width: 100%">
            <a-button type="primary" size="small" block :disabled="!canModify" @click="openAddStepDrawer">
              <PlusOutlined /> 从接口库选择
            </a-button>
            <a-button size="small" block :disabled="!canModify" @click="addBlankStep">
              新建空白请求
            </a-button>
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
              placeholder="输入步骤名称"
              class="step-name-input"
              @change="markDirty"
            />
            <span class="step-origin-tag">
              {{ currentStep.sourceCaseId ? '来自接口库' : '场景内步骤' }}
            </span>
            <a-button
              v-if="currentStep.sourceCaseId"
              size="small"
              type="link"
              data-test="open-step-sync-btn"
              @click="openStepSyncModal(currentStep)"
            >
              {{ isStepSyncStale(currentStep.uid) ? '同步接口变更' : '对比源接口' }}
            </a-button>
          </div>

          <!-- 请求方法 + 请求地址 + 取值 + 调试本步 -->
          <div class="request-address-grid">
            <div class="addr-col-method">
              <label class="field-label">请求方法</label>
              <a-select
                v-model:value="currentStep.method"
                class="method-select"
                @change="markDirty"
              >
                <a-select-option v-for="m in HTTP_METHODS" :key="m" :value="m">{{ m }}</a-select-option>
              </a-select>
            </div>

            <div class="addr-col-url">
              <label class="field-label">请求地址</label>
              <div class="url-input-group">
                <a-input
                  v-model:value="currentStep.url"
                  placeholder="https://example.com/api/v1/resource 或 /api/path"
                  class="url-input"
                  @change="markDirty"
                />
                <a-button
                  class="var-picker-btn"
                  data-test="url-ref-picker-btn"
                  @click="openReferencePicker({ kind: 'url' }, true)"
                >
                  取值
                </a-button>

                <a-dropdown-button
                  type="primary"
                  :disabled="!canModify"
                  :loading="debugging"
                  @click="debugCurrentStep('single')"
                >
                  调试本步
                  <template #overlay>
                    <a-menu @click="({ key }) => debugCurrentStep(key as 'single' | 'through')">
                      <a-menu-item key="single">仅调试当前步骤</a-menu-item>
                      <a-menu-item key="through">从第 1 步连续执行到此步</a-menu-item>
                    </a-menu>
                  </template>
                </a-dropdown-button>
              </div>
            </div>
          </div>

          <!-- 一级 Tab：请求 | 校验 (N) | 提取变量 (N) -->
          <a-tabs v-model:activeKey="inspectorMainTab" class="inspector-main-tabs" size="small">
            <a-tab-pane key="request" tab="请求">
              <!-- 二级 Tab：参数 | 请求体 | 请求头 | 鉴权 | 高级 -->
              <a-tabs v-model:activeKey="requestSubTab" class="inspector-sub-tabs" size="small">
                <a-tab-pane key="params" :tab="`参数 (${queryParamRows.length})`">
                  <div class="kv-section">
                    <div class="kv-header">
                      <span>查询参数 (Query Params)</span>
                      <a-space size="small">
                        <TemplatePickerPopover
                          :items="stepParamPickerItems"
                          :width="350"
                          @select="(item) => applyStepParamPreset(item.id)"
                        >
                          <a-button type="link" size="small">常用参数 <DownOutlined /></a-button>
                        </TemplatePickerPopover>
                        <a-button type="link" size="small" @click="addQueryParamRow">+ 添加参数</a-button>
                      </a-space>
                    </div>
                    <div v-if="!queryParamRows.length" class="kv-empty">暂无查询参数</div>
                    <div v-for="(row, idx) in queryParamRows" :key="idx" class="kv-row">
                      <a-input v-model:value="row.key" placeholder="参数名" size="small" @change="syncQueryParamsToStep" />
                      <a-input v-model:value="row.value" placeholder="参数值（支持 {{变量}}）" size="small" @change="syncQueryParamsToStep" />
                      <a-button size="small" @click="openReferencePicker({ kind: 'query', index: idx }, true)">取值</a-button>
                      <a-button type="text" danger size="small" @click="removeQueryParamRow(idx)">
                        <MinusCircleOutlined />
                      </a-button>
                    </div>
                  </div>
                </a-tab-pane>

                <a-tab-pane key="body" tab="请求体">
                  <div class="body-type-bar">
                    <a-radio-group
                      v-model:value="currentBodyType"
                      size="small"
                      button-style="solid"
                      @change="handleBodyTypeChange"
                    >
                      <a-radio-button value="none">无</a-radio-button>
                      <a-radio-button value="json">JSON</a-radio-button>
                      <a-radio-button value="form">表单</a-radio-button>
                      <a-radio-button value="raw">文本</a-radio-button>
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
                        >
                          字段与引用
                        </button>
                        <button
                          type="button"
                          class="sub-pill"
                          :class="{ active: jsonEditMode === 'preview' }"
                          @click="jsonEditMode = 'preview'"
                        >
                          请求预览
                        </button>
                      </div>
                      <a-space size="small">
                        <TemplatePickerPopover
                          :items="stepBodyPickerItems"
                          :width="380"
                          searchable
                          @select="(item) => applyStepJsonBodyTemplate(item.id)"
                        >
                          <a-button type="link" size="small">Body 模板 <DownOutlined /></a-button>
                        </TemplatePickerPopover>
                        <a-button type="link" size="small" @click="formatCurrentJsonBody">格式化</a-button>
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
                        直接粘贴 JSON，保留数字、布尔、空值、对象和数组类型。支持使用 {{ formatVarToken('变量名') }} 引用前序步骤返回值。
                      </div>
                    </template>

                    <template v-else-if="jsonEditMode === 'fields'">
                      <div class="json-fields-table">
                        <div v-for="(fRow, fIdx) in jsonFieldRows" :key="fIdx" class="json-field-row">
                          <a-input v-model:value="fRow.key" placeholder="字段名" size="small" @change="syncJsonFieldsToStep" />
                          <a-input v-model:value="fRow.value" placeholder="字段值或 {{变量}}" size="small" @change="syncJsonFieldsToStep" />
                          <a-button size="small" @click="openReferencePicker({ kind: 'json_field', index: fIdx }, false)">取值</a-button>
                          <a-button type="text" danger size="small" @click="removeJsonFieldRow(fIdx)">
                            <MinusCircleOutlined />
                          </a-button>
                        </div>
                        <a-button type="dashed" size="small" block style="margin-top: 8px" @click="addJsonFieldRow">
                          + 添加 JSON 字段
                        </a-button>
                      </div>
                    </template>

                    <template v-else>
                      <pre class="json-preview-box">{{ previewInterpolatedBody }}</pre>
                    </template>
                  </div>

                  <div v-else-if="currentBodyType === 'form'" class="kv-section">
                    <div class="kv-header">
                      <span>表单字段 (application/x-www-form-urlencoded)</span>
                      <a-button type="link" size="small" @click="addFormBodyRow">+ 添加字段</a-button>
                    </div>
                    <div v-for="(row, idx) in formBodyRows" :key="idx" class="kv-row">
                      <a-input v-model:value="row.key" placeholder="字段名" size="small" @change="syncFormBodyToStep" />
                      <a-input v-model:value="row.value" placeholder="字段值" size="small" @change="syncFormBodyToStep" />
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
                      placeholder="输入原始文本请求体"
                      @change="syncRawBodyToStep"
                    />
                  </div>

                  <div v-else class="kv-empty">该请求不携带请求体 (None)</div>
                </a-tab-pane>

                <a-tab-pane key="headers" :tab="`请求头 (${headerRows.length})`">
                  <div class="kv-section">
                    <div class="kv-header">
                      <span>HTTP 请求头 (Headers)</span>
                      <a-space size="small">
                        <TemplatePickerPopover
                          :items="stepHeaderPickerItems"
                          :width="350"
                          @select="(item) => applyStepHeaderPreset(item.id)"
                        >
                          <a-button type="link" size="small">常用请求头 <DownOutlined /></a-button>
                        </TemplatePickerPopover>
                        <a-button type="link" size="small" @click="addHeaderRow">+ 添加请求头</a-button>
                      </a-space>
                    </div>
                    <div v-if="!headerRows.length" class="kv-empty">暂无自定义请求头</div>
                    <div v-for="(row, idx) in headerRows" :key="idx" class="kv-row">
                      <a-input v-model:value="row.key" placeholder="Header 名称 (如 Authorization)" size="small" @change="syncHeadersToStep" />
                      <a-input v-model:value="row.value" placeholder="Header 值（支持 {{token}}）" size="small" @change="syncHeadersToStep" />
                      <a-button size="small" @click="openReferencePicker({ kind: 'header', index: idx }, true)">取值</a-button>
                      <a-button type="text" danger size="small" @click="removeHeaderRow(idx)">
                        <MinusCircleOutlined />
                      </a-button>
                    </div>
                  </div>
                </a-tab-pane>

                <a-tab-pane key="auth" tab="鉴权">
                  <div class="auth-section">
                    <label class="field-label">快捷注入 Bearer Token 请求头</label>
                    <div class="url-input-group">
                      <a-input
                        v-model:value="bearerTokenInput"
                        placeholder="输入 Token 或 {{token}} 引用变量"
                        size="small"
                      />
                      <a-button size="small" @click="openReferencePicker({ kind: 'auth_bearer' }, true)">取值</a-button>
                      <a-button size="small" type="primary" @click="applyBearerTokenToHeader">
                        应用到 Authorization 头
                      </a-button>
                    </div>
                    <p class="json-helper-note" style="margin-top: 8px">
                      可使用敏感环境变量或前序登录步骤提取的输出（如 <code>Bearer {{ formatVarToken('token') }}</code>）。
                    </p>
                  </div>
                </a-tab-pane>

                <a-tab-pane key="advanced" tab="高级">
                  <div class="auth-section">
                    <label class="field-label">超时时间（秒，1-60）</label>
                    <a-input-number v-model:value="currentStep.timeout" :min="1" :max="60" size="small" @change="markDirty" />
                  </div>
                </a-tab-pane>
              </a-tabs>
            </a-tab-pane>

            <!-- 校验 (Assertions) Tab -->
            <a-tab-pane key="assertions" :tab="`校验 (${(currentStep.assertions || []).length})`">
              <div class="assertions-section">
                <div class="kv-header">
                  <span>响应断言校验规则</span>
                  <a-space size="small">
                    <TemplatePickerPopover
                      :items="stepAssertionPickerItems"
                      :width="340"
                      :searchable="false"
                      @select="(item) => applyStepAssertionPreset(item.id)"
                    >
                      <a-button size="small">断言模板 <DownOutlined /></a-button>
                    </TemplatePickerPopover>
                    <a-button size="small" @click="addStatus200Assertion">+ 状态码 200</a-button>
                    <a-button type="primary" size="small" @click="addAssertionRow">+ 添加校验</a-button>
                  </a-space>
                </div>

                <div v-if="!(currentStep.assertions || []).length" class="kv-empty">
                  暂无校验规则，可点击上方按钮或在右侧响应面板中点选字段快速生成。
                </div>

                <div
                  v-for="(assertItem, aIdx) in currentStep.assertions"
                  :key="aIdx"
                  class="assertion-row"
                >
                  <a-select v-model:value="assertItem.target" size="small" style="width: 120px" @change="markDirty">
                    <a-select-option value="status_code">状态码</a-select-option>
                    <a-select-option value="jsonpath">JSONPath</a-select-option>
                    <a-select-option value="body_contains">响应体文本</a-select-option>
                    <a-select-option value="response_header">响应头</a-select-option>
                  </a-select>
                  <a-input
                    v-if="assertItem.target === 'jsonpath' || assertItem.target === 'response_header'"
                    v-model:value="assertItem.expression"
                    :placeholder="assertItem.target === 'jsonpath' ? '$.code 或 $.data.id' : 'Content-Type'"
                    size="small"
                    style="width: 160px"
                    @change="markDirty"
                  />
                  <a-select v-model:value="assertItem.operator" size="small" style="width: 110px" @change="markDirty">
                    <a-select-option value="eq">等于</a-select-option>
                    <a-select-option value="ne">不等于</a-select-option>
                    <a-select-option value="contains">包含</a-select-option>
                    <a-select-option value="not_empty">不为空</a-select-option>
                  </a-select>
                  <a-input
                    v-if="assertItem.operator !== 'not_empty'"
                    v-model:value="assertItem.expected"
                    placeholder="期望值"
                    size="small"
                    style="flex: 1"
                    @change="markDirty"
                  />
                  <a-button
                    v-if="assertItem.operator !== 'not_empty'"
                    size="small"
                    @click="openReferencePicker({ kind: 'assertion_expected', index: aIdx }, true)"
                  >
                    取值
                  </a-button>
                  <a-button type="text" danger size="small" @click="removeAssertionRow(aIdx)">
                    <MinusCircleOutlined />
                  </a-button>
                  <div v-if="isDynamicAssertionItem(assertItem)" class="dynamic-assertion-warn">
                    <span>动态字段用固定值易误报</span>
                    <a-button type="link" size="small" @click="convertAssertionToNotEmpty(assertItem)">改为非空</a-button>
                  </div>
                </div>
              </div>
            </a-tab-pane>

            <!-- 提取变量 (Extractions) Tab -->
            <a-tab-pane key="extractions" :tab="`提取变量 (${(currentStep.extractions || []).length})`">
              <div class="assertions-section">
                <div class="kv-header">
                  <span>提取响应字段供后续步骤引用</span>
                  <a-button type="primary" size="small" @click="addExtractionRow">+ 添加提取变量</a-button>
                </div>
                <div v-if="!(currentStep.extractions || []).length" class="kv-empty">
                  暂无提取变量。可在右侧调试响应中一键点选字段提取为变量。
                </div>
                <div
                  v-for="(extItem, eIdx) in currentStep.extractions"
                  :key="eIdx"
                  class="assertion-row"
                >
                  <a-input
                    v-model:value="extItem.variable"
                    placeholder="变量名 (如 token)"
                    size="small"
                    style="width: 140px"
                    @change="markDirty"
                  />
                  <a-select v-model:value="extItem.type" size="small" style="width: 110px" @change="markDirty">
                    <a-select-option value="jsonpath">JSONPath</a-select-option>
                    <a-select-option value="header">响应头</a-select-option>
                    <a-select-option value="regex">正则</a-select-option>
                  </a-select>
                  <a-input
                    v-model:value="extItem.expression"
                    placeholder="表达式 (如 $.data.token)"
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
              ▸ 本步骤配置了 {{ Object.keys(currentStep.headers || {}).length }} 项请求头 · {{ (currentStep.assertions || []).length }} 条校验
              <span class="retry-inline">
                · 连接重试:
                <a-select
                  :value="currentStep.retry_count ?? 0"
                  size="small"
                  style="width: 78px"
                  title="仅在连接未到达服务端（ConnectError/ConnectTimeout）时重试，防止重复写入业务数据"
                  @change="(val: unknown) => { currentStep!.retry_count = Number(val ?? 0); markDirty() }"
                >
                  <a-select-option :value="0">0 次</a-select-option>
                  <a-select-option :value="1">1 次</a-select-option>
                  <a-select-option :value="2">2 次</a-select-option>
                  <a-select-option :value="3">3 次</a-select-option>
                </a-select>
              </span>
            </div>
            <div class="env-execution-note">
              {{ currentEnvName || '未选择环境' }} · 调试将发送真实请求
            </div>
          </div>
        </div>
      </section>

      <section v-else class="step-inspector-empty">
        <h3>从第一个接口步骤开始</h3>
        <p>从接口库选择已有接口或新建请求，按顺序编排业务链路并串联参数与断言。</p>
        <a-space>
          <a-button type="primary" :disabled="!canModify" @click="openAddStepDrawer">从接口库选择</a-button>
          <a-button :disabled="!canModify" @click="addBlankStep">新建空白请求</a-button>
        </a-space>
      </section>

      <!-- 第三栏：实时响应与字段快速点选面板 (Response & Field Picker) -->
      <aside class="step-response-pane">
        <template v-if="currentStep && stepDebugResults[currentStep.uid]">
          <div class="response-status-header">
            <div class="status-badges">
              <a-tag :color="currentDebugResult?.status_code && currentDebugResult.status_code < 400 ? 'success' : 'error'">
                HTTP {{ currentDebugResult?.status_code || 'ERR' }}
              </a-tag>
              <span class="elapsed-tag">{{ currentDebugResult?.elapsed_ms ?? 0 }} ms</span>
              <a-tag v-if="!(currentStep.assertions || []).length" color="orange">
                UNCHECKED（未校验）
              </a-tag>
              <a-tag v-else :color="currentDebugResult?.passed ? 'green' : 'red'">
                {{ currentDebugResult?.passed ? '校验通过' : '存在失败校验' }}
              </a-tag>
            </div>
            <a-space size="small">
              <a-button size="small" :loading="recheckingAssertions" @click="recheckCurrentStepAssertions">
                离线重验
              </a-button>
              <a-button size="small" type="primary" ghost :disabled="!canModify" :loading="suggestionLoading" data-test="open-single-ai-suggest" @click="openSingleAiSuggestModal">
                AI 校验建议
              </a-button>
              <a-button
                v-if="hasUndoableSingleAiForCurrentStep"
                size="small"
                type="link"
                danger
                data-test="undo-single-ai-btn"
                @click="undoLastSingleAiSuggestions"
              >
                撤销 AI 建议
              </a-button>
            </a-space>
          </div>

          <a-tabs v-model:activeKey="responseTab" size="small" class="response-tabs">
            <a-tab-pane key="fields" tab="点选字段 (快速校验/取值)">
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
                    <a-button type="link" size="small" @click="quickAddAssertionFromField(field)">
                      + 校验
                    </a-button>
                    <a-button type="link" size="small" @click="quickAddExtractionFromField(field)">
                      + 取值
                    </a-button>
                    <a-button
                      v-if="field.valueType === 'string' || field.valueType === 'number'"
                      :type="isAuthCandidatePath(field.path) ? 'primary' : 'link'"
                      :ghost="isAuthCandidatePath(field.path)"
                      size="small"
                      data-test="use-for-auth-btn"
                      @click="openApplyAuthModal(field)"
                    >
                      用于鉴权
                    </a-button>
                  </div>
                </div>
              </div>
              <pre v-else class="response-raw-pre">{{ currentDebugResult?.body || '（空响应体）' }}</pre>
            </a-tab-pane>

            <a-tab-pane key="raw" tab="原始响应体">
              <pre class="response-raw-pre">{{ formattedResponseBody }}</pre>
            </a-tab-pane>

            <a-tab-pane key="assertions" :tab="`校验结果 (${(currentDebugResult?.assertionDetails || []).length})`">
              <div v-if="!(currentDebugResult?.assertionDetails || []).length" class="kv-empty">
                当前步骤未配置校验规则
              </div>
              <div
                v-for="(ar, idx) in currentDebugResult?.assertionDetails || []"
                :key="idx"
                class="assertion-result-item"
                :class="ar.passed ? 'is-pass' : 'is-fail'"
              >
                <span class="ar-badge">{{ ar.passed ? 'PASS' : 'FAIL' }}</span>
                <span class="ar-text">{{ ar.label }}（实际值: <code>{{ ar.actual }}</code>）</span>
              </div>
            </a-tab-pane>
          </a-tabs>
        </template>

        <div v-else class="response-empty-hint">
          发送请求后，在这里查看响应，选择字段并添加校验。
        </div>
      </aside>
    </div>

    <!-- 添加步骤抽屉 (从接口库选择 / 新建空白请求) -->
    <a-drawer
      v-model:open="addStepDrawerOpen"
      title="添加步骤"
      :width="620"
    >
      <div class="add-step-toolbar">
        <a-input-search
          v-model:value="librarySearchKeyword"
          placeholder="搜索接口名称或编号"
          allow-clear
          style="flex: 1"
        />
        <a-button @click="addBlankStepFromDrawer">+ 新建空白请求</a-button>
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
          <span>已选 {{ selectedLibraryIds.length }} 个接口</span>
          <a-space>
            <a-button @click="addStepDrawerOpen = false">取消</a-button>
            <a-button
              type="primary"
              :disabled="!selectedLibraryIds.length"
              :loading="addingLibrarySteps"
              @click="confirmAddSelectedLibraryCases"
            >
              添加 {{ selectedLibraryIds.length || '' }} 个接口步骤
            </a-button>
          </a-space>
        </div>
      </template>
    </a-drawer>

    <!-- 打开已有场景用例弹窗 -->
    <a-modal
      v-model:open="loadScenarioModalOpen"
      title="选择已有场景用例"
      :footer="null"
      :width="560"
    >
      <div v-if="!scenarioRecordsList.length" class="kv-empty">
        当前项目暂无已保存的自动化场景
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
            <small style="margin-left: 8px; color: var(--c-text-tertiary)">{{ sc.scenario_code }} · {{ sc.step_count }} 步</small>
          </div>
          <a-button type="link" size="small">加载编排</a-button>
        </div>
      </div>
    </a-modal>

    <!-- 环境变量预览弹窗 -->
    <a-modal
      v-model:open="envModalOpen"
      :title="`环境变量 - ${currentEnvName || '未选择环境'}`"
      :footer="null"
      :width="520"
    >
      <div v-if="!selectedEnv" class="kv-empty">
        请先在顶部下拉框中选择一个运行环境
      </div>
      <div v-else class="env-vars-preview">
        <div class="env-base-url">
          <strong>前置地址 (Base URL)：</strong>
          <code>{{ selectedEnvBaseUrl || '未设置' }}</code>
        </div>
        <div v-if="!currentEnvVariables.length" class="kv-empty">该环境未配置自定义变量</div>
        <div v-for="ev in currentEnvVariables" :key="ev.key" class="env-var-row">
          <code>{{ formatVarToken(ev.key) }}</code>
          <span>{{ ev.value }}</span>
        </div>
      </div>
    </a-modal>

    <!-- DAG 拓扑与数据流校验抽屉 -->
    <a-drawer
      v-model:open="dagDrawerOpen"
      title="工作流拓扑与数据流校验"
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
            :message="dagResult.valid ? `拓扑结构合法（共 ${dagResult.total_nodes} 个节点）` : '拓扑校验未通过'"
            style="margin-bottom: 12px"
          />
          <div class="dag-block">
            <div class="dag-block-title">拓扑执行顺序</div>
            <a-space wrap>
              <a-tag v-for="nid in dagResult.execution_order" :key="nid" color="blue">{{ nid }}</a-tag>
            </a-space>
          </div>
        </template>
        <template v-if="dataflowResult">
          <div class="dag-block">
            <div class="dag-block-title">
              变量数据流检查
              <a-tag :color="dataflowResult.valid ? 'green' : 'orange'" style="margin-left: 8px">
                {{ dataflowResult.valid ? '通过' : '存在引用风险' }}
              </a-tag>
            </div>
            <p class="dag-meta">
              总变量 {{ dataflowResult.total_variables }} 个 · 缺失 {{ dataflowResult.missing_variable_count }} · 逆向引用 {{ dataflowResult.reverse_reference_count }} · 未使用 {{ dataflowResult.unused_variable_count }}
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
      title="工作流断点单步调试"
      :width="720"
    >
      <a-form layout="vertical" style="margin-bottom: 12px">
        <a-form-item label="断点节点">
          <a-checkbox-group v-model:value="debugBreakpoints" :options="debugNodeOptions" />
        </a-form-item>
        <a-form-item label="变量观察器 (逗号分隔)">
          <a-input v-model:value="debugWatchersText" placeholder="例如：token, user_id" />
        </a-form-item>
        <a-space wrap>
          <a-button type="primary" size="small" :loading="debugBusy" @click="handleStartDebug">启动调试</a-button>
          <a-button size="small" :disabled="!debugSession || debugSession.state !== 'paused'" :loading="debugBusy" @click="handleStepDebug">单步执行 (Step Over)</a-button>
          <a-button size="small" :disabled="!debugSession || debugSession.state !== 'paused'" :loading="debugBusy" @click="handleResumeDebug">继续执行 (Resume)</a-button>
          <a-button size="small" danger :disabled="!debugSession" :loading="debugBusy" @click="handleStopDebug">停止调试</a-button>
        </a-space>
      </a-form>

      <template v-if="debugSession">
        <a-descriptions :column="2" size="small" bordered style="margin-bottom: 12px">
          <a-descriptions-item label="会话 ID"><code>{{ debugSession.session_id }}</code></a-descriptions-item>
          <a-descriptions-item label="当前状态">
            <a-tag :color="debugSession.state === 'completed' ? 'green' : debugSession.state === 'error' ? 'red' : 'blue'">
              {{ debugSession.state }}
            </a-tag>
          </a-descriptions-item>
          <a-descriptions-item label="节点进度">{{ debugSession.current_node_index }} / {{ debugSession.total_nodes }}</a-descriptions-item>
          <a-descriptions-item label="当前暂停节点">{{ debugSession.current_node?.name || '-' }}</a-descriptions-item>
        </a-descriptions>
        <a-alert v-if="debugSession.error" type="error" show-icon :message="debugSession.error" style="margin-bottom: 12px" />
        <div class="dag-block">
          <div class="dag-block-title">变量观察器 / 上下文差分</div>
          <pre class="dag-pre">{{ JSON.stringify({ watchers: debugSession.watchers, context_diff: debugSession.context_diff, context: debugSession.context }, null, 2) }}</pre>
        </div>
        <div class="dag-block">
          <div class="dag-block-title">已执行历史 ({{ debugSession.history.length }})</div>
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
      title="应用到后续步骤的鉴权"
      width="620px"
      @ok="confirmApplyAuthToDownstream"
    >
      <div v-if="applyAuthField" class="apply-auth-body">
        <div class="apply-auth-source">
          <strong>源字段：</strong>
          <span>{{ currentStep?.name }} → <code>{{ applyAuthField.path }}</code></span>
        </div>
        <div class="apply-auth-mode">
          <a-radio-group v-model:value="applyAuthMode" size="small">
            <a-radio-button value="bearer">Bearer Token</a-radio-button>
            <a-radio-button value="header">自定义请求头</a-radio-button>
          </a-radio-group>
          <a-input
            v-if="applyAuthMode === 'header'"
            v-model:value="applyAuthHeaderName"
            size="small"
            placeholder="例如 X-Auth-Token / AT"
            style="width: 220px"
          />
        </div>
        <div class="apply-auth-targets">
          <div class="apply-auth-label">选择要自动注入鉴权的后续步骤：</div>
          <div v-if="!downstreamAuthCandidates.length" class="kv-empty">后续暂无其他接口步骤</div>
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
              placeholder="检测到已有鉴权，请选择处理方式"
              style="width: 210px"
            >
              <a-select-option value="keep">保留已有配置</a-select-option>
              <a-select-option value="replace">替换为当前引用</a-select-option>
            </a-select>
          </div>
        </div>
      </div>
    </a-modal>

    <!-- 步骤源接口变更对比与同步弹窗 -->
    <a-modal
      v-model:open="stepSyncModalOpen"
      title="同步源接口变更"
      width="740px"
      :confirm-loading="stepSyncApplying"
      @ok="confirmStepSync"
    >
      <template v-if="stepSyncPreview">
        <p class="json-helper-note" style="margin-top: 0">
          状态：<strong>{{ stepSyncPreview.sync_status === 'up_to_date' ? '已与源接口保持一致' : stepSyncPreview.sync_status === 'conflict' ? '存在局部修改冲突，请逐项确认' : '有可自动同步的更新' }}</strong>
        </p>
        <div v-if="!stepSyncPreview.auto_updates.length && !stepSyncPreview.conflicts.length" class="kv-empty">
          当前步骤请求配置与源接口完全一致，无需同步。
        </div>
        <div v-for="upd in stepSyncPreview.auto_updates" :key="`upd-${upd.field}`" class="sync-diff-block">
          <div class="sync-diff-title">{{ upd.field }}（可自动更新）</div>
          <div class="sync-diff-cols">
            <div><span class="diff-col-label">当前基线</span><pre>{{ formatDiffVal(upd.base) }}</pre></div>
            <div><span class="diff-col-label">最新源接口</span><pre>{{ formatDiffVal(upd.latest) }}</pre></div>
          </div>
        </div>
        <div v-for="conf in stepSyncPreview.conflicts" :key="`conf-${conf.field}`" class="sync-diff-block is-conflict">
          <div class="sync-diff-title">
            <span>{{ conf.field }}（存在本步骤覆盖修改）</span>
            <a-select
              v-model:value="stepSyncChoices[conf.field]"
              size="small"
              placeholder="请选择处理策略"
              style="width: 190px"
            >
              <a-select-option value="keep_local">保留本步骤修改</a-select-option>
              <a-select-option value="use_latest">使用最新源接口</a-select-option>
            </a-select>
          </div>
          <div class="sync-diff-cols">
            <div><span class="diff-col-label">当前本地值</span><pre>{{ formatDiffVal(conf.local) }}</pre></div>
            <div><span class="diff-col-label">最新源接口</span><pre>{{ formatDiffVal(conf.latest) }}</pre></div>
          </div>
        </div>
      </template>
    </a-modal>

    <!-- 单步 AI 校验与取值建议弹窗 -->
    <a-modal
      v-model:open="aiSuggestModalOpen"
      title="AI 校验与取值建议"
      width="700px"
    >
      <p class="json-helper-note" style="margin-top: 0">
        基于真实响应结构与下游引用生成；所有校验建议均已通过当前真实响应自验证。
      </p>
      <a-textarea
        v-model:value="aiBusinessGoal"
        :rows="2"
        placeholder="可选：补充想验证的业务规则（如：订单号非空且状态为 paid）"
        style="margin-bottom: 10px"
      />
      <div class="single-ai-actions-row">
        <a-button type="primary" size="small" :loading="suggestionLoading" @click="requestSuggestions">
          {{ pendingSuggestions ? '重新生成建议' : '生成建议' }}
        </a-button>
        <template v-if="pendingSuggestions">
          <a-tag color="blue">{{ pendingSuggestions.result.source === 'llm' ? 'AI 生成' : '规则引擎' }}</a-tag>
          <a-tag v-if="pendingSuggestions.result.filtered_count" color="orange">
            已过滤 {{ pendingSuggestions.result.filtered_count }} 条动态/无效值
          </a-tag>
          <a-tag v-if="pendingSuggestions.result.already_exists_count">
            跳过已存在 {{ pendingSuggestions.result.already_exists_count }} 条
          </a-tag>
        </template>
      </div>
      <a-alert
        v-if="pendingSuggestions && !suggestionsCurrent"
        type="warning"
        show-icon
        message="当前步骤配置或响应已改变，请重新生成后再应用。"
        style="margin-top: 10px"
      />
      <template v-if="pendingSuggestions && suggestionsCurrent">
        <div v-if="pendingSuggestions.result.assertions.length" class="ai-check-section">
          <div class="ai-check-title">推荐断言 ({{ selectedSingleAssertionIdxs.length }}/{{ pendingSuggestions.result.assertions.length }})</div>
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
            <code>{{ item.expected || '非空' }}</code>
            <small v-if="item.description">{{ item.description }}</small>
          </label>
        </div>
        <div v-if="pendingSuggestions.result.extractions.length" class="ai-check-section">
          <div class="ai-check-title">推荐提取变量 ({{ selectedSingleExtractionIdxs.length }}/{{ pendingSuggestions.result.extractions.length }})</div>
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
        <div v-if="!pendingSuggestions.result.assertions.length && !pendingSuggestions.result.extractions.length" class="kv-empty" style="margin-top: 10px">
          当前响应未发现需要新增的高价值校验规则。
        </div>
      </template>
      <template #footer>
        <a-space>
          <a-button @click="aiSuggestModalOpen = false">关闭</a-button>
          <a-button
            type="primary"
            :disabled="!suggestionsCurrent || (!selectedSingleAssertionIdxs.length && !selectedSingleExtractionIdxs.length)"
            @click="applySuggestions"
          >
            应用选中的 {{ selectedSingleAssertionIdxs.length + selectedSingleExtractionIdxs.length }} 条并离线重验
          </a-button>
        </a-space>
      </template>
    </a-modal>

    <!-- 全场景 AI 批量校验分组审阅抽屉 -->
    <a-drawer
      v-model:open="batchAiDrawerOpen"
      title="AI 批量校验建议（全部步骤审阅）"
      :width="720"
    >
      <p class="json-helper-note" style="margin-top: 0">
        先以收集模式执行全场景并保留每步真实响应，随后按步骤审阅并勾选采纳，最后离线顺序重验（不重发写入请求）。
      </p>
      <div v-if="batchAiPhase === 'running' || batchAiPhase === 'generating'" class="batch-ai-loading">
        <a-spin :tip="batchAiPhase === 'running' ? '正在以收集模式执行场景获取各步真实响应…' : '正在基于真实响应生成断言与取值建议…'" />
      </div>
      <template v-else-if="batchAiPhase === 'review' || batchAiPhase === 'done'">
        <a-alert
          v-if="batchAiPhase === 'done' && batchApplyOutcome"
          :type="batchApplyOutcome.failedStepName ? 'warning' : 'success'"
          show-icon
          style="margin-bottom: 12px"
          :message="batchApplyOutcome.failedStepName
            ? `已应用 ${batchApplyOutcome.addedTotal} 条建议；「${batchApplyOutcome.failedStepName}」离线重验未通过，请调整后重试`
            : `已成功应用 ${batchApplyOutcome.addedTotal} 条建议，并完成 ${batchApplyOutcome.recheckedSteps} 步离线重验`"
        />
        <div v-for="item in batchAiItems" :key="item.step_uid" class="batch-step-block">
          <div class="batch-step-head">
            <strong>{{ item.step_index + 1 }}. {{ item.step_name }}</strong>
            <a-tag :color="item.failure_kind === 'response_error' || item.failure_kind === 'not_executed' ? 'default' : item.failure_kind === 'assertion_mismatch' ? 'orange' : 'green'">
              {{ item.failure_kind === 'response_error' ? '响应异常' : item.failure_kind === 'not_executed' ? '未执行' : item.failure_kind === 'assertion_mismatch' ? '原校验失败' : '响应正常' }}
            </a-tag>
            <span v-if="item.note" class="batch-step-note">{{ item.note }}</span>
            <a-button
              v-if="batchAiPhase === 'review' && (item.assertions.length || item.extractions.length)"
              type="link"
              size="small"
              @click="toggleAllBatchForStep(item)"
            >
              {{ isBatchStepAllSelected(item) ? '取消全选' : '全选' }}
            </a-button>
          </div>
          <template v-if="item.assertions.length || item.extractions.length">
            <label v-for="(a, aIdx) in item.assertions" :key="`ba-${item.step_uid}-${aIdx}`" class="ai-check-item">
              <a-checkbox
                :disabled="batchAiPhase !== 'review'"
                :checked="(batchChosenAssertions[item.step_uid] || []).includes(aIdx)"
                @change="(e: any) => toggleBatchChoice(batchChosenAssertions, item.step_uid, aIdx, Boolean(e?.target?.checked))"
              />
              <code>[断言] {{ a.expression || a.target }} {{ a.operator }} {{ a.expected || '非空' }}</code>
              <small v-if="a.description">{{ a.description }}</small>
            </label>
            <label v-for="(ex, eIdx) in item.extractions" :key="`be-${item.step_uid}-${eIdx}`" class="ai-check-item">
              <a-checkbox
                :disabled="batchAiPhase !== 'review'"
                :checked="(batchChosenExtractions[item.step_uid] || []).includes(eIdx)"
                @change="(e: any) => toggleBatchChoice(batchChosenExtractions, item.step_uid, eIdx, Boolean(e?.target?.checked))"
              />
              <code>[取值] {{ ex.variable }} ← {{ ex.expression }}</code>
              <small v-if="ex.description">{{ ex.description }}</small>
            </label>
          </template>
          <div v-else class="batch-step-empty">本步骤暂无可新增的建议</div>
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
          >
            撤销本次批量应用
          </a-button>
          <span v-else />
          <a-space>
            <a-button @click="batchAiDrawerOpen = false">关闭</a-button>
            <a-button
              v-if="batchAiPhase === 'review'"
              type="primary"
              :disabled="batchSelectedTotal === 0"
              :loading="batchSuggestLoading"
              data-test="confirm-batch-ai-apply"
              @click="applyBatchReviewedSuggestions"
            >
              应用选中的 {{ batchSelectedTotal }} 条并离线重验
            </a-button>
          </a-space>
        </div>
      </template>
    </a-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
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
import { API_BODY_TEMPLATES } from '@/utils/smartJson'
import { buildSchemaDerivedTemplates } from '@/utils/schemaSampleGenerator'
import TemplatePickerPopover from '@/components/common/TemplatePickerPopover.vue'
import ApiReferencePickerModal, {
  type RefPickPayload,
  type UpstreamFieldItem,
  type UpstreamStepSource,
} from '@/components/common/ApiReferencePickerModal.vue'
import { toBodyTemplatePickerItems, toKvPresetPickerItems } from '@/utils/templatePickerItems'
import {
  ASSERTION_PRESETS,
  DYNAMIC_VARIABLE_PRESETS,
  HEADER_PRESETS,
  PARAM_PRESETS,
  SCENARIO_TEMPLATES,
} from '@/utils/apiTemplates'
import {
  parseStepFromCase,
  type ApiAssertionItem,
  type ApiScenarioStep,
} from '@/types/apiScenario'

export interface OrchestratorStep extends ApiScenarioStep {
  uid: string
  sourceCaseId?: number
  sourceCaseFingerprint?: string
}

interface StepDebugResult {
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

const stepBodyTemplates = computed(() => [
  ...API_BODY_TEMPLATES,
  ...buildSchemaDerivedTemplates(props.schemaAssets, props.contractAssets),
])
const stepBodyPickerItems = computed(() =>
  toBodyTemplatePickerItems(stepBodyTemplates.value, {
    builtin: '内置模板',
    schema: 'Schema / 契约生成',
  }),
)
const stepParamPickerItems = toKvPresetPickerItems(PARAM_PRESETS)
const stepHeaderPickerItems = toKvPresetPickerItems(HEADER_PRESETS)
const stepAssertionPickerItems = ASSERTION_PRESETS.map((ap) => ({
  id: ap.id,
  label: ap.label,
  preview: ap.preview,
}))

const emit = defineEmits<{
  exit: []
  saved: [caseId: number]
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

const scenarioName = ref('登录场景回归')
const scenarioDescription = ref('')
const editingCaseId = ref<number | null>(null)
const selectedEnvId = ref<number | undefined>(undefined)
const isDirty = ref(false)
const saving = ref(false)
const runningScenario = ref(false)
const debugging = ref(false)

const steps = ref<OrchestratorStep[]>([])
const selectedStepUid = ref<string | null>(null)
const inspectorMainTab = ref<'request' | 'assertions' | 'extractions'>('request')
const requestSubTab = ref<'params' | 'body' | 'headers' | 'auth' | 'advanced'>('body')
const jsonEditMode = ref<'raw' | 'fields' | 'preview'>('raw')
const responseTab = ref<'fields' | 'raw' | 'assertions'>('fields')

const queryParamRows = ref<Array<{ key: string; value: string }>>([])
const headerRows = ref<Array<{ key: string; value: string }>>([])
const formBodyRows = ref<Array<{ key: string; value: string }>>([])
const jsonFieldRows = ref<Array<{ key: string; value: string }>>([])
const currentBodyType = ref<'none' | 'json' | 'form' | 'raw'>('json')
const jsonBodyText = ref('{\n  \n}')
const rawBodyText = ref('')
const jsonError = ref('')
const bearerTokenInput = ref('{{token}}')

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
let envVarsLoadSeq = 0
let consumedInitialStepIndex = false

watch(
  selectedEnvId,
  async (envId) => {
    const seq = ++envVarsLoadSeq
    if (!envId || typeof environmentApi?.getVariables !== 'function') {
      loadedEnvVariables.value = []
      return
    }
    try {
      const vars = await environmentApi.getVariables(envId)
      if (seq !== envVarsLoadSeq) return
      loadedEnvVariables.value = Array.isArray(vars) ? vars : []
    } catch {
      if (seq === envVarsLoadSeq) loadedEnvVariables.value = []
    }
  },
  { immediate: true },
)

const currentEnvName = computed(() => selectedEnv.value?.name ?? '')

const currentEnvVariables = computed(() => {
  if (loadedEnvVariables.value.length) {
    return loadedEnvVariables.value.map((v) => ({
      key: v.key,
      value: String(v.value ?? ''),
    }))
  }
  const vars = (selectedEnv.value as Record<string, unknown> | null)?.variables
  if (!vars || typeof vars !== 'object') return []
  return Object.entries(vars as Record<string, unknown>).map(([key, value]) => ({
    key,
    value: String(value ?? ''),
  }))
})

const selectedEnvBaseUrl = computed(() => {
  const fromVars = currentEnvVariables.value.find(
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
        list.push({ name: ext.variable.trim(), stepName: s.name || `步骤 ${i + 1}` })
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
  { title: '接口名称', key: 'name', dataIndex: 'name' },
]

function draftStorageKey() {
  return `atp_api_scenario_draft_${props.projectId || 'default'}`
}

function saveDraftToStorage() {
  try {
    const snapshot = {
      editingCaseId: editingCaseId.value,
      scenarioName: scenarioName.value,
      scenarioDescription: scenarioDescription.value,
      selectedEnvId: selectedEnvId.value,
      selectedStepUid: selectedStepUid.value,
      isDirty: isDirty.value,
      steps: steps.value,
    }
    window.localStorage.setItem(draftStorageKey(), JSON.stringify(snapshot))
  } catch {}
}

function restoreDraftFromStorage(): boolean {
  try {
    const raw = window.localStorage.getItem(draftStorageKey())
    if (!raw) return false
    const parsed = JSON.parse(raw)
    if (!parsed || !Array.isArray(parsed.steps) || !parsed.steps.length) return false
    editingCaseId.value = parsed.editingCaseId ?? null
    scenarioName.value = parsed.scenarioName || '登录场景回归'
    scenarioDescription.value = parsed.scenarioDescription || ''
    if (parsed.selectedEnvId) selectedEnvId.value = parsed.selectedEnvId
    steps.value = parsed.steps
    const targetUid = parsed.selectedStepUid && steps.value.some((s) => s.uid === parsed.selectedStepUid)
      ? parsed.selectedStepUid
      : steps.value[0]?.uid ?? null
    selectedStepUid.value = targetUid
    loadStepIntoEditor(steps.value.find((s) => s.uid === targetUid) ?? null)
    isDirty.value = Boolean(parsed.isDirty)
    return true
  } catch {
    return false
  }
}

function markDirty() {
  isDirty.value = true
  precheckIssues.value = []
  saveDraftToStorage()
}

function normalizeAssertionForOrchestrator(raw: Record<string, unknown>) {
  const rawTarget = String(raw.target || 'status_code')
  const rawOperator = String(raw.operator || 'eq')
  const expression = String(raw.expression || '')
  const expected = raw.expected == null ? '' : String(raw.expected)

  let target = rawTarget
  if (rawTarget === 'body') {
    if (expression) {
      target = 'jsonpath'
    } else {
      target = 'body_contains'
    }
  } else if (rawTarget === 'header') {
    target = 'response_header'
  } else if (!['status_code', 'jsonpath', 'body_contains', 'response_header'].includes(rawTarget)) {
    target = 'body_contains'
  }

  let operator = rawOperator
  if (rawOperator === 'exists') operator = 'not_empty'
  else if (!['eq', 'ne', 'contains', 'not_empty'].includes(rawOperator)) operator = 'eq'

  return {
    target,
    operator,
    expression,
    expected,
    description: typeof raw.description === 'string' ? raw.description : undefined,
  }
}

function toOrchestratorStep(raw: ApiScenarioStep, sourceCaseId?: number): OrchestratorStep {
  return {
    uid: nextUid(),
    sourceCaseId: sourceCaseId ?? (typeof raw.sourceCaseId === 'number' ? raw.sourceCaseId : undefined),
    sourceCaseFingerprint: typeof raw.sourceCaseFingerprint === 'string' ? raw.sourceCaseFingerprint : undefined,
    name: raw.name || '未命名步骤',
    method: (raw.method || 'GET').toUpperCase(),
    url: raw.url || '',
    headers: { ...(raw.headers || {}) },
    params: { ...(raw.params || {}) },
    cookies: { ...(raw.cookies || {}) },
    body_type: (raw.body_type as any) || 'none',
    body: raw.body ?? '',
    assertions: Array.isArray(raw.assertions) && raw.assertions.length
      ? raw.assertions.map((a) => normalizeAssertionForOrchestrator(a as Record<string, unknown>))
      : [{ target: 'status_code', operator: 'eq', expected: '200' }],
    extractions: Array.isArray(raw.extractions) ? raw.extractions.map((e) => ({ ...e })) : [],
    timeout: Math.min(Math.max(Number(raw.timeout || 30), 1), 60),
  }
}

function refreshJsonFieldRowsFromStep(step: OrchestratorStep | null) {
  if (!step || step.body_type !== 'json') {
    jsonFieldRows.value = []
    return
  }
  const source = typeof step.body === 'string'
    ? (() => { try { return JSON.parse(step.body) } catch { return null } })()
    : step.body
  if (source && typeof source === 'object' && !Array.isArray(source)) {
    jsonFieldRows.value = Object.entries(source as Record<string, unknown>).map(([key, value]) => ({
      key,
      value: typeof value === 'string' ? value : JSON.stringify(value),
    }))
  } else {
    jsonFieldRows.value = []
  }
}

function loadStepIntoEditor(step: OrchestratorStep | null) {
  if (!step) return
  queryParamRows.value = Object.entries(step.params || {}).map(([key, value]) => ({
    key,
    value: String(value ?? ''),
  }))
  headerRows.value = Object.entries(step.headers || {}).map(([key, value]) => ({
    key,
    value: String(value ?? ''),
  }))
  const bt = step.body_type || 'none'
  currentBodyType.value = bt === 'json' || bt === 'form' || bt === 'raw' ? bt : 'none'
  jsonEditMode.value = 'raw'
  jsonError.value = ''

  if (bt === 'json') {
    if (typeof step.body === 'string') {
      jsonBodyText.value = step.body || '{\n  \n}'
    } else if (step.body && typeof step.body === 'object') {
      jsonBodyText.value = JSON.stringify(step.body, null, 2)
    } else {
      jsonBodyText.value = '{\n  \n}'
    }
    refreshJsonFieldRowsFromStep(step)
    requestSubTab.value = 'body'
  } else if (bt === 'form') {
    const obj = typeof step.body === 'object' && step.body ? (step.body as Record<string, unknown>) : {}
    formBodyRows.value = Object.entries(obj).map(([key, value]) => ({ key, value: String(value ?? '') }))
    jsonFieldRows.value = []
    requestSubTab.value = 'body'
  } else if (bt === 'raw') {
    rawBodyText.value = typeof step.body === 'string' ? step.body : JSON.stringify(step.body ?? '')
    jsonFieldRows.value = []
    requestSubTab.value = 'body'
  } else {
    jsonFieldRows.value = []
    requestSubTab.value = queryParamRows.value.length ? 'params' : 'body'
  }
}

function selectStep(uid: string) {
  selectedStepUid.value = uid
  loadStepIntoEditor(steps.value.find((s) => s.uid === uid) ?? null)
}

function resetExecutionState() {
  runtimeVariables.value = {}
  stepDebugResults.value = {}
  pendingSuggestions.value = null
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
  if (sc.env_id) selectedEnvId.value = sc.env_id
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
    resetExecutionState()
    editingCaseId.value = null
    editingScenarioVersion.value = undefined
    scenarioName.value = '登录场景回归'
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
        restoreDraftFromStorage()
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
      scenarioName.value = `场景编排 - ${names.slice(0, 2).join(' → ')}${names.length > 2 ? ` 等${names.length}步` : ''}`
      selectedStepUid.value = steps.value[0]?.uid ?? null
      loadStepIntoEditor(steps.value[0] ?? null)
      isDirty.value = true
      saveDraftToStorage()
      void refreshStepSyncStatuses()
    } else if (!steps.value.length) {
      if (restoreDraftFromStorage()) {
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
  () => [scenarioName.value, scenarioDescription.value, selectedStepUid.value],
  () => {
    if (steps.value.length) {
      saveDraftToStorage()
    }
  },
)

watch(
  () => props.environments,
  (envs) => {
    if (!envs.length) {
      selectedEnvId.value = undefined
      return
    }
    if (!selectedEnvId.value || !envs.some((env) => env.id === selectedEnvId.value)) {
      selectedEnvId.value = envs[0].id
    }
  },
  { immediate: true },
)

function addBlankStep() {
  const newStep = toOrchestratorStep({
    name: `请求步骤 ${steps.value.length + 1}`,
    method: 'POST',
    url: '',
    headers: { 'Content-Type': 'application/json' },
    params: {},
    body_type: 'json',
    body: { pageNo: 1, pageSize: 10 },
    assertions: [{ target: 'status_code', operator: 'eq', expected: '200' }],
    extractions: [],
  })
  steps.value.push(newStep)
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
  addingLibrarySteps.value = true
  try {
    let lastUid: string | null = null
    for (const id of selectedLibraryIds.value) {
      try {
        const detail = await caseApi.get(id)
        const parsed = parseStepFromCase(detail)
        const step = toOrchestratorStep(parsed, id)
        steps.value.push(step)
        lastUid = step.uid
      } catch {
        const summary = props.cases.find((c) => c.id === id)
        if (summary) {
          const step = toOrchestratorStep({ name: summary.name, method: 'GET', url: '' }, id)
          steps.value.push(step)
          lastUid = step.uid
        }
      }
    }
    if (lastUid) {
      selectStep(lastUid)
    }
    addStepDrawerOpen.value = false
    markDirty()
  } finally {
    addingLibrarySteps.value = false
  }
}

function handleStepAction(action: string, index: number) {
  const target = steps.value[index]
  if (!target) return
  if (action === 'duplicate') {
    const clone: OrchestratorStep = JSON.parse(JSON.stringify(target))
    clone.uid = nextUid()
    clone.name = `${target.name} (副本)`
    steps.value.splice(index + 1, 0, clone)
    selectStep(clone.uid)
    markDirty()
  } else if (action === 'up' && index > 0) {
    const tmp = steps.value[index - 1]
    steps.value[index - 1] = target
    steps.value[index] = tmp
    markDirty()
  } else if (action === 'down' && index < steps.value.length - 1) {
    const tmp = steps.value[index + 1]
    steps.value[index + 1] = target
    steps.value[index] = tmp
    markDirty()
  } else if (action === 'remove') {
    steps.value.splice(index, 1)
    if (selectedStepUid.value === target.uid) {
      selectStep(steps.value[0]?.uid ?? '')
    }
    markDirty()
  }
}

function addQueryParamRow() {
  queryParamRows.value.push({ key: '', value: '' })
}
function removeQueryParamRow(idx: number) {
  queryParamRows.value.splice(idx, 1)
  syncQueryParamsToStep()
}
function syncQueryParamsToStep() {
  if (!currentStep.value) return
  const map: Record<string, string> = {}
  for (const r of queryParamRows.value) {
    if (r.key.trim()) map[r.key.trim()] = r.value
  }
  currentStep.value.params = map
  markDirty()
}

function addHeaderRow() {
  headerRows.value.push({ key: '', value: '' })
}
function removeHeaderRow(idx: number) {
  headerRows.value.splice(idx, 1)
  syncHeadersToStep()
}
function syncHeadersToStep() {
  if (!currentStep.value) return
  const map: Record<string, string> = {}
  for (const r of headerRows.value) {
    if (r.key.trim()) map[r.key.trim()] = r.value
  }
  currentStep.value.headers = map
  markDirty()
}

function handleBodyTypeChange() {
  if (!currentStep.value) return
  currentStep.value.body_type = currentBodyType.value
  if (currentBodyType.value === 'none') {
    currentStep.value.body = ''
  } else if (currentBodyType.value === 'json') {
    syncJsonTextToStep()
  } else if (currentBodyType.value === 'form') {
    syncFormBodyToStep()
  } else {
    syncRawBodyToStep()
  }
  markDirty()
}

function syncJsonTextToStep() {
  if (!currentStep.value) return
  try {
    const parsed = JSON.parse(jsonBodyText.value)
    jsonError.value = ''
    currentStep.value.body = parsed
  } catch (e: any) {
    jsonError.value = `JSON 格式有误: ${e?.message || '请检查括号或引号'}`
    currentStep.value.body = jsonBodyText.value
  }
  markDirty()
}

function formatCurrentJsonBody() {
  try {
    const parsed = JSON.parse(jsonBodyText.value)
    jsonBodyText.value = JSON.stringify(parsed, null, 2)
    jsonError.value = ''
    if (currentStep.value) currentStep.value.body = parsed
  } catch {
    message.warning('当前 JSON 格式有误，无法格式化')
  }
}

function switchToJsonFieldsMode() {
  try {
    const parsed = JSON.parse(jsonBodyText.value)
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      jsonFieldRows.value = Object.entries(parsed).map(([key, value]) => ({
        key,
        value: typeof value === 'string' ? value : JSON.stringify(value),
      }))
    }
  } catch {
    // keep existing rows
  }
  jsonEditMode.value = 'fields'
}

function addJsonFieldRow() {
  jsonFieldRows.value.push({ key: '', value: '' })
}
function removeJsonFieldRow(idx: number) {
  jsonFieldRows.value.splice(idx, 1)
  syncJsonFieldsToStep()
}
function setJsonFieldVar(idx: number, varName: string) {
  if (varName === '__empty') return
  if (jsonFieldRows.value[idx]) {
    const token = varName.startsWith('{{') && varName.endsWith('}}') ? varName : `{{${varName}}}`
    jsonFieldRows.value[idx].value = token
    syncJsonFieldsToStep()
  }
}
function syncJsonFieldsToStep() {
  if (!currentStep.value) return
  const obj: Record<string, unknown> = {}
  for (const r of jsonFieldRows.value) {
    const k = r.key.trim()
    if (!k) continue
    const raw = r.value.trim()
    if (raw === 'true') obj[k] = true
    else if (raw === 'false') obj[k] = false
    else if (raw === 'null') obj[k] = null
    else if (/^-?\d+(\.\d+)?$/.test(raw)) obj[k] = Number(raw)
    else if ((raw.startsWith('{') && raw.endsWith('}')) || (raw.startsWith('[') && raw.endsWith(']'))) {
      try {
        obj[k] = JSON.parse(raw)
      } catch {
        obj[k] = r.value
      }
    } else {
      obj[k] = r.value
    }
  }
  jsonBodyText.value = JSON.stringify(obj, null, 2)
  currentStep.value.body = obj
  markDirty()
}

function addFormBodyRow() {
  formBodyRows.value.push({ key: '', value: '' })
}
function removeFormBodyRow(idx: number) {
  formBodyRows.value.splice(idx, 1)
  syncFormBodyToStep()
}
function syncFormBodyToStep() {
  if (!currentStep.value) return
  const map: Record<string, string> = {}
  for (const r of formBodyRows.value) {
    if (r.key.trim()) map[r.key.trim()] = r.value
  }
  currentStep.value.body = map
  markDirty()
}

function syncRawBodyToStep() {
  if (!currentStep.value) return
  currentStep.value.body = rawBodyText.value
  markDirty()
}

function applyBearerTokenToHeader() {
  if (!currentStep.value) return
  const tokenVal = bearerTokenInput.value.trim()
  if (!tokenVal) return
  const fullVal = tokenVal.toLowerCase().startsWith('bearer ') ? tokenVal : `Bearer ${tokenVal}`
  const existing = headerRows.value.find((r) => r.key.toLowerCase() === 'authorization')
  if (existing) {
    existing.value = fullVal
  } else {
    headerRows.value.push({ key: 'Authorization', value: fullVal })
  }
  syncHeadersToStep()
  requestSubTab.value = 'headers'
  message.success('已写入 Authorization 请求头')
}

function insertVariableIntoUrl(varName: string) {
  if (varName === '__none' || !currentStep.value) return
  const token = varName.startsWith('{{') && varName.endsWith('}}') ? varName : `{{${varName}}}`
  currentStep.value.url = `${currentStep.value.url || ''}${token}`
  markDirty()
}

function applyKvEntriesToRows(rowsRef: { value: Array<{ key: string; value: string }> }, entries: Record<string, string>) {
  for (const [k, v] of Object.entries(entries)) {
    const existing = rowsRef.value.find((r) => r.key.toLowerCase() === k.toLowerCase())
    if (existing) {
      existing.value = v
    } else {
      rowsRef.value.push({ key: k, value: v })
    }
  }
}

function applyStepParamPreset(presetId: string) {
  const preset = PARAM_PRESETS.find((item) => item.id === presetId)
  if (!preset || !currentStep.value) return
  applyKvEntriesToRows(queryParamRows, preset.entries)
  syncQueryParamsToStep()
  message.success(`已应用参数预设：${preset.label}`)
}

function applyStepHeaderPreset(presetId: string) {
  const preset = HEADER_PRESETS.find((item) => item.id === presetId)
  if (!preset || !currentStep.value) return
  applyKvEntriesToRows(headerRows, preset.entries)
  syncHeadersToStep()
  message.success(`已应用请求头预设：${preset.label}`)
}

function applyStepJsonBodyTemplate(templateId: string) {
  const tpl = stepBodyTemplates.value.find((item) => item.id === templateId)
  if (!tpl || !currentStep.value) return
  jsonBodyText.value = tpl.value
  syncJsonTextToStep()
  refreshJsonFieldRowsFromStep(currentStep.value)
  message.success(`已填充 Body 模板：${tpl.label}`)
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
  message.success(`已加载场景模板：${tpl.label}`)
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

function buildEffectiveVarMap(): Record<string, string> {
  const map: Record<string, string> = {}
  for (const ev of currentEnvVariables.value) {
    map[ev.key] = ev.value
  }
  if (!map.base_url && selectedEnvBaseUrl.value) {
    map.base_url = selectedEnvBaseUrl.value
  }
  Object.assign(map, runtimeVariables.value)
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
  res: { status_code: number; body: string; body_json: unknown; headers: Record<string, string> },
) {
  const details: Array<{ label: string; passed: boolean; actual: string }> = []
  let allPassed = true
  for (const a of step.assertions || []) {
    let actualVal = ''
    let passed = false
    const expected = String(a.expected ?? '')
    if (a.target === 'status_code') {
      actualVal = String(res.status_code)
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
    else if (a.operator === 'ne') passed = actualVal !== expected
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
      if (found) runtimeVariables.value[varName] = String(found[1])
    } else if (ext.type === 'regex') {
      try {
        const reg = new RegExp(expr)
        const textSource = res.body || (res.body_json ? JSON.stringify(res.body_json) : '')
        const matched = reg.exec(textSource)
        if (matched) {
          runtimeVariables.value[varName] = matched[1] !== undefined ? String(matched[1]) : String(matched[0])
        }
      } catch {
        // 无效正则忽略
      }
    } else {
      const val = resolveJsonPathValue(res.body_json, expr)
      if (val !== undefined && val !== null) {
        runtimeVariables.value[varName] = typeof val === 'object' ? JSON.stringify(val) : String(val)
      }
    }
  }
}

async function executeSingleStepDebug(step: OrchestratorStep): Promise<boolean> {
  if (!props.projectId) {
    message.warning('请先选择项目后再执行调试')
    return false
  }
  const vars = buildEffectiveVarMap()
  let rawUrl = interpolateString(step.url || '', vars).trim()
  if (!rawUrl) {
    message.warning(`步骤【${step.name}】缺少请求地址`)
    return false
  }
  if (rawUrl.startsWith('/') && selectedEnvBaseUrl.value) {
    rawUrl = `${selectedEnvBaseUrl.value.replace(/\/+$/, '')}${rawUrl}`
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

  const res = await caseApi.previewRequest(props.projectId, {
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
    env_id: selectedEnvId.value ?? null,
  })

  let parsedBodyJson: unknown = null
  if (res.body) {
    try {
      parsedBodyJson = JSON.parse(res.body)
    } catch {
      parsedBodyJson = null
    }
  }

  const evalPayload = {
    status_code: res.status_code,
    body: res.body,
    body_json: parsedBodyJson,
    headers: res.headers || {},
  }

  const { allPassed, details } = evaluateStepAssertions(step, evalPayload)
  extractStepVariables(step, evalPayload)
  const hasExplicitAssertions = (step.assertions || []).length > 0
  const passed = hasExplicitAssertions ? allPassed : (res.status_code > 0 && res.status_code < 400)

  stepDebugResults.value[step.uid] = {
    status_code: res.status_code,
    elapsed_ms: res.duration_ms,
    body: res.body,
    body_json: parsedBodyJson,
    headers: res.headers || {},
    passed,
    assertionDetails: details,
  }
  return stepDebugResults.value[step.uid].passed
}

async function debugCurrentStep(mode: 'single' | 'through') {
  if (!currentStep.value || !props.canModify) return
  debugging.value = true
  try {
    if (mode === 'through') {
      runtimeVariables.value = {}
      pendingSuggestions.value = null
      const targetIdx = currentStepIndex.value
      for (let i = 0; i <= targetIdx; i++) {
        const s = steps.value[i]
        selectStep(s.uid)
        await executeSingleStepDebug(s)
      }
      message.success(`已从第 1 步连续执行至步骤 ${targetIdx + 1}`)
    } else {
      await executeSingleStepDebug(currentStep.value)
    }
  } catch (err: unknown) {
    message.error(`调试请求失败: ${extractApiError(err, '请检查地址或网络')}`)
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
          displayValue: Array.isArray(v) ? `Array(${v.length})` : '{对象}',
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
    stepName: s.name || `步骤 ${stepIndex + 1}`,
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
          description: `从 ${srcStep.name} 提取引用`,
        })
        const rawVal = flattenDebugJsonFields(stepDebugResults.value[srcStep.uid]?.body_json)
          .find((f) => f.path === payload.path)?.rawValue
        if (rawVal !== undefined && rawVal !== null) {
          runtimeVariables.value[varName] = String(rawVal)
        }
        token = `{{${varName}}}`
        message.success(`已在「${srcStep.name}」自动提取 ${token}`)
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
    name: step.name || `步骤 ${idx + 2 + offset}`,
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
    message.warning('请至少选择一个后续步骤')
    return
  }
  if (applyAuthMode.value === 'header' && !applyAuthHeaderName.value.trim()) {
    message.warning('请输入自定义请求头名称')
    return
  }

  const targets = downstreamAuthCandidates.value.filter((c) => applyAuthTargetUids.value.includes(c.uid))
  if (targets.some((c) => hasStepAuthConflict(c.step) && !applyAuthConflicts.value[c.uid])) {
    message.warning('存在已有鉴权配置的步骤，请逐项选择保留或替换')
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
      description: '自动提取鉴权凭证',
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
  message.success(`已为 ${appliedCount} 个后续步骤注入 ${headerName} 引用 {{${varName}}}`)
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
      message.info(`已过滤 ${result.filtered_count} 条无效/动态固定值建议`)
    }
  } catch (error: unknown) {
    message.error(`生成建议失败: ${extractApiError(error, '请稍后重试')}`)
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
    message.info('建议均已存在或未勾选任何建议')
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
  message.success('已撤销上次应用的 AI 建议')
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
  message.success(`已添加校验: ${field.path}`)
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
  message.success(`已提取变量 {{${varName}}} = ${field.path}`)
}

async function handleSaveScenario(silent = false): Promise<number | null> {
  if (!props.projectId) {
    message.warning('请先选择所属项目')
    return null
  }
  if (!scenarioName.value.trim()) {
    message.warning('请输入场景名称')
    return null
  }
  if (!steps.value.length) {
    message.warning('请至少添加一个接口步骤')
    return null
  }

  saving.value = true
  try {
    const serializedSteps = steps.value.map((s, idx) => ({
      uid: s.uid,
      name: s.name || `步骤 ${idx + 1}`,
      method: (s.method || 'GET').toUpperCase(),
      url: s.url || '/',
      headers: s.headers || {},
      params: s.params || {},
      cookies: s.cookies || {},
      body_type: s.body_type || 'none',
      body: s.body ?? '',
      assertions: s.assertions || [],
      extractions: s.extractions || [],
      depends_on: idx > 0 ? [idx - 1] : [],
      timeout: Math.min(Math.max(Number(s.timeout || 30), 1), 60),
      retry_count: s.retry_count ?? 0,
      sourceCaseId: s.sourceCaseId,
      sourceCaseFingerprint: s.sourceCaseFingerprint,
      ...(s.sourceSnapshot ? { sourceSnapshot: s.sourceSnapshot } : {}),
      ...(s.overriddenFields ? { overriddenFields: s.overriddenFields } : {}),
    }))

    const payload = {
      project_id: props.projectId,
      module_id: props.moduleId,
      name: scenarioName.value.trim(),
      description: scenarioDescription.value.trim(),
      env_id: selectedEnvId.value ?? null,
      ...(editingCaseId.value && editingScenarioVersion.value ? { version: editingScenarioVersion.value } : {}),
      steps: serializedSteps,
    }

    if (editingCaseId.value) {
      const updated = await apiScenarioApi.update(editingCaseId.value, payload)
      editingScenarioVersion.value = updated.version ?? editingScenarioVersion.value
      isDirty.value = false
      saveDraftToStorage()
      if (!silent) message.success('已保存到自动化场景列表')
      emit('saved', updated.id)
      return updated.id
    } else {
      const created = await apiScenarioApi.create(payload)
      editingCaseId.value = created.id
      editingScenarioVersion.value = created.version ?? 1
      isDirty.value = false
      saveDraftToStorage()
      if (!silent) message.success(`已保存到自动化场景列表（${created.scenario_code}）`)
      emit('saved', created.id)
      return created.id
    }
  } catch (err: unknown) {
    message.error(`保存场景失败: ${extractApiError(err, '请检查输入')}`)
    return null
  } finally {
    saving.value = false
  }
}

async function handleRunScenario() {
  if (!steps.value.length || !props.canModify) return
  runningScenario.value = true
  let scenarioId = editingCaseId.value
  const startedAt = performance.now()
  try {
    if (!scenarioId || isDirty.value) {
      scenarioId = await handleSaveScenario(true)
      if (!scenarioId) return
    }
    resetExecutionState()
    let allPassed = true
    let passedCount = 0
    for (let i = 0; i < steps.value.length; i++) {
      const s = steps.value[i]
      selectStep(s.uid)
      const stepOk = await executeSingleStepDebug(s)
      if (stepOk) {
        passedCount++
      } else {
        allPassed = false
      }
    }
    const durationMs = Math.round(performance.now() - startedAt)
    if (scenarioId) {
      await apiScenarioApi.recordRun(scenarioId, {
        status: allPassed ? 'passed' : 'failed',
        duration_ms: durationMs,
      })
      emit('saved', scenarioId)
    }
    if (allPassed) {
      message.success(`场景执行全部通过（${passedCount}/${steps.value.length} 步，耗时 ${durationMs} ms）`)
    } else {
      message.warning(`场景执行完成：${passedCount}/${steps.value.length} 步通过（耗时 ${durationMs} ms）`)
    }
  } catch (err: unknown) {
    const durationMs = Math.round(performance.now() - startedAt)
    if (scenarioId) {
      try {
        await apiScenarioApi.recordRun(scenarioId, { status: 'failed', duration_ms: durationMs })
        emit('saved', scenarioId)
      } catch {}
    }
    message.error(`运行场景失败: ${extractApiError(err, '请稍后重试')}`)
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
    editingCaseId.value = null
    editingScenarioVersion.value = undefined
    scenarioName.value = '新接口自动化场景'
    scenarioDescription.value = ''
    steps.value = []
    stepDebugResults.value = {}
    addBlankStep()
    isDirty.value = false
    saveDraftToStorage()
    runtimeVariables.value = {}
    message.success('已新建空白场景')
  } else if (key === 'clear_debug') {
    stepDebugResults.value = {}
    runtimeVariables.value = {}
    message.info('已清空调试结果')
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
    label: `${idx + 1}. ${step.name || `步骤 ${idx + 1}`}`,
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
  return steps.value.map((step, idx) => {
    const id = `step_${idx + 1}`
    const explicitDeps = Array.isArray(step.depends_on)
      ? step.depends_on
          .map((d) => Number(d))
          .filter((d) => Number.isInteger(d) && d >= 0 && d < steps.value.length && d !== idx)
          .map((d) => `step_${d + 1}`)
      : []
    const dependsOn = explicitDeps.length ? explicitDeps : idx > 0 ? [`step_${idx}`] : []
    const extractions: Record<string, string> = {}
    for (const ex of step.extractions || []) {
      const varName = ex.variable?.trim()
      if (varName) {
        extractions[varName] = ex.expression?.trim() || '$'
      }
    }
    return {
      id,
      name: step.name || `步骤 ${idx + 1}`,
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
  for (const ev of currentEnvVariables.value) {
    if (ev.key) ctx[ev.key] = ev.value
  }
  if (!ctx.base_url && selectedEnvBaseUrl.value) {
    ctx.base_url = selectedEnvBaseUrl.value
  }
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
      message.error(extractApiError(err, '停止调试失败'))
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
const editingScenarioVersion = ref<number | undefined>(undefined)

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
    message.error(extractApiError(err, '获取源接口变更对比失败'))
  }
}

function formatDiffVal(val: unknown): string {
  if (val === undefined || val === null || val === '') return '（空）'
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
    message.warning('存在局部修改冲突字段，请逐项选择保留或覆盖')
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
    message.success('已同步最新源接口配置到当前场景草稿，请记得保存')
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
    uid: step.uid,
    name: step.name || `步骤 ${idx + 1}`,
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
      message.success('运行前预检全部通过')
    } else {
      precheckIssues.value = res.issues || []
      const first = res.issues[0]
      if (first) locatePrecheckIssue(first)
      message.warning(`预检发现 ${res.issues.length} 项问题：${first?.message || '请检查步骤配置'}`)
    }
  } catch (err: unknown) {
    message.error(extractApiError(err, '预检失败'))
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
      message.success(stepRes.status === 'unchecked' ? '离线重验完成：当前未配置断言（UNCHECKED）' : '已基于缓存响应完成离线重验（未重发请求）')
      return
    }
    const { allPassed, details } = evaluateStepAssertions(step, response)
    response.assertionDetails = details
    response.passed = (step.assertions || []).length > 0 ? allPassed : false
    message.success((step.assertions || []).length > 0 ? '已基于当前缓存响应完成离线重验（未重发请求）' : '当前步骤尚未配置断言（UNCHECKED）')
  } catch (err: unknown) {
    message.error(extractApiError(err, '离线重验失败'))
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
  if (!steps.value.length || !props.canModify || !props.projectId) return
  batchSuggestLoading.value = true
  batchAiDrawerOpen.value = true
  batchAiPhase.value = 'running'
  batchAiItems.value = []
  batchApplyOutcome.value = null
  try {
    if (apiDebugSessionId.value && typeof apiScenarioApi.deleteDebugSession === 'function') {
      await apiScenarioApi.deleteDebugSession(apiDebugSessionId.value).catch(() => undefined)
      apiDebugSessionId.value = null
    }
    const created = await apiScenarioApi.createDebugSession({
      project_id: props.projectId,
      editor_id: `scenario-${editingCaseId.value ?? 'draft'}`,
      env_id: selectedEnvId.value,
    })
    apiDebugSessionId.value = created.session_id
    const debugSteps = buildScenarioDebugStepsPayload()
    const execRes = await apiScenarioApi.executeDebugSession(created.session_id, {
      steps: debugSteps,
      mode: 'collect',
      extra_vars: buildInitialScenarioContext(),
    })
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
      project_id: props.projectId,
      debug_session_id: created.session_id,
      steps: debugSteps,
    })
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
    batchAiPhase.value = 'review'
    message.error(extractApiError(err, 'AI 批量生成校验失败'))
  } finally {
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
      message.success(`AI 批量校验完成：已应用 ${addedTotal} 条建议并离线重验 ${recheckedSteps} 步`)
    } else {
      message.info('未选中需要新增的断言或取值建议')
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
  message.success('已撤销上次批量应用的 AI 建议')
}

function handleBatchAiSuggest() {
  if (!steps.value.length || !props.canModify || !props.projectId) return
  Modal.confirm({
    title: '确认执行「AI 批量生成校验」',
    content: '该操作会以收集模式真实请求当前场景全部步骤以获取响应（写入接口可能产生业务数据），是否继续？',
    okText: '继续执行',
    cancelText: '取消',
    onOk: () => runBatchAiSuggest(),
  })
}

onBeforeUnmount(() => {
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
    dagValidationError.value = extractApiError(err, '工作流拓扑校验失败')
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
    message.error(extractApiError(err, '启动调试会话失败'))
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
    message.error(extractApiError(err, '单步执行失败'))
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
    message.error(extractApiError(err, '继续执行失败'))
  } finally {
    debugBusy.value = false
  }
}

async function handleStopDebug() {
  if (!debugSession.value) return
  debugBusy.value = true
  try {
    await releaseActiveDebugSession(false)
    message.info('已停止调试会话')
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
  display: flex;
  flex-direction: column;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  overflow: hidden;
  min-height: 700px;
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
  padding: 16px 20px;
  border-right: 1px solid var(--c-border);
  overflow-y: auto;
  min-width: 0;
}

.step-title-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

.step-name-input {
  max-width: 320px;
  font-weight: 600;
}

.step-origin-tag {
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.request-address-grid {
  display: grid;
  grid-template-columns: 104px minmax(0, 1fr);
  gap: 10px;
  margin-bottom: 14px;
}

.field-label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text-secondary);
  margin-bottom: 6px;
}

.method-select {
  width: 100%;
}

.url-input-group {
  display: flex;
  align-items: center;
  gap: 8px;
}

.url-input {
  flex: 1;
  min-width: 0;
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

.response-empty-hint {
  padding: 24px 8px;
  color: var(--c-text-tertiary);
  font-size: 12.5px;
}

.response-status-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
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

@media (min-width: 1360px) {
  .scenario-orchestrator {
    height: 100%;
    min-height: 0;
  }
  .scenario-workspace {
    grid-template-columns: 224px minmax(0, 1.15fr) minmax(320px, 0.95fr);
    min-height: 0;
    overflow: hidden;
  }
  .steps-flow-pane,
  .step-inspector-pane,
  .step-response-pane {
    height: 100%;
    min-height: 0;
    overflow-y: auto;
  }
}

@media (max-width: 1359px) {
  .scenario-workspace {
    grid-template-columns: 205px minmax(0, 1fr);
  }
  .step-response-pane {
    grid-column: 1 / -1;
    border-top: 1px solid var(--c-border);
  }
}
</style>

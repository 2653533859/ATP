<template>
  <div class="graphite-page case-page">
    <header class="view-heading">
      <div class="view-actions">
        <h1>{{ t('case.title') }}</h1>
        <div v-if="selectedProjectId" class="case-inline-metrics">
          <span>{{ t('case.list.showing') }} <b>{{ filteredCases.length }}</b> / {{ cases.length }}</span>
          <span>{{ t('case.list.modules') }} <b>{{ moduleCount }}</b></span>
          <span :class="{ 'is-warn': pendingReviewCount > 0 }">{{ t('case.list.pending') }} <b>{{ pendingReviewCount }}</b></span>
          <span :class="{ 'is-danger': flakyCaseCount > 0 }">{{ t('case.list.flaky') }} <b>{{ flakyCaseCount }}</b></span>
        </div>
      </div>
      <div class="view-actions">
        <a-button @click="router.push({ name: 'projects' })">{{ t('case.project_management') }}</a-button>
        <a-button :disabled="!selectedProjectId" @click="refreshCurrentProject">{{ t('common.refresh') }}</a-button>
      </div>
    </header>

    <a-alert
      v-if="pendingAiGeneration"
      type="info"
      show-icon
      closable
      class="ai-route-notice"
      :message="t('case.ai.title')"
      :description="t('case.ai.select_module_alert')"
      @close="clearPendingAiGeneration"
    />

    <template v-if="selectedProjectId">
      <div class="workspace" :class="{ 'tree-collapsed': !moduleTreeVisible }">
        <div v-show="moduleTreeVisible" class="side-panel">
          <ModuleTree
            :key="selectedProjectId"
            :project-id="selectedProjectId"
            :module-type="activeModuleDomain"
            :selected-module-id="selectedModuleId"
            show-reset
            :reset-disabled="!selectedModuleId"
            @select="onModuleSelect"
            @reset="clearModuleFilter"
            @changed="loadModules(true)"
          />
        </div>

        <div class="main-panel">
          <div class="table-card">
            <div class="integrated-table-header">
              <div class="integrated-header-left">
                <a-tooltip :title="moduleTreeVisible ? t('case.list.collapse') : t('case.list.expand')">
                  <a-button
                    class="module-tree-toggle-btn"
                    type="text"
                    :aria-label="moduleTreeVisible ? t('case.list.collapse') : t('case.list.expand')"
                    :aria-expanded="moduleTreeVisible"
                    data-test="toggle-module-tree"
                    @click="toggleModuleTree"
                  >
                    <FolderOpenOutlined />
                  </a-button>
                </a-tooltip>
                <div class="category-tabs-pill">
                  <button
                    type="button"
                    class="category-pill-btn"
                    :class="{ 'is-active': activeCategoryTab === 'all' }"
                    :aria-pressed="activeCategoryTab === 'all'"
                    @click="handleCategoryTabChange('all')"
                  >
                    <span>{{ t('case.list.all') }}</span>
                    <span class="pill-count">{{ categoryCounts.all }}</span>
                  </button>
                  <button
                    type="button"
                    class="category-pill-btn pill-api"
                    :class="{ 'is-active': activeCategoryTab === 'api' }"
                    :aria-pressed="activeCategoryTab === 'api'"
                    @click="handleCategoryTabChange('api')"
                  >
                    <span>{{ t('case.list.api') }}</span>
                    <span class="pill-count">{{ categoryCounts.api }}</span>
                  </button>
                  <button
                    type="button"
                    class="category-pill-btn pill-web"
                    :class="{ 'is-active': activeCategoryTab === 'web' }"
                    :aria-pressed="activeCategoryTab === 'web'"
                    @click="handleCategoryTabChange('web')"
                  >
                    <span>Web</span>
                    <span class="pill-count">{{ categoryCounts.web }}</span>
                  </button>
                  <button
                    type="button"
                    class="category-pill-btn pill-mobile"
                    :class="{ 'is-active': activeCategoryTab === 'mobile' }"
                    :aria-pressed="activeCategoryTab === 'mobile'"
                    @click="handleCategoryTabChange('mobile')"
                  >
                    <span>APP</span>
                    <span class="pill-count">{{ categoryCounts.mobile }}</span>
                  </button>
                </div>
              </div>

              <div class="view-actions">
                <a-tag v-if="selectedModuleId" color="blue" class="selected-module-tag">
                  {{ activeModuleName }}
                </a-tag>
                <a-dropdown overlay-class-name="atp-compact-dropdown">
                  <a-button data-test="case-tools-menu-btn">{{ t('case.list.tools') }} <DownOutlined /></a-button>
                  <template #overlay>
                    <a-menu>
                      <a-menu-item key="import-zip" :disabled="!canModifyCases || importPreviewLoading" @click="triggerBatchImportZip">
                        <UploadOutlined /> {{ t('case.import_zip') }}
                      </a-menu-item>
                      <a-menu-item key="tpl" :disabled="!canModifyCases" @click="handleDownloadImportTemplate">
                        <DownloadOutlined /> {{ t('case.import_template') }}
                      </a-menu-item>
                      <a-menu-divider />
                      <a-menu-item key="api-wb" @click="router.push('/api-workbench')">
                        <ArrowRightOutlined /> 接口资产库 / 工作台
                      </a-menu-item>
                    </a-menu>
                  </template>
                </a-dropdown>
                <input
                  ref="importZipInputRef"
                  type="file"
                  accept=".zip"
                  class="sr-only-file-input"
                  data-test="import-zip-input"
                  @change="handleBatchImportInputChange"
                />
                <a-tooltip :title="caseCreateDisabledTip">
                  <a-button :disabled="!canModifyCases" @click="openAiGenerate">
                    <ThunderboltOutlined /> {{ t('case.ai_generate') }}
                  </a-button>
                </a-tooltip>
                <a-dropdown :disabled="!canModifyCases">
                  <template #overlay>
                    <a-menu>
                      <a-menu-item key="api" @click="openCreate('api')">{{ t('case.types.api') }}</a-menu-item>
                      <a-menu-item key="graphql" @click="openCreate('graphql')">{{ t('case.types.graphql') }}</a-menu-item>
                      <a-menu-item key="websocket" @click="openCreate('websocket')">{{ t('case.types.websocket') }}</a-menu-item>
                      <a-menu-item key="grpc" @click="openCreate('grpc')">{{ t('case.types.grpc') }}</a-menu-item>
                      <a-menu-item key="web" @click="openCreate('web')">{{ t('case.types.web') }}</a-menu-item>
                      <a-menu-item key="android" @click="openCreate('android')">{{ t('case.types.android') }}</a-menu-item>
                      <a-menu-item key="ios" @click="openCreate('ios')">{{ t('case.types.ios') }}</a-menu-item>
                    </a-menu>
                  </template>
                  <a-button type="primary" :disabled="!canModifyCases">
                    <PlusOutlined /> {{ t('case.new_case') }} <DownOutlined />
                  </a-button>
                </a-dropdown>
              </div>
            </div>

            <div class="toolbar-main view-actions">
              <a-input-search
                v-model:value="keyword"
                :placeholder="t('case.search_placeholder')"
                style="width: 210px"
                allow-clear
                @search="handleSearch"
              />
              <a-select
                v-model:value="filterPriority"
                :aria-label="t('case.filters.priority')"
                :placeholder="t('case.filters.priority')"
                allow-clear
                style="width: 96px"
                :options="priorityOptions"
                @change="handleFilterChange"
              />
              <a-select
                v-model:value="filterLevel"
                :aria-label="t('case.filters.level')"
                :placeholder="t('case.filters.level')"
                allow-clear
                style="width: 102px"
              >
                <a-select-option value="smoke">{{ t('case.levels.smoke') }}</a-select-option>
                <a-select-option value="core">{{ t('case.levels.core') }}</a-select-option>
                <a-select-option value="regression">{{ t('case.levels.regression') }}</a-select-option>
                <a-select-option value="extended">{{ t('case.levels.extended') }}</a-select-option>
              </a-select>
              <a-button
                :type="showAdvancedFilters ? 'primary' : 'default'"
                class="adv-filter-btn"
                :aria-expanded="showAdvancedFilters"
                @click="showAdvancedFilters = !showAdvancedFilters"
              >
                <FilterOutlined /> {{ t('case.list.filters') }} <DownOutlined :class="{ 'rotate-180': showAdvancedFilters }" />
              </a-button>
              <a-button @click="handleResetFilters">{{ t('common.reset') }}</a-button>
            </div>

            <div
              v-if="activeCategoryTab === 'api' || showAdvancedFilters || activeFilterTags.length"
              class="integrated-sub-strip"
            >
              <div v-if="activeCategoryTab === 'api'" class="api-sub-category-pills">
                <button
                  type="button"
                  class="sub-pill-btn"
                  :class="{ 'is-active': apiSubFilter === 'all' }"
                  @click="apiSubFilter = 'all'"
                >
                  全部接口 ({{ apiCategoryCount }})
                </button>
                <button
                  type="button"
                  class="sub-pill-btn btn-scenario"
                  :class="{ 'is-active': apiSubFilter === 'scenario' }"
                  @click="apiSubFilter = 'scenario'"
                >
                  <ClusterOutlined /> 场景链路 ({{ apiScenarioCount }})
                </button>
                <button
                  type="button"
                  class="sub-pill-btn btn-single"
                  :class="{ 'is-active': apiSubFilter === 'single' }"
                  @click="apiSubFilter = 'single'"
                >
                  <ThunderboltOutlined /> 单接口 ({{ apiSingleCount }})
                </button>
              </div>

              <div v-if="showAdvancedFilters" class="filter-advanced-inline">
                <a-select
                  v-model:value="filterTags"
                  mode="tags"
                  allow-clear
                  class="case-tag-filter"
                  :aria-label="t('case.tag_input')"
                  :placeholder="t('case.tag_input')"
                  :options="tagOptions"
                  :token-separators="[',', '，']"
                  @change="handleSearch"
                />
                <a-radio-group v-if="filterTags.length > 1" v-model:value="tagMatch" @change="handleSearch">
                  <a-radio-button value="any">{{ t('case.tag_any') }}</a-radio-button>
                  <a-radio-button value="all">{{ t('case.tag_all') }}</a-radio-button>
                </a-radio-group>
                <a-select
                  v-model:value="filterStatus"
                  size="small"
                  :aria-label="t('case.filters.status')"
                  :placeholder="t('case.filters.status')"
                  allow-clear
                  style="width: 112px"
                  :options="statusOptions"
                  @change="handleFilterChange"
                />
                <a-select
                  v-model:value="filterReviewStatus"
                  size="small"
                  :aria-label="t('case.filters.review_status')"
                  :placeholder="t('case.filters.review_status')"
                  allow-clear
                  style="width: 120px"
                  :options="reviewStatusOptions"
                  @change="handleFilterChange"
                />
                <a-select
                  v-model:value="filterAutomationStatus"
                  size="small"
                  :aria-label="t('case.filters.automation_status')"
                  :placeholder="t('case.filters.automation_status')"
                  allow-clear
                  style="width: 120px"
                  :options="automationStatusOptions"
                  @change="handleFilterChange"
                />
              </div>

              <div v-if="activeFilterTags.length" class="active-filter-row" style="margin-top: 0">
                <span class="active-filter-label">{{ t('case.active_filters') }}</span>
                <a-tag
                  v-for="tag in activeFilterTags"
                  :key="tag.key"
                  closable
                  @close.prevent="clearFilter(tag.key)"
                >
                  {{ tag.label }}
                </a-tag>
                <a-button size="small" type="link" @click="handleResetFilters">{{ t('case.clear_filters') }}</a-button>
              </div>
            </div>

            <BatchOperationBar :selected-count="selectedRowKeys.length" @cancel="selectedRowKeys = []">
              <a-button size="small" @click="handleBatchExport">{{ t('case.export_csv') }}</a-button>
              <a-button size="small" @click="handleBatchExportZip">{{ t('case.export_zip') }}</a-button>
              <a-button size="small" :disabled="!canModifyCases" @click="confirmBatchCopy">
                {{ t('case.batch_copy') }}
              </a-button>
              <a-button size="small" :disabled="!canModifyCases" @click="openBatchMove">
                {{ t('case.batch_move') }}
              </a-button>
              <a-button size="small" danger :disabled="!canModifyCases" @click="confirmBatchDelete">
                {{ t('case.batch_delete') }}
              </a-button>
            </BatchOperationBar>
            <a-table
              class="records-table"
              table-layout="fixed"
              :columns="columns"
              :data-source="filteredCases"
              :loading="loading"
              row-key="id"
              size="small"
              :pagination="{ pageSize: 20, showSizeChanger: true }"
              :scroll="tableScroll"
              :row-selection="{ selectedRowKeys, columnWidth: 36, onChange: (keys: (string | number)[]) => (selectedRowKeys = keys as number[]) }"
            >
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'name'">
                <div class="case-single-line">
                  <span class="case-type-badge" :class="`badge-${record.case_type}`">
                    <ApiOutlined v-if="isApiType(record.case_type)" />
                    <GlobalOutlined v-else-if="record.case_type === 'web'" />
                    <AndroidOutlined v-else-if="record.case_type === 'android'" />
                    <AppleOutlined v-else-if="record.case_type === 'ios'" />
                    <span>{{ caseTypeShortLabel(record.case_type) }}</span>
                  </span>
                  <button
                    class="case-link-title"
                    type="button"
                    :title="`${record.name}${cleanSummary(record) ? ' · ' + cleanSummary(record) : ''}`"
                    @click="openDetail(record.id)"
                  >
                    {{ record.name }}
                  </button>
                  <span v-if="getApiMethod(record)" class="method-tag" :class="`method-${getApiMethod(record)}`">
                    {{ getApiMethod(record) }}
                  </span>
                  <span
                    v-if="isApiType(record.case_type) && (record.case_mode === 'scenario' || record.is_scenario)"
                    class="scenario-pipeline-tag"
                  >
                    场景 · {{ record.step_count || 2 }}步
                  </span>
                  <span v-if="record.ai_generated" class="ai-chip">AI</span>
                  <span
                    v-if="moduleNameMap[record.module_id] || record.module_id"
                    class="case-module-chip"
                    :title="moduleNameMap[record.module_id] ?? t('case.module_fallback', { id: record.module_id })"
                  >
                    {{ moduleNameMap[record.module_id] ?? t('case.module_fallback', { id: record.module_id }) }}
                  </span>
                </div>
              </template>
              <template v-else-if="column.key === 'level_priority'">
                <div class="level-priority-inline">
                  <button type="button" class="priority-tag" :class="{ 'is-danger': record.priority === 'P0' }" @click.stop="quickFilterPriority(record.priority)">{{ record.priority }}</button>
                  <button type="button" class="level-sub-text" @click.stop="quickFilterLevel(record.case_level)">{{ caseLevelLabel(record.case_level) }}</button>
                </div>
              </template>
              <template v-else-if="column.key === 'latest_run'">
                <a-popover trigger="click" placement="bottomRight">
                  <template #content>
                    <dl class="atp-meta-dl">
                      <dt>用例 ID</dt><dd>#{{ record.id }}</dd>
                      <dt>编号</dt><dd><code>{{ record.case_code }}</code></dd>
                      <dt v-if="getApiPath(record)">接口路径</dt><dd v-if="getApiPath(record)"><code>{{ getApiPath(record) }}</code></dd>
                      <dt>模块</dt><dd>{{ moduleNameMap[record.module_id] ?? t('case.module_fallback', { id: record.module_id }) }}</dd>
                      <dt>自动化</dt><dd>{{ automationStatusLabel(record.automation_status) }}</dd>
                      <dt>评审</dt><dd>{{ reviewStatusLabel(record.review_status) }}</dd>
                      <dt>更新时间</dt><dd>{{ formatLocalDateTime(record.updated_at || record.created_at, '-') }}</dd>
                    </dl>
                  </template>
                  <button type="button" class="run-meta-trigger" :title="t('case.list.info')">
                    <template v-if="getLatestRun(record.id)">
                      <span class="run-badge-line">
                        <span class="record-state" :data-status="getLatestRun(record.id)?.status">
                          {{ latestRunLabel(getLatestRun(record.id)?.status) }}
                        </span>
                        <span v-if="getLatestRun(record.id)?.duration_ms" class="run-duration">
                          {{ formatDuration(getLatestRun(record.id)?.duration_ms) }}
                        </span>
                      </span>
                      <span class="run-date-line">{{ formatShortTime(getLatestRun(record.id)?.created_at) }}</span>
                    </template>
                    <span v-else class="tag-none">{{ t('case.list.not_run') }}</span>
                  </button>
                </a-popover>
              </template>
              <template v-else-if="column.key === 'review_status'">
                <span :class="{ 'is-warn': record.review_status === 'pending', 'is-danger': record.review_status === 'rejected' }">
                  {{ reviewStatusLabel(record.review_status) }}
                </span>
              </template>
              <template v-else-if="column.key === 'stability'">
                <a-tooltip :title="flakyTooltip(asCase(record))">
                  <span v-if="!record.flaky_stats?.total_runs" class="tag-none stability-status-text">{{ t('case.flaky.no_runs') }}</span>
                  <span v-else class="stability-status-text" :class="record.flaky_stats?.is_flaky ? 'is-danger' : 'is-stable'">
                    {{ record.flaky_stats?.is_flaky ? t('case.flaky.flaky') : t('case.flaky.stable') }}
                  </span>
                </a-tooltip>
              </template>

              <template v-else-if="column.key === 'action'">
                <div class="atp-row-actions">
                  <a-tooltip :title="runDisabledTip(asCase(record))">
                    <a-button
                      type="link"
                      size="small"
                      :loading="runningId === record.id"
                      :disabled="!record.is_ready_for_execution || !canRunCases"
                      @click="handleRun(asCase(record))"
                    >
                      {{ t('case.actions.run') }}
                    </a-button>
                  </a-tooltip>
                  <a-tooltip :title="canModifyCases ? t('case.actions.edit') : t('case.msg.read_only_role')">
                    <a-button type="link" size="small" :disabled="!canModifyCases" @click="openEdit(asCase(record))">{{ t('case.actions.edit') }}</a-button>
                  </a-tooltip>
                  <a-dropdown overlay-class-name="atp-compact-dropdown">
                    <a-button type="link" size="small">
                      {{ t('common.more') }} <DownOutlined />
                    </a-button>
                    <template #overlay>
                      <a-menu>
                        <a-menu-item key="detail" @click="openDetail(record.id)">{{ t('case.actions.detail') }}</a-menu-item>
                        <a-menu-item key="copy" :disabled="!canModifyCases" @click="handleCopy(record.id)">{{ t('case.actions.copy') }}</a-menu-item>
                        <a-menu-item key="history" @click="openHistory(record.id)">
                          <HistoryOutlined /> {{ t('case.actions.history') }}
                        </a-menu-item>
                        <a-menu-divider />
                        <a-menu-item v-if="canSubmitReview(asCase(record))" key="submit-review" @click="handleWorkflow(asCase(record), 'submitReview')">
                          {{ t('case.actions.submit_review') }}
                        </a-menu-item>
                        <a-menu-item v-if="canApprove(asCase(record))" key="approve" @click="handleWorkflow(asCase(record), 'approve')">
                          {{ t('case.actions.approve') }}
                        </a-menu-item>
                        <a-menu-item v-if="canReject(asCase(record))" key="reject" @click="handleWorkflow(asCase(record), 'reject')">
                          {{ t('case.actions.reject') }}
                        </a-menu-item>
                        <a-menu-item v-if="canDeprecate(asCase(record))" key="deprecate" @click="handleWorkflow(asCase(record), 'deprecate')">
                          {{ t('case.actions.deprecate') }}
                        </a-menu-item>
                        <a-menu-item v-if="canReactivate(asCase(record))" key="reactivate" @click="handleWorkflow(asCase(record), 'reactivate')">
                          {{ t('case.actions.reactivate') }}
                        </a-menu-item>
                        <a-menu-divider />
                        <a-menu-item key="delete" :disabled="!canModifyCases" @click="confirmDelete(asCase(record))">
                          {{ t('case.actions.delete') }}
                        </a-menu-item>
                      </a-menu>
                    </template>
                  </a-dropdown>
                </div>
              </template>
            </template>
            <template #emptyText>
              <div v-if="loading" class="table-loading-placeholder" aria-hidden="true" />
              <div v-else-if="loadError" class="case-empty-state case-empty-error" data-test="case-load-error" role="alert">
                <ExclamationCircleOutlined class="empty-guide-icon" />
                <h4>用例加载失败</h4>
                <p>{{ loadError }}</p>
                <a-button type="primary" size="small" data-test="case-retry-btn" @click="loadCases">
                  重试
                </a-button>
              </div>
              <div v-else-if="hasActiveFilters" class="case-empty-state case-empty-filtered" data-test="case-empty-filtered">
                <FilterOutlined class="empty-guide-icon" />
                <h4>无匹配用例</h4>
                <p>当前筛选条件下没有找到匹配的用例，可清空条件后重新查看。</p>
                <a-button size="small" data-test="case-clear-filters-btn" @click="handleClearAllFilters">
                  {{ t('case.clear_filters') }}
                </a-button>
              </div>
              <div v-else class="case-empty-state case-empty-first-use" data-test="case-empty-first-use">
                <ApiOutlined class="empty-guide-icon" />
                <h4>当前项目暂无用例</h4>
                <p>新建接口、Web 或移动端用例，或通过右上角「导入与工具」批量导入。</p>
                <a-button
                  v-if="canModifyCases"
                  type="primary"
                  size="small"
                  data-test="case-empty-create-btn"
                  @click="openCreate('api')"
                >
                  <PlusOutlined /> {{ t('case.new_case') }}
                </a-button>
              </div>
            </template>
          </a-table>
          </div>
        </div>
      </div>
    </template>

    <a-result
      v-else
      status="info"
      data-test="unselected-project-result"
      :title="t('case.select_project_result')"
      :sub-title="t('case.select_project_subtitle')"
    >
      <template #extra>
        <a-space>
          <a-button
            v-if="projectOptions.length"
            type="primary"
            @click="handleSelectFirstProject"
          >
            {{ projectOptions[0]?.label ? t('case.enter_project', { name: projectOptions[0]?.label }) : t('case.select_project') }}
          </a-button>
          <a-button @click="router.push({ name: 'projects' })">
            {{ t('case.project_management') }}
          </a-button>
        </a-space>
      </template>
    </a-result>

    <CaseFormDrawer
      v-if="drawerOpen !== undefined"
      :open="drawerOpen"
      :module-id="editingCase ? selectedModuleId : createModuleId"
      :project-id="selectedProjectId"
      :edit-case="editingCase"
      :default-case-type="createCaseType"
      @close="drawerOpen = false"
      @saved="onSaved"
    />

    <WebCaseDrawer
      v-if="webDrawerOpen !== undefined"
      :open="webDrawerOpen"
      :module-id="webEditingCase ? selectedModuleId : createModuleId"
      :project-id="selectedProjectId"
      :edit-case="webEditingCase"
      @close="webDrawerOpen = false"
      @saved="onSaved"
    />

    <AndroidCaseDrawer
      v-if="androidDrawerOpen !== undefined"
      :open="androidDrawerOpen"
      :module-id="androidEditingCase ? selectedModuleId : createModuleId"
      :project-id="selectedProjectId"
      :edit-case="androidEditingCase"
      @close="androidDrawerOpen = false"
      @saved="onSaved"
    />

    <a-modal
      v-model:open="runModalOpen"
      :title="t('case.run_modal_title')"
      :ok-text="t('case.actions.run')"
      :cancel-text="t('common.cancel')"
      :confirm-loading="runConfirming"
      @ok="confirmRun"
    >
      <p class="run-tip">{{ t('case.run_modal_tip') }}</p>
      <a-select
        v-model:value="(runEnvId as number | undefined)"
        :aria-label="t('case.no_environment')"
        :placeholder="t('case.no_environment')"
        allow-clear
        style="width: 100%"
        :options="runEnvOptions"
        :loading="runEnvLoading"
      />
    </a-modal>

    <a-modal
      v-model:open="batchMoveOpen"
      :title="t('case.batch_move_title')"
      :ok-text="t('case.confirm_move')"
      :cancel-text="t('common.cancel')"
      :confirm-loading="batchMoveLoading"
      @ok="submitBatchMove"
    >
      <p class="run-tip">{{ t('case.batch_move_tip', { count: selectedRowKeys.length }) }}</p>
      <p v-if="batchMoveMixedDomains" class="run-tip is-warn">
        所选用例包含多种类型，仅可移动至「通用」模块
      </p>
      <a-select
        v-model:value="(batchMoveTargetId as number | undefined)"
        :aria-label="t('case.select_target_module')"
        :placeholder="t('case.select_target_module')"
        style="width: 100%"
        :options="batchMoveModuleOptions"
        show-search
        :filter-option="filterModuleOption"
      />
    </a-modal>

    <CaseHistoryDrawer
      v-if="historyOpen !== undefined"
      :open="historyOpen"
      :case-id="historyCaseId"
      :can-modify="canModifyCases"
      @close="historyOpen = false"
      @rolled="handleHistoryRolled"
    />

    <AIGenerateDrawer
      v-if="aiDrawerOpen !== undefined"
      :open="aiDrawerOpen"
      :project-id="selectedProjectId"
      :module-id="selectedModuleId"
      :initial-dataset-id="aiGenerationContext.datasetId"
      :initial-dataset-version="aiGenerationContext.datasetVersion"
      :initial-mock-rule-ids="aiGenerationContext.mockRuleIds"
      @close="handleAIDrawerClose"
      @saved="onSaved"
    />

    <a-modal
      v-model:open="importPreviewOpen"
      :title="t('case.import_preview.title')"
      :ok-text="t('case.import_preview.confirm')"
      :cancel-text="t('common.cancel')"
      :confirm-loading="importConfirming"
      :ok-button-props="{ disabled: !importPreview?.valid_count }"
      width="720px"
      @ok="confirmBatchImport"
    >
      <template v-if="importPreview">
        <a-alert
          class="import-preview-alert"
          :type="importPreview.invalid_count ? 'warning' : 'success'"
          show-icon
          :message="t('case.import_preview.summary', {
            total: importPreview.total,
            valid: importPreview.valid_count,
            invalid: importPreview.invalid_count,
          })"
        />
        <a-table
          size="small"
          :pagination="false"
          :columns="importPreviewColumns"
          :data-source="importPreview.preview_cases"
          row-key="row"
          :scroll="{ x: 620 }"
        />
        <div v-if="importPreview.errors.length" class="import-error-list">
          <div class="import-error-title">{{ t('case.import_preview.errors') }}</div>
          <a-alert
            v-for="error in importPreview.errors.slice(0, 8)"
            :key="error"
            type="error"
            show-icon
            :message="error"
          />
        </div>
      </template>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch, type Ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import {
  DownOutlined,
  HistoryOutlined,
  PlusOutlined,
  ThunderboltOutlined,
  ApiOutlined,
  GlobalOutlined,
  AndroidOutlined,
  AppleOutlined,
  ExclamationCircleOutlined,
  FilterOutlined,
  FolderOpenOutlined,
  DownloadOutlined,
  UploadOutlined,
  ClusterOutlined,
  ArrowRightOutlined,
} from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { useConfirmedSelection } from '@/composables/useConfirmedSelection'
import { caseApi, environmentApi, projectApi, runApi, type RunDetailItem } from '@/api'
import type {
  AutomationStatus,
  CaseLevel,
  CasePriority,
  CaseQueryParams,
  CaseStatus,
  CaseSummaryItem,
  CaseType,
  ModuleDomainType,
  ProjectItem,
  ReviewStatus,
} from '@/api'
import ModuleTree from '@/components/common/ModuleTree.vue'
import BatchOperationBar from '@/components/common/BatchOperationBar.vue'
import { canEditProjectByRole } from '@/utils/permissions'
import {
  buildCaseDetailLocation,
  buildCasesQuery,
  readCaseRouteSelection,
} from '@/utils/caseNavigation'
import { buildEnvironmentOptions, buildRunDetailLocation, buildRunPayload } from '@/utils/caseExecution'
import { formatLocalDateTime } from '@/utils/dateTime'
import { downloadBlob } from '@/utils/download'
import {
  caseWorkflowGuards,
  collectActiveFilters,
  countFlakyCases,
  countPendingReviews,
  filterCasesByLevel,
  flakyTooltipParams,
} from '@/utils/caseList'
import {
  expectedModuleDomainForCaseType,
  flattenModuleMeta,
  moduleDomainLabel,
  type ModuleMetaInfo,
} from '@/utils/moduleTree'
import { useAuthStore } from '@/stores/auth'

function asyncDrawerComponent(
  loader: () => Promise<{ default: unknown }>,
  openFlag: () => Ref<boolean | undefined>,
) {
  return defineAsyncComponent({
    loader: loader as never,
    onError(error, _retry, fail) {
      openFlag().value = undefined
      message.error(error instanceof Error ? error.message : '页面组件加载失败，请重试')
      fail()
    },
  })
}

const CaseFormDrawer = asyncDrawerComponent(() => import('@/components/common/CaseFormDrawer.vue'), () => drawerOpen)
const WebCaseDrawer = asyncDrawerComponent(() => import('@/views/case/WebCaseDrawer.vue'), () => webDrawerOpen)
const AndroidCaseDrawer = asyncDrawerComponent(() => import('@/views/case/AndroidCaseDrawer.vue'), () => androidDrawerOpen)
const CaseHistoryDrawer = asyncDrawerComponent(() => import('@/views/case/CaseHistoryDrawer.vue'), () => historyOpen)
const AIGenerateDrawer = asyncDrawerComponent(() => import('@/views/case/AIGenerateDrawer.vue'), () => aiDrawerOpen)

type WorkflowAction = 'submitReview' | 'approve' | 'reject' | 'deprecate' | 'reactivate'
type FilterKey = 'keyword' | 'type' | 'priority' | 'level' | 'status' | 'review_status' | 'automation_status' | 'tags'
type DisplayFilterKey = FilterKey | 'category' | 'api_sub'
type FilterTag = { key: DisplayFilterKey; label: string }
type ImportPreview = {
  total: number
  valid_count: number
  invalid_count: number
  preview_cases: Array<{ row: number; name: string; case_type: string; priority: string; step_count: number }>
  errors: string[]
}
type ErrorLike = {
  message?: unknown
  response?: {
    data?: {
      detail?: unknown
    }
  }
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { t } = useI18n()

const caseTypeOptions = computed<Array<{ label: string; value: CaseType }>>(() => [
  { label: t('case.types.api'), value: 'api' },
  { label: t('case.types.graphql'), value: 'graphql' },
  { label: t('case.types.websocket'), value: 'websocket' },
  { label: t('case.types.grpc'), value: 'grpc' },
  { label: t('case.types.web'), value: 'web' },
  { label: t('case.types.android'), value: 'android' },
  { label: t('case.types.ios'), value: 'ios' },
])

const priorityOptions: Array<{ label: string; value: CasePriority }> = [
  { label: 'P0', value: 'P0' },
  { label: 'P1', value: 'P1' },
  { label: 'P2', value: 'P2' },
  { label: 'P3', value: 'P3' },
]

const statusOptions = computed<Array<{ label: string; value: CaseStatus }>>(() => [
  { label: t('case.statuses.draft'), value: 'draft' },
  { label: t('case.statuses.active'), value: 'active' },
  { label: t('case.statuses.deprecated'), value: 'deprecated' },
])

const reviewStatusOptions = computed<Array<{ label: string; value: ReviewStatus }>>(() => [
  { label: t('case.review_statuses.pending'), value: 'pending' },
  { label: t('case.review_statuses.approved'), value: 'approved' },
  { label: t('case.review_statuses.rejected'), value: 'rejected' },
])

const automationStatusOptions = computed<Array<{ label: string; value: AutomationStatus }>>(() => [
  { label: t('case.automation_statuses.manual'), value: 'manual' },
  { label: t('case.automation_statuses.semi_auto'), value: 'semi_auto' },
  { label: t('case.automation_statuses.auto'), value: 'auto' },
])

const projects = ref<ProjectItem[]>([])
const selectedProjectId = ref<number | null>(null)
const cases = ref<CaseSummaryItem[]>([])
// a-table #bodyCell 的 record 类型是 Record<string, any>；本表数据源恒为 CaseSummaryItem
const asCase = (record: unknown) => record as CaseSummaryItem
const loading = ref(false)
const loadError = ref<string | null>(null)
let casesLoadSeq = 0
let routeApplySeq = 0
let skipNextRouteApplyKey: string | null = null
const selectedModuleId = ref<number | null>(null)
const keyword = ref('')
const appliedKeyword = ref('')
type CaseCategory = 'all' | 'api' | 'web' | 'mobile'
const activeCategoryTab = ref<CaseCategory>('all')
const filterType = ref<CaseType | undefined>(undefined)
const activeModuleDomain = computed<ModuleDomainType | undefined>(() => {
  if (activeCategoryTab.value === 'api') return 'api'
  if (activeCategoryTab.value === 'web') return 'web'
  if (activeCategoryTab.value === 'mobile') return 'app'
  const t = filterType.value
  if (t === 'web') return 'web'
  if (t === 'android' || t === 'ios') return 'app'
  if (t === 'api' || t === 'graphql' || t === 'grpc' || t === 'websocket') return 'api'
  return undefined
})
const filterPriority = ref<CasePriority | undefined>(undefined)
const filterLevel = ref<CaseLevel | undefined>(undefined)
const filterStatus = ref<CaseStatus | undefined>(undefined)
const filterReviewStatus = ref<ReviewStatus | undefined>(undefined)
const filterAutomationStatus = ref<AutomationStatus | undefined>(undefined)
const filterTags = ref<string[]>([])
const tagMatch = ref<'any' | 'all'>('any')
const tagOptions = ref<{ value: string }[]>([])
// undefined 表示从未打开。首次展示才加载，关闭时保留实例以完成动画和清理。
const drawerOpen = ref<boolean>()
const editingCase = ref<CaseSummaryItem | null>(null)
const createCaseType = ref<CaseType>('api')
const createModuleId = ref<number | null>(null)
const webDrawerOpen = ref<boolean>()
const webEditingCase = ref<CaseSummaryItem | null>(null)
const androidDrawerOpen = ref<boolean>()
const androidEditingCase = ref<CaseSummaryItem | null>(null)
const runningId = ref<number | null>(null)
const selectedRowKeys = ref<number[]>([])
const batchMoveOpen = ref(false)
const batchMoveTargetId = ref<number | null>(null)
const batchMoveLoading = ref(false)
const historyOpen = ref<boolean>()
const historyCaseId = ref<number | null>(null)
const aiDrawerOpen = ref<boolean>()
type AIGenerationContext = { datasetId: number | null; datasetVersion: number | null; mockRuleIds: number[] }
const pendingAiGeneration = ref<AIGenerationContext | null>(null)
const aiGenerationContext = ref<AIGenerationContext>({ datasetId: null, datasetVersion: null, mockRuleIds: [] })
const importZipInputRef = ref<HTMLInputElement | null>(null)
const importPreviewOpen = ref(false)
const importPreviewLoading = ref(false)
const importConfirming = ref(false)
const pendingImportFile = ref<File | null>(null)
const importPreview = ref<ImportPreview | null>(null)

const runModalOpen = ref(false)
const runEnvId = ref<number | null>(null)
const runEnvOptions = ref<Array<{ label: string; value: number }>>([])
const runEnvLoading = ref(false)
const runConfirming = ref(false)
const pendingRunCase = ref<CaseSummaryItem | null>(null)

const columns = computed(() => [
  { title: t('case.columns.case'), key: 'name', minWidth: 210 },
  { title: t('case.list.level'), key: 'level_priority', width: 80, align: 'center' as const },
  { title: t('case.list.latest'), key: 'latest_run', width: 124 },
  { title: t('case.columns.review_status'), key: 'review_status', width: 80, align: 'center' as const },
  { title: t('case.columns.stability'), key: 'stability', width: 100, align: 'center' as const },
  {
    title: t('case.columns.action'),
    key: 'action',
    width: 148,
    fixed: filteredCases.value.length ? ('right' as const) : undefined,
  },
])
const tableScroll = computed(() => (filteredCases.value.length > 0 ? { x: 778 } : undefined))

const moduleTreeVisible = ref<boolean>(
  typeof window === 'undefined' ? true : window.localStorage?.getItem('atp.caseList.moduleTreeVisible') !== '0',
)
function toggleModuleTree() {
  moduleTreeVisible.value = !moduleTreeVisible.value
  try {
    window.localStorage?.setItem('atp.caseList.moduleTreeVisible', moduleTreeVisible.value ? '1' : '0')
  } catch {
    // ignore storage failures in private/test environments
  }
}

function formatShortTime(value?: string | null): string {
  const formatted = formatLocalDateTime(value, '')
  return formatted ? formatted.slice(5, 16) : ''
}

const showAdvancedFilters = ref(false)
const recentRuns = ref<RunDetailItem[]>([])
const latestRunMap = computed<Record<number, RunDetailItem>>(() => {
  const map: Record<number, RunDetailItem> = {}
  for (const item of recentRuns.value) {
    if (item.case_id && !(item.case_id in map)) {
      map[item.case_id] = item
    }
  }
  return map
})

const categoryCounts = computed(() => {
  const all = cases.value.length
  let api = 0
  let web = 0
  let mobile = 0
  cases.value.forEach((c) => {
    if (['api', 'graphql', 'websocket', 'grpc'].includes(c.case_type)) api++
    else if (c.case_type === 'web') web++
    else if (['android', 'ios'].includes(c.case_type)) mobile++
  })
  return { all, api, web, mobile }
})

function handleCategoryTabChange(cat: CaseCategory) {
  activeCategoryTab.value = cat
  apiSubFilter.value = 'all'
}
function isApiType(type: string): boolean {
  return ['api', 'graphql', 'websocket', 'grpc'].includes(type)
}

function caseTypeShortLabel(type?: unknown): string {
  if (typeof type !== 'string') return ''
  if (type === 'api') return 'API'
  if (type === 'graphql') return 'GQL'
  if (type === 'websocket') return 'WS'
  if (type === 'grpc') return 'gRPC'
  if (type === 'web') return 'Web'
  if (type === 'android') return 'Android'
  if (type === 'ios') return 'iOS'
  return type.toUpperCase()
}

function getApiMethod(record: unknown): string {
  const c = record as CaseSummaryItem
  if (!isApiType(c?.case_type)) return ''
  if (c.case_type === 'graphql') return 'GRAPHQL'
  if (c.case_type === 'websocket') return 'WS'
  const summary = c.summary || ''
  const m = summary.match(/^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)/i)
  return m ? m[1].toUpperCase() : ''
}

function getApiPath(record: unknown): string {
  const c = record as CaseSummaryItem
  if (!isApiType(c?.case_type)) return ''
  const summary = c.summary || ''
  const parts = summary.split(' ')
  if (parts.length > 1 && (parts[1].startsWith('/') || parts[1].startsWith('http'))) {
    return parts[1]
  }
  return ''
}

function cleanSummary(record: unknown): string {
  const c = record as CaseSummaryItem
  const s = (c?.summary || '').trim()
  if (!s || s === c?.name) return ''
  return s
}

function getLatestRun(caseId: number): RunDetailItem | undefined {
  return latestRunMap.value[caseId]
}

function formatDuration(value?: number | null) {
  if (value == null) return ''
  return value < 1000 ? `${value}ms` : `${(value / 1000).toFixed(1)}s`
}

let recentRunsLoadSeq = 0

async function loadRecentRuns() {
  const seq = ++recentRunsLoadSeq
  const projectId = selectedProjectId.value
  if (!projectId) {
    recentRuns.value = []
    return
  }
  try {
    const res = await runApi.list({ page_size: 100, project_id: projectId })
    if (seq !== recentRunsLoadSeq || selectedProjectId.value !== projectId) return
    recentRuns.value = res.items || []
  } catch {
    if (seq !== recentRunsLoadSeq || selectedProjectId.value !== projectId) return
    recentRuns.value = []
  }
}

const importPreviewColumns = computed(() => [
  { title: t('case.import_preview.columns.row'), dataIndex: 'row', key: 'row', width: 80 },
  { title: t('case.import_preview.columns.name'), dataIndex: 'name', key: 'name', width: 260 },
  { title: t('case.import_preview.columns.type'), dataIndex: 'case_type', key: 'case_type', width: 120 },
  { title: t('case.import_preview.columns.priority'), dataIndex: 'priority', key: 'priority', width: 100 },
  { title: t('case.import_preview.columns.steps'), dataIndex: 'step_count', key: 'step_count', width: 100 },
])

const projectOptions = computed(() =>
  projects.value.map((project) => ({ label: project.name, value: project.id })),
)

const moduleCount = computed(() => Object.keys(moduleNameMap.value).length)

const activeModuleName = computed(() =>
  selectedModuleId.value ? (moduleNameMap.value[selectedModuleId.value] ?? t('case.module_fallback', { id: selectedModuleId.value })) : t('common.all'),
)

const apiSubFilter = ref<'all' | 'scenario' | 'single'>('all')

const apiCategoryCases = computed(() => cases.value.filter((c) => isApiType(c.case_type)))
const apiCategoryCount = computed(() => apiCategoryCases.value.length)
const apiScenarioCount = computed(() =>
  apiCategoryCases.value.filter((c) => c.case_mode === 'scenario' || Boolean(c.is_scenario)).length,
)
const apiSingleCount = computed(() =>
  apiCategoryCases.value.filter((c) => c.case_mode !== 'scenario' && !c.is_scenario).length,
)

const filteredCases = computed(() => {
  let list = cases.value
  if (activeCategoryTab.value === 'api') {
    list = list.filter((c) => isApiType(c.case_type))
    if (apiSubFilter.value === 'scenario') {
      list = list.filter((c) => c.case_mode === 'scenario' || Boolean(c.is_scenario))
    } else if (apiSubFilter.value === 'single') {
      list = list.filter((c) => c.case_mode !== 'scenario' && !c.is_scenario)
    }
  } else if (activeCategoryTab.value === 'web') {
    list = list.filter((c) => c.case_type === 'web')
  } else if (activeCategoryTab.value === 'mobile') {
    list = list.filter((c) => ['android', 'ios'].includes(c.case_type))
  }
  return filterCasesByLevel(list, filterLevel.value)
})

// 分类、接口子类型和用例分级在本地过滤，保留仍可见的勾选项。
watch(filteredCases, rows => {
  if (!selectedRowKeys.value.length) return
  const visible = new Set(rows.map(row => row.id))
  selectedRowKeys.value = selectedRowKeys.value.filter(id => visible.has(id))
})

const pendingReviewCount = computed(() => countPendingReviews(filteredCases.value))

const flakyCaseCount = computed(() => countFlakyCases(filteredCases.value))

const selectedProjectRole = computed(() =>
  projects.value.find((project) => project.id === selectedProjectId.value)?.current_user_role,
)
const canModifyCases = computed(() => canEditProjectByRole(auth.user?.role, selectedProjectRole.value))
const canApproveCases = canModifyCases
const canRunCases = canModifyCases
const caseCreateDisabledTip = computed(() => {
  if (!canModifyCases.value) return t('case.msg.read_only_role')
  if (!selectedModuleId.value) return t('case.msg.select_module_first')
  return t('case.new_case')
})

// 非空筛选收集在 utils/caseList；此处仅做 i18n 标签渲染
const filterTagLabelers: Record<FilterKey, (value: string) => string> = {
  tags: (value) => `${t(`case.tag_${tagMatch.value}`)} · ${value}`,
  keyword: (value) => t('case.filter_tags.keyword', { value }),
  type: (value) => t('case.filter_tags.type', { value: caseTypeLabel(value as CaseType) }),
  priority: (value) => t('case.filter_tags.priority', { value }),
  level: (value) => t('case.filter_tags.level', { value: caseLevelLabel(value as CaseLevel) }),
  status: (value) => t('case.filter_tags.status', { value: statusLabel(value as CaseStatus) }),
  review_status: (value) => t('case.filter_tags.review_status', { value: reviewStatusLabel(value as ReviewStatus) }),
  automation_status: (value) => t('case.filter_tags.automation_status', { value: automationStatusLabel(value as AutomationStatus) }),
}

const activeFilterTags = computed<FilterTag[]>(() => {
  const tags: FilterTag[] = collectActiveFilters({
    tags: filterTags.value.join(', '),
    keyword: appliedKeyword.value,
    type: filterType.value,
    priority: filterPriority.value,
    level: filterLevel.value,
    status: filterStatus.value,
    review_status: filterReviewStatus.value,
    automation_status: filterAutomationStatus.value,
  }).map(({ key, value }) => ({ key, label: filterTagLabelers[key](value) }))
  if (activeCategoryTab.value !== 'all') {
    const categoryLabel =
      activeCategoryTab.value === 'api' ? 'API' : activeCategoryTab.value === 'web' ? 'Web' : 'APP'
    tags.unshift({ key: 'category', label: t('case.filter_tags.type', { value: categoryLabel }) })
  }
  if (activeCategoryTab.value === 'api' && apiSubFilter.value !== 'all') {
    tags.splice(1, 0, {
      key: 'api_sub',
      label: apiSubFilter.value === 'scenario' ? '场景链路' : '单接口',
    })
  }
  return tags
})

const hasActiveFilters = computed(() =>
  activeFilterTags.value.length > 0
  || Boolean(appliedKeyword.value.trim())
  || Boolean(selectedModuleId.value)
  || activeCategoryTab.value !== 'all'
  || apiSubFilter.value !== 'all',
)

function filterModuleOption(input: string, option?: { label?: unknown }) {
  return String(option?.label ?? '').toLowerCase().includes(input.toLowerCase())
}

function errorMessage(error: unknown, fallback: string) {
  if (typeof error === 'string') return error
  if (error instanceof Error) return error.message
  if (typeof error === 'object' && error !== null) {
    const typed = error as ErrorLike
    if (typeof typed.response?.data?.detail === 'string') return typed.response.data.detail
    if (typeof typed.message === 'string') return typed.message
  }
  return fallback
}

const selectedCasesForBatchMove = computed(() =>
  cases.value.filter((item) => selectedRowKeys.value.includes(item.id)),
)
const batchMoveExpectedDomains = computed(() => {
  const domains = new Set<ModuleDomainType>()
  for (const item of selectedCasesForBatchMove.value) {
    domains.add(expectedModuleDomainForCaseType(item.case_type))
  }
  return domains
})
const batchMoveMixedDomains = computed(() => batchMoveExpectedDomains.value.size > 1)
const batchMoveModuleOptions = computed(() => {
  const required = batchMoveExpectedDomains.value
  return Object.entries(moduleMetaMap.value)
    .filter(([, meta]) => {
      if (meta.module_type === 'general') return true
      return required.size === 1 && required.has(meta.module_type)
    })
    .map(([id, meta]) => ({
      value: Number(id),
      label: `${meta.name} [${moduleDomainLabel(meta.module_type)}]`,
    }))
})


function caseTypeLabel(type: CaseType) {
  return caseTypeOptions.value.find((item) => item.value === type)?.label ?? type
}


function caseLevelLabel(level: CaseLevel) {
  return {
    smoke: t('case.levels.smoke'),
    core: t('case.levels.core'),
    regression: t('case.levels.regression'),
    extended: t('case.levels.extended'),
  }[level]
}

function latestRunLabel(status?: string) {
  return status ? t('run.statuses.' + status, status) : t('case.list.not_run')
}

function reviewStatusLabel(status: ReviewStatus) {
  return {
    pending: t('case.review_statuses.pending'),
    approved: t('case.review_statuses.approved'),
    rejected: t('case.review_statuses.rejected'),
  }[status]
}

function statusLabel(status: CaseStatus) {
  return {
    draft: t('case.statuses.draft'),
    active: t('case.statuses.active'),
    deprecated: t('case.statuses.deprecated'),
  }[status]
}


function automationStatusLabel(status: AutomationStatus) {
  return {
    manual: t('case.automation_statuses.manual'),
    semi_auto: t('case.automation_statuses.semi_auto'),
    auto: t('case.automation_statuses.auto'),
  }[status]
}



const workflowAbility = computed(() => ({ canModify: canModifyCases.value, canApprove: canApproveCases.value }))

function canSubmitReview(testCase: CaseSummaryItem) {
  return caseWorkflowGuards(testCase, workflowAbility.value).submitReview
}

function canApprove(testCase: CaseSummaryItem) {
  return caseWorkflowGuards(testCase, workflowAbility.value).approve
}

function canReject(testCase: CaseSummaryItem) {
  return caseWorkflowGuards(testCase, workflowAbility.value).reject
}

function canDeprecate(testCase: CaseSummaryItem) {
  return caseWorkflowGuards(testCase, workflowAbility.value).deprecate
}

function canReactivate(testCase: CaseSummaryItem) {
  return caseWorkflowGuards(testCase, workflowAbility.value).reactivate
}

function flakyTooltip(testCase: CaseSummaryItem) {
  const params = flakyTooltipParams(testCase.flaky_stats)
  return params ? t('case.flaky.tooltip', params) : t('case.flaky.no_runs')
}

function runDisabledTip(testCase: CaseSummaryItem) {
  if (!canRunCases.value) return t('case.msg.read_only_role')
  return testCase.is_ready_for_execution ? t('case.actions.run') : t('case.detail.run_disabled_tooltip')
}

async function loadProjects() {
  try {
    projects.value = await projectApi.list()
  } catch (error: unknown) {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      projects.value = [
        { id: 1, name: 'LexGuard Mobile Clean' } as unknown as ProjectItem,
        { id: 2, name: 'ATP 移动端核心业务' } as unknown as ProjectItem,
      ]
      if (!selectedProjectId.value) {
        selectedProjectId.value = 1
        await handleProjectChange(1)
      }
      return
    }
    message.error(errorMessage(error, t('case.msg.load_projects_failed')))
    projects.value = []
  }
}

const allModuleMetaMap = ref<Record<number, ModuleMetaInfo>>({})
const moduleMetaMap = computed<Record<number, ModuleMetaInfo>>(() => {
  const domain = activeModuleDomain.value
  const modules = allModuleMetaMap.value
  if (!domain) return modules
  return Object.fromEntries(Object.entries(modules).filter(([, meta]) =>
    meta.module_type === domain || meta.module_type === 'general',
  ))
})
const moduleNameMap = computed<Record<number, string>>(() =>
  Object.fromEntries(Object.entries(moduleMetaMap.value).map(([id, meta]) => [id, meta.name])),
)
let modulesLoadSeq = 0

function clearInvalidModule(reload: boolean) {
  if (!selectedModuleId.value || moduleMetaMap.value[selectedModuleId.value]) return
  selectedModuleId.value = null
  if (reload) {
    skipNextRouteApplyKey = syncRoute()
    void loadCases()
  }
}

async function loadModules(reloadIfCleared = false) {
  const seq = ++modulesLoadSeq
  const projectId = selectedProjectId.value
  if (!projectId) {
    allModuleMetaMap.value = {}
    return
  }

  try {
    const fullTree = await projectApi.getModules(projectId)
    if (seq !== modulesLoadSeq || selectedProjectId.value !== projectId) return
    allModuleMetaMap.value = flattenModuleMeta(Array.isArray(fullTree) ? fullTree : [])
    clearInvalidModule(reloadIfCleared)
  } catch (error: unknown) {
    if (seq !== modulesLoadSeq || selectedProjectId.value !== projectId) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      allModuleMetaMap.value = {
        1: { name: '用户鉴权', module_type: 'general' },
        2: { name: '结算服务', module_type: 'general' },
        3: { name: '商品中心', module_type: 'general' },
      }
      return
    }
    allModuleMetaMap.value = {}
    message.error(errorMessage(error, t('case.msg.load_modules_failed')))
  }
}

async function loadCases() {
  const projectId = selectedProjectId.value
  if (!projectId) {
    casesLoadSeq += 1
    cases.value = []
    recentRuns.value = []
    selectedRowKeys.value = []
    loadError.value = null
    loading.value = false
    return
  }

  const sequence = ++casesLoadSeq
  loading.value = true
  loadError.value = null
  try {
    const params: CaseQueryParams = {
      ...(filterTags.value.length ? { tags: filterTags.value, tag_match: tagMatch.value } : {}),
      project_id: projectId,
      module_id: selectedModuleId.value ?? undefined,
      case_type: filterType.value,
      priority: filterPriority.value,
      status: filterStatus.value,
      review_status: filterReviewStatus.value,
      automation_status: filterAutomationStatus.value,
      keyword: appliedKeyword.value.trim() || undefined,
    }
    const result = await caseApi.list(params)
    if (sequence !== casesLoadSeq || selectedProjectId.value !== projectId) return
    cases.value = result
    loadError.value = null
    if (!filterTags.value.length) {
      tagOptions.value = [...new Set(result.flatMap(item => item.tags ?? []))].map(value => ({ value }))
    }
    selectedRowKeys.value = []
    void loadRecentRuns()
  } catch (error: unknown) {
    if (sequence !== casesLoadSeq || selectedProjectId.value !== projectId) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      cases.value = [
        {
          id: 101,
          name: '手机验证码登录流程鉴权校验',
          case_type: 'android',
          priority: 'P0',
          status: 'active',
          review_status: 'approved',
          automation_status: 'automated',
          module_id: 1,
          module_name: '用户鉴权',
          updated_at: new Date().toISOString(),
        },
        {
          id: 102,
          name: '电商下单金额计算与促销优惠券抵扣校验',
          case_type: 'api',
          priority: 'P0',
          status: 'active',
          review_status: 'approved',
          automation_status: 'automated',
          module_id: 2,
          module_name: '结算服务',
          updated_at: new Date(Date.now() - 3600000).toISOString(),
        },
        {
          id: 103,
          name: '商品列表页面翻页与条件组合筛选',
          case_type: 'web',
          priority: 'P1',
          status: 'active',
          review_status: 'pending',
          automation_status: 'manual',
          module_id: 3,
          module_name: '商品中心',
          updated_at: new Date(Date.now() - 7200000).toISOString(),
        },
      ] as unknown as CaseSummaryItem[]
      loadError.value = null
      return
    }
    const msg = errorMessage(error, t('case.msg.load_cases_failed'))
    loadError.value = msg
    message.error(msg)
    cases.value = []
  } finally {
    if (sequence === casesLoadSeq && selectedProjectId.value === projectId) {
      loading.value = false
    }
  }
}

function routeKeyFromQuery(query: Record<string, string>) {
  return [
    '',
    query.project_id ?? '',
    query.module_id ?? '',
    query.keyword ?? '',
    query.review_status ?? '',
    query.case_type ?? '',
  ].join('|')
}

function syncRoute() {
  const generationContext = pendingAiGeneration.value
  const query = buildCasesQuery({
    projectId: selectedProjectId.value,
    moduleId: selectedModuleId.value,
    keyword: appliedKeyword.value,
    reviewStatus: filterReviewStatus.value,
    caseType: filterType.value,
    aiGenerate: !!generationContext,
    aiDatasetId: generationContext?.datasetId,
    aiDatasetVersion: generationContext?.datasetVersion,
    aiMockRuleIds: generationContext?.mockRuleIds,
  })
  const {
    projectId: currentProjectId,
    moduleId: currentModuleId,
    keyword: currentKeyword,
    reviewStatus: currentReviewStatus,
  } = readCaseRouteSelection(route)
  if (
    currentProjectId === selectedProjectId.value
    && currentModuleId === selectedModuleId.value
    && currentKeyword === (appliedKeyword.value.trim() || undefined)
    && currentReviewStatus === filterReviewStatus.value
    && route.query.case_type === filterType.value
  ) {
    return null
  }

  void router.replace({ name: 'cases', query })
  return routeKeyFromQuery(query)
}

function replaceRouteWithoutAIGeneration() {
  const query = buildCasesQuery({
    projectId: selectedProjectId.value,
    moduleId: selectedModuleId.value,
    keyword: appliedKeyword.value,
    reviewStatus: filterReviewStatus.value,
    caseType: filterType.value,
  })
  void router.replace({ name: 'cases', query })
}

function openPendingAIGeneration() {
  if (!pendingAiGeneration.value || !selectedProjectId.value) return
  aiGenerationContext.value = {
    datasetId: pendingAiGeneration.value.datasetId,
    datasetVersion: pendingAiGeneration.value.datasetVersion,
    mockRuleIds: [...pendingAiGeneration.value.mockRuleIds],
  }
  pendingAiGeneration.value = null
  aiDrawerOpen.value = true
  replaceRouteWithoutAIGeneration()
}

function clearPendingAiGeneration() {
  pendingAiGeneration.value = null
  aiGenerationContext.value = { datasetId: null, datasetVersion: null, mockRuleIds: [] }
  replaceRouteWithoutAIGeneration()
}

function handleAIDrawerClose() {
  aiDrawerOpen.value = false
  aiGenerationContext.value = { datasetId: null, datasetVersion: null, mockRuleIds: [] }
}

function resetProjectScopedState() {
  casesLoadSeq += 1
  modulesLoadSeq += 1
  recentRunsLoadSeq += 1
  filterTags.value = []
  tagOptions.value = []
  selectedRowKeys.value = []
  allModuleMetaMap.value = {}
  cases.value = []
  recentRuns.value = []
  loadError.value = null
  selectedModuleId.value = null
  pendingAiGeneration.value = null
  aiGenerationContext.value = { datasetId: null, datasetVersion: null, mockRuleIds: [] }
}

async function applyRouteSelection(useDefaultProject = false) {
  const applySeq = ++routeApplySeq
  const {
    projectId: routeProjectId,
    moduleId: routeModuleId,
    keyword: routeKeyword,
    reviewStatus: routeReviewStatus,
    aiGenerate: routeAIGenerate,
    aiDatasetId: routeAIDatasetId,
    aiDatasetVersion: routeAIDatasetVersion,
    aiMockRuleIds: routeAIMockRuleIds,
  } = readCaseRouteSelection(route)
  const fallbackProjectId = useDefaultProject ? (projects.value[0]?.id ?? null) : null
  const nextProjectId = routeProjectId ?? fallbackProjectId
  const projectChanged = nextProjectId !== selectedProjectId.value

  if (projectChanged) {
    resetProjectScopedState()
  }
  selectedProjectId.value = nextProjectId
  keyword.value = routeKeyword ?? ''
  appliedKeyword.value = routeKeyword ?? ''
  filterReviewStatus.value = routeReviewStatus
  filterType.value = caseTypeOptions.value.find(option => option.value === route.query.case_type)?.value
  pendingAiGeneration.value = routeAIGenerate
    ? { datasetId: routeAIDatasetId, datasetVersion: routeAIDatasetVersion, mockRuleIds: routeAIMockRuleIds }
    : null

  if (!selectedProjectId.value) {
    resetProjectScopedState()
    loading.value = false
    return
  }

  if (projectChanged || Object.keys(moduleNameMap.value).length === 0) {
    await loadModules()
    if (applySeq !== routeApplySeq || selectedProjectId.value !== nextProjectId) return
  }

  selectedModuleId.value = routeModuleId && moduleNameMap.value[routeModuleId] ? routeModuleId : null
  await loadCases()
  if (applySeq !== routeApplySeq || selectedProjectId.value !== nextProjectId) return

  if (pendingAiGeneration.value && selectedProjectId.value) {
    openPendingAIGeneration()
  }

  if ((!routeProjectId && selectedProjectId.value) || (routeModuleId && !selectedModuleId.value)) {
    skipNextRouteApplyKey = syncRoute()
  }
}

watch(activeCategoryTab, () => clearInvalidModule(true))

// a-select @change 的参数类型是 SelectValue；本列选项 value 恒为 number（allow-clear 时为 undefined）
async function handleProjectChange(projectId: unknown) {
  const nextProjectId = typeof projectId === 'number' ? projectId : null
  resetProjectScopedState()
  selectedProjectId.value = nextProjectId
  skipNextRouteApplyKey = syncRoute()
  if (!nextProjectId) {
    loading.value = false
    return
  }
  await Promise.all([loadModules(), loadCases()])
}

function handleSelectFirstProject() {
  if (projectOptions.value.length) {
    const firstOption = projectOptions.value[0]
    if (firstOption && typeof firstOption.value === 'number') {
      handleProjectChange(firstOption.value)
    }
  }
}
function onModuleSelect(moduleId: number | null) {
  selectedModuleId.value = moduleId
  if (moduleId && pendingAiGeneration.value) {
    openPendingAIGeneration()
    return
  }
  syncRoute()
}

function clearModuleFilter() {
  selectedModuleId.value = null
  syncRoute()
}

async function refreshCurrentProject() {
  const projectId = selectedProjectId.value
  await loadProjects()
  if (selectedProjectId.value !== projectId) return
  await loadModules()
  if (selectedProjectId.value !== projectId) return
  await loadCases()
}

function handleFilterChange() {
  void loadCases()
  skipNextRouteApplyKey = syncRoute()
}

function handleSearch() {
  appliedKeyword.value = keyword.value.trim()
  void loadCases()
  skipNextRouteApplyKey = syncRoute()
}

function clearFilter(key: DisplayFilterKey) {
  if (key === 'category') {
    activeCategoryTab.value = 'all'
    apiSubFilter.value = 'all'
    return
  }
  if (key === 'api_sub') {
    apiSubFilter.value = 'all'
    return
  }
  if (key === 'level') {
    filterLevel.value = undefined
    return
  }
  if (key === 'tags') filterTags.value = []
  if (key === 'keyword') {
    keyword.value = ''
    appliedKeyword.value = ''
  }
  if (key === 'type') filterType.value = undefined
  if (key === 'priority') filterPriority.value = undefined
  if (key === 'status') filterStatus.value = undefined
  if (key === 'review_status') filterReviewStatus.value = undefined
  if (key === 'automation_status') filterAutomationStatus.value = undefined
  void loadCases()
  skipNextRouteApplyKey = syncRoute()
}

function handleResetFilters() {
  filterTags.value = []
  tagMatch.value = 'any'
  keyword.value = ''
  appliedKeyword.value = ''
  activeCategoryTab.value = 'all'
  apiSubFilter.value = 'all'
  filterType.value = undefined
  filterPriority.value = undefined
  filterLevel.value = undefined
  filterStatus.value = undefined
  filterReviewStatus.value = undefined
  filterAutomationStatus.value = undefined
  void loadCases()
  skipNextRouteApplyKey = syncRoute()
}

function handleClearAllFilters() {
  selectedModuleId.value = null
  activeCategoryTab.value = 'all'
  apiSubFilter.value = 'all'
  handleResetFilters()
}

function resolveActiveModuleId(): number | null {
  if (selectedModuleId.value) return selectedModuleId.value
  const firstId = Object.keys(moduleNameMap.value)[0]
  if (firstId) {
    selectedModuleId.value = Number(firstId)
    return Number(firstId)
  }
  return null
}

function openCreate(type: CaseType) {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  const domain = expectedModuleDomainForCaseType(type)
  const modules = allModuleMetaMap.value
  const compatible = (id: number) => {
    const moduleType = modules[id]?.module_type
    return moduleType === domain || moduleType === 'general'
  }
  const selected = selectedModuleId.value
  createModuleId.value = selected && compatible(selected)
    ? selected
    : Object.keys(modules).map(Number).find(compatible) ?? null
  if (!createModuleId.value) {
    message.warning(t('case.msg.select_module_first'))
    return
  }

  if (type === 'web') {
    webEditingCase.value = null
    webDrawerOpen.value = true
  } else if (type === 'android') {
    androidEditingCase.value = null
    androidDrawerOpen.value = true
  } else {
    editingCase.value = null
    createCaseType.value = type
    drawerOpen.value = true
  }
}
function openAiGenerate() {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  aiDrawerOpen.value = true
}

function quickFilterPriority(p: CasePriority) {
  filterPriority.value = p
  void loadCases()
}

function quickFilterLevel(lvl: CaseLevel) {
  filterLevel.value = lvl
}


async function openEdit(testCase: CaseSummaryItem) {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  if (testCase.case_type === 'web') {
    webEditingCase.value = testCase
    webDrawerOpen.value = true
    return
  }
  try {
    const detail = await caseApi.get(testCase.id)
    if (testCase.case_type === 'android') {
      androidEditingCase.value = detail
      androidDrawerOpen.value = true
    } else {
      editingCase.value = detail
      drawerOpen.value = true
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.msg.load_failed')))
  }
}

function openDetail(caseId: number) {
  void router.push(buildCaseDetailLocation(caseId, {
    projectId: selectedProjectId.value,
    moduleId: selectedModuleId.value,
  }))
}

function onSaved() {
  void loadCases()
}

async function handleRun(testCase: CaseSummaryItem) {
  if (!canRunCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  if (!selectedProjectId.value) {
    return
  }

  pendingRunCase.value = testCase
  runEnvId.value = null
  runModalOpen.value = true
  runEnvLoading.value = true
  try {
    const environments = await environmentApi.list(selectedProjectId.value)
    runEnvOptions.value = buildEnvironmentOptions(environments)
  } catch {
    runEnvOptions.value = []
    message.warning(t('case.msg.load_env_failed'))
  } finally {
    runEnvLoading.value = false
  }
}

async function confirmRun() {
  const testCase = pendingRunCase.value
  if (!testCase) {
    return
  }

  runConfirming.value = true
  runningId.value = testCase.id
  try {
    const run = await caseApi.run(testCase.id, buildRunPayload(runEnvId.value))
    runModalOpen.value = false
    message.success(t('case.msg.run_started'))
    void router.push(buildRunDetailLocation(run.id, selectedProjectId.value))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.msg.run_failed')))
  } finally {
    runConfirming.value = false
    runningId.value = null
  }
}

async function handleCopy(caseId: number) {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  try {
    const copied = await caseApi.copy(caseId)
    message.success(t('case.msg.copied', { code: copied.case_code }))
    await loadCases()
    openDetail(copied.id)
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.msg.copy_failed')))
  }
}

async function handleWorkflow(testCase: CaseSummaryItem, action: WorkflowAction) {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  try {
    switch (action) {
      case 'submitReview':
        await caseApi.submitReview(testCase.id)
        message.success(t('case.msg.submit_review_done'))
        break
      case 'approve':
        await caseApi.approve(testCase.id)
        message.success(t('case.msg.approve_done'))
        break
      case 'reject':
        await caseApi.reject(testCase.id)
        message.success(t('case.msg.reject_done'))
        break
      case 'deprecate':
        await caseApi.deprecate(testCase.id)
        message.success(t('case.msg.deprecate_done'))
        break
      case 'reactivate':
        await caseApi.reactivate(testCase.id)
        message.success(t('case.msg.reactivate_done'))
        break
    }
    await loadCases()
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.msg.workflow_failed')))
  }
}

function confirmDelete(testCase: CaseSummaryItem) {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  Modal.confirm({
    title: t('case.msg.delete_title', { name: testCase.name }),
    content: t('case.msg.delete_content'),
    okText: t('common.delete'),
    cancelText: t('common.cancel'),
    okType: 'danger',
    async onOk() {
      await caseApi.delete(testCase.id)
      message.success(t('case.msg.deleted'))
      await loadCases()
    },
  })
}

const captureSelection = useConfirmedSelection(selectedProjectId, selectedRowKeys, canModifyCases)

function confirmBatchCopy() {
  if (!canModifyCases.value || !selectedRowKeys.value.length) return
  Modal.confirm({
    title: t('case.confirm_batch_copy', { count: selectedRowKeys.value.length }),
    okText: t('case.batch_copy'),
    cancelText: t('common.cancel'),
    onOk: captureSelection(async (ids, isSameProject) => {
      try {
        const result = await caseApi.batchCopy(ids)
        if (!isSameProject()) return
        message.success(t('case.batch_copy_done', result))
        await loadCases()
      } catch (error) {
        if (isSameProject()) message.error(errorMessage(error, t('case.batch_copy_failed')))
      }
    }),
  })
}

function confirmBatchDelete() {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  if (!selectedRowKeys.value.length) return
  Modal.confirm({
    title: t('case.confirm_batch_delete', { count: selectedRowKeys.value.length }),
    okText: t('common.delete'),
    cancelText: t('common.cancel'),
    okType: 'danger',
    onOk: captureSelection(handleBatchDelete),
  })
}

async function handleBatchDelete(ids: number[], isSameProject: () => boolean) {
  try {
    const result = await caseApi.batchDelete(ids)
    if (!isSameProject()) return
    message.success(t('case.msg.batch_delete_success', { processed: result.processed, requested: result.requested }))
    const removed = new Set(ids)
    selectedRowKeys.value = selectedRowKeys.value.filter(id => !removed.has(id))
    if (selectedRowKeys.value.length) {
      cases.value = cases.value.filter(row => !removed.has(row.id))
    } else {
      await loadCases()
    }
  } catch (e: unknown) {
    if (isSameProject()) message.error(errorMessage(e, t('case.msg.batch_delete_failed')))
  }
}

async function handleBatchExport() {
  if (!selectedRowKeys.value.length) return
  try {
    const blob = await caseApi.batchExportCsv(selectedRowKeys.value)
    downloadBlob(blob, `cases-export-${new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')}.csv`)
    message.success(t('case.msg.export_success', { count: selectedRowKeys.value.length }))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.msg.export_failed')))
  }
}

async function handleBatchExportZip() {
  if (!selectedRowKeys.value.length) return
  try {
    const blob = await caseApi.batchExportZip(selectedRowKeys.value)
    downloadBlob(blob, `cases-export-${new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')}.zip`)
    message.success(t('case.msg.export_zip_success', { count: selectedRowKeys.value.length }))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.msg.export_failed')))
  }
}

async function handleDownloadImportTemplate() {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  try {
    const blob = await caseApi.downloadImportTemplate()
    downloadBlob(blob, 'case-import-template.zip')
    message.success(t('case.msg.template_downloaded'))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.msg.template_download_failed')))
  }
}

function triggerBatchImportZip() {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  resolveActiveModuleId()
  if (!selectedModuleId.value) {
    message.warning(t('case.msg.select_target_module_first'))
    return
  }
  importZipInputRef.value?.click()
}

function handleBatchImportInputChange(event: Event) {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0]
  if (input) input.value = ''
  if (file) handleBatchImportBeforeUpload(file)
}

function handleBatchImportBeforeUpload(file: File) {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return false
  }
  resolveActiveModuleId()
  if (!selectedModuleId.value) {
    message.warning(t('case.msg.select_target_module_first'))
    return false
  }
  ;(async () => {
    importPreviewLoading.value = true
    try {
      importPreview.value = await caseApi.previewImportZip(file)
      pendingImportFile.value = file
      importPreviewOpen.value = true
    } catch (e: unknown) {
      message.error(errorMessage(e, t('case.msg.import_preview_failed')))
    } finally {
      importPreviewLoading.value = false
    }
  })()
  return false
}

async function confirmBatchImport() {
  if (!pendingImportFile.value || !selectedModuleId.value) {
    return
  }
  importConfirming.value = true
  try {
    const result = await caseApi.batchImportZip(pendingImportFile.value, selectedModuleId.value)
    if (result.errors.length) {
      message.warning(t('case.msg.import_done_with_skips', { imported: result.imported, skipped: result.skipped_count }))
    } else {
      message.success(t('case.msg.import_success', { imported: result.imported }))
    }
    importPreviewOpen.value = false
    pendingImportFile.value = null
    importPreview.value = null
    await loadCases()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.msg.import_failed')))
  } finally {
    importConfirming.value = false
  }
}

function openBatchMove() {
  if (!canModifyCases.value) {
    message.warning(t('case.msg.read_only_role'))
    return
  }
  if (!selectedRowKeys.value.length) return
  batchMoveTargetId.value = null
  batchMoveOpen.value = true
}

async function submitBatchMove() {
  if (!batchMoveTargetId.value) {
    message.warning(t('case.msg.select_target_module_first'))
    return
  }
  batchMoveLoading.value = true
  try {
    const result = await caseApi.batchMove(selectedRowKeys.value, batchMoveTargetId.value)
    message.success(t('case.msg.move_success', { processed: result.processed, requested: result.requested }))
    batchMoveOpen.value = false
    selectedRowKeys.value = []
    await loadCases()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.msg.move_failed')))
  } finally {
    batchMoveLoading.value = false
  }
}

function openHistory(caseId: number) {
  historyCaseId.value = caseId
  historyOpen.value = true
}

function handleHistoryRolled() {
  void loadCases()
}

watch(
  () => [route.params.projectId, route.query.project_id, route.query.module_id, route.query.keyword, route.query.review_status, route.query.case_type].join('|'),
  (routeKey) => {
    const skipKey = skipNextRouteApplyKey
    skipNextRouteApplyKey = null
    if (skipKey && routeKey === skipKey) return
    void applyRouteSelection(false)
  },
)

onMounted(async () => {
  await loadProjects()
  await applyRouteSelection(true)
})
</script>

<style scoped>
.case-inline-metrics, .integrated-header-left, .category-tabs-pill, .category-pill-btn,
.api-sub-category-pills, .filter-advanced-inline, .active-filter-row, .atp-row-actions,
.case-single-line, .case-type-badge, .run-badge-line {
  display: flex;
  align-items: center;
  gap: 8px;
}
.case-inline-metrics {
  margin-left: var(--space-3);
  gap: var(--space-4);
  color: var(--c-text-secondary);
  font-size: 12px;
  flex-wrap: wrap;
}
.case-inline-metrics b { font-weight: 600; }
.is-stable { color: var(--c-success); }
.is-warn { color: var(--c-warning); }
.case-page .is-danger { color: var(--c-error); }
.selected-module-tag { margin: 0; }
.workspace {
  display: grid;
  grid-template-columns: 244px minmax(0, 1fr);
  border-top: 1px solid var(--c-border);
  gap: var(--space-5);
}
.workspace.tree-collapsed { grid-template-columns: minmax(0, 1fr); }
.side-panel {
  display: flex;
  flex-direction: column;
  padding: var(--space-3) var(--space-3) 0 0;
  border-right: 1px solid var(--c-border);
  overflow: hidden;
  max-height: 76dvh;
}
.side-panel :deep(.module-tree) {
  flex: 1;
  min-height: 0;
  height: auto;
}
.side-panel :deep(.tree-header) { min-height: 32px; }
.main-panel { min-width: 0; }
.integrated-table-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  flex-wrap: wrap;
  padding-block: 10px;
  border-bottom: 1px solid var(--c-border-subtle);
}
.integrated-header-left { min-width: 0; }
.category-tabs-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  gap: 2px;
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  overflow-x: auto;
}
.category-pill-btn, .sub-pill-btn, .case-link-title, .priority-tag, .level-sub-text, .run-meta-trigger {
  border: none;
  background: transparent;
  color: inherit;
  padding: 0;
  cursor: pointer;
}
.category-pill-btn, .sub-pill-btn {
  color: var(--c-text-secondary);
  white-space: nowrap;
  font-size: 12.5px;
  line-height: 24px;
}
.category-pill-btn {
  padding: 0 10px;
  border-radius: var(--radius-xs);
  transition:
    color var(--duration-fast) var(--ease-standard),
    background-color var(--duration-fast) var(--ease-standard),
    border-color var(--duration-fast) var(--ease-standard);
}
.category-pill-btn:focus-visible,
.sub-pill-btn:focus-visible,
.case-link-title:focus-visible,
.priority-tag:focus-visible,
.level-sub-text:focus-visible,
.run-meta-trigger:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
  border-radius: var(--radius-xs);
}
.category-pill-btn.is-active {
  background: var(--c-bg-elevated);
  color: var(--c-primary);
  font-weight: 600;
  box-shadow: var(--shadow-xs);
}
.pill-count { color: var(--c-text-secondary); font-size: 12px; font-weight: 400; }
.toolbar-main { margin-block: 14px; }
.rotate-180 { transform: rotate(180deg); }
.integrated-sub-strip { display: grid; gap: 10px; margin-bottom: 14px; }
.api-sub-category-pills, .filter-advanced-inline, .active-filter-row { flex-wrap: wrap; }
.case-tag-filter { min-width: 14em; max-width: 100%; }
.sub-pill-btn { padding-inline: 8px; border-radius: var(--radius-sm); }
.sub-pill-btn.is-active { color: var(--c-primary); background: var(--c-primary-soft); }
.case-single-line { flex-wrap: wrap; gap: 3px 8px; }
.case-type-badge, .method-tag, .scenario-pipeline-tag, .ai-chip, .level-sub-text, .run-duration,
.run-date-line, .tag-none, .active-filter-label, .run-tip, .import-error-title {
  color: var(--c-text-secondary);
  font-size: 12px;
}
.sr-only-file-input {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
.case-module-chip {
  color: var(--c-text-tertiary);
  font-size: 12px;
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stability-status-text {
  display: inline-block;
  white-space: nowrap;
}
.table-loading-placeholder {
  min-height: 120px;
}
.records-table :deep(.ant-table-thead > tr > th.ant-table-cell-fix-right) {
  background: var(--c-table-head-bg);
  z-index: 3;
}
.records-table :deep(.ant-table-tbody > tr > td.ant-table-cell-fix-right) {
  background: var(--c-bg-elevated);
  z-index: 2;
}
.records-table :deep(.ant-table-tbody > tr:hover > td.ant-table-cell-fix-right) {
  background: var(--c-bg-subtle);
}
.case-type-badge { gap: 4px; }
.case-link-title { order: -1; flex-basis: 100%; font-weight: 500; text-align: left; }
.case-link-title {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.case-link-title:hover, .level-sub-text:hover, .priority-tag:hover, .run-meta-trigger:hover,
.category-pill-btn:hover, .sub-pill-btn:hover { color: var(--c-primary); }
.method-tag, .priority-tag, .run-duration { font: 12px var(--font-mono); }
.level-priority-inline { display: grid; justify-items: center; gap: 3px; }
.priority-tag { font-weight: 600; }
.run-meta-trigger { text-align: left; }
.run-date-line { display: block; }
.atp-row-actions { gap: 0; white-space: nowrap; }
.atp-row-actions :deep(.ant-btn) { font-size: 13px; padding-inline: 3px; }
.atp-meta-dl { display: grid; grid-template-columns: auto 1fr; gap: 6px 14px; max-width: min(420px, 75vw); }
.atp-meta-dl dd { margin: 0; overflow-wrap: anywhere; }
.atp-meta-dl dt { color: var(--c-text-secondary); }
.ai-route-notice, .import-preview-alert { margin-bottom: var(--space-3); }
.import-error-list { display: grid; gap: var(--space-2); margin-top: var(--space-3); }
.case-empty-state {
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  padding: var(--space-6) var(--space-4);
  text-align: center;
}
.case-empty-state h4 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--c-text);
}
.case-empty-state p {
  margin: 0;
  max-width: 420px;
  font-size: 13px;
  color: var(--c-text-secondary);
}
.empty-guide-icon {
  font-size: 22px;
  color: var(--c-primary);
  margin-bottom: var(--space-1);
}
.case-empty-error .empty-guide-icon {
  color: var(--c-error);
}
@container business (max-width: 680px) {
  .case-inline-metrics {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-2) var(--space-3);
    margin-left: 0;
    width: 100%;
  }
}
@container business (max-width: 940px) {
  .workspace { grid-template-columns: minmax(0, 1fr); gap: 0; }
  .side-panel { border-right: none; border-bottom: 1px solid var(--c-border); max-height: 320px; }
}
@media (max-width: 640px) {
  .toolbar-main :deep(.ant-input-search) { width: 100% !important; }
  .case-page .view-heading > .view-actions { width: 100%; }
  .case-project-select { flex: 1; min-width: 120px; }
  .workspace .side-panel { max-height: 170px; }
  .toolbar-main :deep(.ant-select) { flex: 1; min-width: 90px; }
  .toolbar-main :deep(.ant-btn) { padding-inline: 9px; }
  .toolbar-main .adv-filter-btn :deep(.anticon-down) { display: none; }
  .integrated-table-header .view-actions :deep(.ant-btn) { padding-inline: 6px; font-size: 13px; }
  .integrated-table-header .view-actions { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr)); width: 100%; }
  .integrated-table-header .view-actions :deep(.ant-btn) { width: 100%; }
  .integrated-table-header .view-actions :deep(.ant-tag) { grid-column: 1 / -1; }
  .case-inline-metrics { margin-left: 0; gap: 6px 10px; }
  .category-tabs-pill { gap: 12px; }
}
</style>

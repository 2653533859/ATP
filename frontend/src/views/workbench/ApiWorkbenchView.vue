<template>
  <div class="graphite-page api-workbench">
    <header class="view-heading">
      <h1>{{ t('api_workbench.title') }}</h1>
      <div class="view-actions">
        <a-button v-if="selectedCase && selectedCase.case_type === 'api'" @click="openSourceUsagesDrawer(selectedCase.id)">
          {{ t('api_workbench.references') }}
        </a-button>
        <a-button v-if="selectedProjectId" @click="openSchemaManager">
          {{ t('api_workbench.schema_assets_manage') }}
        </a-button>
        <a-button v-if="selectedProjectId" @click="openRequestFilesManager">
          {{ t('api_workbench.request_files_manage') }}
        </a-button>
        <a-button :loading="loading || environmentsLoading" @click="refreshWorkbench">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
      </div>
    </header>

    <div v-if="selectedProjectId" class="mode-bar">
      <div class="workbench-top-mode-switch" role="tablist" :aria-label="t('api_workbench.title')">
        <button
          type="button"
          class="top-mode-btn"
          :class="{ 'is-active': workbenchView === 'assets' }"
          :aria-pressed="workbenchView === 'assets'"
          data-test="mode-assets"
          @click="setWorkbenchView('assets')"
        >
          {{ t('api_workbench.mode_assets') }}
        </button>
        <button
          type="button"
          class="top-mode-btn"
          :class="{ 'is-active': workbenchView === 'debug' }"
          :aria-pressed="workbenchView === 'debug'"
          data-test="mode-debug"
          @click="setWorkbenchView('debug')"
        >
          {{ t('api_workbench.mode_debug') }}
        </button>
        <button
          type="button"
          class="top-mode-btn"
          :class="{ 'is-active': workbenchView === 'automation' }"
          :aria-pressed="workbenchView === 'automation'"
          data-test="mode-automation"
          @click="setWorkbenchView('automation')"
        >
          {{ t('api_workbench.mode_automation') }}
        </button>
      </div>
      <div class="mode-bar-controls">
        <div
          v-if="workbenchView !== 'assets'"
          class="split-ratio-control"
          role="group"
          :aria-label="isEn ? 'Request and response split ratio' : '请求与响应分栏比例'"
        >
          <span class="split-ratio-label">{{ isEn ? 'Split' : '分栏比例' }}</span>
          <div class="split-preset-group">
            <button
              v-for="preset in SPLIT_PRESETS"
              :key="preset"
              type="button"
              class="split-preset-btn"
              :class="{ 'is-active': splitRatio === preset }"
              :aria-pressed="splitRatio === preset"
              :data-test="`split-preset-${preset}`"
              @click="setSplitRatio(preset)"
            >
              {{ preset }}:{{ 100 - preset }}
            </button>
          </div>
          <input
            type="range"
            class="split-ratio-slider"
            :min="SPLIT_RATIO_MIN"
            :max="SPLIT_RATIO_MAX"
            step="5"
            :value="effectiveSplitPercent"
            :aria-label="isEn ? 'Adjust request pane ratio' : '调整请求栏占比'"
            data-test="split-ratio-slider"
            @input="handleSplitSliderInput"
          />
          <span class="split-ratio-value tabular-nums" data-test="split-ratio-value">{{ effectiveSplitLabel }}</span>
          <a-button
            size="small"
            class="split-reset-btn"
            :disabled="splitRatio === null"
            data-test="reset-split-ratio"
            @click="resetSplitRatio"
          >
            <UndoOutlined /> {{ isEn ? 'Reset' : '重置' }}
          </a-button>
        </div>
        <span v-else class="assets-mode-meta tabular-nums" data-test="assets-mode-meta">
          {{ assetsModeMetaText }}
        </span>
        <a-button
          v-if="workbenchView !== 'assets'"
          size="small"
          data-test="toggle-collections-pane"
          @click="toggleCollectionsPane"
        >
          <MenuUnfoldOutlined v-if="sidebarCollapsed" />
          <MenuFoldOutlined v-else />
          {{ sidebarCollapsed ? t('api_workbench.expand_collections') : t('api_workbench.collapse_collections') }}
        </a-button>
      </div>
    </div>

    <a-alert
      v-if="selectedProjectId && !canModify"
      class="readonly-alert"
      type="info"
      show-icon
      :message="t('api_workbench.readonly_title')"
      :description="t('api_workbench.readonly_description')"
    />
    <a-empty v-if="!selectedProjectId" class="project-empty" :description="t('api_workbench.select_project_hint')" />

    <template v-else>
      <section
        class="workspace-frame"
        :class="{
          'is-assets-view': workbenchView === 'assets',
          'is-sidebar-hidden': workbenchView === 'assets',
          'is-sidebar-collapsed': sidebarCollapsed && workbenchView !== 'assets',
          'has-custom-split': splitRatio !== null,
        }"
        :style="workspaceSplitStyle"
      >
        <aside v-show="!sidebarCollapsed && workbenchView !== 'assets'" class="collections-pane">
          <div class="collections-heading">
            <h2>{{ t('api_workbench.console.collection') }}</h2>
            <div class="collections-heading-actions">
              <a-dropdown :trigger="['click']" placement="bottomRight">
                <a-button size="small" type="text" class="collection-plus-btn" :title="t('api_workbench.console.new_request')">
                  <PlusOutlined />
                </a-button>
                <template #overlay>
                  <a-menu @click="handlePlusMenuClick">
                    <a-menu-item key="debug">
                      <SendOutlined style="margin-right: 8px; color: var(--c-primary)" />
                      <span>{{ t('api_workbench.menu_new_debug') }}</span>
                    </a-menu-item>
                    <a-menu-item key="case" :disabled="!canModify">
                      <FileAddOutlined style="margin-right: 8px; color: var(--c-success)" />
                      <span>{{ t('api_workbench.menu_new_case') }}</span>
                    </a-menu-item>
                    <a-menu-item key="scenario" :disabled="!canModify">
                      <ThunderboltOutlined style="margin-right: 8px; color: var(--c-warning)" />
                      <span>{{ t('api_workbench.menu_new_scenario') }}</span>
                    </a-menu-item>
                  </a-menu>
                </template>
              </a-dropdown>
              <a-button
                size="small"
                type="text"
                class="collection-plus-btn"
                data-test="collapse-collections-inline"
                :title="t('api_workbench.collapse_collections')"
                :aria-label="t('api_workbench.collapse_collections')"
                @click="collapseCollectionsPane"
              >
                <MenuFoldOutlined />
              </a-button>
            </div>
          </div>
          <ModuleTree
            :key="selectedProjectId"
            :project-id="selectedProjectId"
            :selected-module-id="selectedModuleId"
            module-type="api"
            show-reset
            :reset-disabled="!selectedModuleId"
            :editable="canModify"
            @select="handleModuleSelect"
            @reset="handleModuleReset"
          />
          <!-- 独立保存的自动化场景列表（不混入普通用例管理库） -->
          <div v-if="isAutomationMode" class="saved-scenarios-section">
            <div class="collection-separator scenario-list-header">
              <div class="separator-left-meta">
                <span :title="isEn ? 'Standalone DAG scenarios saved from the orchestrator' : '编排器独立保存的自动化场景（区别于接口库内的多步骤场景用例）'">
                  {{ savedScenariosLabel }}
                </span>
                <span class="count-tag">{{ scenarios.length }}</span>
              </div>
              <a-button v-if="canModify" type="link" size="small" style="padding: 0; font-size: 12px" @click="startNewBlankScenario">
                {{ t('api_workbench.new_scenario_btn') }}
              </a-button>
            </div>
            <div class="scenario-saved-list">
              <div v-if="!scenarios.length" class="scenario-saved-empty">
                {{ t('api_workbench.scenario_empty_tip') }}
              </div>
              <div
                v-for="sc in scenarios"
                :key="sc.id"
                class="request-list-item scenario-saved-item"
                :class="{ 'is-selected': activeScenarioRecord?.id === sc.id }"
                @click="selectSavedScenario(sc)"
              >
                <span class="request-list-method method-scenario">场景</span>
                <span class="request-list-text">
                  <strong>{{ sc.name }}</strong>
                  <small>
                    {{ sc.scenario_code }} · {{ sc.step_count }} 步
                    <a-tag v-if="(sc.stale_step_count || 0) > 0" color="orange" style="margin-left: 4px">
                      源接口有更新 ({{ sc.stale_step_count }})
                    </a-tag>
                  </small>
                </span>
                <span class="request-list-state" :class="`run-${sc.last_run_status || 'none'}`" />
                <a-popconfirm
                  v-if="canModify"
                  :title="t('api_workbench.scenario_delete_confirm')"
                  :ok-text="t('common.delete')"
                  :cancel-text="t('common.cancel')"
                  ok-type="danger"
                  @confirm="handleDeleteScenario(sc.id, sc.version)"
                >
                  <button
                    type="button"
                    class="scenario-del-btn"
                    :title="t('common.delete')"
                    @click.stop
                  >
                    ×
                  </button>
                </a-popconfirm>
              </div>
            </div>
          </div>
          <div class="collection-separator">
            <div class="separator-left-meta">
              <span>{{ isAutomationMode ? t('api_workbench.pending_cases_title') : t('api_workbench.console.saved_requests') }}</span>
              <span class="count-tag">{{ filteredCases.length }}</span>
            </div>
            <div v-if="isAutomationMode" class="separator-right-meta">
              <span class="automation-badge-indicator">{{ t('api_workbench.batch_orchestrating') }}</span>
            </div>
          </div>
          <div class="collection-filters">
            <a-input-search v-model:value="keyword" allow-clear :placeholder="t('api_workbench.search_placeholder')" @search="loadCases" />
            <a-select v-model:value="protocolFilter" :options="protocolOptions" @change="loadCases" />
          </div>
          <div class="request-list" :aria-label="t('api_workbench.console.saved_requests')">
            <a-spin :spinning="loading">
              <div v-if="!filteredCases.length" class="request-list-empty">{{ t('api_workbench.empty_cases') }}</div>
              <div
                v-for="item in filteredCases"
                :key="item.id"
                class="request-list-item"
                :class="{ 'is-selected': selectedCase?.id === item.id, 'is-batch-checked': selectedBatchCaseIds.includes(item.id) }"
                @click="handleRequestItemClick(item)"
              >
                <a-checkbox
                  v-if="isAutomationMode"
                  :checked="selectedBatchCaseIds.includes(item.id)"
                  class="batch-checkbox"
                  @click.stop="toggleBatchSelectCase(item.id)"
                />
                <span
                  v-if="item.is_scenario"
                  class="request-list-method method-scenario"
                  :title="scenarioCasesLabel"
                  data-test="collection-scenario-case-badge"
                >{{ isEn ? 'Flow' : '多步用例' }}</span>
                <span v-else class="request-list-method" :class="`method-${item.case_type}`">{{ requestMethod(item) }}</span>
                <span class="request-list-text"><strong>{{ item.name }}</strong><small>{{ item.case_code }}</small></span>
                <span class="request-list-state" :class="`run-${lastRunStatus(item)}`" />
              </div>
            </a-spin>
          </div>

          <!-- 自动化编排模式悬浮操作栏 -->
          <div v-if="isAutomationMode && selectedBatchCaseIds.length" class="workbench-automation-bar">
            <div class="automation-bar-header">
              <span class="automation-selected-count">{{ t('api_workbench.batch_selected_count', { count: selectedBatchCaseIds.length }) }}</span>
              <a-space size="small">
                <a-button type="link" size="small" @click="selectAllFiltered">{{ t('api_workbench.batch_select_all') }}</a-button>
                <a-button type="link" size="small" @click="selectedBatchCaseIds = []">{{ t('api_workbench.batch_clear_all') }}</a-button>
              </a-space>
            </div>
            <div class="automation-bar-buttons">
              <a-button
                block
                type="primary"
                size="small"
                :disabled="!canModify"
                :loading="orchestratingLoading"
                @click="orchestrateSelectedIntoScenario"
              >
                <ClusterOutlined /> {{ t('api_workbench.batch_orchestrate_scenario') }}
              </a-button>
              <a-button
                block
                size="small"
                :disabled="!canModify"
                :loading="batchRunning"
                @click="openBatchRunModal"
              >
                <PlayCircleOutlined /> {{ t('api_workbench.batch_run_selected') }}
              </a-button>
            </div>
          </div>
          <div class="collection-actions">
            <a-button block :disabled="!selectedModuleId || !canModify" @click="openCreate"><PlusOutlined />{{ t('api_workbench.new_case') }}</a-button>
            <a-button block :disabled="!selectedModuleId || !canModify" @click="openImport"><ThunderboltOutlined />{{ t('api_workbench.import_generate') }}</a-button>
          </div>
        </aside>
        <div
          v-if="sidebarCollapsed && workbenchView !== 'assets'"
          class="collections-collapsed-rail"
          data-test="collections-collapsed-rail"
        >
          <a-button
            size="small"
            type="text"
            class="restore-collections-btn"
            data-test="restore-collections-pane"
            :title="t('api_workbench.expand_collections')"
            :aria-label="t('api_workbench.expand_collections')"
            @click="expandCollectionsPane"
          >
            <MenuUnfoldOutlined />
          </a-button>
          <span class="collapsed-rail-label">{{ t('api_workbench.console.collection') }}</span>
        </div>
        <!-- 资产总览全屏高密度表格视图（接口库 + 场景列表） -->
        <section v-show="workbenchView === 'assets'" class="assets-overview-pane">
          <div class="assets-overview-bar">
            <div class="assets-sub-tabs">
              <button
                type="button"
                class="assets-sub-btn"
                :class="{ 'is-active': assetTab === 'interfaces' }"
                data-test="assets-tab-interfaces"
                @click="assetTab = 'interfaces'"
              >
                {{ t('api_workbench.interfaces') }} ({{ filteredCases.length }})
              </button>
              <button
                type="button"
                class="assets-sub-btn"
                :class="{ 'is-active': assetTab === 'scenarios' }"
                data-test="assets-tab-scenarios"
                @click="assetTab = 'scenarios'"
              >
                {{ savedScenariosLabel }} ({{ scenarios.length }})
              </button>
            </div>
            <div class="assets-bar-tools">
              <a-input-search
                v-model:value="keyword"
                allow-clear
                :placeholder="t('api_workbench.asset_search')"
                style="width: 220px"
                @search="loadCases"
              />
              <a-select
                v-if="assetTab === 'interfaces'"
                v-model:value="protocolFilter"
                :options="protocolOptions"
                style="width: 120px"
                @change="loadCases"
              />
              <a-button v-if="assetTab === 'interfaces'" :disabled="!selectedModuleId || !canModify" @click="openImport">
                <ThunderboltOutlined /> {{ t('api_workbench.import_generate') }}
              </a-button>
              <a-button
                v-if="assetTab === 'interfaces'"
                type="primary"
                :disabled="!selectedModuleId || !canModify"
                @click="openCreate"
              >
                <PlusOutlined /> {{ t('api_workbench.new_case') }}
              </a-button>
              <a-button
                v-else
                type="primary"
                :disabled="!canModify"
                @click="startNewBlankScenario(); setWorkbenchView('automation')"
              >
                <PlusOutlined /> {{ t('api_workbench.new_scenario_btn') }}
              </a-button>
            </div>
          </div>

          <div v-if="assetTab === 'interfaces'" class="assets-table-scroll">
            <table class="atp-dense-table">
              <thead>
                <tr>
                  <th>接口名称</th>
                  <th style="width: 96px">协议/方法</th>
                  <th style="width: 96px">最近状态</th>
                  <th style="width: 176px; text-align: right">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="item in filteredCases"
                  :key="item.id"
                  class="dense-asset-row"
                  @click="handleRequestItemClick(item)"
                >
                  <td class="asset-name-cell">
                    <div class="asset-name-main">
                      <a-tooltip :title="item.name">
                        <span class="asset-link-title asset-title-ellipsis">{{ item.name }}</span>
                      </a-tooltip>
                      <a-tag
                        v-if="item.is_scenario"
                        color="blue"
                        size="small"
                        class="scenario-case-tag"
                        data-test="asset-scenario-case-tag"
                      >
                        {{ scenarioCasesLabel }}
                      </a-tag>
                    </div>
                    <div class="asset-subtitle-row">
                      <a-tooltip :title="item.case_code">
                        <code class="asset-code asset-code-ellipsis" data-test="asset-case-code">{{ item.case_code }}</code>
                      </a-tooltip>
                    </div>
                  </td>
                  <td><span class="request-list-method" :class="`method-${item.case_type}`">{{ requestMethod(item) }}</span></td>
                  <td><span class="record-state" :data-status="lastRunStatus(item)">{{ runStatusLabel(lastRunStatus(item)) }}</span></td>
                  <td style="text-align: right">
                    <div class="dense-row-actions" @click.stop>
                      <a-button type="link" size="small" data-test="asset-debug-btn" @click="handleRequestItemClick(item)">调试</a-button>
                      <a-button
                        type="link"
                        size="small"
                        data-test="asset-run-btn"
                        :disabled="!canModify || !item.is_ready_for_execution"
                        @click="openRun(item)"
                      >运行</a-button>
                      <a-dropdown :trigger="['click']" placement="bottomRight">
                        <a-button type="link" size="small" data-test="asset-more-btn" @click.stop>
                          {{ isEn ? 'More' : '更多' }} <DownOutlined />
                        </a-button>
                        <template #overlay>
                          <a-menu @click="(info: { key: string | number }) => handleAssetMoreMenuClick(String(info.key), item)">
                            <a-menu-item key="edit" :disabled="!canModify" data-test="asset-more-edit">
                              {{ t('common.edit') }}
                            </a-menu-item>
                            <a-menu-item v-if="item.case_type === 'api'" key="perf" :disabled="!canModify" data-test="asset-more-perf">
                              {{ isEn ? 'To performance test' : '转压测' }}
                            </a-menu-item>
                            <a-menu-item key="usages" data-test="asset-more-usages">
                              {{ isEn ? 'Scenario references' : '引用同步' }}
                            </a-menu-item>
                            <a-menu-item key="detail" data-test="asset-more-detail">
                              {{ isEn ? 'View detail' : '查看详情' }}
                            </a-menu-item>
                          </a-menu>
                        </template>
                      </a-dropdown>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
            <a-empty v-if="!filteredCases.length" :description="t('api_workbench.empty_cases')" />
          </div>

          <div v-else class="assets-table-scroll">
            <table class="atp-dense-table">
              <thead>
                <tr>
                  <th>场景名称</th>
                  <th style="width: 72px">步骤</th>
                  <th style="width: 96px">最近执行</th>
                  <th style="width: 146px">更新时间</th>
                  <th style="width: 140px; text-align: right">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="sc in scenarios"
                  :key="sc.id"
                  class="dense-asset-row"
                  @click="selectSavedScenario(sc); setWorkbenchView('automation')"
                >
                  <td class="asset-name-cell">
                    <div class="asset-name-main">
                      <a-tooltip :title="sc.name">
                        <span class="asset-link-title asset-title-ellipsis">{{ sc.name }}</span>
                      </a-tooltip>
                      <a-tag v-if="(sc.stale_step_count || 0) > 0" color="orange" size="small" style="margin-left: 6px">
                        源接口有更新 ({{ sc.stale_step_count }})
                      </a-tag>
                    </div>
                    <div class="asset-subtitle-row">
                      <a-tooltip :title="sc.scenario_code">
                        <code class="asset-code asset-code-ellipsis">{{ sc.scenario_code }}</code>
                      </a-tooltip>
                    </div>
                  </td>
                  <td>{{ sc.step_count }}</td>
                  <td>
                    <span class="record-state" :data-status="sc.last_run_status">{{ runStatusLabel(sc.last_run_status) }}
                    </span>
                  </td>
                  <td><span class="asset-time">{{ formatTime(sc.updated_at) }}</span></td>
                  <td style="text-align: right">
                    <div class="dense-row-actions" @click.stop>
                      <a-button type="link" size="small" @click="selectSavedScenario(sc); setWorkbenchView('automation')">编排</a-button>
                      <a-button type="link" size="small" :disabled="!canModify || !(sc.steps?.length || sc.step_count)" @click="openConvertPerfFromScenario(sc)">转压测</a-button>
                      <a-popconfirm
                        v-if="canModify"
                        :title="t('api_workbench.scenario_delete_confirm')"
                        :ok-text="t('common.delete')"
                        :cancel-text="t('common.cancel')"
                        ok-type="danger"
                        @confirm="handleDeleteScenario(sc.id, sc.version)"
                      >
                        <a-button type="link" size="small" danger>删除</a-button>
                      </a-popconfirm>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
            <a-empty v-if="!scenarios.length" :description="savedScenarioEmptyDescription" data-test="saved-scenarios-empty" />
          </div>
        </section>

        <ApiScenarioOrchestrator
          v-show="workbenchView === 'automation'"
          :project-id="selectedProjectId"
          :module-id="selectedModuleId"
          :can-modify="canModify"
          :cases="filteredCases"
          :scenarios="scenarios"
          :environments="environments"
          :schema-assets="schemaAssets"
          :contract-assets="contractAssets"
          :initial-steps="initialScenarioSteps"
          :initial-scenario="activeScenarioRecord"
          :initial-step-index="linkedStepIndex"
          :initial-case="scenarioEditingCase"
          @exit="setWorkbenchView('debug')"
          @saved="handleScenarioSaved"
          @refresh-scenarios="loadScenarios"
          @run-created="openRunDetail"
        />
        <ApiRequestConsole
          v-show="workbenchView === 'debug'"
          :project-id="selectedProjectId"
          :module-id="selectedModuleId"
          :can-modify="canModify"
          :case-detail="selectedCaseDetail"
          :environments="environments"
          :schema-assets="schemaAssets"
          :contract-assets="contractAssets"
          :reset-key="consoleResetKey"
          @save-draft="saveDraftAsCase"
          @edit="editSelectedCase"
          @detail="viewSelectedCase"
          @run="runSelectedCase"
        />
      </section>
    </template>

    <a-drawer v-model:open="detailOpen" :title="selectedCase?.name || t('api_workbench.detail_title')" width="620px">
      <a-spin :spinning="detailLoading">
        <template v-if="selectedCase">
          <div class="detail-headline">
            <div>
              <span class="case-code">{{ selectedCase.case_code }}</span>
              <h2>{{ selectedCase.name }}</h2>
            </div>
            <a-tag :color="protocolColor(selectedCase.case_type)">{{ protocolLabel(selectedCase.case_type as ApiCaseType) }}</a-tag>
          </div>
          <div class="detail-actions">
            <a-button type="primary" :disabled="!canModify || !selectedCase.is_ready_for_execution" @click="openRun(selectedCase)">
              <PlayCircleOutlined /> {{ t('api_workbench.run_now') }}
            </a-button>
            <a-button :disabled="!canModify" @click="openEdit(selectedCase)">{{ t('common.edit') }}</a-button>
          </div>

          <section class="detail-block">
            <div class="detail-block-title">{{ t('api_workbench.request_snapshot') }}</div>
            <div class="request-snapshot">
              <div class="request-method">{{ selectedRequest.method }}</div>
              <code>{{ selectedRequest.target || t('api_workbench.target_missing') }}</code>
            </div>
            <div class="request-meta">
              <span>{{ t('api_workbench.request_steps', { count: selectedSteps.length }) }}</span>
              <span>{{ t('api_workbench.request_assertions', { count: selectedAssertionCount }) }}</span>
              <span>{{ selectedCase.dataset_id ? t('api_workbench.dataset_bound') : t('api_workbench.dataset_unbound') }}</span>
            </div>
          </section>

          <section class="detail-block">
            <div class="detail-block-title">{{ t('api_workbench.recent_runs') }}</div>
            <a-empty v-if="!selectedRunHistory.length" :description="t('api_workbench.no_runs')" />
            <div v-for="run in selectedRunHistory" :key="run.id" class="run-history-row">
              <div>
                <span class="record-state" :data-status="run.status">{{ runStatusLabel(run.status) }}</span>
                <span class="run-time">{{ formatTime(run.created_at) }}</span>
              </div>
              <div class="run-history-right">
                <span>{{ formatDuration(run.duration_ms) }}</span>
                <a-button type="link" size="small" @click="openRunDetail(run.id)">{{ t('api_workbench.open_result') }}</a-button>
              </div>
            </div>
          </section>
        </template>
      </a-spin>
    </a-drawer>

    <a-modal v-model:open="runModalOpen" :title="t('api_workbench.run_title')" :confirm-loading="runLoading" @ok="confirmRun">
      <a-form layout="vertical">
        <a-form-item :label="t('api_workbench.run_case_label')">
          <strong>{{ pendingRunCase?.name || '—' }}</strong>
        </a-form-item>
        <a-form-item :label="t('api_workbench.environment_label')">
          <a-select
            v-model:value="runEnvironmentId"
            allow-clear
            :options="environmentOptions"
            :placeholder="t('api_workbench.environment_placeholder')"
            style="width: 100%"
          />
          <div class="form-hint">{{ t('api_workbench.environment_hint') }}</div>
        </a-form-item>
      </a-form>
    </a-modal>

    <CaseFormDrawer
      :open="caseFormOpen"
      :project-id="selectedProjectId"
      :module-id="selectedModuleId"
      :edit-case="editingCase"
      :draft-request="draftRequest"
      :default-case-type="draftRequest ? 'api' : defaultCaseType"
      :initial-scenario-steps="initialScenarioSteps"
      @close="closeCaseForm"
      @saved="handleSaved"
    />

    <AIGenerateDrawer
      :open="importDrawerOpen"
      :project-id="selectedProjectId"
      :module-id="selectedModuleId"
      :allowed-case-types="API_CASE_TYPES"
      @close="importDrawerOpen = false"
      @saved="handleSaved"
    />

    <a-modal
      v-model:open="batchRunModalOpen"
      :title="t('api_workbench.batch_run_confirm_title')"
      :confirm-loading="batchRunning"
      @ok="confirmBatchRun"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('api_workbench.batch_selected_count', { count: selectedBatchCaseIds.length })">
          <div class="batch-run-cases-preview">
            <a-tag v-for="id in selectedBatchCaseIds" :key="id" color="blue">
              {{ cases.find(c => c.id === id)?.name || `#${id}` }}
            </a-tag>
          </div>
        </a-form-item>
        <a-form-item :label="t('api_workbench.environment_label')">
          <a-select
            v-model:value="batchRunEnvironmentId"
            allow-clear
            :options="environmentOptions"
            :placeholder="t('api_workbench.environment_placeholder')"
            style="width: 100%"
          />
          <div class="form-hint">{{ t('api_workbench.environment_hint') }}</div>
        </a-form-item>
      </a-form>
    </a-modal>

    <a-drawer
      v-model:open="schemaDrawerOpen"
      :title="t('api_workbench.schema_assets_title')"
      :width="660"
    >
      <div class="schema-drawer-toolbar">
        <a-button v-if="canModify" type="primary" size="small" @click="openSchemaEditor(null)">
          <PlusOutlined /> {{ t('api_workbench.schema_create') }}
        </a-button>
      </div>
      <a-table
        :columns="schemaColumns"
        :data-source="schemaAssets"
        :pagination="false"
        row-key="id"
        size="small"
        :locale="{ emptyText: t('api_workbench.schema_empty') }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'actions'">
            <a-space v-if="canModify">
              <a-button type="link" size="small" @click="openSchemaEditor(record as ApiSchemaAssetItem)">
                {{ t('common.edit') }}
              </a-button>
              <a-popconfirm
                :title="t('common.confirm_delete')"
                @confirm="handleDeleteSchema(record.id)"
              >
                <a-button type="link" size="small" danger :loading="deletingSchemaId === record.id">
                  {{ t('common.delete') }}
                </a-button>
              </a-popconfirm>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-drawer>

    <a-modal
      v-model:open="schemaEditorOpen"
      :title="editingSchemaId ? t('api_workbench.schema_edit') : t('api_workbench.schema_create')"
      :confirm-loading="savingSchema"
      width="620px"
      @ok="handleSaveSchema"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('common.name')" required>
          <a-input v-model:value="schemaFormName" />
        </a-form-item>
        <a-form-item :label="t('common.description')">
          <a-input v-model:value="schemaFormDescription" />
        </a-form-item>
        <a-form-item :label="t('api_workbench.schema_definition_json')" required>
          <a-textarea v-model:value="schemaFormDefinition" :rows="10" style="font-family: monospace" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-drawer
      v-model:open="requestFilesDrawerOpen"
      :title="t('api_workbench.request_files_title')"
      :width="680"
    >
      <a-table
        :columns="requestFileColumns"
        :data-source="requestFiles"
        :loading="requestFilesLoading"
        :pagination="false"
        row-key="object_name"
        size="small"
        :locale="{ emptyText: t('api_workbench.request_files_empty') }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'size'">{{ formatBytes(record.size) }}</template>
          <template v-else-if="column.key === 'last_modified'">{{ record.last_modified ? formatTime(record.last_modified) : '-' }}</template>
          <template v-else-if="column.key === 'actions'">
            <a-space v-if="canModify">
              <a-button type="link" size="small" @click="openRenameRequestFile(record as { object_name: string; filename: string })">{{ t('web_assets.rename') }}</a-button>
              <a-popconfirm :title="t('common.confirm_delete')" @confirm="handleDeleteRequestFile(record.object_name)">
                <a-button type="link" size="small" danger :loading="deletingRequestFileName === record.object_name">{{ t('common.delete') }}</a-button>
              </a-popconfirm>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-drawer>

    <a-modal
      v-model:open="renameRequestFileOpen"
      :title="t('web_assets.rename_file_title')"
      :confirm-loading="renamingRequestFile"
      @ok="handleRenameRequestFile"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('web_assets.filename')" required>
          <a-input v-model:value="renameRequestFileForm.filename" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-drawer
      v-model:open="usagesDrawerOpen"
      title="场景引用影响面与批量同步"
      :width="680"
    >
      <a-spin :spinning="usagesLoading">
        <template v-if="sourceCaseUsages">
          <div class="schema-drawer-toolbar" style="justify-content: space-between; align-items: center">
            <span>
              被 <strong>{{ sourceCaseUsages.total_scenarios }}</strong> 个场景的
              <strong>{{ sourceCaseUsages.total_steps }}</strong> 个步骤引用
              （待同步 {{ sourceCaseUsages.stale_steps }} · 冲突 {{ sourceCaseUsages.conflict_steps }}）
            </span>
            <a-button
              v-if="canModify && autoSyncableUsageItems.length"
              type="primary"
              size="small"
              :loading="syncingUsages"
              @click="handleBatchSyncAutoSteps"
            >
              一键同步 {{ autoSyncableUsageItems.length }} 个无冲突步骤
            </a-button>
          </div>
          <a-empty v-if="!sourceCaseUsages.scenarios.length" description="暂无自动化场景引用此接口用例" />
          <div v-for="sc in sourceCaseUsages.scenarios" :key="sc.scenario_id" style="margin-bottom: 12px">
            <div style="font-weight: 600; margin-bottom: 6px">
              {{ sc.scenario_name }} ({{ sc.scenario_code }} · v{{ sc.scenario_version }})
            </div>
            <div
              v-for="st in sc.steps"
              :key="st.step_uid"
              style="display: flex; align-items: center; justify-content: space-between; padding: 6px 10px; border: 1px solid var(--c-border); border-radius: 6px; margin-bottom: 6px"
            >
              <span>#{{ st.step_index + 1 }} {{ st.step_name }}</span>
              <a-space size="small">
                <a-tag :color="st.sync_status === 'up_to_date' ? 'green' : st.sync_status === 'conflict' ? 'red' : 'orange'">
                  {{ st.sync_status === 'up_to_date' ? t('api_workbench.sync_up_to_date') : st.sync_status === 'conflict' ? t('api_workbench.sync_conflict', { fields: st.conflict_fields.join(',') }) : t('api_workbench.sync_auto') }}
                </a-tag>
                <a-button
                  v-if="canModify && st.sync_status === 'conflict'"
                  size="small"
                  type="primary"
                  ghost
                  @click="openSyncConflictModal(sc, st)"
                >
                  处理冲突
                </a-button>
              </a-space>
            </div>
          </div>
        </template>
      </a-spin>
    </a-drawer>

    <a-modal
      v-model:open="conflictSyncOpen"
      title="冲突字段逐项确认同步"
      :confirm-loading="resolvingConflictSync"
      width="720px"
      @ok="submitConflictSync"
    >
      <div v-for="c in conflictDiffItems" :key="c.field" style="margin-bottom: 14px; padding: 10px; border: 1px solid var(--c-border); border-radius: 6px">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px">
          <strong>字段：{{ c.field }}</strong>
          <a-radio-group v-model:value="conflictChoices[c.field]" size="small">
            <a-radio-button value="keep_local">保留当前覆盖</a-radio-button>
            <a-radio-button value="use_latest">采用最新模板</a-radio-button>
          </a-radio-group>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 12px">
          <div>
            <div style="color: var(--c-text-secondary)">当前步骤覆盖值：</div>
            <pre style="margin: 4px 0 0; max-height: 120px; overflow: auto">{{ JSON.stringify(c.local, null, 2) }}</pre>
          </div>
          <div>
            <div style="color: var(--c-text-secondary)">源接口最新值：</div>
            <pre style="margin: 4px 0 0; max-height: 120px; overflow: auto">{{ JSON.stringify(c.latest, null, 2) }}</pre>
          </div>
        </div>
      </div>
    </a-modal>

    <a-modal
      v-model:open="perfConvertOpen"
      title="一键生成 k6 性能压测任务"
      ok-text="创建并前往性能工作台"
      :confirm-loading="perfConverting"
      width="560px"
      @ok="confirmConvertToPerformance"
    >
      <a-form layout="vertical">
        <a-form-item label="压测任务名称" required>
          <a-input v-model:value="perfConvertForm.name" placeholder="例如：订单接口 - k6 基准压测" />
        </a-form-item>
        <a-form-item label="目标环境（用于补全相对路径）">
          <a-select
            v-model:value="perfConvertForm.envId"
            allow-clear
            placeholder="可选，不选则直接使用用例内完整 URL"
            :options="environmentOptions"
          />
        </a-form-item>
        <a-form-item label="负载模板">
          <a-select v-model:value="perfConvertForm.loadTemplate">
            <a-select-option value="smoke">冒烟验证（1 VU / 30s）</a-select-option>
            <a-select-option value="load">常规负载（自定义 VUs / 时长）</a-select-option>
            <a-select-option value="stress">压力阶梯（10 → 50 VU）</a-select-option>
            <a-select-option value="spike">突发峰值（5 → 50 VU）</a-select-option>
            <a-select-option value="soak">长稳压测（10 VU / 10m）</a-select-option>
          </a-select>
        </a-form-item>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px">
          <a-form-item label="并发虚拟用户 (VUs)">
            <a-input-number v-model:value="perfConvertForm.vus" :min="1" :max="500" style="width: 100%" />
          </a-form-item>
          <a-form-item label="持续时长（如 1m / 30s）">
            <a-input v-model:value="perfConvertForm.duration" placeholder="例如：2m" />
          </a-form-item>
          <a-form-item label="P95 延迟阈值 (ms)">
            <a-input-number v-model:value="perfConvertForm.p95ThresholdMs" :min="10" :max="60000" style="width: 100%" />
          </a-form-item>
          <a-form-item label="错误率上限 (%)">
            <a-input-number v-model:value="perfConvertForm.errorRateThresholdPercent" :min="0" :max="100" :step="0.5" style="width: 100%" />
          </a-form-item>
        </div>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import {
  DownOutlined,
  FileAddOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
  SendOutlined,
  ThunderboltOutlined,
  ClusterOutlined,
  UndoOutlined,
} from '@ant-design/icons-vue'
import { parseStepFromCase, type ApiScenarioStep } from '@/types/apiScenario'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import {
  apiContractAssetApi,
  apiScenarioApi,
  apiSchemaAssetApi,
  caseApi,
  environmentApi,
  performanceApi,
  projectApi,
  runApi,
  type ApiContractAssetItem,
  type ApiRequestPreviewPayload,
  type ApiScenarioRecord,
  type ApiSchemaAssetItem,
  type CaseDetailItem,
  type CaseSummaryItem,
  type CaseType,
  type EnvironmentItem,
  type ProjectItem,
  type SourceCaseScenarioUsageOut,
  type RunDetailItem,
} from '@/api'
import ModuleTree from '@/components/common/ModuleTree.vue'
import CaseFormDrawer from '@/components/common/CaseFormDrawer.vue'
import ApiRequestConsole from './components/ApiRequestConsole.vue'
import ApiScenarioOrchestrator from './components/ApiScenarioOrchestrator.vue'
import AIGenerateDrawer from '@/views/case/AIGenerateDrawer.vue'
import { canEditProjectByRole } from '@/utils/permissions'
import { extractApiError } from '@/utils/apiError'
import { useAuthStore } from '@/stores/auth'
import {
  buildPerformanceScenarioFromApiConfig,
  buildPerformanceScenarioFromApiSteps,
} from '@/utils/apiToPerformance'
import {
  buildPerformanceOptions,
  generatePerformanceK6Script,
  type PerformanceLoadTemplate,
} from '@/utils/performanceScriptGenerator'
function positiveInt(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

type ApiCaseType = 'api' | 'graphql' | 'websocket' | 'grpc'
type ProtocolFilter = 'all' | ApiCaseType

const API_CASE_TYPES: CaseType[] = ['api', 'graphql', 'websocket', 'grpc']

const { t, locale } = useI18n()
const isEn = computed(() => locale?.value === 'en-US')
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const projects = ref<ProjectItem[]>([])
const selectedProjectId = ref<number | null>(positiveInt(route.query.project_id))
const selectedModuleId = ref<number | null>(positiveInt(route.query.module_id))
const linkedStepIndex = ref<number | null>(null)
const cases = ref<CaseSummaryItem[]>([])
const recentRuns = ref<RunDetailItem[]>([])
const environments = ref<EnvironmentItem[]>([])
const schemaAssets = ref<ApiSchemaAssetItem[]>([])
const contractAssets = ref<ApiContractAssetItem[]>([])
const keyword = ref('')
const protocolFilter = ref<ProtocolFilter>('all')
const loading = ref(false)
const environmentsLoading = ref(false)

const selectedProject = computed(() => projects.value.find((project) => project.id === selectedProjectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, selectedProject.value?.current_user_role))
function protocolLabel(protocol: ApiCaseType | CaseType) {
  return t(`api_workbench.protocols.${protocol}`)
}

function protocolColor(protocol: CaseType) {
  return ({ api: 'blue', graphql: 'orange', websocket: 'cyan', grpc: 'purple' } as Record<string, string>)[protocol] || 'default'
}

function requestMethod(item: CaseSummaryItem) {
  return ({ api: 'HTTP', graphql: 'GQL', websocket: 'WS', grpc: 'RPC' } as Record<string, string>)[item.case_type] || 'API'
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value, '—')
}

function formatDuration(value?: number | null) {
  if (value == null) return '—'
  return value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`
}

function runStatusLabel(status?: string | null) {
  if (!status || status === 'none') return t('api_workbench.run_status.none')
  const key = ['pending', 'running', 'passed', 'failed', 'error', 'cancelled', 'stopped', 'skipped'].includes(status) ? status : 'unknown'
  return t(`api_workbench.run_status.${key}`)
}

function lastRunStatus(item: CaseSummaryItem) {
  return recentRuns.value.find((run) => run.case_id === item.id)?.status || 'none'
}

const defaultCaseType = computed<CaseType>(() => protocolFilter.value === 'all' ? 'api' : protocolFilter.value)
const protocolOptions = computed(() => [
  { label: t('api_workbench.protocol_all'), value: 'all' },
  ...API_CASE_TYPES.map((protocol) => ({ label: protocolLabel(protocol), value: protocol })),
])
const environmentOptions = computed(() => environments.value.map((environment) => ({
  label: environment.name,
  value: environment.id,
})))
const isAutomationMode = ref(false)
const workbenchView = ref<'assets' | 'debug' | 'automation'>('debug')
const assetTab = ref<'interfaces' | 'scenarios'>('interfaces')
const collapsedByView = ref<{ debug: boolean; automation: boolean }>({
  debug: false,
  automation: true,
})
const sidebarCollapsed = computed<boolean>({
  get: () => {
    if (workbenchView.value === 'assets') return true
    return collapsedByView.value[workbenchView.value]
  },
  set: (val: boolean) => {
    if (workbenchView.value === 'debug' || workbenchView.value === 'automation') {
      collapsedByView.value[workbenchView.value] = val
    }
  },
})

function toggleCollectionsPane() {
  sidebarCollapsed.value = !sidebarCollapsed.value
}

function collapseCollectionsPane() {
  sidebarCollapsed.value = true
}

function expandCollectionsPane() {
  sidebarCollapsed.value = false
}

const SPLIT_RATIO_STORAGE_KEY = 'atp.apiWorkbench.splitRatio.v1'
const SPLIT_RATIO_MIN = 30
const SPLIT_RATIO_MAX = 75
const SPLIT_PRESETS = [65, 50, 35] as const

function loadSavedSplitRatio(): number | null {
  try {
    const raw = window.localStorage.getItem(SPLIT_RATIO_STORAGE_KEY)
    if (!raw || raw === 'default') return null
    const parsed = Number(raw)
    if (Number.isFinite(parsed) && parsed >= SPLIT_RATIO_MIN && parsed <= SPLIT_RATIO_MAX) {
      return Math.round(parsed)
    }
  } catch {
    // ignore storage errors
  }
  return null
}

const splitRatio = ref<number | null>(loadSavedSplitRatio())

function setSplitRatio(next: number | null) {
  if (next === null) {
    splitRatio.value = null
    try {
      window.localStorage.removeItem(SPLIT_RATIO_STORAGE_KEY)
    } catch {
      // ignore storage errors
    }
    return
  }
  const clamped = Math.min(SPLIT_RATIO_MAX, Math.max(SPLIT_RATIO_MIN, Math.round(next)))
  splitRatio.value = clamped
  try {
    window.localStorage.setItem(SPLIT_RATIO_STORAGE_KEY, String(clamped))
  } catch {
    // ignore storage errors
  }
}

function resetSplitRatio() {
  setSplitRatio(null)
}

function handleSplitSliderInput(event: Event) {
  const value = Number((event.target as HTMLInputElement | null)?.value)
  if (Number.isFinite(value)) setSplitRatio(value)
}

const effectiveSplitPercent = computed(() => {
  if (splitRatio.value !== null) return splitRatio.value
  return workbenchView.value === 'automation' ? 60 : 52
})

const effectiveSplitLabel = computed(() => {
  const left = effectiveSplitPercent.value
  return `${left}:${100 - left}`
})

const workspaceSplitStyle = computed<Record<string, string> | undefined>(() => {
  if (splitRatio.value === null) return undefined
  return {
    '--api-split-req': `${splitRatio.value}fr`,
    '--api-split-res': `${100 - splitRatio.value}fr`,
  }
})

function setWorkbenchView(view: 'assets' | 'debug' | 'automation') {
  workbenchView.value = view
  if (view === 'automation') {
    isAutomationMode.value = true
    void loadScenarios()
  } else {
    isAutomationMode.value = false
    selectedBatchCaseIds.value = []
    if (view === 'assets') {
      void loadScenarios()
    }
  }
}

watch(isAutomationMode, (val) => {
  if (val && workbenchView.value !== 'automation') {
    workbenchView.value = 'automation'
  } else if (!val && workbenchView.value === 'automation') {
    workbenchView.value = 'debug'
  }
})
const filteredCases = computed(() => {
  return cases.value.filter((item) => {
    if (protocolFilter.value !== 'all' && item.case_type !== protocolFilter.value) {
      return false
    }
    if (isAutomationMode.value && item.is_scenario) {
      return false
    }
    return true
  })
})

watch(filteredCases, (visibleList) => {
  if (!selectedBatchCaseIds.value.length) return
  const visibleSet = new Set(visibleList.map((item) => item.id))
  const next = selectedBatchCaseIds.value.filter((id) => visibleSet.has(id))
  if (next.length !== selectedBatchCaseIds.value.length) {
    selectedBatchCaseIds.value = next
  }
})

const detailOpen = ref(false)
const detailLoading = ref(false)
const selectedCase = ref<CaseSummaryItem | null>(null)
const selectedCaseDetail = ref<CaseDetailItem | null>(null)
const caseFormOpen = ref(false)
const editingCase = ref<CaseDetailItem | null>(null)
const draftRequest = ref<ApiRequestPreviewPayload | null>(null)
const consoleResetKey = ref(0)
const selectedSteps = computed(() => {
  const raw = selectedCaseDetail.value?.config?.steps
  return Array.isArray(raw) ? (raw as Array<Record<string, unknown>>) : []
})
const selectedRequest = computed(() => {
  const step = selectedSteps.value[0] || {}
  const type = selectedCaseDetail.value?.case_type
  if (type === 'graphql') return { method: 'POST', target: String(step.endpoint || '') }
  if (type === 'grpc') return { method: 'RPC', target: `${String(step.target || '')}/${String(step.service || '')}/${String(step.method || '')}` }
  return { method: String(step.method || (type === 'websocket' ? 'WS' : 'GET')), target: String(step.url || '') }
})
const selectedAssertionCount = computed(() =>
  selectedSteps.value.reduce(
    (sum, step) => sum + (Array.isArray(step.assertions) ? step.assertions.length : 0),
    0,
  ),
)
const selectedRunHistory = computed(() =>
  selectedCase.value
    ? recentRuns.value.filter((run) => run.case_id === selectedCase.value?.id).slice(0, 8)
    : [],
)
const importDrawerOpen = ref(false)
const runModalOpen = ref(false)
const runLoading = ref(false)
const pendingRunCase = ref<CaseSummaryItem | null>(null)
const runEnvironmentId = ref<number | undefined>(undefined)
const selectedBatchCaseIds = ref<number[]>([])
const orchestratingLoading = ref(false)
const batchRunning = ref(false)
const initialScenarioSteps = ref<ApiScenarioStep[] | null>(null)
const activeScenarioRecord = ref<ApiScenarioRecord | null>(null)
const scenarios = ref<ApiScenarioRecord[]>([])
const scenarioCaseCount = computed(() => filteredCases.value.filter((item) => item.is_scenario).length)
const savedScenariosLabel = computed(() => (isEn.value ? 'Saved scenarios' : '独立自动化场景'))
const scenarioCasesLabel = computed(() => (isEn.value ? 'Multi-step case' : '多步骤场景用例'))
const assetsModeMetaText = computed(() => {
  const base = `${t('api_workbench.interfaces')} ${filteredCases.value.length}`
  const multiStepPart = scenarioCaseCount.value > 0
    ? (isEn.value
        ? ` (incl. ${scenarioCaseCount.value} ${scenarioCasesLabel.value})`
        : `（含${scenarioCasesLabel.value} ${scenarioCaseCount.value}）`)
    : ''
  return `${base}${multiStepPart} · ${savedScenariosLabel.value} ${scenarios.value.length}`
})
const savedScenarioEmptyDescription = computed(() => {
  if (scenarioCaseCount.value > 0) {
    return isEn.value
      ? `No standalone saved scenarios yet. ${scenarioCaseCount.value} multi-step scenario case(s) exist in API Cases — click Debug to open orchestration or create a standalone scenario.`
      : `当前暂无独立自动化场景（编排器保存的 DAG 场景）。接口库中另有 ${scenarioCaseCount.value} 条「多步骤场景用例」，可点击调试进入编排或新建独立自动化场景。`
  }
  return t('api_workbench.scenario_empty_tip')
})
const scenarioEditingCase = ref<CaseDetailItem | null>(null)
const batchRunModalOpen = ref(false)
const batchRunEnvironmentId = ref<number | undefined>(undefined)

let scenarioSequence = 0

async function loadScenarios() {
  const sequence = ++scenarioSequence
  if (!selectedProjectId.value || !apiScenarioApi?.list) {
    scenarios.value = []
    return
  }
  try {
    const list = await apiScenarioApi.list({ project_id: selectedProjectId.value })
    if (sequence !== scenarioSequence) return
    scenarios.value = list
  } catch {
    if (sequence === scenarioSequence) scenarios.value = []
  }
}

function selectSavedScenario(sc: ApiScenarioRecord) {
  linkedStepIndex.value = null
  activeScenarioRecord.value = sc
  initialScenarioSteps.value = null
  scenarioEditingCase.value = null
}

function startNewBlankScenario() {
  activeScenarioRecord.value = null
  scenarioEditingCase.value = null
  initialScenarioSteps.value = [
    {
      name: '请求步骤 1',
      method: 'POST',
      url: '/',
      headers: { 'Content-Type': 'application/json' },
      params: {},
      cookies: {},
      body_type: 'json',
      body: { pageNo: 1, pageSize: 10 },
      assertions: [{ target: 'status_code', operator: 'eq', expected: '200' }],
      extractions: [],
    },
  ]
}

async function handleDeleteScenario(scenarioId: number, version?: number) {
  if (!canModify.value) return
  try {
    await apiScenarioApi.delete(scenarioId, version)
    if (activeScenarioRecord.value?.id === scenarioId) {
      startNewBlankScenario()
    }
    await loadScenarios()
    message.success(t('api_workbench.scenario_delete_success'))
  } catch (error: unknown) {
    message.error(extractApiError(error, t('api_workbench.scenario_delete_failed')))
  }
}

function setAutomationMode(val: boolean) {
  setWorkbenchView(val ? 'automation' : 'debug')
}

async function handleScenarioSaved(scenarioId: number, stillCurrent?: () => boolean) {
  const project = selectedProjectId.value
  const active = activeScenarioRecord.value
  const initial = initialScenarioSteps.value
  const source = scenarioEditingCase.value
  await loadScenarios()
  if (stillCurrent && !stillCurrent()) return
  if (selectedProjectId.value !== project || activeScenarioRecord.value !== active
    || initialScenarioSteps.value !== initial || scenarioEditingCase.value !== source) return
  const found = scenarios.value.find((s) => s.id === scenarioId)
  if (found) {
    if (activeScenarioRecord.value && activeScenarioRecord.value.id === scenarioId) {
      Object.assign(activeScenarioRecord.value, found)
    } else {
      activeScenarioRecord.value = found
    }
  }
}

function toggleBatchSelectCase(id: number) {
  const idx = selectedBatchCaseIds.value.indexOf(id)
  if (idx > -1) {
    selectedBatchCaseIds.value.splice(idx, 1)
  } else {
    selectedBatchCaseIds.value.push(id)
  }
}

function selectAllFiltered() {
  selectedBatchCaseIds.value = filteredCases.value.map((c) => c.id)
}



async function orchestrateSelectedIntoScenario() {
  if (!canModify.value || !selectedBatchCaseIds.value.length || orchestratingLoading.value) return
  orchestratingLoading.value = true
  try {
    const steps: ApiScenarioStep[] = []
    let resolvedModuleId = selectedModuleId.value
    for (let i = 0; i < selectedBatchCaseIds.value.length; i++) {
      const id = selectedBatchCaseIds.value[i]
      try {
        const detail = await caseApi.get(id)
        if (!resolvedModuleId && detail.module_id) {
          resolvedModuleId = detail.module_id
        }
        const parsed = parseStepFromCase(detail)
        steps.push({
          ...parsed,
          sourceCaseId: id,
          depends_on: i > 0 ? [i - 1] : [],
        })
      } catch {
        const fallback = filteredCases.value.find((c) => c.id === id)
        if (fallback) {
          if (!resolvedModuleId && fallback.module_id) {
            resolvedModuleId = fallback.module_id
          }
          steps.push({
            name: fallback.name,
            method: requestMethod(fallback),
            url: '',
            headers: {},
            params: {},
            cookies: {},
            body_type: 'none',
            body: '',
            assertions: [],
            extractions: [],
            depends_on: i > 0 ? [i - 1] : [],
          })
        }
      }
    }
    if (!resolvedModuleId && filteredCases.value.length) {
      resolvedModuleId = filteredCases.value[0]?.module_id ?? null
    }
    if (resolvedModuleId) {
      selectedModuleId.value = resolvedModuleId
    }
    const stepNames = steps.map((s) => s.name || 'API').filter(Boolean)
    const autoName = `场景 - ${stepNames.slice(0, 2).join(' → ')}${stepNames.length > 2 ? ` 等${stepNames.length}步` : ''}`
    if (apiScenarioApi?.create && selectedProjectId.value) {
      const created = await apiScenarioApi.create({
        project_id: selectedProjectId.value,
        module_id: resolvedModuleId,
        name: autoName,
        description: `由 ${steps.length} 个接口编排生成`,
        steps: steps as unknown as Array<Record<string, unknown>>,
      })
      await loadScenarios()
      activeScenarioRecord.value = created
      initialScenarioSteps.value = null
      scenarioEditingCase.value = null
      selectedBatchCaseIds.value = []
      isAutomationMode.value = true
      message.success(t('api_workbench.orchestrate_saved_success', { code: created.scenario_code, count: steps.length }))
    } else {
      scenarioEditingCase.value = null
      activeScenarioRecord.value = null
      initialScenarioSteps.value = steps
      isAutomationMode.value = true
      message.success(t('api_workbench.orchestrate_loaded_success', { count: steps.length }))
    }
  } catch (error: unknown) {
    message.error(errorMessage(error, t('api_workbench.orchestrate_failed')))
  } finally {
    orchestratingLoading.value = false
  }
}
function openBatchRunModal() {
  if (!selectedBatchCaseIds.value.length) return
  batchRunModalOpen.value = true
  batchRunEnvironmentId.value = undefined
}

async function confirmBatchRun() {
  if (!selectedBatchCaseIds.value.length) return
  batchRunning.value = true
  try {
    let triggered = 0
    for (const id of selectedBatchCaseIds.value) {
      try {
        await caseApi.run(id, { env_id: batchRunEnvironmentId.value })
        triggered++
      } catch {
        // continue running other selected cases
      }
    }
    if (triggered > 0) {
      message.success(t('api_workbench.batch_run_success', { count: triggered }))
    } else {
      message.error(t('api_workbench.run_failed'))
    }
    batchRunModalOpen.value = false
    selectedBatchCaseIds.value = []
    if (selectedProjectId.value) {
      void loadRecentRuns(filteredCases.value.map((c) => c.id))
    }
  } finally {
    batchRunning.value = false
  }
}

let loadSequence = 0
let detailSequence = 0
let environmentSequence = 0
let schemaAssetsSequence = 0
let projectSequence = 0
function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

function syncRoute() {
  void router.replace({
    query: {
      ...(selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {}),
      ...(selectedModuleId.value ? { module_id: String(selectedModuleId.value) } : {}),
    },
  })
}

async function loadEnvironments() {
  const projectId = selectedProjectId.value
  const sequence = ++environmentSequence
  if (!projectId) {
    environments.value = []
    environmentsLoading.value = false
    return
  }
  environmentsLoading.value = true
  try {
    const result = await environmentApi.list(projectId)
    if (sequence !== environmentSequence) return
    environments.value = result
  } catch {
    if (sequence === environmentSequence) environments.value = []
  } finally {
    if (sequence === environmentSequence) environmentsLoading.value = false
  }
}

async function loadSchemaAndContractAssets() {
  const projectId = selectedProjectId.value
  const sequence = ++schemaAssetsSequence
  if (!projectId) {
    schemaAssets.value = []
    contractAssets.value = []
    return
  }
  const [schemaRes, contractRes] = await Promise.allSettled([
    apiSchemaAssetApi?.list ? apiSchemaAssetApi.list(projectId) : Promise.resolve([]),
    apiContractAssetApi?.list ? apiContractAssetApi.list(projectId) : Promise.resolve([]),
  ])
  if (sequence !== schemaAssetsSequence || selectedProjectId.value !== projectId) return
  schemaAssets.value = schemaRes.status === 'fulfilled' && Array.isArray(schemaRes.value) ? schemaRes.value : []
  contractAssets.value = contractRes.status === 'fulfilled' && Array.isArray(contractRes.value) ? contractRes.value : []
}

async function loadRecentRuns(caseIds: number[], sequence?: number) {
  if (sequence !== undefined && sequence !== loadSequence) return
  if (!caseIds.length || !selectedProjectId.value) {
    recentRuns.value = []
    return
  }
  try {
    const result = await runApi.list({ project_id: selectedProjectId.value, page: 1, page_size: 100 })
    if (sequence !== undefined && sequence !== loadSequence) return
    recentRuns.value = result.items
      .filter((run) => caseIds.includes(run.case_id))
      .sort((left, right) => right.created_at.localeCompare(left.created_at))
  } catch {
    if (sequence === undefined || sequence === loadSequence) recentRuns.value = []
  }
}

async function loadCases() {
  const projectId = selectedProjectId.value
  const sequence = ++loadSequence
  if (!projectId) {
    cases.value = []
    recentRuns.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const result = await caseApi.list({
      project_id: projectId,
      module_id: selectedModuleId.value ?? undefined,
      keyword: keyword.value.trim() || undefined,
    })
    if (sequence !== loadSequence) return
    cases.value = result.filter((item) => API_CASE_TYPES.includes(item.case_type))
    await loadRecentRuns(cases.value.map((item) => item.id), sequence)
  } catch (error: unknown) {
    if (sequence === loadSequence) message.error(errorMessage(error, t('api_workbench.load_failed')))
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

async function loadProjects() {
  const sequence = ++projectSequence
  try {
    const result = await projectApi.list()
    if (sequence !== projectSequence) return
    projects.value = result
    const requestedProjectId = positiveInt(route.query.project_id)
    if (requestedProjectId && projects.value.some((item) => item.id === requestedProjectId)) {
      selectedProjectId.value = requestedProjectId
    } else if (!selectedProjectId.value || !projects.value.some((item) => item.id === selectedProjectId.value)) {
      selectedProjectId.value = projects.value[0]?.id ?? null
    }
    await Promise.all([loadEnvironments(), loadCases(), loadSchemaAndContractAssets()])
    if (sequence !== projectSequence) return
    const linkedScenarioId = positiveInt(route.query.scenario_id)
    if (linkedScenarioId) {
      const requestedStepIndex = Number(route.query.step_index)
      linkedStepIndex.value = Number.isInteger(requestedStepIndex) && requestedStepIndex >= 0 ? requestedStepIndex : null
      isAutomationMode.value = true
      await loadScenarios()
      const linkedScenario = scenarios.value.find((item) => item.id === linkedScenarioId)
      if (linkedScenario) activeScenarioRecord.value = linkedScenario
    }
    syncRoute()
  } catch (error: unknown) {
    if (sequence === projectSequence) message.error(errorMessage(error, t('api_workbench.load_failed')))
  }
}

async function applyProjectChange(nextProjectId: number | null, options: { syncUrl?: boolean } = {}) {
  selectedProjectId.value = nextProjectId
  selectedModuleId.value = null
  linkedStepIndex.value = null
  selectedBatchCaseIds.value = []
  activeScenarioRecord.value = null
  scenarioEditingCase.value = null
  initialScenarioSteps.value = null
  scenarios.value = []
  startNewRequest()
  if (options.syncUrl) {
    syncRoute()
  }
  const tasks: Promise<unknown>[] = [loadEnvironments(), loadCases(), loadSchemaAndContractAssets()]
  if (isAutomationMode.value || workbenchView.value === 'assets') {
    tasks.push(loadScenarios())
  }
  await Promise.all(tasks)
}

watch(
  () => route.query.project_id,
  (rawProjectId) => {
    const nextProjectId = positiveInt(rawProjectId)
    if (nextProjectId === selectedProjectId.value) return
    void applyProjectChange(nextProjectId, { syncUrl: Boolean(positiveInt(route.query.module_id)) })
  },
)

async function handleModuleSelect(moduleId: number | null) {
  selectedModuleId.value = moduleId
  if (selectedCase.value && selectedCase.value.module_id !== moduleId) {
    invalidateDetailRequest()
    selectedCase.value = null
    selectedCaseDetail.value = null
    consoleResetKey.value += 1
  }
  await loadCases()
  syncRoute()
}

async function handleModuleReset() {
  selectedModuleId.value = null
  await loadCases()
  syncRoute()
}

async function refreshWorkbench() {
  // loadProjects 会在确认当前项目后统一刷新环境、用例和 URL，避免刷新按钮触发重复请求。
  await loadProjects()
  if (isAutomationMode.value || workbenchView.value === 'assets') {
    await loadScenarios()
  }
}

function openCreate() {
  if (!selectedModuleId.value) {
    message.warning(t('api_workbench.select_module_first'))
    return
  }
  if (!canModify.value) {
    message.warning(t('api_workbench.readonly_title'))
    return
  }
  invalidateDetailRequest()
  editingCase.value = null
  draftRequest.value = null
  initialScenarioSteps.value = null
  caseFormOpen.value = true
}

function invalidateDetailRequest() {
  detailSequence += 1
  detailLoading.value = false
}

async function openDetail(item: CaseSummaryItem) {
  const sequence = ++detailSequence
  selectedCase.value = item
  selectedCaseDetail.value = null
  detailOpen.value = true
  detailLoading.value = true
  try {
    const detail = await caseApi.get(item.id)
    if (sequence !== detailSequence) return
    selectedCaseDetail.value = detail
  } catch (error: unknown) {
    if (sequence === detailSequence) message.error(errorMessage(error, t('api_workbench.detail_failed')))
  } finally {
    if (sequence === detailSequence) detailLoading.value = false
  }
}

async function handleRequestItemClick(item: CaseSummaryItem) {
  if (isAutomationMode.value) {
    toggleBatchSelectCase(item.id)
  } else if (item.is_scenario) {
    setAutomationMode(true)
    try {
      const detail = await caseApi.get(item.id)
      activeScenarioRecord.value = null
      scenarioEditingCase.value = detail
      initialScenarioSteps.value = null
    } catch (error: unknown) {
      message.error(errorMessage(error, t('api_workbench.detail_failed')))
    }
  } else {
    setWorkbenchView('debug')
    selectRequest(item)
  }
}

function startNewRequest() {
  invalidateDetailRequest()
  selectedCase.value = null
  selectedCaseDetail.value = null
  detailOpen.value = false
  consoleResetKey.value += 1
}
function handlePlusMenuClick({ key }: { key: string | number }) {
  if (key === 'debug') {
    if (isAutomationMode.value) {
      setAutomationMode(false)
    }
    startNewRequest()
    message.success(t('api_workbench.new_debug_hint'))
  } else if (key === 'case') {
    if (!canModify.value) return
    openCreate()
  } else if (key === 'scenario') {
    if (!canModify.value) return
    if (!isAutomationMode.value) {
      setAutomationMode(true)
    }
    startNewBlankScenario()
    message.success(t('api_workbench.new_scenario_hint'))
  }
}


async function selectRequest(item: CaseSummaryItem) {
  if (item.case_type !== 'api') {
    startNewRequest()
    await openDetail(item)
    return
  }
  const sequence = ++detailSequence
  selectedCase.value = item
  selectedCaseDetail.value = null
  detailOpen.value = false
  detailLoading.value = true
  try {
    const detail = await caseApi.get(item.id)
    if (sequence !== detailSequence) return
    selectedCaseDetail.value = detail
  } catch (error: unknown) {
    if (sequence === detailSequence) message.error(errorMessage(error, t('api_workbench.detail_failed')))
  } finally {
    if (sequence === detailSequence) detailLoading.value = false
  }
}

function saveDraftAsCase(value: ApiRequestPreviewPayload) {
  if (!selectedModuleId.value || !canModify.value) {
    message.warning(t('api_workbench.select_module_first'))
    return
  }
  editingCase.value = null
  draftRequest.value = value
  initialScenarioSteps.value = null
  caseFormOpen.value = true
}

function editSelectedCase() {
  if (selectedCase.value) void openEdit(selectedCase.value)
}

function viewSelectedCase() {
  if (selectedCase.value) void openDetail(selectedCase.value)
}

function runSelectedCase() {
  if (selectedCase.value) openRun(selectedCase.value)
}

function closeCaseForm() {
  invalidateDetailRequest()
  caseFormOpen.value = false
  editingCase.value = null
  draftRequest.value = null
  initialScenarioSteps.value = null
}

function handleAssetMoreMenuClick(key: string, item: CaseSummaryItem) {
  if (key === 'edit') {
    void openEdit(item)
  } else if (key === 'perf') {
    openConvertPerfFromCase(item)
  } else if (key === 'usages') {
    void openSourceUsagesDrawer(item.id)
  } else if (key === 'detail') {
    void openDetail(item)
  }
}

async function openEdit(item: CaseSummaryItem) {
  if (!canModify.value) return
  draftRequest.value = null
  const sequence = ++detailSequence
  detailLoading.value = true
  try {
    const detail = await caseApi.get(item.id)
    if (sequence !== detailSequence) return
    editingCase.value = detail
    caseFormOpen.value = true
  } catch (error: unknown) {
    if (sequence === detailSequence) message.error(errorMessage(error, t('api_workbench.detail_failed')))
  } finally {
    if (sequence === detailSequence) detailLoading.value = false
  }
}


function openImport() {
  if (!canModify.value) {
    message.warning(t('api_workbench.readonly_title'))
    return
  }
  if (!selectedModuleId.value) {
    message.warning(t('api_workbench.select_module_first'))
    return
  }
  importDrawerOpen.value = true
}

function handleSaved() {
  invalidateDetailRequest()
  caseFormOpen.value = false
  draftRequest.value = null
  initialScenarioSteps.value = null
  importDrawerOpen.value = false
  const currentSelected = selectedCase.value
  void loadCases()
  if (currentSelected && currentSelected.case_type === 'api') {
    void selectRequest(currentSelected)
  }
}

function openRun(item: CaseSummaryItem) {
  if (!canModify.value || !item.is_ready_for_execution) return
  pendingRunCase.value = item
  runEnvironmentId.value = undefined
  runModalOpen.value = true
}

async function confirmRun() {
  if (!pendingRunCase.value) return
  runLoading.value = true
  try {
    const result = await caseApi.run(pendingRunCase.value.id, {
      env_id: runEnvironmentId.value,
    })
    runModalOpen.value = false
    message.success(t('api_workbench.run_started'))
    await loadCases()
    await router.push({ name: 'run-detail', params: { runId: String(result.id) } })
  } catch (error: unknown) {
    message.error(errorMessage(error, t('api_workbench.run_failed')))
  } finally {
    runLoading.value = false
  }
}

function openRunDetail(runId: number) {
  void router.push({ name: 'run-detail', params: { runId: String(runId) } })
}

const schemaDrawerOpen = ref(false)
const schemaEditorOpen = ref(false)
const editingSchemaId = ref<number | null>(null)
const savingSchema = ref(false)
const deletingSchemaId = ref<number | null>(null)
const schemaFormName = ref('')
const schemaFormDescription = ref('')
const schemaFormDefinition = ref('{\n  "type": "object",\n  "properties": {}\n}')

const schemaColumns = computed(() => [
  { title: t('common.name'), dataIndex: 'name', key: 'name', ellipsis: true },
  { title: t('common.description'), dataIndex: 'description', key: 'description', ellipsis: true },
  { title: t('common.actions'), key: 'actions', width: 140 },
])

function openSchemaManager() {
  schemaDrawerOpen.value = true
  void loadSchemaAndContractAssets()
}

function openSchemaEditor(asset: ApiSchemaAssetItem | null) {
  editingSchemaId.value = asset?.id ?? null
  schemaFormName.value = asset?.name || ''
  schemaFormDescription.value = asset?.description || ''
  schemaFormDefinition.value = asset
    ? JSON.stringify(asset.definition, null, 2)
    : '{\n  "type": "object",\n  "properties": {}\n}'
  schemaEditorOpen.value = true
}

async function handleSaveSchema() {
  if (!selectedProjectId.value) return
  const name = schemaFormName.value.trim()
  if (!name) {
    message.warning(t('api_workbench.schema_name_required'))
    return
  }
  let definition: Record<string, unknown>
  try {
    const parsed = JSON.parse(schemaFormDefinition.value)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('invalid')
    }
    definition = parsed as Record<string, unknown>
  } catch {
    message.error(t('api_workbench.schema_invalid_json'))
    return
  }
  savingSchema.value = true
  try {
    const payload = {
      name,
      description: schemaFormDescription.value.trim() || undefined,
      definition,
    }
    if (editingSchemaId.value) {
      await apiSchemaAssetApi.update(editingSchemaId.value, payload)
      message.success(t('api_workbench.schema_update_success'))
    } else {
      await apiSchemaAssetApi.create(selectedProjectId.value, payload)
      message.success(t('api_workbench.schema_create_success'))
    }
    schemaEditorOpen.value = false
    await loadSchemaAndContractAssets()
  } catch (error: unknown) {
    message.error(errorMessage(error, t('api_workbench.schema_save_failed')))
  } finally {
    savingSchema.value = false
  }
}

async function handleDeleteSchema(id: number) {
  deletingSchemaId.value = id
  try {
    await apiSchemaAssetApi.delete(id)
    message.success(t('api_workbench.schema_delete_success'))
    await loadSchemaAndContractAssets()
  } catch (error: unknown) {
    message.error(errorMessage(error, t('api_workbench.schema_delete_failed')))
  } finally {
    deletingSchemaId.value = null
  }
}

const requestFilesDrawerOpen = ref(false)
const requestFilesLoading = ref(false)
const requestFiles = ref<Array<{ object_name: string; filename: string; size: number; last_modified?: string | null }>>([])
const renameRequestFileOpen = ref(false)
const renamingRequestFile = ref(false)
const deletingRequestFileName = ref<string | null>(null)
const renameRequestFileForm = ref({ object_name: '', filename: '' })

const requestFileColumns = computed(() => [
  { title: t('web_assets.filename'), dataIndex: 'filename', key: 'filename', ellipsis: true },
  { title: t('performance.script_size'), key: 'size', width: 95 },
  { title: t('common.updated_at'), key: 'last_modified', width: 165 },
  { title: t('common.actions'), key: 'actions', width: 140 },
])

function formatBytes(bytes: number) {
  if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes || 0} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

async function loadRequestFiles() {
  if (!selectedProjectId.value) {
    requestFiles.value = []
    return
  }
  requestFilesLoading.value = true
  try {
    requestFiles.value = await caseApi.listRequestFiles(selectedProjectId.value)
  } catch (error: unknown) {
    requestFiles.value = []
    message.error(errorMessage(error, t('api_workbench.request_files_load_failed')))
  } finally {
    requestFilesLoading.value = false
  }
}

function openRequestFilesManager() {
  requestFilesDrawerOpen.value = true
  void loadRequestFiles()
}

function openRenameRequestFile(item: { object_name: string; filename: string }) {
  renameRequestFileForm.value = { object_name: item.object_name, filename: item.filename }
  renameRequestFileOpen.value = true
}

async function handleRenameRequestFile() {
  if (!selectedProjectId.value) return
  const filename = renameRequestFileForm.value.filename.trim()
  if (!filename) {
    message.warning(t('web_assets.filename_required'))
    return
  }
  renamingRequestFile.value = true
  try {
    await caseApi.renameRequestFile(selectedProjectId.value, {
      object_name: renameRequestFileForm.value.object_name,
      filename,
    })
    renameRequestFileOpen.value = false
    message.success(t('web_assets.rename_success'))
    await loadRequestFiles()
  } catch (error: unknown) {
    message.error(errorMessage(error, t('web_assets.rename_failed')))
  } finally {
    renamingRequestFile.value = false
  }
}

async function handleDeleteRequestFile(objectName: string) {
  if (!selectedProjectId.value) return
  deletingRequestFileName.value = objectName
  try {
    await caseApi.deleteRequestFile(selectedProjectId.value, objectName)
    message.success(t('api_workbench.request_file_delete_success'))
    await loadRequestFiles()
  } catch (error: unknown) {
    message.error(errorMessage(error, t('api_workbench.request_file_delete_failed')))
  } finally {
    deletingRequestFileName.value = null
  }
}

const usagesDrawerOpen = ref(false)
const usagesLoading = ref(false)
const syncingUsages = ref(false)
const sourceCaseUsages = ref<SourceCaseScenarioUsageOut | null>(null)
const conflictSyncOpen = ref(false)
const resolvingConflictSync = ref(false)
const conflictTarget = ref<{ caseId: number; scenarioId: number; scenarioVersion: number; stepUid: string } | null>(null)
const conflictDiffItems = ref<Array<{ field: string; base: unknown; local: unknown; latest: unknown }>>([])
const conflictChoices = ref<Record<string, 'keep_local' | 'use_latest'>>({})

async function openSyncConflictModal(
  sc: SourceCaseScenarioUsageOut['scenarios'][number],
  st: SourceCaseScenarioUsageOut['scenarios'][number]['steps'][number],
) {
  if (!sourceCaseUsages.value) return
  try {
    const preview = await apiScenarioApi.previewSourceCaseSync(sourceCaseUsages.value.case_id, {
      scenario_id: sc.scenario_id,
      step_uid: st.step_uid,
    })
    conflictTarget.value = {
      caseId: sourceCaseUsages.value.case_id,
      scenarioId: sc.scenario_id,
      scenarioVersion: sc.scenario_version,
      stepUid: st.step_uid,
    }
    conflictDiffItems.value = preview.conflicts || []
    const initChoices: Record<string, 'keep_local' | 'use_latest'> = {}
    for (const c of conflictDiffItems.value) {
      initChoices[c.field] = 'keep_local'
    }
    conflictChoices.value = initChoices
    conflictSyncOpen.value = true
  } catch (error: unknown) {
    message.error(errorMessage(error, '加载冲突详情失败'))
  }
}

async function submitConflictSync() {
  if (!conflictTarget.value) return
  resolvingConflictSync.value = true
  try {
    const res = await apiScenarioApi.applySourceCaseSync(conflictTarget.value.caseId, {
      items: [
        {
          scenario_id: conflictTarget.value.scenarioId,
          scenario_version: conflictTarget.value.scenarioVersion,
          step_uid: conflictTarget.value.stepUid,
          choices: conflictChoices.value,
        },
      ],
    })
    if (res.applied > 0) {
      message.success('冲突字段已按选择同步完成')
      conflictSyncOpen.value = false
      await openSourceUsagesDrawer(conflictTarget.value.caseId)
      await loadScenarios()
    } else {
      message.warning(res.items[0]?.reason || '同步未生效，请刷新后重试')
    }
  } catch (error: unknown) {
    message.error(errorMessage(error, '提交冲突同步失败'))
  } finally {
    resolvingConflictSync.value = false
  }
}

const autoSyncableUsageItems = computed(() => {
  const usages = sourceCaseUsages.value
  if (!usages) return []
  const items: Array<{ scenario_id: number; scenario_version: number; step_uid: string }> = []
  for (const sc of usages.scenarios) {
    for (const st of sc.steps) {
      if (st.sync_status === 'stale_auto_syncable') {
        items.push({
          scenario_id: sc.scenario_id,
          scenario_version: sc.scenario_version,
          step_uid: st.step_uid,
        })
      }
    }
  }
  return items
})

async function openSourceUsagesDrawer(caseId: number) {
  usagesDrawerOpen.value = true
  usagesLoading.value = true
  try {
    sourceCaseUsages.value = await apiScenarioApi.getSourceCaseUsages(caseId)
  } catch (error: unknown) {
    sourceCaseUsages.value = null
    message.error(errorMessage(error, '加载场景引用影响面失败'))
  } finally {
    usagesLoading.value = false
  }
}

async function handleBatchSyncAutoSteps() {
  if (!sourceCaseUsages.value || !autoSyncableUsageItems.value.length) return
  syncingUsages.value = true
  try {
    const res = await apiScenarioApi.applySourceCaseSync(sourceCaseUsages.value.case_id, {
      items: autoSyncableUsageItems.value,
    })
    message.success(`批量同步完成：成功 ${res.applied} 项，跳过/失败 ${res.failed} 项`)
    await openSourceUsagesDrawer(sourceCaseUsages.value.case_id)
    await loadScenarios()
  } catch (error: unknown) {
    message.error(errorMessage(error, '批量同步失败'))
  } finally {
    syncingUsages.value = false
  }
}

const perfConvertOpen = ref(false)
const perfConverting = ref(false)
const perfConvertSource = ref<{ kind: 'case'; item: CaseSummaryItem } | { kind: 'scenario'; scenario: ApiScenarioRecord } | null>(null)
const perfConvertForm = ref<{
  name: string
  envId?: number
  loadTemplate: PerformanceLoadTemplate
  vus: number
  duration: string
  p95ThresholdMs: number
  errorRateThresholdPercent: number
}>({
  name: '',
  envId: undefined,
  loadTemplate: 'load',
  vus: 20,
  duration: '2m',
  p95ThresholdMs: 500,
  errorRateThresholdPercent: 1,
})

function openConvertPerfFromCase(item: CaseSummaryItem) {
  if (!canModify.value) return
  perfConvertSource.value = { kind: 'case', item }
  perfConvertForm.value = {
    name: `${item.name} - k6 压测`,
    envId: environments.value[0]?.id,
    loadTemplate: 'load',
    vus: 20,
    duration: '2m',
    p95ThresholdMs: 500,
    errorRateThresholdPercent: 1,
  }
  perfConvertOpen.value = true
}

function openConvertPerfFromScenario(scenario: ApiScenarioRecord) {
  if (!canModify.value) return
  perfConvertSource.value = { kind: 'scenario', scenario }
  perfConvertForm.value = {
    name: `${scenario.name} - k6 压测`,
    envId: scenario.env_id ?? environments.value[0]?.id,
    loadTemplate: 'load',
    vus: 20,
    duration: '2m',
    p95ThresholdMs: 500,
    errorRateThresholdPercent: 1,
  }
  perfConvertOpen.value = true
}

async function confirmConvertToPerformance() {
  const projectId = selectedProjectId.value
  const source = perfConvertSource.value
  const testName = perfConvertForm.value.name.trim()
  if (!projectId || !source || !testName) {
    message.warning('请填写压测任务名称')
    return
  }
  perfConverting.value = true
  try {
    const selectedEnv = perfConvertForm.value.envId
      ? environments.value.find((e) => e.id === perfConvertForm.value.envId)
      : undefined
    const baseUrl = selectedEnv?.base_url || undefined
    const commonOpts = {
      baseUrl,
      loadTemplate: perfConvertForm.value.loadTemplate,
      vus: perfConvertForm.value.vus,
      duration: perfConvertForm.value.duration,
      p95ThresholdMs: perfConvertForm.value.p95ThresholdMs,
      errorRateThresholdPercent: perfConvertForm.value.errorRateThresholdPercent,
    }
    let scenarioDef
    if (source.kind === 'case') {
      const detail = await caseApi.get(source.item.id)
      scenarioDef = buildPerformanceScenarioFromApiConfig(
        (detail.config as Record<string, unknown> | undefined) ?? {},
        commonOpts,
      )
    } else {
      scenarioDef = buildPerformanceScenarioFromApiSteps(source.scenario.steps || [], commonOpts)
    }
    const scriptText = generatePerformanceK6Script(scenarioDef)
    const safeSlug = testName.replace(/[^a-zA-Z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 48) || 'api-load'
    const scriptFile = new File([scriptText], `${safeSlug}.js`, { type: 'application/javascript' })
    const uploaded = await performanceApi.uploadScript(projectId, scriptFile, 'k6')
    const created = await performanceApi.createTest({
      project_id: projectId,
      name: testName,
      description: source.kind === 'case' ? `由接口用例 #${source.item.id} 一键生成` : `由接口场景 ${source.scenario.scenario_code} 一键生成`,
      executor: 'k6',
      script_object_name: uploaded.script_object_name,
      default_options: buildPerformanceOptions(scenarioDef),
    })
    perfConvertOpen.value = false
    message.success('已生成 k6 性能压测任务，正在前往性能工作台')
    await router.push({
      path: '/workbench/performance',
      query: { project_id: String(projectId), test_id: String(created.id) },
    })
  } catch (error: unknown) {
    message.error(errorMessage(error, '生成压测任务失败'))
  } finally {
    perfConverting.value = false
  }
}

onMounted(() => {
  void loadProjects()
})
</script>

<style scoped>
.schema-drawer-toolbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}
.readonly-alert { margin: 14px 0; }
.project-empty { min-height: 320px; padding: 100px 0; }
.mode-bar, .mode-bar-controls, .assets-overview-bar, .assets-bar-tools, .assets-sub-tabs, .workbench-top-mode-switch {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.mode-bar {
  justify-content: space-between;
  margin-bottom: var(--space-3);
  padding: var(--space-2) var(--space-3);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.assets-overview-bar {
  justify-content: space-between;
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--c-border-subtle);
}
.assets-mode-meta {
  font-size: 12px;
  color: var(--c-text-tertiary);
}
.split-ratio-control {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 2px var(--space-2);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}
.split-ratio-label {
  font-size: 12px;
  color: var(--c-text-secondary);
  white-space: nowrap;
}
.split-preset-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}
.split-preset-btn {
  border: 1px solid transparent;
  background: transparent;
  color: var(--c-text-secondary);
  border-radius: var(--radius-xs);
  padding: 2px 6px;
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 1.4;
  cursor: pointer;
  transition: background-color var(--duration-fast) var(--ease-standard), color var(--duration-fast) var(--ease-standard);
}
.split-preset-btn:hover {
  color: var(--c-text);
  background: var(--c-bg-muted);
}
.split-preset-btn.is-active {
  color: var(--c-primary);
  background: var(--c-primary-soft);
  border-color: var(--c-primary-border-hover);
  font-weight: 600;
}
.split-ratio-slider {
  width: 78px;
  accent-color: var(--c-primary);
  cursor: pointer;
}
.split-ratio-value {
  min-width: 40px;
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--c-text-secondary);
  text-align: center;
}
.top-mode-btn, .assets-sub-btn {
  border: none;
  background: transparent;
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  font-size: 13px;
  color: var(--c-text-secondary);
  cursor: pointer;
  transition: background-color var(--duration-fast) var(--ease-standard), color var(--duration-fast) var(--ease-standard);
}
.top-mode-btn:hover, .assets-sub-btn:hover { color: var(--c-text); }
.top-mode-btn.is-active { color: var(--c-text); font-weight: 600; background: var(--c-bg-muted); }
.assets-sub-btn { padding-inline: 0; margin-right: 12px; border-radius: 0; border-bottom: 2px solid transparent; }
.assets-sub-btn.is-active { color: var(--c-text); font-weight: 600; border-color: currentColor; }
.workspace-frame {
  display: grid;
  grid-template-columns: 244px minmax(0, 1fr);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
  overflow: hidden;
  min-height: 520px;
}
.workspace-frame.is-assets-view,
.workspace-frame.is-sidebar-hidden { grid-template-columns: minmax(0, 1fr); }
.workspace-frame.is-sidebar-collapsed { grid-template-columns: 40px minmax(0, 1fr); }
.assets-overview-pane {
  min-width: 0;
  padding: var(--space-4) var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.assets-table-scroll {
  overflow: auto;
  max-height: max(400px, 65dvh);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}
.atp-dense-table { width: 100%; min-width: 820px; border-collapse: collapse; font-size: 13px; }
.atp-dense-table thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  padding: 10px;
  color: var(--c-text-secondary);
  background: var(--c-table-head-bg);
  border-bottom: 1px solid var(--c-border);
  text-align: left;
  font-weight: 500;
  font-size: 12px;
  white-space: nowrap;
}
.dense-asset-row { cursor: pointer; border-bottom: 1px solid var(--c-border-subtle); }
.dense-asset-row:hover { background: var(--c-bg-subtle); }
.dense-asset-row td { padding: 10px; vertical-align: middle; }
.asset-name-cell { max-width: 440px; }
.asset-name-main { display: flex; align-items: center; gap: 6px; min-width: 0; }
.asset-link-title { font-weight: 500; color: var(--c-text); overflow-wrap: anywhere; }
.asset-title-ellipsis { display: inline-block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.asset-subtitle-row { margin-top: 2px; min-width: 0; }
.asset-code-ellipsis { display: block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.scenario-case-tag { margin-inline-end: 0; flex-shrink: 0; }
.dense-asset-row:hover .asset-link-title { color: var(--c-primary); }
.asset-code, .asset-time { font: 12px var(--font-mono); color: var(--c-text-secondary); }
.dense-row-actions { display: inline-flex; align-items: center; gap: 2px; white-space: nowrap; }
.dense-row-actions :deep(.ant-btn) { padding-inline: 5px; font-size: 13px; }
.collections-pane {
  display: flex;
  min-width: 0;
  flex-direction: column;
  background: var(--c-bg-subtle);
  border-right: 1px solid var(--c-border);
  padding: 0 var(--space-3) 0 var(--space-4);
  height: clamp(460px, calc(100dvh - 190px), 680px);
  overflow: hidden;
}
.collections-collapsed-rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: var(--space-3) 4px;
  gap: var(--space-2);
  background: var(--c-bg-subtle);
  border-right: 1px solid var(--c-border);
}
.restore-collections-btn {
  color: var(--c-text-secondary);
  border-radius: var(--radius-xs);
}
.restore-collections-btn:hover {
  color: var(--c-primary);
  background: var(--c-bg-muted);
}
.collapsed-rail-label {
  writing-mode: vertical-rl;
  font-size: 11px;
  letter-spacing: 1px;
  color: var(--c-text-tertiary);
  user-select: none;
}
.collections-pane :deep(.module-tree) {
  flex: 0 1 auto;
  min-height: 96px;
  max-height: 210px;
  height: auto;
}
.collections-heading { display: flex; align-items: center; justify-content: space-between; flex-shrink: 0; padding: 14px 0; }
.collections-heading h2 { margin: 3px 0 0; color: var(--c-text); font-size: 15px; font-weight: 600; }
.collections-heading-actions { display: inline-flex; align-items: center; gap: 2px; }
.collection-plus-btn { color: var(--c-text-secondary); border-radius: var(--radius-sm); transition: color var(--duration-fast) ease, background-color var(--duration-fast) ease; }
.collection-plus-btn:hover { color: var(--c-primary); background: var(--c-bg-muted); }

@container console (min-width: 840px) {
  .api-workbench .workspace-frame.has-custom-split :deep(.console-split-body) {
    grid-template-columns: minmax(0, var(--api-split-req, 1.1fr)) minmax(0, var(--api-split-res, 1fr));
  }
}

@container scenario (min-width: 1140px) {
  .api-workbench .workspace-frame.has-custom-split :deep(.scenario-workspace:not(.is-response-collapsed)) {
    grid-template-columns: 216px minmax(280px, var(--api-split-req, 1.35fr)) minmax(240px, var(--api-split-res, 0.9fr));
  }
}
.collection-separator { display: flex; flex-shrink: 0; justify-content: space-between; padding: 15px 0 8px; color: var(--c-text-secondary); font-size: 12px; font-weight: 500; }
.collection-filters { display: grid; flex-shrink: 0; gap: 8px; padding-bottom: 12px; }
.collection-filters :deep(.ant-select) { width: 100%; }
.request-list { min-height: 110px; flex: 1; overflow-y: auto; border-top: 1px solid var(--c-border-subtle); }
.request-list-empty { padding: 27px 18px; color: var(--c-text-tertiary); font-size: 12px; line-height: 1.6; }
.request-list-item { display: flex; align-items: center; width: 100%; gap: 9px; padding: 9px 8px; border: 0; border-bottom: 1px solid var(--c-border-subtle); border-radius: var(--radius-xs); background: transparent; text-align: left; cursor: pointer; color: var(--c-text); transition: background-color 0.14s ease; }
.request-list-item:hover, .request-list-item:focus-visible { background: var(--c-bg-muted); outline: none; }
.request-list-item.is-selected { background: var(--c-primary-soft); box-shadow: inset 3px 0 var(--c-primary); color: var(--c-primary); }
.request-list-method { min-width: 40px; padding: 1px 5px; border-radius: var(--radius-xs); background: var(--c-primary-soft); text-align: center; flex-shrink: 0; white-space: nowrap; color: var(--c-primary); font: 600 11px var(--font-mono); }
.request-list-method.method-graphql { color: var(--c-warning); }.request-list-method.method-websocket { color: var(--c-success); }.request-list-method.method-grpc { color: var(--c-info); }
.request-list-text { min-width: 0; flex: 1; }
.request-list-text strong, .request-list-text small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.request-list-text strong { color: var(--c-text); font-size: 13px; font-weight: 500; }
.request-list-text small { margin-top: 3px; color: var(--c-text-tertiary); font: 11px var(--font-mono); }
.request-list-state { width: 6px; height: 6px; flex-shrink: 0; border-radius: 50%; background: var(--c-border-strong); }
.request-list-state.run-passed { background: var(--c-success); }.request-list-state.run-failed, .request-list-state.run-error { background: var(--c-error); }
.collection-actions { display: grid; flex-shrink: 0; gap: 7px; padding: 12px 0; border-top: 1px solid var(--c-border-subtle); }
.collection-actions :deep(.ant-btn) { margin: 0; text-align: left; }
.case-code { margin-top: 4px; color: var(--c-text-tertiary); font-family: 'JetBrains Mono', monospace; font-size: 11px; }
.detail-headline { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.detail-headline h2 { margin: 4px 0 0; color: var(--c-text); font-size: 20px; font-weight: 600; }
.detail-actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 18px 0 24px; }
.detail-block { margin-top: 24px; padding-top: 18px; border-top: 1px solid var(--c-border); }
.detail-block-title { margin-bottom: 11px; color: var(--c-text-secondary); font-size: 12px; font-weight: 600; }
.request-snapshot { display: flex; align-items: center; gap: 11px; padding: 13px; border: 1px solid var(--c-border); border-radius: var(--radius-md); background: var(--c-bg-subtle); }
.request-method { color: var(--c-info); font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 600; }
.request-snapshot code { overflow: hidden; color: var(--c-text); font-size: 12px; text-overflow: ellipsis; white-space: nowrap; font-family: 'JetBrains Mono', monospace; }
.request-meta { display: flex; flex-wrap: wrap; gap: 8px 15px; margin-top: 9px; color: var(--c-text-tertiary); font-size: 11px; }
.run-history-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 11px 0; border-bottom: 1px solid var(--c-border-subtle); }
.run-time { margin-left: 10px; color: var(--c-text-tertiary); font-size: 11px; font-family: 'JetBrains Mono', monospace; }
.run-history-right { display: flex; align-items: center; gap: 7px; color: var(--c-text-secondary); font-size: 11px; }
.form-hint { margin-top: 6px; color: var(--c-text-tertiary); font-size: 12px; line-height: 1.5; }

@container business (max-width: 880px) {
  .workspace-frame,
  .workspace-frame.is-sidebar-collapsed { grid-template-columns: minmax(0, 1fr); }
  .collections-pane { border: none; border-bottom: 1px solid var(--c-border); max-height: 360px; overflow: hidden; padding: 0 var(--space-3); }
  .collections-collapsed-rail { flex-direction: row; justify-content: flex-start; border-right: 0; border-bottom: 1px solid var(--c-border); padding: var(--space-2) var(--space-3); }
  .collapsed-rail-label { writing-mode: horizontal-tb; letter-spacing: 0; }
  .collections-pane :deep(.module-tree) { max-height: 140px; }
  .request-list { min-height: 90px; }
  .top-mode-btn { padding-inline: 7px; }
}

@media (prefers-reduced-motion: reduce) {
  .request-list-item { scroll-behavior: auto; }
}
.separator-left-meta {
  display: flex;
  align-items: center;
  gap: 8px;
}

.count-tag {
  padding: 1px 6px;
  font-size: 11px;
  background: var(--c-bg-muted);
  border-radius: 4px;
  color: var(--c-text-tertiary);
}

.automation-badge-indicator {
  font-size: 12px;
  font-weight: 500;
  color: var(--c-primary);
  background: var(--c-primary-soft);
  padding: 1px 6px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border);
}

.batch-checkbox {
  margin-right: 6px;
}

.request-list-item.is-batch-checked {
  background: var(--c-primary-soft);
}

.workbench-automation-bar {
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  gap: 8px;
  padding: 10px 12px;
  background: var(--c-bg-subtle);
  border-top: 1px solid var(--c-border);
}

.automation-bar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
}

.automation-selected-count {
  font-weight: 600;
  color: var(--c-primary);
}

.automation-bar-buttons {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.batch-run-cases-preview {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 120px;
  overflow-y: auto;
  padding: 6px;
  background: var(--c-bg-subtle);
  border-radius: 6px;
  border: 1px solid var(--c-border);
}
.request-list-method.method-scenario {
  color: var(--c-info);
  background: var(--c-info-soft);
  font-weight: 600;
}

.saved-scenarios-section {
  flex-shrink: 0;
  border-bottom: 1px solid var(--c-border);
  padding-bottom: 8px;
  margin-bottom: 4px;
}

.scenario-saved-list {
  max-height: 132px;
  overflow-y: auto;
  padding: 0 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.scenario-saved-empty {
  padding: 10px 8px;
  font-size: 11.5px;
  color: var(--c-text-tertiary);
  text-align: center;
  background: var(--c-bg-subtle);
  border-radius: 6px;
}

.scenario-del-btn {
  border: none;
  background: transparent;
  color: var(--c-text-tertiary);
  cursor: pointer;
  font-size: 14px;
  line-height: 1;
  padding: 2px 4px;
  border-radius: 4px;
}
.scenario-del-btn:hover {
  color: var(--c-error);
  background: var(--c-error-soft);
}
</style>

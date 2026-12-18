<template>
  <div class="page-shell system-page dataset-library">
    <div class="page-hero header">
      <div>
        <h2 class="page-title">{{ t('system_pages.dataset.title') }}</h2>
      </div>
      <a-space wrap>
        <a-select
          v-model:value="(projectId as number | undefined)"
          :options="projectOptions"
          :loading="projectLoading"
          :aria-label="t('system_pages.dataset.select_project')"
          :placeholder="t('system_pages.dataset.select_project')"
          class="project-select"
          allow-clear
          data-test="dataset-project-select"
          @change="onProjectChange"
        />
        <a-button type="primary" :disabled="!projectId || !canModify" @click="openCreate">
          + {{ t('system_pages.dataset.create') }}
        </a-button>
        <a-tooltip :title="t('system_pages.dataset.ai_generate_data_tooltip')">
          <a-button :disabled="!projectId || !canModify" data-test="dataset-ai-data-btn" @click="openAIDatasetGeneration()">
            <ThunderboltOutlined />{{ t('system_pages.dataset.ai_generate_data') }}
          </a-button>
        </a-tooltip>
        <a-button :disabled="!projectId || projectLoading" :loading="loading" data-test="dataset-refresh-btn" @click="loadList">
          {{ t('common.refresh') }}
        </a-button>
      </a-space>
    </div>

    <input
      ref="uploadInputRef"
      type="file"
      class="sr-only-input"
      @change="handleFileInputChange"
    />

    <div v-if="projectLoading" class="dataset-state-panel" data-test="dataset-loading">
      <a-spin :spinning="true" />
      <p class="dataset-state-desc">{{ loadingProjectsText }}</p>
    </div>

    <div v-else-if="projectLoadError" class="dataset-state-panel is-error" role="alert" data-test="dataset-project-error">
      <strong class="dataset-state-title">{{ t('system_pages.dataset.projects_load_failed') }}</strong>
      <a-button type="primary" data-test="dataset-project-retry-btn" @click="loadProjects">
        {{ retryLabel }}
      </a-button>
    </div>

    <div v-else-if="!projectId" class="dataset-state-panel" data-test="dataset-unselected-project">
      <a-empty :description="t('system_pages.dataset.select_project_before_create')">
        <a-button
          v-if="projectOptions.length"
          type="primary"
          data-test="dataset-select-first-project-btn"
          @click="selectFirstProject"
        >
          {{ enterProjectLabel(projectOptions[0]?.label || '') }}
        </a-button>
      </a-empty>
    </div>

    <div v-else-if="loading && datasets.length === 0" class="dataset-state-panel" data-test="dataset-loading">
      <a-spin :spinning="true" />
      <p class="dataset-state-desc">{{ loadingDatasetsText }}</p>
    </div>

    <div v-else-if="loadError" class="dataset-state-panel is-error" role="alert" data-test="dataset-error-state">
      <strong class="dataset-state-title">{{ t('system_pages.dataset.load_failed') }}</strong>
      <p class="dataset-state-desc">{{ loadError }}</p>
      <a-button type="primary" data-test="dataset-retry-btn" @click="loadList">
        {{ retryLabel }}
      </a-button>
    </div>

    <template v-else>
      <a-row :gutter="[12, 12]" class="summary-row" data-test="dataset-summary-row">
        <a-col :xs="12" :md="6"><a-card size="small"><a-statistic :title="t('system_pages.dataset.summary.datasets')" :value="datasets.length" /></a-card></a-col>
        <a-col :xs="12" :md="6"><a-card size="small"><a-statistic :title="t('system_pages.dataset.summary.rows')" :value="totalRows" /></a-card></a-col>
        <a-col :xs="12" :md="6"><a-card size="small"><a-statistic :title="t('system_pages.dataset.summary.schema_fields')" :value="totalSchemaFields" /></a-card></a-col>
        <a-col :xs="12" :md="6"><a-card size="small"><a-statistic :title="t('system_pages.dataset.summary.hard_block')" :value="hardBlockCount" /></a-card></a-col>
      </a-row>

      <div class="toolbar">
        <a-input-search
          v-model:value="keyword"
          :placeholder="t('system_pages.dataset.search_placeholder')"
          allow-clear
          class="toolbar-search"
        />
        <span class="toolbar-hint">{{ t('system_pages.dataset.limit_hint') }}</span>
      </div>

      <a-table
        class="dataset-table"
        data-test="dataset-table"
        :columns="columns"
        :data-source="filteredDatasets"
        :loading="loading"
        :pagination="{ pageSize: 10, showSizeChanger: true }"
        row-key="id"
        :expanded-row-keys="expandedRowKeys"
        :scroll="filteredDatasets.length ? { x: 1000 } : undefined"
        :locale="{ emptyText: t('system_pages.dataset.empty') }"
        @expand="onExpandDatasetRow"
      >
      <template #expandedRowRender="{ record }">
        <div class="dataset-expand-panel" :data-test="`dataset-expand-${record.id}`">
          <a-spin :spinning="Boolean(expandedRowState[record.id]?.loading)">
            <a-alert
              v-if="expandedRowState[record.id]?.error"
              type="error"
              show-icon
              :message="expandedRowState[record.id]?.error"
            />
            <a-tabs
              v-else
              v-model:activeKey="expandedActiveTabs[record.id]"
              size="small"
              class="dataset-expand-tabs"
            >
              <a-tab-pane key="schema" :tab="t('system_pages.dataset.detail_tabs.schema')">
                <template v-if="expandedRowState[record.id]?.detail?.schema_fields?.length">
                  <div class="expand-schema-grid">
                    <div
                      v-for="field in expandedRowState[record.id]?.detail?.schema_fields"
                      :key="field.name"
                      class="expand-schema-chip"
                    >
                      <strong class="expand-schema-name">{{ field.name }}</strong>
                      <a-tag color="blue">{{ field.type }}</a-tag>
                      <a-tag v-if="field.required" color="red">{{ t('system_pages.dataset.schema_required') }}</a-tag>
                    </div>
                  </div>
                </template>
                <span v-else class="muted-text">{{ t('system_pages.dataset.schema_empty') }}</span>
              </a-tab-pane>
              <a-tab-pane key="versions" :tab="t('system_pages.dataset.detail_tabs.versions')">
                <template v-if="expandedRowState[record.id]?.versions?.length">
                  <div class="expand-versions-list">
                    <div
                      v-for="ver in expandedRowState[record.id]?.versions.slice(0, 5)"
                      :key="ver.id"
                      class="expand-version-row"
                    >
                      <a-tag>v{{ ver.version }}</a-tag>
                      <span>{{ ver.change_type }}</span>
                      <span class="muted-text tabular-nums">{{ ver.row_count }} {{ t('system_pages.dataset.row_count') }}</span>
                      <span class="muted-text tabular-nums">{{ formatLocalDateTime(ver.created_at) }}</span>
                    </div>
                  </div>
                </template>
                <span v-else class="muted-text">{{ t('system_pages.dataset.versions_empty') }}</span>
              </a-tab-pane>
              <a-tab-pane key="impact" :tab="t('system_pages.dataset.detail_tabs.impact')">
                <template v-if="expandedRowState[record.id]?.impact">
                  <div class="expand-impact-summary">
                    <a-tag :color="(expandedRowState[record.id]?.impact?.total_count ?? 0) > 0 ? 'warning' : 'success'">
                      {{
                        (expandedRowState[record.id]?.impact?.total_count ?? 0) > 0
                          ? t('system_pages.dataset.impact_found', { count: expandedRowState[record.id]?.impact?.total_count ?? 0 })
                          : t('system_pages.dataset.impact_empty')
                      }}
                    </a-tag>
                    <span class="muted-text">
                      {{ t('system_pages.dataset.impact_cases') }}: {{ expandedRowState[record.id]?.impact?.cases.length ?? 0 }}
                      · {{ t('system_pages.dataset.impact_suites') }}: {{ expandedRowState[record.id]?.impact?.suites.length ?? 0 }}
                      · {{ t('system_pages.dataset.impact_plans') }}: {{ expandedRowState[record.id]?.impact?.plans.length ?? 0 }}
                    </span>
                    <a-button size="small" type="link" @click="openImpact(asDataset(record))">
                      {{ t('system_pages.dataset.view_reference') }}
                    </a-button>
                  </div>
                </template>
              </a-tab-pane>
            </a-tabs>
          </a-spin>
        </div>
      </template>
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'name'">
          <a-tooltip :title="record.description ? `${record.name} — ${record.description}` : record.name">
            <span class="dataset-name-text" :title="record.name">{{ record.name }}</span>
          </a-tooltip>
        </template>
        <template v-else-if="column.key === 'format_storage'">
          <div class="dataset-format-storage">
            <a-tag :color="record.format === 'csv' ? 'green' : 'blue'">{{ record.format.toUpperCase() }}</a-tag>
            <a-tag :color="record.storage_mode === 'minio' ? 'purple' : 'cyan'">
              {{ record.storage_mode === 'minio' ? t('system_pages.dataset.storage_minio') : t('system_pages.dataset.storage_database') }}
            </a-tag>
          </div>
        </template>
        <template v-else-if="column.key === 'validation_policy'">
          <a-tag :color="record.validation_policy === 'hard' ? 'red' : 'gold'">
            {{ record.validation_policy === 'hard' ? t('system_pages.dataset.validation_hard') : t('system_pages.dataset.validation_soft') }}
          </a-tag>
        </template>
        <template v-else-if="column.key === 'row_schema'">
          <a-tooltip
            :title="`${t('system_pages.dataset.row_count')}: ${record.row_count} · ${t('system_pages.dataset.schema_field_count')}: ${record.schema_field_count}`"
          >
            <span class="dataset-counts tabular-nums">
              {{ formatRowSchemaSummary(record.row_count, record.schema_field_count) }}
            </span>
          </a-tooltip>
        </template>
        <template v-else-if="column.key === 'updated_at'">
          <a-tooltip :title="formatLocalDateTime(record.updated_at)">
            <span class="dataset-time tabular-nums" :title="formatLocalDateTime(record.updated_at)">
              {{ formatShortTime(record.updated_at) }}
            </span>
          </a-tooltip>
        </template>
        <template v-else-if="column.key === 'actions'">
          <div class="dataset-row-actions">
            <a-button size="small" :disabled="!canModify" @click="openEdit(asDataset(record))">
              {{ t('common.edit') }}
            </a-button>
            <a-tooltip :title="t('system_pages.dataset.ai_generate_cases_tooltip')">
              <a-button
                size="small"
                type="primary"
                ghost
                :disabled="!canModify"
                data-test="dataset-ai-cases-btn"
                @click="openAIGeneration(asDataset(record))"
              >
                <FileAddOutlined />{{ t('system_pages.dataset.ai_generate') }}
              </a-button>
            </a-tooltip>
            <a-dropdown :trigger="['click']" placement="bottomRight">
              <a-button
                size="small"
                class="row-more-btn"
                :aria-label="t('common.more')"
                :title="t('common.more')"
              >
                <MoreOutlined />
              </a-button>
              <template #overlay>
                <a-menu>
                  <a-menu-item key="ai-data" :disabled="!canModify" @click="openAIDatasetGeneration(asDataset(record))">
                    {{ t('system_pages.dataset.ai_generate_data') }}
                  </a-menu-item>
                  <a-menu-item key="upload" :disabled="!canModify" @click="triggerUpload(asDataset(record))">
                    {{ t('system_pages.dataset.upload') }}
                  </a-menu-item>
                  <a-menu-divider />
                  <a-menu-item key="impact" @click="openImpact(asDataset(record))">
                    {{ t('system_pages.dataset.impact') }}
                  </a-menu-item>
                  <a-menu-item key="versions" @click="openVersions(asDataset(record))">
                    {{ t('system_pages.dataset.versions') }}
                  </a-menu-item>
                  <a-menu-divider />
                  <a-menu-item key="delete" danger :disabled="!canModify" @click="confirmDelete(asDataset(record))">
                    {{ t('common.delete') }}
                  </a-menu-item>
                </a-menu>
              </template>
            </a-dropdown>
          </div>
        </template>
      </template>
      </a-table>
    </template>

    <a-drawer
      v-model:open="editorOpen"
      :mask-closable="false"
      :title="editing ? t('system_pages.dataset.edit_title') : t('system_pages.dataset.create_title')"
      :width="860"
    >
      <a-alert
        type="info"
        show-icon
        :message="t('system_pages.dataset.purpose')"
        :description="t('system_pages.dataset.purpose_hint')"
        class="drawer-notice"
      />
      <a-form layout="vertical">
        <a-form-item :label="t('system_pages.dataset.name')">
          <a-input v-model:value="form.name" :placeholder="t('system_pages.dataset.name_placeholder')" />
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.description')">
          <a-textarea v-model:value="form.description" :rows="2" />
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.format')">
          <a-radio-group v-model:value="form.format" :disabled="!!editing">
            <a-radio value="json">JSON</a-radio>
            <a-radio value="csv">CSV</a-radio>
          </a-radio-group>
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.storage_mode')">
          <a-radio-group v-model:value="form.storage_mode">
            <a-radio-button value="database">{{ t('system_pages.dataset.storage_database') }}</a-radio-button>
            <a-radio-button value="minio">{{ t('system_pages.dataset.storage_minio') }}</a-radio-button>
          </a-radio-group>
          <div class="form-hint">{{ t('system_pages.dataset.storage_hint') }}</div>
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.validation_policy')">
          <a-radio-group v-model:value="form.validation_policy">
            <a-radio-button value="soft">{{ t('system_pages.dataset.validation_soft') }}</a-radio-button>
            <a-radio-button value="hard">{{ t('system_pages.dataset.validation_hard') }}</a-radio-button>
          </a-radio-group>
          <div class="form-hint">
            {{ form.validation_policy === 'hard' ? t('system_pages.dataset.validation_hard_hint') : t('system_pages.dataset.validation_soft_hint') }}
          </div>
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.schema_fields')">
          <a-table
            :columns="schemaColumns"
            :data-source="schemaRows"
            :pagination="false"
            size="small"
            row-key="key"
          >
            <template #bodyCell="{ column, index }">
              <template v-if="column.key === 'name'">
                <a-input v-model:value="form.schema_fields[index].name" />
              </template>
              <template v-else-if="column.key === 'type'">
                <a-select v-model:value="form.schema_fields[index].type" :options="schemaTypeOptions" style="width: 120px" />
              </template>
              <template v-else-if="column.key === 'required'">
                <a-checkbox v-model:checked="form.schema_fields[index].required" />
              </template>
              <template v-else-if="column.key === 'default'">
                <a-input v-model:value="form.schema_fields[index].defaultText" :placeholder="t('system_pages.dataset.default_placeholder')" />
              </template>
              <template v-else-if="column.key === 'actions'">
                <a-button size="small" danger @click="removeSchemaField(index)">{{ t('common.delete') }}</a-button>
              </template>
            </template>
          </a-table>
          <a-button size="small" style="margin-top: 8px" @click="addSchemaField">
            {{ t('system_pages.dataset.add_schema_field') }}
          </a-button>
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.rows_editor') + ` (${liveRowCount})`">
          <DatasetRowsEditor
            v-model:value="rowsText"
            :schema-fields="form.schema_fields"
            :rows-count="10"
            :placeholder="t('system_pages.dataset.rows_editor_placeholder')"
          />
          <div v-if="rowsTextError" class="input-error">{{ rowsTextError }}</div>
          <div v-else class="form-hint">{{ t('system_pages.dataset.rows_editor_hint') }}</div>
        </a-form-item>
        <a-space>
          <a-button @click="formatRowsText">{{ t('system_pages.dataset.format_json') }}</a-button>
          <a-button :loading="validating" @click="validateCurrentRows">{{ t('system_pages.dataset.validate_rows') }}</a-button>
        </a-space>
      </a-form>
      <template #footer>
        <div class="drawer-footer">
          <a-button @click="editorOpen = false">{{ t('common.cancel') }}</a-button>
          <a-button type="primary" :loading="saving" @click="onSave">{{ t('common.save') }}</a-button>
        </div>
      </template>
    </a-drawer>

    <a-modal
      v-model:open="aiDatasetOpen"
      :title="aiDatasetTarget ? t('system_pages.dataset.ai_generate_existing_title') : t('system_pages.dataset.ai_generate_data')"
      :confirm-loading="aiDatasetLoading"
      :ok-text="t('system_pages.dataset.ai_generate_confirm')"
      :cancel-text="t('common.cancel')"
      @ok="generateAIDataset"
    >
      <a-alert
        type="info"
        show-icon
        :message="t('system_pages.dataset.ai_generate_hint')"
        :description="t('system_pages.dataset.ai_generate_review_hint')"
        class="drawer-notice"
      />
      <a-form layout="vertical">
        <a-form-item v-if="!aiDatasetTarget" :label="t('system_pages.dataset.name')" required>
          <a-input v-model:value="aiDatasetName" :placeholder="t('system_pages.dataset.ai_name_placeholder')" />
        </a-form-item>
        <a-form-item v-else :label="t('system_pages.dataset.name')">
          <a-input :value="aiDatasetTarget.name" disabled />
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.ai_row_count')">
          <a-input-number v-model:value="aiDatasetRowCount" :min="1" :max="200" style="width: 160px" />
        </a-form-item>
        <a-form-item :label="t('system_pages.dataset.ai_requirement')">
          <a-textarea
            v-model:value="aiDatasetRequirement"
            :rows="5"
            :placeholder="t('system_pages.dataset.ai_requirement_placeholder')"
          />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="validationOpen"
      :title="t('system_pages.dataset.validation_title')"
      :ok-text="pendingUpload ? t('system_pages.dataset.confirm_upload') : t('common.ok')"
      :cancel-text="t('common.cancel')"
      :confirm-loading="uploading"
      :ok-button-props="{ disabled: pendingUpload ? !!validationResult && validationResult.can_upload === false : false }"
      width="720px"
      @ok="confirmValidationAction"
    >
      <a-alert
        v-if="validationResult"
        :type="validationResult.valid ? 'success' : 'warning'"
        :message="validationResult.valid
          ? t('system_pages.dataset.validation_passed', { count: validationResult.row_count })
          : t('system_pages.dataset.validation_failed', { count: validationResult.issues.length })"
        show-icon
      />
      <a-alert
        v-if="pendingUpload && validationResult && !validationResult.valid && validationResult.can_upload"
        type="warning"
        :message="t('system_pages.dataset.soft_policy_allows_upload')"
        show-icon
        class="validation-section"
      />
      <a-alert
        v-if="pendingUpload && validationResult?.can_upload === false"
        type="error"
        :message="t('system_pages.dataset.hard_policy_blocks_upload')"
        show-icon
        class="validation-section"
      />
      <div v-if="validationResult?.issues.length" class="validation-section">
        <div class="section-label">{{ t('system_pages.dataset.validation_issues') }}</div>
        <a-table
          :columns="issueColumns"
          :data-source="validationIssues"
          :pagination="{ pageSize: 5 }"
          size="small"
          row-key="key"
        />
      </div>
      <div v-if="validationResult?.normalized_rows.length" class="validation-section">
        <div class="section-label">{{ t('system_pages.dataset.normalized_preview') }}</div>
        <pre class="rows-preview">{{ JSON.stringify(validationResult.normalized_rows, null, 2) }}</pre>
      </div>
    </a-modal>

    <a-modal
      v-model:open="versionOpen"
      :title="t('system_pages.dataset.version_title')"
      :footer="null"
      width="760px"
    >
      <a-table
        :columns="versionColumns"
        :data-source="versions"
        :loading="versionLoading"
        :pagination="{ pageSize: 6 }"
        row-key="id"
        size="small"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'created_at'">
            <span class="tabular-nums">{{ formatLocalDateTime(record.created_at) }}</span>
          </template>
          <template v-else-if="column.key === 'action'">
            <a-popconfirm :disabled="!canModify" :title="t('system_pages.dataset.rollback_confirm', { version: record.version })" @confirm="rollbackVersion(record.version)">
              <a-button size="small" :disabled="!canModify">{{ t('system_pages.dataset.rollback') }}</a-button>
            </a-popconfirm>
          </template>
        </template>
      </a-table>
    </a-modal>

    <a-modal
      v-model:open="impactOpen"
      :title="activeImpactDataset ? t('system_pages.dataset.impact_title_with_name', { name: activeImpactDataset.name }) : t('system_pages.dataset.impact_title')"
      :footer="null"
      width="860px"
    >
      <a-spin :spinning="impactLoading">
        <a-alert
          v-if="impact"
          :type="impact.total_count > 0 ? 'warning' : 'success'"
          :message="impact.total_count > 0
            ? t('system_pages.dataset.impact_found', { count: impact.total_count })
            : t('system_pages.dataset.impact_empty')"
          show-icon
        />
        <a-row v-if="impact" :gutter="[12, 12]" class="impact-summary">
          <a-col :xs="12" :sm="6">
            <div class="impact-stat">
              <div class="impact-stat-value">{{ impact.total_count }}</div>
              <div class="impact-stat-label">{{ t('system_pages.dataset.impact_total') }}</div>
            </div>
          </a-col>
          <a-col :xs="12" :sm="6">
            <div class="impact-stat">
              <div class="impact-stat-value">{{ impact.cases.length }}</div>
              <div class="impact-stat-label">{{ t('system_pages.dataset.impact_cases') }}</div>
            </div>
          </a-col>
          <a-col :xs="12" :sm="6">
            <div class="impact-stat">
              <div class="impact-stat-value">{{ impact.suites.length }}</div>
              <div class="impact-stat-label">{{ t('system_pages.dataset.impact_suites') }}</div>
            </div>
          </a-col>
          <a-col :xs="12" :sm="6">
            <div class="impact-stat">
              <div class="impact-stat-value">{{ impact.plans.length }}</div>
              <div class="impact-stat-label">{{ t('system_pages.dataset.impact_plans') }}</div>
            </div>
          </a-col>
        </a-row>
        <div v-if="impact" class="validation-section">
          <div class="section-label">{{ t('system_pages.dataset.impact_cases') }}</div>
          <a-table :columns="impactColumns" :data-source="impactRows('case', impact.cases)" :pagination="false" :locale="{ emptyText: t('system_pages.dataset.impact_no_cases') }" size="small" row-key="key">
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'reason'">
                <a-space wrap :size="[4, 4]">
                  <a-tag v-for="reason in record.reasonLabels" :key="reason" color="blue">{{ reason }}</a-tag>
                </a-space>
              </template>
              <template v-else-if="column.key === 'action'">
                <a-button size="small" type="link" @click="openImpactTarget(asImpact(record))">{{ t('system_pages.dataset.view_reference') }}</a-button>
              </template>
            </template>
          </a-table>
        </div>
        <div v-if="impact" class="validation-section">
          <div class="section-label">{{ t('system_pages.dataset.impact_suites') }}</div>
          <a-table :columns="impactColumns" :data-source="impactRows('suite', impact.suites)" :pagination="false" :locale="{ emptyText: t('system_pages.dataset.impact_no_suites') }" size="small" row-key="key">
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'reason'">
                <a-space wrap :size="[4, 4]">
                  <a-tag v-for="reason in record.reasonLabels" :key="reason" color="purple">{{ reason }}</a-tag>
                </a-space>
              </template>
              <template v-else-if="column.key === 'action'">
                <a-button size="small" type="link" @click="openImpactTarget(asImpact(record))">{{ t('system_pages.dataset.view_reference') }}</a-button>
              </template>
            </template>
          </a-table>
        </div>
        <div v-if="impact" class="validation-section">
          <div class="section-label">{{ t('system_pages.dataset.impact_plans') }}</div>
          <a-table :columns="impactColumns" :data-source="impactRows('plan', impact.plans)" :pagination="false" :locale="{ emptyText: t('system_pages.dataset.impact_no_plans') }" size="small" row-key="key">
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'reason'">
                <a-space wrap :size="[4, 4]">
                  <a-tag v-for="reason in record.reasonLabels" :key="reason" color="orange">{{ reason }}</a-tag>
                </a-space>
              </template>
              <template v-else-if="column.key === 'action'">
                <a-button size="small" type="link" @click="openImpactTarget(asImpact(record))">{{ t('system_pages.dataset.view_reference') }}</a-button>
              </template>
            </template>
          </a-table>
        </div>
      </a-spin>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { message, Modal } from 'ant-design-vue'
import { FileAddOutlined, MoreOutlined, ThunderboltOutlined } from '@ant-design/icons-vue'
import { datasetApi, projectApi, type DatasetDetail, type DatasetImpact, type DatasetImpactItem, type DatasetListItem, type DatasetFormat, type DatasetSchemaField, type DatasetSchemaFieldType, type DatasetStorageMode, type DatasetValidationPolicy, type DatasetValidationResult, type DatasetVersionItem, type ProjectItem } from '@/api'
import { buildCasesQuery } from '@/utils/caseNavigation'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import { canEditProjectByRole } from '@/utils/permissions'
import { extractApiError } from '@/utils/apiError'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useAuthStore } from '@/stores/auth'
import { parseDatasetRowsText } from '@/utils/datasetTable'
import DatasetRowsEditor from '@/components/common/DatasetRowsEditor.vue'

const auth = useAuthStore()
// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asDataset = (record: unknown) => record as DatasetListItem
const asImpact = (record: unknown) => record as ImpactRow

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const router = useRouter()
const route = useRoute()

const retryLabel = computed(() => (isEn.value ? 'Retry' : '重试'))
const loadingProjectsText = computed(() => (isEn.value ? 'Loading projects...' : '正在加载项目...'))
const loadingDatasetsText = computed(() => (isEn.value ? 'Loading datasets...' : '正在加载数据集...'))
function enterProjectLabel(projectName: string) {
  return isEn.value ? `Select ${projectName}` : `进入「${projectName}」`
}

const projects = ref<ProjectItem[]>([])
const projectId = ref<number | null>(null)
const currentProject = computed(() => projects.value.find((p) => p.id === projectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, currentProject.value?.current_user_role))
const projectOptions = ref<{ label: string; value: number }[]>([])
const projectLoading = ref(false)
const projectLoadError = ref(false)
const datasets = ref<DatasetListItem[]>([])
const loading = ref(false)
const loadError = ref<string | null>(null)
let projectsLoadSeq = 0
let loadSeq = 0
let detailSeq = 0
let versionSeq = 0
let impactSeq = 0
let uploadPreviewSeq = 0
let expandDetailEpoch = 0
const expandDetailSeqMap: Record<number, number> = {}
let aiGenerateSeq = 0
let uploadConfirmSeq = 0
const expandedRowKeys = ref<number[]>([])
const expandedActiveTabs = ref<Record<number, string>>({})
type ExpandedDatasetEntry = {
  loading: boolean
  error: string
  detail: DatasetDetail | null
  versions: DatasetVersionItem[]
  impact: DatasetImpact | null
}
const expandedRowState = ref<Record<number, ExpandedDatasetEntry>>({})
const saving = ref(false)
const editorOpen = ref(false)
const editing = ref<DatasetDetail | null>(null)
const validating = ref(false)
const validationOpen = ref(false)
const validationResult = ref<DatasetValidationResult | null>(null)
const pendingUpload = ref<{ id: number; file: File } | null>(null)
const uploading = ref(false)
const aiDatasetOpen = ref(false)
const aiDatasetLoading = ref(false)
const aiDatasetTarget = ref<DatasetListItem | null>(null)
const aiDatasetName = ref('')
const aiDatasetRequirement = ref('')
const aiDatasetRowCount = ref(10)
const versionOpen = ref(false)
const versionLoading = ref(false)
const versionDatasetId = ref<number | null>(null)
const versions = ref<DatasetVersionItem[]>([])
const impactOpen = ref(false)
const impactLoading = ref(false)
const impact = ref<DatasetImpact | null>(null)
const activeImpactDataset = ref<DatasetListItem | null>(null)
const keyword = ref('')
const uploadInputRef = ref<HTMLInputElement | null>(null)
const uploadTargetId = ref<number | null>(null)
const rowsText = ref('[]')
const rowsTextError = ref('')
const liveRowCount = computed(() => {
  const parsed = parseDatasetRowsText(rowsText.value)
  return parsed.valid ? parsed.rows.length : form.value.rows.length
})

type SchemaFieldForm = {
  name: string
  type: DatasetSchemaFieldType
  required: boolean
  defaultText: string
}

const form = ref<{ name: string; description: string; format: DatasetFormat; storage_mode: DatasetStorageMode; validation_policy: DatasetValidationPolicy; rows: Record<string, unknown>[]; schema_fields: SchemaFieldForm[] }>(
  { name: '', description: '', format: 'json', storage_mode: 'database', validation_policy: 'soft', rows: [], schema_fields: [] },
)

const columns = computed(() => [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 64 },
  { title: t('system_pages.dataset.name'), dataIndex: 'name', key: 'name', ellipsis: { showTitle: false } },
  {
    title: `${t('system_pages.dataset.format')} / ${t('system_pages.dataset.storage_mode')}`,
    key: 'format_storage',
    width: 176,
  },
  { title: t('system_pages.dataset.validation_policy'), dataIndex: 'validation_policy', key: 'validation_policy', width: 116 },
  {
    title: `${t('system_pages.dataset.row_count')} / ${t('system_pages.dataset.schema_field_count')}`,
    key: 'row_schema',
    width: 156,
  },
  { title: t('system_pages.dataset.updated_at'), dataIndex: 'updated_at', key: 'updated_at', width: 112 },
  { title: t('common.actions'), key: 'actions', width: 240 },
])

function formatRowSchemaSummary(rowCount: number, fieldCount: number): string {
  return isEn.value ? `${rowCount} rows · ${fieldCount} fields` : `${rowCount} 行 · ${fieldCount} 字段`
}

function formatShortTime(value?: string | null): string {
  const formatted = formatLocalDateTime(value, '')
  return formatted ? formatted.slice(5, 16) : '-'
}

const filteredDatasets = computed(() => {
  const needle = keyword.value.trim().toLowerCase()
  if (!needle) return datasets.value
  return datasets.value.filter((item) =>
    [item.name, item.description ?? '', item.format, item.validation_policy]
      .some((value) => value.toLowerCase().includes(needle)),
  )
})

const totalRows = computed(() => datasets.value.reduce((total, item) => total + item.row_count, 0))
const totalSchemaFields = computed(() => datasets.value.reduce((total, item) => total + item.schema_field_count, 0))
const hardBlockCount = computed(() => datasets.value.filter((item) => item.validation_policy === 'hard').length)

const issueColumns = computed(() => [
  { title: t('system_pages.dataset.issue_row'), dataIndex: 'row_index', key: 'row_index', width: 110 },
  { title: t('system_pages.dataset.issue_field'), dataIndex: 'field', key: 'field', width: 180 },
  { title: t('system_pages.dataset.issue_message'), dataIndex: 'message', key: 'message' },
])

const schemaColumns = computed(() => [
  { title: t('system_pages.dataset.schema_name'), key: 'name', width: 160 },
  { title: t('system_pages.dataset.schema_type'), key: 'type', width: 140 },
  { title: t('system_pages.dataset.schema_required'), key: 'required', width: 90 },
  { title: t('system_pages.dataset.schema_default'), key: 'default' },
  { title: t('common.actions'), key: 'actions', width: 90 },
])

const versionColumns = computed(() => [
  { title: t('system_pages.dataset.version'), dataIndex: 'version', key: 'version', width: 90 },
  { title: t('system_pages.dataset.change_type'), dataIndex: 'change_type', key: 'change_type', width: 140 },
  { title: t('system_pages.dataset.row_count'), dataIndex: 'row_count', key: 'row_count', width: 100 },
  { title: t('system_pages.dataset.validation_policy'), dataIndex: 'validation_policy', key: 'validation_policy', width: 120 },
  { title: t('system_pages.dataset.created_at'), dataIndex: 'created_at', key: 'created_at', width: 180 },
  { title: t('common.actions'), key: 'action', width: 100 },
])

const impactColumns = computed(() => [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 90 },
  { title: t('system_pages.dataset.name'), dataIndex: 'name', key: 'name' },
  { title: t('system_pages.dataset.impact_reason'), dataIndex: 'reason', key: 'reason', width: 220 },
  { title: t('common.actions'), key: 'action', width: 100 },
])

const schemaTypeOptions = ['string', 'number', 'integer', 'boolean', 'object', 'array']
  .map((value) => ({ label: value, value }))

const schemaRows = computed(() =>
  form.value.schema_fields.map((field, index) => ({ ...field, key: `${field.name || 'field'}:${index}` })),
)

const validationIssues = computed(() =>
  (validationResult.value?.issues ?? []).map((issue, index) => ({
    ...issue,
    key: `${issue.row_index}:${issue.field}:${index}`,
  })),
)

type ImpactCategory = 'case' | 'suite' | 'plan'
type ImpactRow = DatasetImpactItem & {
  category: ImpactCategory
  key: string
  reasonLabels: string[]
}

function impactReasonLabel(reason: string) {
  const key = `system_pages.dataset.impact_reasons.${reason}`
  const translated = t(key)
  return translated === key ? reason : translated
}

function impactRows(category: ImpactCategory, items: DatasetImpactItem[]): ImpactRow[] {
  return items.map((item) => ({
    ...item,
    category,
    key: `${category}:${item.id}:${item.reason}`,
    reasonLabels: item.reason.split(',').filter(Boolean).map(impactReasonLabel),
  }))
}

function openImpactTarget(row: ImpactRow) {
  const query = projectId.value ? { project_id: String(projectId.value) } : undefined
  if (row.category === 'case') {
    void router.push({ name: 'case-detail', params: { caseId: String(row.id) }, query })
    return
  }
  if (row.category === 'suite') {
    void router.push({ name: 'suites', query })
    return
  }
  void router.push({ name: 'plans', query })
}

function syncRouteProjectId(nextProjectId: number | null) {
  if (!router || typeof router.replace !== 'function') return
  const currentQuery = route?.query ?? {}
  const currentQueryId = projectIdFromQuery(currentQuery.project_id)
  if (currentQueryId === (nextProjectId ?? undefined)) return
  const nextQuery = { ...currentQuery }
  if (nextProjectId) {
    nextQuery.project_id = String(nextProjectId)
  } else {
    delete nextQuery.project_id
  }
  void Promise.resolve(
    router.replace({ ...(route?.path ? { path: route.path } : {}), query: nextQuery }),
  ).catch(() => {})
}

function resetProjectScopedState() {
  loadSeq += 1
  detailSeq += 1
  versionSeq += 1
  impactSeq += 1
  uploadPreviewSeq += 1

  datasets.value = []
  loading.value = false
  loadError.value = null
  keyword.value = ''

  editorOpen.value = false
  editing.value = null
  saving.value = false
  validating.value = false
  form.value = { name: '', description: '', format: 'json', storage_mode: 'database', validation_policy: 'soft', rows: [], schema_fields: [] }
  rowsText.value = '[]'
  rowsTextError.value = ''

  aiDatasetOpen.value = false
  aiDatasetLoading.value = false
  aiDatasetTarget.value = null
  aiDatasetName.value = ''
  aiDatasetRequirement.value = ''
  aiDatasetRowCount.value = 10

  validationOpen.value = false
  validationResult.value = null
  pendingUpload.value = null
  uploading.value = false
  uploadTargetId.value = null

  versionOpen.value = false
  versionLoading.value = false
  versionDatasetId.value = null
  versions.value = []

  impactOpen.value = false
  impactLoading.value = false
  impact.value = null
  activeImpactDataset.value = null

  expandDetailEpoch += 1
  aiGenerateSeq += 1
  uploadConfirmSeq += 1
  expandedRowKeys.value = []
  expandedActiveTabs.value = {}
  expandedRowState.value = {}
}

async function loadExpandedDetail(datasetId: number) {
  const targetProjectId = projectId.value
  const epoch = expandDetailEpoch
  const seq = (expandDetailSeqMap[datasetId] ?? 0) + 1
  expandDetailSeqMap[datasetId] = seq
  if (!expandedActiveTabs.value[datasetId]) {
    expandedActiveTabs.value[datasetId] = 'schema'
  }
  expandedRowState.value[datasetId] = {
    loading: true,
    error: '',
    detail: expandedRowState.value[datasetId]?.detail ?? null,
    versions: expandedRowState.value[datasetId]?.versions ?? [],
    impact: expandedRowState.value[datasetId]?.impact ?? null,
  }
  try {
    const [detailRes, versionsRes, impactRes] = await Promise.all([
      datasetApi.get(datasetId),
      datasetApi.listVersions(datasetId),
      datasetApi.getImpact(datasetId),
    ])
    if (seq !== expandDetailSeqMap[datasetId] || epoch !== expandDetailEpoch || projectId.value !== targetProjectId) return
    expandedRowState.value[datasetId] = {
      loading: false,
      error: '',
      detail: detailRes,
      versions: versionsRes,
      impact: impactRes,
    }
  } catch (error) {
    if (seq !== expandDetailSeqMap[datasetId] || epoch !== expandDetailEpoch || projectId.value !== targetProjectId) return
    expandedRowState.value[datasetId] = {
      loading: false,
      error: errorMessage(error, t('system_pages.dataset.detail_load_failed')),
      detail: null,
      versions: [],
      impact: null,
    }
  }
}

function onExpandDatasetRow(expanded: boolean, record: DatasetListItem) {
  if (expanded) {
    if (!expandedRowKeys.value.includes(record.id)) {
      expandedRowKeys.value = [...expandedRowKeys.value, record.id]
    }
    void loadExpandedDetail(record.id)
    return
  }
  expandedRowKeys.value = expandedRowKeys.value.filter((id) => id !== record.id)
}

async function switchProject(nextProjectId: number | null, syncUrl = true) {
  resetProjectScopedState()
  projectId.value = nextProjectId
  if (syncUrl) {
    syncRouteProjectId(nextProjectId)
  }
  if (!nextProjectId) return
  await loadList()
}

function onProjectChange(value: unknown) {
  const nextId = typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null
  void switchProject(nextId, true)
}

function selectFirstProject() {
  const firstId = projects.value[0]?.id ?? null
  if (firstId) {
    void switchProject(firstId, true)
  }
}

watch(
  () => route?.query?.project_id,
  (rawQuery) => {
    if (!projects.value.length) return
    const queryPid = projectIdFromQuery(rawQuery)
    if (queryPid === undefined) {
      if (projectId.value !== null) {
        void switchProject(null, false)
      }
      return
    }
    if (projects.value.some((p) => p.id === queryPid) && queryPid !== projectId.value) {
      void switchProject(queryPid, false)
    }
  },
)

async function loadProjects() {
  const seq = ++projectsLoadSeq
  projectLoading.value = true
  projectLoadError.value = false
  let nextProjectId: number | null = null
  try {
    const items = await projectApi.list()
    if (seq !== projectsLoadSeq) return
    projects.value = items
    projectOptions.value = items.map((p: ProjectItem) => ({ label: p.name, value: p.id }))
    nextProjectId = selectAvailableProjectId(projectIdFromQuery(route?.query?.project_id), items) ?? null
  } catch (error) {
    if (seq !== projectsLoadSeq) return
    projects.value = []
    projectOptions.value = []
    projectId.value = null
    resetProjectScopedState()
    projectLoadError.value = true
    message.error(errorMessage(error, t('system_pages.dataset.projects_load_failed')))
    return
  } finally {
    if (seq === projectsLoadSeq) {
      projectLoading.value = false
    }
  }
  await switchProject(nextProjectId, true)
}

async function loadList() {
  const targetProjectId = projectId.value
  if (!targetProjectId) {
    datasets.value = []
    loadError.value = null
    loading.value = false
    return
  }
  const seq = ++loadSeq
  loading.value = true
  loadError.value = null
  try {
    const items = await datasetApi.list(targetProjectId)
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    datasets.value = items
  } catch (error) {
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    datasets.value = []
    const errMsg = errorMessage(error, t('system_pages.dataset.load_failed'))
    loadError.value = errMsg
    message.error(errMsg)
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

function openCreate() {
  if (!projectId.value) {
    message.warning(t('system_pages.dataset.select_project_before_create'))
    return
  }
  editing.value = null
  form.value = { name: '', description: '', format: 'json', storage_mode: 'database', validation_policy: 'soft', rows: [], schema_fields: [] }
  rowsText.value = '[]'
  rowsTextError.value = ''
  editorOpen.value = true
}

function openAIDatasetGeneration(dataset?: DatasetListItem) {
  if (!projectId.value) {
    message.warning(t('system_pages.dataset.select_project_before_create'))
    return
  }
  aiDatasetTarget.value = dataset ?? null
  aiDatasetName.value = dataset ? dataset.name : ''
  aiDatasetRequirement.value = dataset?.description ?? ''
  aiDatasetRowCount.value = Math.min(Math.max(dataset?.row_count || 10, 1), 200)
  aiDatasetOpen.value = true
}

async function generateAIDataset() {
  const targetProjectId = projectId.value
  if (aiDatasetLoading.value || !targetProjectId) return
  if (!aiDatasetTarget.value && !aiDatasetName.value.trim()) {
    message.warning(t('system_pages.dataset.ai_name_required'))
    return
  }
  const seq = ++aiGenerateSeq
  aiDatasetLoading.value = true
  try {
    const target = aiDatasetTarget.value
    const result = await datasetApi.aiGenerate({
      project_id: targetProjectId,
      dataset_id: target?.id,
      requirement: aiDatasetRequirement.value.trim() || undefined,
      row_count: aiDatasetRowCount.value,
    })
    if (seq !== aiGenerateSeq || projectId.value !== targetProjectId) return
    if (target) {
      const detail = await datasetApi.get(target.id)
      if (seq !== aiGenerateSeq || projectId.value !== targetProjectId) return
      editing.value = detail
      form.value = {
        name: detail.name,
        description: detail.description || '',
        format: detail.format,
        storage_mode: detail.storage_mode ?? 'database',
        validation_policy: detail.validation_policy ?? 'soft',
        rows: result.rows,
        schema_fields: (result.schema_fields.length ? result.schema_fields : detail.schema_fields).map(schemaFieldToForm),
      }
    } else {
      editing.value = null
      form.value = {
        name: aiDatasetName.value.trim(),
        description: aiDatasetRequirement.value.trim(),
        format: 'json',
        storage_mode: 'database',
        validation_policy: 'soft',
        rows: result.rows,
        schema_fields: result.schema_fields.map(schemaFieldToForm),
      }
    }
    rowsText.value = JSON.stringify(result.rows, null, 2)
    rowsTextError.value = ''
    aiDatasetOpen.value = false
    editorOpen.value = true
    if (result.warnings.length) message.warning(result.warnings.join('；'))
    else message.success(t('system_pages.dataset.ai_generate_success'))
  } catch (error) {
    if (seq !== aiGenerateSeq || projectId.value !== targetProjectId) return
    message.error(errorMessage(error, t('system_pages.dataset.ai_generate_failed')))
  } finally {
    if (seq === aiGenerateSeq) {
      aiDatasetLoading.value = false
    }
  }
}

async function openAIGeneration(dataset: DatasetListItem) {
  try {
    const versions = await datasetApi.listVersions(dataset.id)
    await router.push({
      name: 'cases',
      query: buildCasesQuery({
        projectId: dataset.project_id,
        aiGenerate: true,
        aiDatasetId: dataset.id,
        aiDatasetVersion: versions[0]?.version ?? null,
      }),
    })
  } catch (error: unknown) {
    message.error(errorMessage(error, t('system_pages.dataset.load_failed')))
  }
}

function schemaFieldToForm(field: DatasetSchemaField): SchemaFieldForm {
  return {
    name: field.name,
    type: field.type ?? 'string',
    required: Boolean(field.required),
    defaultText: field.default === undefined || field.default === null ? '' : JSON.stringify(field.default),
  }
}

function parseSchemaDefault(raw: string): unknown {
  const text = raw.trim()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

function normalizedSchemaFields(): DatasetSchemaField[] | null {
  const fields: DatasetSchemaField[] = []
  for (const field of form.value.schema_fields) {
    const name = field.name.trim()
    if (!name) {
      message.warning(t('system_pages.dataset.schema_name_required'))
      return null
    }
    fields.push({
      name,
      type: field.type,
      required: field.required,
      default: parseSchemaDefault(field.defaultText),
    })
  }
  return fields
}

function addSchemaField() {
  form.value.schema_fields.push({ name: '', type: 'string', required: false, defaultText: '' })
}

function removeSchemaField(index: number) {
  form.value.schema_fields.splice(index, 1)
}

async function openEdit(record: DatasetListItem) {
  const targetProjectId = projectId.value
  const seq = ++detailSeq
  try {
    const detail = await datasetApi.get(record.id)
    if (seq !== detailSeq || projectId.value !== targetProjectId) return
    editing.value = detail
    form.value = {
      name: detail.name,
      description: detail.description || '',
      format: detail.format,
      storage_mode: detail.storage_mode ?? 'database',
      validation_policy: detail.validation_policy ?? 'soft',
      rows: detail.rows,
      schema_fields: (detail.schema_fields ?? []).map(schemaFieldToForm),
    }
    rowsText.value = JSON.stringify(detail.rows, null, 2)
    rowsTextError.value = ''
    editorOpen.value = true
  } catch (error) {
    if (seq !== detailSeq || projectId.value !== targetProjectId) return
    message.error(errorMessage(error, t('system_pages.dataset.load_detail_failed')))
  }
}

function applyRowsText(): boolean {
  const text = rowsText.value.trim()
  if (!text) {
    form.value.rows = []
    rowsText.value = '[]'
    rowsTextError.value = ''
    return true
  }
  try {
    const parsed: unknown = JSON.parse(text)
    if (!Array.isArray(parsed) || !parsed.every((row) => typeof row === 'object' && row !== null && !Array.isArray(row))) {
      rowsTextError.value = t('system_pages.dataset.rows_array_required')
      return false
    }
    form.value.rows = parsed as Record<string, unknown>[]
    rowsTextError.value = ''
    return true
  } catch {
    rowsTextError.value = t('system_pages.dataset.rows_parse_failed')
    return false
  }
}

function formatRowsText() {
  if (!applyRowsText()) return
  rowsText.value = JSON.stringify(form.value.rows, null, 2)
}

async function onSave() {
  if (!projectId.value) {
    message.warning(t('system_pages.dataset.select_project_before_create'))
    return
  }
  if (!form.value.name.trim()) {
    message.warning(t('system_pages.dataset.name_required'))
    return
  }
  if (!applyRowsText()) return
  const schemaFields = normalizedSchemaFields()
  if (schemaFields == null) return
  saving.value = true
  try {
    if (editing.value) {
      await datasetApi.update(editing.value.id, {
        name: form.value.name,
        description: form.value.description,
        storage_mode: form.value.storage_mode,
        rows: form.value.rows,
        schema_fields: schemaFields,
        validation_policy: form.value.validation_policy,
      })
    } else {
      await datasetApi.create({
        name: form.value.name,
        project_id: projectId.value,
        description: form.value.description || undefined,
        format: form.value.format,
        storage_mode: form.value.storage_mode,
        rows: form.value.rows,
        schema_fields: schemaFields,
        validation_policy: form.value.validation_policy,
      })
    }
    const savedId = editing.value?.id
    editorOpen.value = false
    await loadList()
    if (savedId && expandedRowKeys.value.includes(savedId)) {
      void loadExpandedDetail(savedId)
    }
    message.success(t('common.saved'))
  } catch (error) {
    message.error(errorMessage(error, t('system_pages.dataset.save_failed')))
  } finally {
    saving.value = false
  }
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

async function validateCurrentRows() {
  validating.value = true
  pendingUpload.value = null
  try {
    if (!applyRowsText()) return
    const schemaFields = normalizedSchemaFields()
    if (schemaFields == null) return
    validationResult.value = await datasetApi.validate({
      schema_fields: schemaFields,
      rows: form.value.rows,
      preview_limit: 5,
    })
    validationOpen.value = true
  } catch (error) {
    message.error(errorMessage(error, t('system_pages.dataset.validate_failed')))
  } finally {
    validating.value = false
  }
}

function confirmDelete(record: DatasetListItem) {
  if (!canModify.value) return
  Modal.confirm({
    title: t('system_pages.dataset.delete_confirm'),
    okText: t('common.delete'),
    cancelText: t('common.cancel'),
    okType: 'danger',
    onOk: () => onDelete(record.id),
  })
}

function triggerUpload(record: DatasetListItem) {
  if (!canModify.value) return
  uploadTargetId.value = record.id
  uploadInputRef.value?.click()
}

async function handleFileInputChange(event: Event) {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0]
  const targetId = uploadTargetId.value
  if (input) input.value = ''
  uploadTargetId.value = null
  if (!file || !targetId) return
  await onUpload(targetId, file)
}

async function onDelete(id: number) {
  try {
    await datasetApi.delete(id)
    await loadList()
    message.success(t('common.deleted'))
  } catch (error) {
    message.error(errorMessage(error, t('system_pages.dataset.delete_failed')))
  }
}

async function openImpact(record: DatasetListItem) {
  const targetProjectId = projectId.value
  const seq = ++impactSeq
  impact.value = null
  activeImpactDataset.value = record
  impactOpen.value = true
  impactLoading.value = true
  try {
    const result = await datasetApi.getImpact(record.id)
    if (seq !== impactSeq || projectId.value !== targetProjectId) return
    impact.value = result
  } catch (error) {
    if (seq !== impactSeq || projectId.value !== targetProjectId) return
    message.error(errorMessage(error, t('system_pages.dataset.impact_load_failed')))
  } finally {
    if (seq === impactSeq) {
      impactLoading.value = false
    }
  }
}

async function openVersions(record: DatasetListItem) {
  const targetProjectId = projectId.value
  const seq = ++versionSeq
  versionDatasetId.value = record.id
  versionOpen.value = true
  versionLoading.value = true
  try {
    const result = await datasetApi.listVersions(record.id)
    if (seq !== versionSeq || projectId.value !== targetProjectId) return
    versions.value = result
  } catch (error) {
    if (seq !== versionSeq || projectId.value !== targetProjectId) return
    message.error(errorMessage(error, t('system_pages.dataset.versions_load_failed')))
  } finally {
    if (seq === versionSeq) {
      versionLoading.value = false
    }
  }
}

async function rollbackVersion(version: number) {
  if (!versionDatasetId.value) return
  const targetProjectId = projectId.value
  const targetDatasetId = versionDatasetId.value
  try {
    await datasetApi.rollback(targetDatasetId, version)
    if (projectId.value !== targetProjectId || versionDatasetId.value !== targetDatasetId) return
    versions.value = await datasetApi.listVersions(targetDatasetId)
    await loadList()
    message.success(t('system_pages.dataset.rollback_success'))
  } catch (error) {
    if (projectId.value !== targetProjectId) return
    message.error(errorMessage(error, t('system_pages.dataset.rollback_failed')))
  }
}

async function onUpload(id: number, file: File) {
  const targetProjectId = projectId.value
  const seq = ++uploadPreviewSeq
  pendingUpload.value = { id, file }
  uploading.value = false
  try {
    const preview = await datasetApi.previewUpload(id, file)
    if (seq !== uploadPreviewSeq || projectId.value !== targetProjectId) return false
    validationResult.value = preview
    validationOpen.value = true
  } catch (error) {
    if (seq !== uploadPreviewSeq || projectId.value !== targetProjectId) return false
    message.error(errorMessage(error, t('system_pages.dataset.upload_preview_failed')))
  }
  return false  // 阻止默认上传行为
}

async function confirmValidationAction() {
  if (!pendingUpload.value) {
    validationOpen.value = false
    return
  }
  const targetProjectId = projectId.value
  if (!targetProjectId) {
    validationOpen.value = false
    pendingUpload.value = null
    return
  }
  const seq = ++uploadConfirmSeq
  const uploadPayload = pendingUpload.value
  uploading.value = true
  try {
    await datasetApi.upload(uploadPayload.id, uploadPayload.file)
    if (seq !== uploadConfirmSeq || projectId.value !== targetProjectId) return
    validationOpen.value = false
    pendingUpload.value = null
    await loadList()
    message.success(t('system_pages.dataset.upload_success'))
  } catch (error) {
    if (seq !== uploadConfirmSeq || projectId.value !== targetProjectId) return
    message.error(errorMessage(error, t('system_pages.dataset.upload_failed')))
  } finally {
    if (seq === uploadConfirmSeq) {
      uploading.value = false
    }
  }
}

onMounted(loadProjects)
</script>

<style scoped>
.dataset-library {
  padding: var(--space-4);
}

.header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-3);
  margin-bottom: var(--space-4);
}

.project-select {
  width: 240px;
  max-width: 100%;
}

.subtitle,
.toolbar-hint,
.form-hint {
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.summary-row,
.toolbar {
  margin-bottom: var(--space-4);
}

.page-notice,
.drawer-notice {
  margin-bottom: var(--space-4);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.toolbar-search {
  width: 320px;
  max-width: 100%;
}

.sr-only-input {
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

.dataset-table :deep(.ant-table-thead > tr > th) {
  white-space: nowrap;
}

.dataset-name-text {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--c-text);
  font-weight: 500;
}

.dataset-format-storage {
  display: inline-flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: var(--space-1);
  white-space: nowrap;
}

.dataset-format-storage :deep(.ant-tag) {
  margin-inline-end: 0;
}

.dataset-counts,
.dataset-time {
  color: var(--c-text-secondary);
  white-space: nowrap;
}

.dataset-row-actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: var(--space-2);
  white-space: nowrap;
}

.row-more-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding-inline: var(--space-2);
}

.rows-preview {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  background: var(--c-bg-subtle);
  border-radius: var(--radius-sm);
  max-height: 240px;
  overflow: auto;
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-word;
}

.rows-editor {
  font-family: var(--font-mono);
  font-size: 12px;
}

.input-error {
  color: var(--c-error);
  font-size: 12px;
  margin-top: var(--space-1);
}

.drawer-footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
}

.validation-section {
  margin-top: var(--space-3);
}

.section-label {
  font-weight: 600;
  color: var(--c-text-secondary);
  margin-bottom: var(--space-2);
}

.impact-summary {
  margin-top: var(--space-3);
}

.impact-stat {
  padding: var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-subtle);
}

.impact-stat-value {
  color: var(--c-text);
  font-size: 22px;
  font-weight: 600;
  line-height: 1.2;
}

.impact-stat-label {
  margin-top: 2px;
  color: var(--c-text-secondary);
  font-size: 12px;
}

.dataset-state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-6) var(--space-5);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  text-align: center;
}

.dataset-state-panel.is-error {
  border-color: var(--c-error);
}

.dataset-state-title {
  color: var(--c-text);
  font-size: 15px;
  font-weight: 600;
}

.dataset-state-desc {
  margin: 0;
  max-width: 52ch;
  color: var(--c-text-secondary);
  font-size: 13px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.dataset-expand-panel {
  padding: var(--space-3) var(--space-4);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}

.expand-schema-grid {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.expand-schema-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-1) var(--space-2);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
}

.expand-schema-name {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-text);
  overflow-wrap: anywhere;
}

.expand-versions-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.expand-version-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  font-size: 12px;
}

.expand-impact-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  font-size: 12px;
}
</style>

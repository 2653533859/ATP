<template>
  <div class="graphite-page web-assets-page">
    <header class="view-heading">
      <div class="web-assets-heading-main">
        <div class="web-assets-title-row">
          <h1>{{ t('web_assets.title') }}</h1>
          <a-tag v-if="selectedProjectId && !canModify" class="readonly-badge" data-test="readonly-badge">
            {{ readOnlyBadgeText }}
          </a-tag>
        </div>
        <p class="view-subtitle">{{ t('web_assets.subtitle') }}</p>
      </div>
      <div class="view-actions">
        <a-select
          v-model:value="selectedProjectId"
          :options="projectOptions"
          :loading="projectsLoading"
          :aria-label="t('web_assets.select_project')"
          :placeholder="t('web_assets.select_project')"
          class="project-select-dropdown"
          allow-clear
          data-test="web-assets-project-select"
          @change="handleProjectChange"
        />
        <a-button
          :disabled="!selectedProjectId || projectsLoading"
          :loading="loading"
          data-test="web-assets-refresh-btn"
          @click="loadAll"
        >
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
      </div>
    </header>

    <section class="assets-content" aria-live="polite">
      <div v-if="projectsLoading" class="assets-state-panel" data-test="projects-loading">
        <a-spin :spinning="true" />
        <p class="assets-state-desc">{{ loadingProjectsText }}</p>
      </div>

      <div v-else-if="projectLoadError" class="assets-state-panel is-error" role="alert" data-test="projects-error-state">
        <strong class="assets-state-title">{{ t('web_assets.load_failed') }}</strong>
        <p class="assets-state-desc">{{ projectLoadError }}</p>
        <a-button type="primary" data-test="projects-retry-btn" @click="loadProjects">
          {{ retryLabel }}
        </a-button>
      </div>

      <div v-else-if="!selectedProjectId" class="assets-state-panel" data-test="unselected-project-state">
        <a-empty :description="t('web_assets.select_project_hint')">
          <a-button
            v-if="projectOptions.length"
            type="primary"
            data-test="select-first-project-btn"
            @click="selectFirstProject"
          >
            {{ enterFirstProjectLabel }}
          </a-button>
        </a-empty>
      </div>

      <template v-else>
        <a-alert
          v-if="!canModify"
          class="readonly-alert"
          type="info"
          show-icon
          :message="t('ui_workbench.readonly_title')"
          :description="t('ui_workbench.readonly_description')"
        />

        <a-tabs v-model:active-key="activeTab" class="assets-tabs">
          <a-tab-pane key="elements">
            <template #tab>
              <span class="tab-label">
                {{ t('web_assets.elements_tab') }}
                <span class="tab-count tabular-nums">{{ elements.length }}</span>
              </span>
            </template>
            <div class="assets-toolbar">
              <div class="assets-toolbar-actions">
                <a-button type="primary" :disabled="!canModify" @click="openRecorder('elements')">{{ t('web_assets.record_elements') }}</a-button>
                <a-button :disabled="!canModify" @click="openElementCreate">{{ t('web_assets.new_element') }}</a-button>
                <a-input-search
                  v-model:value="keyword"
                  class="assets-search"
                  allow-clear
                  :placeholder="searchPlaceholderText"
                />
              </div>
              <span class="toolbar-hint">{{ t('web_assets.record_elements_hint') }}</span>
            </div>
            <div v-if="loading && elements.length === 0" class="assets-state-panel" data-test="tab-loading-elements">
              <a-spin :spinning="true" />
              <p class="assets-state-desc">{{ loadingAssetsText }}</p>
            </div>
            <div v-else-if="tabErrors.elements" class="assets-state-panel is-error" role="alert" data-test="tab-error-elements">
              <strong class="assets-state-title">{{ t('web_assets.load_failed') }}</strong>
              <p class="assets-state-desc">{{ tabErrors.elements }}</p>
              <a-button type="primary" size="small" data-test="retry-elements-btn" @click="loadAll">{{ retryLabel }}</a-button>
            </div>
            <div v-else-if="filteredElements.length === 0" class="assets-state-panel" data-test="tab-empty-elements">
              <a-empty :description="keyword.trim() ? emptySearchText : emptyElementsText">
                <a-button v-if="keyword.trim()" size="small" @click="keyword = ''">{{ t('common.reset') }}</a-button>
                <a-button v-else-if="canModify" type="primary" size="small" @click="openElementCreate">{{ t('web_assets.new_element') }}</a-button>
              </a-empty>
            </div>
            <a-table
              v-else
              class="records-table assets-table"
              :data-source="filteredElements"
              :columns="elementColumns"
              :loading="loading"
              row-key="id"
              size="small"
              :pagination="{ pageSize: 10, showSizeChanger: false }"
              :scroll="{ x: 860 }"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'name'">
                  <a-tooltip v-if="asElement(record).description" :title="asElement(record).description || undefined">
                    <span class="asset-name-text">{{ asElement(record).name }}</span>
                  </a-tooltip>
                  <span v-else class="asset-name-text">{{ asElement(record).name }}</span>
                </template>
                <template v-else-if="column.key === 'page_url'">
                  <span class="muted-cell">{{ asElement(record).page_url || '-' }}</span>
                </template>
                <template v-else-if="column.key === 'locator'">
                  <div class="locator-cell">
                    <span
                      class="mono locator-text"
                      :class="{ 'is-expanded': isLocatorExpanded(asElement(record).id) }"
                      data-test="element-locator-text"
                      :title="locatorLabel(asElement(record).locator)"
                    >{{ locatorLabel(asElement(record).locator) }}</span>
                    <div
                      v-if="asElement(record).fallback_locators?.length || isLongLocator(asElement(record).locator)"
                      class="locator-meta"
                    >
                      <a-tag v-if="asElement(record).fallback_locators?.length" color="blue">+{{ asElement(record).fallback_locators.length }}</a-tag>
                      <button
                        v-if="isLongLocator(asElement(record).locator)"
                        type="button"
                        class="locator-toggle-btn"
                        data-test="toggle-locator-btn"
                        :aria-expanded="isLocatorExpanded(asElement(record).id)"
                        @click="toggleLocatorExpanded(asElement(record).id)"
                      >
                        {{ isLocatorExpanded(asElement(record).id) ? collapseLabel : expandLabel }}
                      </button>
                    </div>
                  </div>
                </template>
                <template v-else-if="column.key === 'version'">
                  <span class="tabular-nums">v{{ asElement(record).version }}</span>
                </template>
                <template v-else-if="column.key === 'status'">
                  <span class="record-state" :data-status="asElement(record).last_failed_at ? 'pending' : 'passed'">
                    {{ asElement(record).last_failed_at ? t('web_assets.has_failure') : t('web_assets.healthy') }}
                  </span>
                </template>
                <template v-else-if="column.key === 'updated_at'">
                  <span class="tabular-nums muted-cell">{{ formatTime(asElement(record).updated_at) }}</span>
                </template>
                <template v-else-if="column.key === 'actions'">
                  <div class="atp-row-actions">
                    <a-button v-if="asElement(record).last_failed_at" type="link" size="small" :disabled="!canModify" @click="openRepair(asElement(record))">{{ t('web_assets.repair') }}</a-button>
                    <a-button type="link" size="small" :disabled="!canModify" @click="openElementEdit(asElement(record))">{{ t('common.edit') }}</a-button>
                    <a-popconfirm :title="t('common.confirm_delete')" :disabled="!canModify" @confirm="deleteElement(asElement(record).id)">
                      <a-button type="link" danger size="small" :disabled="!canModify">{{ t('common.delete') }}</a-button>
                    </a-popconfirm>
                  </div>
                </template>
              </template>
            </a-table>
          </a-tab-pane>

          <a-tab-pane key="page_objects">
            <template #tab>
              <span class="tab-label">
                {{ t('web_assets.page_objects_tab') }}
                <span class="tab-count tabular-nums">{{ pageObjects.length }}</span>
              </span>
            </template>
            <div class="assets-toolbar">
              <div class="assets-toolbar-actions">
                <a-button type="primary" :disabled="!canModify" @click="openRecorder('page_object')">{{ t('web_assets.record_page_object') }}</a-button>
                <a-button :disabled="!canModify" @click="openPageObjectCreate">{{ t('web_assets.new_page_object') }}</a-button>
                <a-input-search
                  v-model:value="keyword"
                  class="assets-search"
                  allow-clear
                  :placeholder="searchPlaceholderText"
                />
              </div>
              <span class="toolbar-hint">{{ t('web_assets.record_page_object_hint') }}</span>
            </div>
            <div v-if="loading && pageObjects.length === 0" class="assets-state-panel" data-test="tab-loading-page_objects">
              <a-spin :spinning="true" />
              <p class="assets-state-desc">{{ loadingAssetsText }}</p>
            </div>
            <div v-else-if="tabErrors.page_objects" class="assets-state-panel is-error" role="alert" data-test="tab-error-page_objects">
              <strong class="assets-state-title">{{ t('web_assets.load_failed') }}</strong>
              <p class="assets-state-desc">{{ tabErrors.page_objects }}</p>
              <a-button type="primary" size="small" data-test="retry-page_objects-btn" @click="loadAll">{{ retryLabel }}</a-button>
            </div>
            <div v-else-if="filteredPageObjects.length === 0" class="assets-state-panel" data-test="tab-empty-page_objects">
              <a-empty :description="keyword.trim() ? emptySearchText : emptyPageObjectsText">
                <a-button v-if="keyword.trim()" size="small" @click="keyword = ''">{{ t('common.reset') }}</a-button>
              </a-empty>
            </div>
            <a-table
              v-else
              class="records-table assets-table"
              :data-source="filteredPageObjects"
              :columns="pageObjectColumns"
              :loading="loading"
              row-key="id"
              size="small"
              :pagination="{ pageSize: 10, showSizeChanger: false }"
              :scroll="{ x: 820 }"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'name'">
                  <a-tooltip v-if="asPageObject(record).description" :title="asPageObject(record).description || undefined">
                    <span class="asset-name-text">{{ asPageObject(record).name }}</span>
                  </a-tooltip>
                  <span v-else class="asset-name-text">{{ asPageObject(record).name }}</span>
                </template>
                <template v-else-if="column.key === 'url_pattern'">
                  <span class="muted-cell">{{ asPageObject(record).url_pattern || '-' }}</span>
                </template>
                <template v-else-if="column.key === 'counts'">
                  <span class="tabular-nums">{{ t('web_assets.page_object_counts', { elements: asPageObject(record).element_refs?.length || 0, actions: asPageObject(record).actions?.length || 0 }) }}</span>
                </template>
                <template v-else-if="column.key === 'version'">
                  <span class="tabular-nums">v{{ asPageObject(record).version }}</span>
                </template>
                <template v-else-if="column.key === 'updated_at'">
                  <span class="tabular-nums muted-cell">{{ formatTime(asPageObject(record).updated_at) }}</span>
                </template>
                <template v-else-if="column.key === 'actions'">
                  <div class="atp-row-actions">
                    <a-button type="link" size="small" :disabled="!canModify" @click="openPageObjectEdit(asPageObject(record))">{{ t('common.edit') }}</a-button>
                    <a-popconfirm :title="t('common.confirm_delete')" :disabled="!canModify" @confirm="deletePageObject(asPageObject(record).id)">
                      <a-button type="link" danger size="small" :disabled="!canModify">{{ t('common.delete') }}</a-button>
                    </a-popconfirm>
                  </div>
                </template>
              </template>
            </a-table>
          </a-tab-pane>

          <a-tab-pane key="visual_baselines">
            <template #tab>
              <span class="tab-label">
                {{ t('web_assets.visual_baselines_tab') }}
                <span class="tab-count tabular-nums">{{ visualBaselines.length }}</span>
              </span>
            </template>
            <div class="assets-toolbar">
              <div class="assets-toolbar-actions">
                <a-button type="primary" :disabled="!canModify" @click="openRecorder('visual_baseline')">{{ t('web_assets.capture_visual_baseline') }}</a-button>
                <a-button :disabled="!canModify" @click="openVisualBaselineCreate">{{ t('web_assets.new_visual_baseline') }}</a-button>
                <a-input-search
                  v-model:value="keyword"
                  class="assets-search"
                  allow-clear
                  :placeholder="searchPlaceholderText"
                />
              </div>
              <span class="toolbar-hint">{{ t('web_assets.capture_visual_baseline_hint') }}</span>
            </div>
            <div v-if="loading && visualBaselines.length === 0" class="assets-state-panel" data-test="tab-loading-visual_baselines">
              <a-spin :spinning="true" />
              <p class="assets-state-desc">{{ loadingAssetsText }}</p>
            </div>
            <div v-else-if="tabErrors.visual_baselines" class="assets-state-panel is-error" role="alert" data-test="tab-error-visual_baselines">
              <strong class="assets-state-title">{{ t('web_assets.load_failed') }}</strong>
              <p class="assets-state-desc">{{ tabErrors.visual_baselines }}</p>
              <a-button type="primary" size="small" data-test="retry-visual_baselines-btn" @click="loadAll">{{ retryLabel }}</a-button>
            </div>
            <div v-else-if="filteredVisualBaselines.length === 0" class="assets-state-panel" data-test="tab-empty-visual_baselines">
              <a-empty :description="keyword.trim() ? emptySearchText : emptyVisualBaselinesText">
                <a-button v-if="keyword.trim()" size="small" @click="keyword = ''">{{ t('common.reset') }}</a-button>
              </a-empty>
            </div>
            <a-table
              v-else
              class="records-table assets-table"
              :data-source="filteredVisualBaselines"
              :columns="visualBaselineColumns"
              :loading="loading"
              row-key="id"
              size="small"
              :pagination="{ pageSize: 10, showSizeChanger: false }"
              :scroll="{ x: 920 }"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'preview'">
                  <a-image
                    v-if="asVisualBaseline(record).object_name"
                    :src="visualMediaUrl(asVisualBaseline(record).object_name)"
                    :width="64"
                    :preview="{ src: visualMediaUrl(asVisualBaseline(record).object_name) }"
                  />
                  <span v-else class="muted-cell">-</span>
                </template>
                <template v-else-if="column.key === 'page_url'">
                  <span class="muted-cell">{{ asVisualBaseline(record).page_url || '-' }}</span>
                </template>
                <template v-else-if="column.key === 'size'">
                  <span class="tabular-nums">{{ asVisualBaseline(record).width || '-' }} × {{ asVisualBaseline(record).height || '-' }}</span>
                </template>
                <template v-else-if="column.key === 'threshold'">
                  <span class="tabular-nums">{{ asVisualBaseline(record).threshold }}</span>
                </template>
                <template v-else-if="column.key === 'version'">
                  <span class="tabular-nums">v{{ asVisualBaseline(record).version }}</span>
                </template>
                <template v-else-if="column.key === 'updated_at'">
                  <span class="tabular-nums muted-cell">{{ formatTime(asVisualBaseline(record).updated_at) }}</span>
                </template>
                <template v-else-if="column.key === 'actions'">
                  <div class="atp-row-actions">
                    <a-button type="link" size="small" :disabled="!canModify" @click="openVisualBaselineEdit(asVisualBaseline(record))">{{ t('common.edit') }}</a-button>
                    <a-popconfirm :title="t('common.confirm_delete')" :disabled="!canModify" @confirm="deleteVisualBaseline(asVisualBaseline(record).id)">
                      <a-button type="link" danger size="small" :disabled="!canModify">{{ t('common.delete') }}</a-button>
                    </a-popconfirm>
                  </div>
                </template>
              </template>
            </a-table>
          </a-tab-pane>

          <a-tab-pane key="storage_states">
            <template #tab>
              <span class="tab-label">
                {{ t('web_assets.storage_states_tab') }}
                <span class="tab-count tabular-nums">{{ storageStates.length }}</span>
              </span>
            </template>
            <div class="assets-toolbar">
              <div class="assets-toolbar-actions">
                <a-input-search
                  v-model:value="keyword"
                  class="assets-search"
                  allow-clear
                  :placeholder="searchPlaceholderText"
                />
              </div>
              <span class="toolbar-hint">{{ storageStatesHintText }}</span>
            </div>
            <div v-if="loading && storageStates.length === 0" class="assets-state-panel" data-test="tab-loading-storage_states">
              <a-spin :spinning="true" />
              <p class="assets-state-desc">{{ loadingAssetsText }}</p>
            </div>
            <div v-else-if="tabErrors.storage_states" class="assets-state-panel is-error" role="alert" data-test="tab-error-storage_states">
              <strong class="assets-state-title">{{ t('web_assets.load_failed') }}</strong>
              <p class="assets-state-desc">{{ tabErrors.storage_states }}</p>
              <a-button type="primary" size="small" data-test="retry-storage_states-btn" @click="loadAll">{{ retryLabel }}</a-button>
            </div>
            <div v-else-if="filteredStorageStates.length === 0" class="assets-state-panel" data-test="tab-empty-storage_states">
              <a-empty :description="keyword.trim() ? emptySearchText : t('web_assets.empty_storage_states')">
                <a-button v-if="keyword.trim()" size="small" @click="keyword = ''">{{ t('common.reset') }}</a-button>
              </a-empty>
            </div>
            <a-table
              v-else
              class="records-table assets-table"
              :data-source="filteredStorageStates"
              :columns="storageStateColumns"
              :loading="loading"
              row-key="name"
              size="small"
              :pagination="{ pageSize: 10, showSizeChanger: false }"
              :scroll="{ x: 640 }"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'name'">
                  <a-tooltip v-if="asStorageState(record).object_name" :title="asStorageState(record).object_name">
                    <span class="asset-name-text">{{ asStorageState(record).name }}</span>
                  </a-tooltip>
                  <span v-else class="asset-name-text">{{ asStorageState(record).name }}</span>
                </template>
                <template v-else-if="column.key === 'size'">
                  <span class="tabular-nums">{{ formatBytes(asStorageState(record).size) }}</span>
                </template>
                <template v-else-if="column.key === 'updated_at'">
                  <span class="tabular-nums muted-cell">{{ asStorageState(record).updated_at ? formatTime(asStorageState(record).updated_at) : '-' }}</span>
                </template>
                <template v-else-if="column.key === 'actions'">
                  <div class="atp-row-actions">
                    <a-popconfirm :title="t('common.confirm_delete')" :disabled="!canModify" @confirm="deleteStorageState(asStorageState(record).name)">
                      <a-button type="link" danger size="small" :disabled="!canModify">{{ t('common.delete') }}</a-button>
                    </a-popconfirm>
                  </div>
                </template>
              </template>
            </a-table>
          </a-tab-pane>

          <a-tab-pane key="uploaded_files">
            <template #tab>
              <span class="tab-label">
                {{ t('web_assets.uploaded_files_tab') }}
                <span class="tab-count tabular-nums">{{ uploadedFiles.length }}</span>
              </span>
            </template>
            <div class="assets-toolbar">
              <div class="assets-toolbar-actions">
                <a-input-search
                  v-model:value="keyword"
                  class="assets-search"
                  allow-clear
                  :placeholder="searchPlaceholderText"
                />
              </div>
              <span class="toolbar-hint">{{ uploadedFilesHintText }}</span>
            </div>
            <div v-if="loading && uploadedFiles.length === 0" class="assets-state-panel" data-test="tab-loading-uploaded_files">
              <a-spin :spinning="true" />
              <p class="assets-state-desc">{{ loadingAssetsText }}</p>
            </div>
            <div v-else-if="tabErrors.uploaded_files" class="assets-state-panel is-error" role="alert" data-test="tab-error-uploaded_files">
              <strong class="assets-state-title">{{ t('web_assets.load_failed') }}</strong>
              <p class="assets-state-desc">{{ tabErrors.uploaded_files }}</p>
              <a-button type="primary" size="small" data-test="retry-uploaded_files-btn" @click="loadAll">{{ retryLabel }}</a-button>
            </div>
            <div v-else-if="filteredUploadedFiles.length === 0" class="assets-state-panel" data-test="tab-empty-uploaded_files">
              <a-empty :description="keyword.trim() ? emptySearchText : t('web_assets.empty_uploaded_files')">
                <a-button v-if="keyword.trim()" size="small" @click="keyword = ''">{{ t('common.reset') }}</a-button>
              </a-empty>
            </div>
            <a-table
              v-else
              class="records-table assets-table"
              :data-source="filteredUploadedFiles"
              :columns="uploadedFileColumns"
              :loading="loading"
              row-key="object_name"
              size="small"
              :pagination="{ pageSize: 10, showSizeChanger: false }"
              :scroll="{ x: 760 }"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'object_name'">
                  <span class="mono muted-cell">{{ asUploadedFile(record).object_name }}</span>
                </template>
                <template v-else-if="column.key === 'size'">
                  <span class="tabular-nums">{{ formatBytes(asUploadedFile(record).size) }}</span>
                </template>
                <template v-else-if="column.key === 'last_modified'">
                  <span class="tabular-nums muted-cell">{{ asUploadedFile(record).last_modified ? formatTime(asUploadedFile(record).last_modified) : '-' }}</span>
                </template>
                <template v-else-if="column.key === 'actions'">
                  <div class="atp-row-actions">
                    <a-button type="link" size="small" :disabled="!canModify" @click="openRenameFileModal(asUploadedFile(record))">{{ t('web_assets.rename') }}</a-button>
                    <a-popconfirm :title="t('common.confirm_delete')" :disabled="!canModify" @confirm="deleteUploadedFile(asUploadedFile(record).object_name)">
                      <a-button type="link" danger size="small" :disabled="!canModify">{{ t('common.delete') }}</a-button>
                    </a-popconfirm>
                  </div>
                </template>
              </template>
            </a-table>
          </a-tab-pane>
        </a-tabs>
      </template>
    </section>

    <a-modal
      v-model:open="renameFileModalOpen"
      :title="t('web_assets.rename_file_title')"
      :confirm-loading="saving"
      @ok="handleRenameFile"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('web_assets.filename')" required>
          <a-input v-model:value="renameFileForm.filename" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="elementModalOpen"
      :title="editingElement ? t('web_assets.edit_element') : t('web_assets.new_element')"
      :confirm-loading="saving"
      :mask-closable="false"
      width="680px"
      @ok="saveElement"
      @cancel="resetElementModal"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('web_assets.name')" required><a-input v-model:value="elementForm.name" /></a-form-item>
        <a-form-item :label="t('web_assets.page_url')"><a-input v-model:value="elementForm.page_url" /></a-form-item>
        <a-form-item :label="t('web_assets.locator')" required>
          <WebAssetFieldEditor
            v-model:value="elementForm.locatorText"
            kind="locator"
            :rows="4"
            placeholder='{"strategy":"role","value":"button"}'
          />
        </a-form-item>
        <a-form-item :label="t('web_assets.fallback_locators')">
          <WebAssetFieldEditor
            v-model:value="elementForm.fallbackText"
            kind="fallbacks"
            :rows="3"
            placeholder="[]"
          />
        </a-form-item>
        <a-form-item :label="t('common.description')"><a-textarea v-model:value="elementForm.description" :rows="2" /></a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="pageObjectModalOpen"
      :title="editingPageObject ? t('web_assets.edit_page_object') : t('web_assets.new_page_object')"
      :confirm-loading="saving"
      :mask-closable="false"
      width="720px"
      @ok="savePageObject"
      @cancel="resetPageObjectModal"
    >
      <a-form layout="vertical">
        <a-form-item :label="webAssetsLabel('name')" required><a-input v-model:value="pageObjectForm.name" /></a-form-item>
        <a-form-item :label="t('web_assets.url_pattern')"><a-input v-model:value="pageObjectForm.url_pattern" /></a-form-item>
        <a-form-item :label="t('web_assets.element_refs')">
          <WebAssetFieldEditor
            v-model:value="pageObjectForm.elementRefsText"
            kind="element_refs"
            :elements="elements"
            :rows="4"
            placeholder='[{"asset_id":1,"alias":"submit"}]'
          />
        </a-form-item>
        <a-form-item :label="t('web_assets.actions')">
          <WebAssetFieldEditor
            v-model:value="pageObjectForm.actionsText"
            kind="actions"
            :element-refs-text="pageObjectForm.elementRefsText"
            :rows="4"
            placeholder='[{"name":"submit","step":"click"}]'
          />
        </a-form-item>
        <a-form-item :label="t('common.description')"><a-textarea v-model:value="pageObjectForm.description" :rows="2" /></a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="visualBaselineModalOpen"
      :title="editingVisualBaseline ? t('web_assets.edit_visual_baseline') : (visualBaselineFromRecorder ? t('web_assets.capture_baseline_title') : t('web_assets.new_visual_baseline'))"
      :confirm-loading="saving"
      :mask-closable="false"
      width="640px"
      @ok="saveVisualBaseline"
      @cancel="resetVisualBaselineModal"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('web_assets.name')" required><a-input v-model:value="visualBaselineForm.name" :disabled="Boolean(editingVisualBaseline)" /></a-form-item>
        <a-form-item :label="t('web_assets.page_url')"><a-input v-model:value="visualBaselineForm.page_url" :disabled="Boolean(editingVisualBaseline)" /></a-form-item>
        <a-form-item :label="t('web_assets.visual_threshold')"><a-input-number v-model:value="visualBaselineForm.threshold" :min="0" :max="1" :step="0.001" /></a-form-item>
        <a-form-item :label="t('web_assets.pixel_threshold')"><a-input-number v-model:value="visualBaselineForm.pixel_threshold" :min="0" :max="255" /></a-form-item>
        <a-form-item :label="t('web_assets.ignore_regions')">
          <WebAssetFieldEditor
            v-model:value="visualBaselineForm.ignoreText"
            kind="ignore_regions"
            :rows="3"
            placeholder="[]"
          />
        </a-form-item>
        <a-upload
          v-if="!editingVisualBaseline"
          :file-list="visualBaselineFileList"
          :before-upload="selectVisualBaselineFile"
          :show-upload-list="true"
          :max-count="1"
          accept=".png"
          @remove="clearVisualBaselineFile"
        >
          <a-button>{{ t('web_assets.choose_visual_baseline') }}</a-button>
        </a-upload>
        <a-alert v-if="visualBaselineFromRecorder && !editingVisualBaseline" type="info" show-icon :message="t('web_assets.capture_visual_baseline_hint')" style="margin-top: 12px" />
      </a-form>
    </a-modal>

    <WebRecorderModal
      :open="recorderOpen"
      :project-id="selectedProjectId"
      :show-capture="recorderMode === 'visual_baseline'"
      :auto-apply="recorderMode !== 'visual_baseline'"
      source="assets"
      @close="handleRecorderClose"
      @recorded="handleRecorded"
      @captured="handleScreenshotCaptured"
    />

    <a-modal
      v-model:open="repairModalOpen"
      :title="t('web_assets.repair_title')"
      :confirm-loading="repairLoading"
      :mask-closable="false"
      :ok-button-props="{ disabled: selectedRepairIndex == null || !canModify }"
      @ok="applyRepair"
      @cancel="resetRepairModal"
    >
      <a-alert type="info" show-icon :message="t('web_assets.repair_hint')" />
      <div v-if="repairLoading" class="assets-state-panel is-compact">
        <a-spin :spinning="true" />
      </div>
      <div v-else-if="!repairCandidates.length" class="assets-state-panel is-compact">
        <a-empty :description="t('web_assets.no_repair_candidates')" />
      </div>
      <a-radio-group v-else v-model:value="selectedRepairIndex" class="repair-radio-group">
        <a-space direction="vertical" class="repair-radio-list">
          <a-radio v-for="(candidate, index) in repairCandidates" :key="index" :value="index">
            <span class="mono">{{ JSON.stringify(candidate.locator) }}</span>
            <a-tag color="blue">{{ Math.round(candidate.confidence * 100) }}%</a-tag>
            <span class="repair-reason">{{ candidate.reason }}</span>
          </a-radio>
        </a-space>
      </a-radio-group>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { ReloadOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { projectApi, webAssetsApi, webFilesApi, webVisualApi, type ProjectItem, type WebElementAssetItem, type WebLocatorRepairCandidate, type WebPageObjectItem, type WebRecordingStep, type WebStorageStateItem, type WebVisualBaselineItem } from '@/api'
import { formatLocalDateTime } from '@/utils/dateTime'
import WebRecorderModal from '@/components/common/WebRecorderModal.vue'
import WebAssetFieldEditor from '@/components/common/WebAssetFieldEditor.vue'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { canEditProjectByRole } from '@/utils/permissions'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'

type AssetTabKey = 'elements' | 'page_objects' | 'visual_baselines' | 'storage_states' | 'uploaded_files'
type UploadedFileItem = { object_name: string; filename: string; size: number; last_modified?: string | null }

const { locale, t } = useI18n()
const route = useRoute()
const auth = useAuthStore()
const projectsLoading = ref(false)
const projectLoadError = ref('')
const loading = ref(false)
const saving = ref(false)
const activeTab = ref<AssetTabKey>('elements')
const keyword = ref('')
const projects = ref<ProjectItem[]>([])
const selectedProjectId = ref<number | undefined>()
const elements = ref<WebElementAssetItem[]>([])
const pageObjects = ref<WebPageObjectItem[]>([])
const visualBaselines = ref<WebVisualBaselineItem[]>([])
const storageStates = ref<WebStorageStateItem[]>([])
const uploadedFiles = ref<UploadedFileItem[]>([])
const tabErrors = ref<Record<AssetTabKey, string>>({
  elements: '',
  page_objects: '',
  visual_baselines: '',
  storage_states: '',
  uploaded_files: '',
})
const renameFileModalOpen = ref(false)
const renameFileForm = ref({ object_name: '', filename: '' })
const editingElement = ref<WebElementAssetItem | null>(null)
const editingPageObject = ref<WebPageObjectItem | null>(null)
const editingVisualBaseline = ref<WebVisualBaselineItem | null>(null)
const elementModalOpen = ref(false)
const pageObjectModalOpen = ref(false)
const visualBaselineModalOpen = ref(false)
const visualBaselineFile = ref<File | null>(null)
const visualBaselineFromRecorder = ref(false)
const recorderOpen = ref(false)
const recorderMode = ref<'elements' | 'page_object' | 'visual_baseline' | null>(null)
const pageObjectFromRecorder = ref(false)
const repairModalOpen = ref(false)
const repairLoading = ref(false)
const repairAsset = ref<WebElementAssetItem | null>(null)
const repairCandidates = ref<WebLocatorRepairCandidate[]>([])
const selectedRepairIndex = ref<number | null>(null)
const expandedLocatorIds = ref<number[]>([])
let loadSeq = 0
let repairSeq = 0

const projectOptions = computed(() => projects.value.map((project) => ({ label: project.name, value: project.id })))
const currentProject = computed(() => projects.value.find((project) => project.id === selectedProjectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, currentProject.value?.current_user_role))
const isEnglishLocale = computed(() => String(locale?.value || '').toLowerCase().startsWith('en'))
const readOnlyBadgeText = computed(() => (isEnglishLocale.value ? 'Read-only' : '只读'))
const loadingProjectsText = computed(() => (isEnglishLocale.value ? 'Loading projects...' : '正在加载项目...'))
const loadingAssetsText = computed(() => (isEnglishLocale.value ? 'Loading Web assets...' : '正在加载 Web 资产...'))
const retryLabel = computed(() => (isEnglishLocale.value ? 'Retry' : '重试'))
const expandLabel = computed(() => (isEnglishLocale.value ? 'Expand' : '展开'))
const collapseLabel = computed(() => (isEnglishLocale.value ? 'Collapse' : '收起'))
const enterFirstProjectLabel = computed(() => {
  const name = projectOptions.value[0]?.label || ''
  return isEnglishLocale.value ? `Enter ${name}` : `进入 ${name}`
})
const searchPlaceholderText = computed(() => (isEnglishLocale.value ? 'Search by name, URL, or key' : '按名称、地址或键筛选'))
const emptySearchText = computed(() => (isEnglishLocale.value ? 'No matching Web assets' : '未找到匹配的 Web 资产'))
const emptyElementsText = computed(() => (isEnglishLocale.value ? 'No element assets in this project' : '当前项目暂无元素资产'))
const emptyPageObjectsText = computed(() => (isEnglishLocale.value ? 'No page objects in this project' : '当前项目暂无页面对象'))
const emptyVisualBaselinesText = computed(() => (isEnglishLocale.value ? 'No visual baselines in this project' : '当前项目暂无视觉基线'))
const storageStatesHintText = computed(() => (
  isEnglishLocale.value
    ? 'Saved automatically from Web recording or login steps for reuse in authenticated runs.'
    : '由 Web 录制或登录步骤自动保存，供后续用例复用已登录会话。'
))
const uploadedFilesHintText = computed(() => (
  isEnglishLocale.value
    ? 'Test files uploaded for Web upload steps; rename or remove unused files here.'
    : '用于 Web 上传步骤的测试文件，可在此统一重命名或清理。'
))

const normalizedKeyword = computed(() => keyword.value.trim().toLowerCase())
const filteredElements = computed(() => {
  const q = normalizedKeyword.value
  if (!q) return elements.value
  return elements.value.filter((item) =>
    `${item.name} ${item.page_url || ''} ${locatorLabel(item.locator)}`.toLowerCase().includes(q),
  )
})
const filteredPageObjects = computed(() => {
  const q = normalizedKeyword.value
  if (!q) return pageObjects.value
  return pageObjects.value.filter((item) =>
    `${item.name} ${item.url_pattern || ''} ${item.description || ''}`.toLowerCase().includes(q),
  )
})
const filteredVisualBaselines = computed(() => {
  const q = normalizedKeyword.value
  if (!q) return visualBaselines.value
  return visualBaselines.value.filter((item) =>
    `${item.name} ${item.page_url || ''} ${item.object_name || ''}`.toLowerCase().includes(q),
  )
})
const filteredStorageStates = computed(() => {
  const q = normalizedKeyword.value
  if (!q) return storageStates.value
  return storageStates.value.filter((item) =>
    `${item.name} ${item.object_name || ''}`.toLowerCase().includes(q),
  )
})
const filteredUploadedFiles = computed(() => {
  const q = normalizedKeyword.value
  if (!q) return uploadedFiles.value
  return uploadedFiles.value.filter((item) =>
    `${item.filename} ${item.object_name || ''}`.toLowerCase().includes(q),
  )
})
const visualBaselineFileList = computed(() =>
  visualBaselineFile.value
    ? [{ uid: 'visual-baseline', name: visualBaselineFile.value.name, status: 'done' as const }]
    : [],
)
const elementColumns = computed(() => [
  { title: t('web_assets.name'), key: 'name', dataIndex: 'name' },
  { title: t('web_assets.page_url'), key: 'page_url', dataIndex: 'page_url', ellipsis: true },
  { title: t('web_assets.locator'), key: 'locator' },
  { title: t('web_assets.version'), key: 'version', dataIndex: 'version', width: 80 },
  { title: t('web_assets.status'), key: 'status', width: 108 },
  { title: t('common.updated_at'), key: 'updated_at', width: 168 },
  { title: t('common.actions'), key: 'actions', width: 170, fixed: 'right' as const },
])
const pageObjectColumns = computed(() => [
  { title: t('web_assets.name'), key: 'name', dataIndex: 'name' },
  { title: t('web_assets.url_pattern'), key: 'url_pattern', dataIndex: 'url_pattern', ellipsis: true },
  { title: t('web_assets.counts'), key: 'counts', width: 160 },
  { title: t('web_assets.version'), key: 'version', dataIndex: 'version', width: 80 },
  { title: t('common.updated_at'), key: 'updated_at', width: 168 },
  { title: t('common.actions'), key: 'actions', width: 130, fixed: 'right' as const },
])
const visualBaselineColumns = computed(() => [
  { title: t('web_assets.preview'), key: 'preview', width: 96 },
  { title: t('web_assets.name'), key: 'name', dataIndex: 'name' },
  { title: t('web_assets.page_url'), key: 'page_url', dataIndex: 'page_url', ellipsis: true },
  { title: t('web_assets.size'), key: 'size', width: 120 },
  { title: t('web_assets.visual_threshold'), key: 'threshold', dataIndex: 'threshold', width: 100 },
  { title: t('web_assets.version'), key: 'version', dataIndex: 'version', width: 80 },
  { title: t('common.updated_at'), key: 'updated_at', width: 168 },
  { title: t('common.actions'), key: 'actions', width: 130, fixed: 'right' as const },
])
const storageStateColumns = computed(() => [
  { title: t('web_assets.name'), key: 'name', dataIndex: 'name' },
  { title: t('web_assets.size'), key: 'size', width: 110 },
  { title: t('common.updated_at'), key: 'updated_at', width: 168 },
  { title: t('common.actions'), key: 'actions', width: 100, fixed: 'right' as const },
])
const uploadedFileColumns = computed(() => [
  { title: t('web_assets.filename'), key: 'filename', dataIndex: 'filename', ellipsis: true },
  { title: t('web_assets.object_key'), key: 'object_name', dataIndex: 'object_name', ellipsis: true },
  { title: t('web_assets.size'), key: 'size', width: 110 },
  { title: t('common.updated_at'), key: 'last_modified', width: 168 },
  { title: t('common.actions'), key: 'actions', width: 150, fixed: 'right' as const },
])

const elementForm = ref({ name: '', page_url: '', locatorText: '{}', fallbackText: '[]', description: '' })
const pageObjectForm = ref({ name: '', url_pattern: '', elementRefsText: '[]', actionsText: '[]', description: '' })
const visualBaselineForm = ref({ name: '', page_url: '', threshold: 0.01, pixel_threshold: 10, ignoreText: '[]' })

const asElement = (record: unknown) => record as WebElementAssetItem
const asPageObject = (record: unknown) => record as WebPageObjectItem
const asVisualBaseline = (record: unknown) => record as WebVisualBaselineItem
const asStorageState = (record: unknown) => record as WebStorageStateItem
const asUploadedFile = (record: unknown) => record as UploadedFileItem

function webAssetsLabel(key: 'name') {
  return t(`web_assets.${key}`)
}

function visualMediaUrl(objectName: string) {
  return `/api/v1/storage/media/${objectName.replace(/^\/+/, '')}`
}

function locatorLabel(locator: Record<string, unknown>) {
  return `${String(locator.strategy || 'locator')}: ${String(locator.value || '')}`
}

function isLongLocator(locator: Record<string, unknown>) {
  const text = locatorLabel(locator)
  return text.includes('\n') || text.length > 48
}

function isLocatorExpanded(id: number) {
  return expandedLocatorIds.value.includes(id)
}

function toggleLocatorExpanded(id: number) {
  if (expandedLocatorIds.value.includes(id)) {
    expandedLocatorIds.value = expandedLocatorIds.value.filter((item) => item !== id)
  } else {
    expandedLocatorIds.value = [...expandedLocatorIds.value, id]
  }
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value)
}

function formatBytes(bytes: number) {
  if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes || 0} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function parseJson<T>(text: string, label: string): T | null {
  try {
    return JSON.parse(text) as T
  } catch {
    message.warning(t('web_assets.invalid_json', { value: label }))
    return null
  }
}

function clearTabErrors() {
  tabErrors.value = {
    elements: '',
    page_objects: '',
    visual_baselines: '',
    storage_states: '',
    uploaded_files: '',
  }
}

function clearAssets() {
  elements.value = []
  pageObjects.value = []
  visualBaselines.value = []
  storageStates.value = []
  uploadedFiles.value = []
  expandedLocatorIds.value = []
  clearTabErrors()
}

function selectFirstProject() {
  const firstId = projects.value[0]?.id
  if (!firstId) return
  selectedProjectId.value = firstId
  void handleProjectChange()
}

async function handleProjectChange() {
  loadSeq += 1
  repairSeq += 1
  keyword.value = ''
  clearAssets()
  resetElementModal()
  resetPageObjectModal()
  resetVisualBaselineModal()
  resetRepairModal()
  await loadAll()
}

async function loadAll() {
  const projectId = selectedProjectId.value
  if (!projectId) {
    loadSeq += 1
    clearAssets()
    return
  }
  const seq = ++loadSeq
  loading.value = true
  clearTabErrors()
  try {
    const [elementsRes, pageObjectsRes, baselinesRes, storageStatesRes, filesRes] = await Promise.allSettled([
      webAssetsApi.listElements(projectId),
      webAssetsApi.listPageObjects(projectId),
      webVisualApi.listBaselines(projectId),
      webAssetsApi.listStorageStates ? webAssetsApi.listStorageStates(projectId) : Promise.resolve([]),
      webFilesApi?.list ? webFilesApi.list(projectId) : Promise.resolve([]),
    ])
    if (seq !== loadSeq || selectedProjectId.value !== projectId) return

    let firstError = ''
    if (elementsRes.status === 'fulfilled') {
      elements.value = elementsRes.value
    } else {
      elements.value = []
      const msg = extractApiError(elementsRes.reason, t('web_assets.load_failed'))
      tabErrors.value.elements = msg
      firstError ||= msg
    }

    if (pageObjectsRes.status === 'fulfilled') {
      pageObjects.value = pageObjectsRes.value
    } else {
      pageObjects.value = []
      const msg = extractApiError(pageObjectsRes.reason, t('web_assets.load_failed'))
      tabErrors.value.page_objects = msg
      firstError ||= msg
    }

    if (baselinesRes.status === 'fulfilled') {
      visualBaselines.value = baselinesRes.value
    } else {
      visualBaselines.value = []
      const msg = extractApiError(baselinesRes.reason, t('web_assets.load_failed'))
      tabErrors.value.visual_baselines = msg
      firstError ||= msg
    }

    if (storageStatesRes.status === 'fulfilled') {
      storageStates.value = storageStatesRes.value
    } else {
      storageStates.value = []
      const msg = extractApiError(storageStatesRes.reason, t('web_assets.load_failed'))
      tabErrors.value.storage_states = msg
      firstError ||= msg
    }

    if (filesRes.status === 'fulfilled') {
      uploadedFiles.value = filesRes.value
    } else {
      uploadedFiles.value = []
      const msg = extractApiError(filesRes.reason, t('web_assets.load_failed'))
      tabErrors.value.uploaded_files = msg
      firstError ||= msg
    }

    if (firstError) {
      message.error(firstError)
    }
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

function applyRequestedTab(value: unknown) {
  const requestedTab = Array.isArray(value) ? value[0] : value
  if (
    requestedTab === 'elements' ||
    requestedTab === 'page_objects' ||
    requestedTab === 'visual_baselines' ||
    requestedTab === 'storage_states' ||
    requestedTab === 'uploaded_files'
  ) {
    activeTab.value = requestedTab
  }
}

async function deleteStorageState(name: string) {
  if (!selectedProjectId.value || !canModify.value) return
  try {
    await webAssetsApi.deleteStorageState(selectedProjectId.value, name)
    message.success(t('web_assets.storage_state_deleted'))
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.delete_failed')))
  }
}

function openRenameFileModal(item: { object_name: string; filename: string }) {
  if (!canModify.value) return
  renameFileForm.value = { object_name: item.object_name, filename: item.filename }
  renameFileModalOpen.value = true
}

async function handleRenameFile() {
  if (!selectedProjectId.value || !canModify.value) return
  const filename = renameFileForm.value.filename.trim()
  if (!filename) {
    message.warning(t('web_assets.filename_required'))
    return
  }
  saving.value = true
  try {
    await webFilesApi.rename(selectedProjectId.value, {
      object_name: renameFileForm.value.object_name,
      filename,
    })
    renameFileModalOpen.value = false
    message.success(t('web_assets.rename_success'))
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.rename_failed')))
  } finally {
    saving.value = false
  }
}

async function deleteUploadedFile(objectName: string) {
  if (!selectedProjectId.value || !canModify.value) return
  try {
    await webFilesApi.delete(selectedProjectId.value, objectName)
    message.success(t('web_assets.file_deleted'))
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.delete_failed')))
  }
}

function resetVisualBaselineModal() {
  visualBaselineModalOpen.value = false
  editingVisualBaseline.value = null
  visualBaselineForm.value = { name: '', page_url: '', threshold: 0.01, pixel_threshold: 10, ignoreText: '[]' }
  visualBaselineFile.value = null
  visualBaselineFromRecorder.value = false
}

function openVisualBaselineCreate() {
  if (!canModify.value) return
  resetVisualBaselineModal()
  visualBaselineModalOpen.value = true
}

function openVisualBaselineEdit(item: WebVisualBaselineItem) {
  if (!canModify.value) return
  resetVisualBaselineModal()
  editingVisualBaseline.value = item
  visualBaselineForm.value = {
    name: item.name,
    page_url: item.page_url || '',
    threshold: item.threshold,
    pixel_threshold: item.pixel_threshold,
    ignoreText: JSON.stringify(item.ignore_regions || [], null, 2),
  }
  visualBaselineModalOpen.value = true
}

function selectVisualBaselineFile(file: File) {
  visualBaselineFile.value = file
  visualBaselineFromRecorder.value = false
  return false
}

function clearVisualBaselineFile() {
  visualBaselineFile.value = null
}

async function saveVisualBaseline() {
  if (!canModify.value || !selectedProjectId.value) return
  if (visualBaselineForm.value.threshold == null || visualBaselineForm.value.pixel_threshold == null) {
    message.warning(t('web_assets.save_failed'))
    return
  }
  const ignoreRegions = parseJson<Array<Record<string, unknown>>>(visualBaselineForm.value.ignoreText, t('web_assets.ignore_regions'))
  if (!ignoreRegions || !Array.isArray(ignoreRegions)) return
  if (editingVisualBaseline.value) {
    saving.value = true
    try {
      await webVisualApi.updateBaseline(editingVisualBaseline.value.id, {
        threshold: visualBaselineForm.value.threshold,
        pixel_threshold: visualBaselineForm.value.pixel_threshold,
        ignore_regions: ignoreRegions,
      })
      resetVisualBaselineModal()
      message.success(t('common.success'))
      await loadAll()
    } catch (error: unknown) {
      message.error(extractApiError(error, t('web_assets.save_failed')))
    } finally {
      saving.value = false
    }
    return
  }
  if (!visualBaselineForm.value.name.trim()) {
    message.warning(t('web_assets.name_required'))
    return
  }
  if (!visualBaselineFile.value) {
    message.warning(t('web_assets.save_failed'))
    return
  }
  saving.value = true
  try {
    await webVisualApi.uploadBaseline(selectedProjectId.value, {
      name: visualBaselineForm.value.name.trim(),
      page_url: visualBaselineForm.value.page_url.trim() || undefined,
      threshold: visualBaselineForm.value.threshold,
      pixel_threshold: visualBaselineForm.value.pixel_threshold,
      ignore_regions: ignoreRegions,
      file: visualBaselineFile.value,
    })
    resetVisualBaselineModal()
    message.success(t('common.success'))
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.save_failed')))
  } finally {
    saving.value = false
  }
}

async function deleteVisualBaseline(id: number) {
  if (!canModify.value) return
  try {
    await webVisualApi.deleteBaseline(id)
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.delete_failed')))
  }
}

function nextGeneratedName(prefix: string, names: string[]) {
  let index = 1
  while (names.includes(`${prefix}_${index}`)) index += 1
  return `${prefix}_${index}`
}

function openRecorder(mode: 'elements' | 'page_object' | 'visual_baseline') {
  if (!selectedProjectId.value || !canModify.value) return
  recorderMode.value = mode
  recorderOpen.value = true
}

function handleRecorderClose() {
  recorderOpen.value = false
  recorderMode.value = null
}

function buildRecordedPageObject(steps: WebRecordingStep[], assetIds: number[]) {
  const aliases = new Map<number, string>()
  const elementRefs: Array<Record<string, unknown>> = []
  let aliasIndex = 1
  const ensureAlias = (assetId: number) => {
    const existing = aliases.get(assetId)
    if (existing) return existing
    const alias = `element_${aliasIndex++}`
    aliases.set(assetId, alias)
    elementRefs.push({ asset_id: assetId, alias })
    return alias
  }

  for (const assetId of assetIds) {
    if (Number.isInteger(assetId) && assetId > 0) ensureAlias(assetId)
  }

  const actions = steps
    .filter((step) => ['goto', 'click', 'fill', 'select', 'press'].includes(step.action))
    .map((step) => {
      const params = { ...step.params }
      const rawAssetId = Number(params.element_asset_id)
      delete params.element_asset_id
      const action: Record<string, unknown> = {
        name: step.name,
        step: step.action,
        params,
      }
      if (Number.isInteger(rawAssetId) && rawAssetId > 0) action.alias = ensureAlias(rawAssetId)
      return action
    })

  const lastGoto = [...steps].reverse().find((step) => step.action === 'goto')
  const url = String(lastGoto?.params.url || '').trim()
  return { elementRefs, actions, url }
}

async function handleRecorded(steps: WebRecordingStep[], assetIds: number[]) {
  if (recorderMode.value === 'elements') {
    await loadAll()
    message.success(t('web_assets.recorded_elements', { count: assetIds.length }))
    return
  }
  if (recorderMode.value !== 'page_object' || !canModify.value) return

  const generated = buildRecordedPageObject(steps, assetIds)
  if (!generated.actions.length) {
    message.warning(t('web_assets.no_recorded_steps'))
    return
  }
  editingPageObject.value = null
  pageObjectFromRecorder.value = true
  pageObjectForm.value = {
    name: nextGeneratedName(t('web_assets.recorded_page_object_prefix'), pageObjects.value.map((item) => item.name)),
    url_pattern: generated.url,
    elementRefsText: JSON.stringify(generated.elementRefs, null, 2),
    actionsText: JSON.stringify(generated.actions, null, 2),
    description: t('web_assets.recorded_page_object_description'),
  }
  pageObjectModalOpen.value = true
}

function handleScreenshotCaptured(file: File, pageUrl: string) {
  if (!canModify.value) return
  editingVisualBaseline.value = null
  visualBaselineFile.value = file
  visualBaselineFromRecorder.value = true
  visualBaselineForm.value = {
    name: nextGeneratedName(t('web_assets.recorded_visual_baseline_prefix'), visualBaselines.value.map((item) => item.name)),
    page_url: pageUrl,
    threshold: 0.01,
    pixel_threshold: 10,
    ignoreText: '[]',
  }
  visualBaselineModalOpen.value = true
}

function resetElementModal() {
  elementModalOpen.value = false
  editingElement.value = null
  elementForm.value = { name: '', page_url: '', locatorText: '{}', fallbackText: '[]', description: '' }
}

function openElementCreate() {
  if (!canModify.value) return
  resetElementModal()
  elementModalOpen.value = true
}

function openElementEdit(item: WebElementAssetItem) {
  if (!canModify.value) return
  editingElement.value = item
  elementForm.value = {
    name: item.name,
    page_url: item.page_url || '',
    locatorText: JSON.stringify(item.locator, null, 2),
    fallbackText: JSON.stringify(item.fallback_locators, null, 2),
    description: item.description || '',
  }
  elementModalOpen.value = true
}

async function saveElement() {
  if (!canModify.value || !selectedProjectId.value) return
  if (!elementForm.value.name.trim()) {
    message.warning(t('web_assets.name_required'))
    return
  }
  const locator = parseJson<Record<string, unknown>>(elementForm.value.locatorText, t('web_assets.locator'))
  const fallback = parseJson<Array<Record<string, unknown>>>(elementForm.value.fallbackText, t('web_assets.fallback_locators'))
  if (!locator || !fallback || !Array.isArray(fallback)) return
  saving.value = true
  try {
    const body = {
      name: elementForm.value.name.trim(),
      page_url: elementForm.value.page_url.trim() || null,
      locator,
      fallback_locators: fallback,
      description: elementForm.value.description.trim() || null,
    }
    if (editingElement.value) await webAssetsApi.updateElement(editingElement.value.id, body)
    else await webAssetsApi.createElement(selectedProjectId.value, body)
    resetElementModal()
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.save_failed')))
  } finally {
    saving.value = false
  }
}

async function deleteElement(id: number) {
  if (!canModify.value) return
  try {
    await webAssetsApi.deleteElement(id)
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.delete_failed')))
  }
}

function resetRepairModal() {
  repairModalOpen.value = false
  repairLoading.value = false
  repairAsset.value = null
  repairCandidates.value = []
  selectedRepairIndex.value = null
}

async function openRepair(item: WebElementAssetItem) {
  if (!canModify.value) return
  const seq = ++repairSeq
  repairAsset.value = item
  repairCandidates.value = []
  selectedRepairIndex.value = null
  repairModalOpen.value = true
  repairLoading.value = true
  try {
    const result = await webAssetsApi.previewElementRepair(item.id)
    if (seq !== repairSeq || !repairModalOpen.value) return
    repairCandidates.value = result.candidates
    selectedRepairIndex.value = result.candidates.length ? 0 : null
  } catch (error: unknown) {
    if (seq !== repairSeq) return
    message.error(extractApiError(error, t('web_assets.repair_failed')))
  } finally {
    if (seq === repairSeq) {
      repairLoading.value = false
    }
  }
}

async function applyRepair() {
  if (!canModify.value || !repairAsset.value || selectedRepairIndex.value == null) return
  const candidate = repairCandidates.value[selectedRepairIndex.value]
  if (!candidate) return
  repairLoading.value = true
  try {
    await webAssetsApi.updateElement(repairAsset.value.id, {
      locator: candidate.locator,
      fallback_locators: repairAsset.value.fallback_locators,
    })
    resetRepairModal()
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.repair_failed')))
  } finally {
    repairLoading.value = false
  }
}

function resetPageObjectModal() {
  pageObjectModalOpen.value = false
  editingPageObject.value = null
  pageObjectFromRecorder.value = false
  pageObjectForm.value = { name: '', url_pattern: '', elementRefsText: '[]', actionsText: '[]', description: '' }
}

function openPageObjectCreate() {
  if (!canModify.value) return
  resetPageObjectModal()
  pageObjectModalOpen.value = true
}

function openPageObjectEdit(item: WebPageObjectItem) {
  if (!canModify.value) return
  editingPageObject.value = item
  pageObjectFromRecorder.value = false
  pageObjectForm.value = {
    name: item.name,
    url_pattern: item.url_pattern || '',
    elementRefsText: JSON.stringify(item.element_refs, null, 2),
    actionsText: JSON.stringify(item.actions, null, 2),
    description: item.description || '',
  }
  pageObjectModalOpen.value = true
}

async function savePageObject() {
  if (!canModify.value || !selectedProjectId.value) return
  if (!pageObjectForm.value.name.trim()) {
    message.warning(t('web_assets.name_required'))
    return
  }
  const refs = parseJson<Array<Record<string, unknown>>>(pageObjectForm.value.elementRefsText, t('web_assets.element_refs'))
  const actions = parseJson<Array<Record<string, unknown>>>(pageObjectForm.value.actionsText, t('web_assets.actions'))
  if (!refs || !actions || !Array.isArray(refs) || !Array.isArray(actions)) return
  saving.value = true
  try {
    const body = {
      name: pageObjectForm.value.name.trim(),
      url_pattern: pageObjectForm.value.url_pattern.trim() || null,
      element_refs: refs,
      actions,
      description: pageObjectForm.value.description.trim() || null,
    }
    if (editingPageObject.value) await webAssetsApi.updatePageObject(editingPageObject.value.id, body)
    else await webAssetsApi.createPageObject(selectedProjectId.value, body)
    message.success(pageObjectFromRecorder.value ? t('web_assets.recorded_page_object') : t('common.success'))
    resetPageObjectModal()
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.save_failed')))
  } finally {
    saving.value = false
  }
}

async function deletePageObject(id: number) {
  if (!canModify.value) return
  try {
    await webAssetsApi.deletePageObject(id)
    await loadAll()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('web_assets.delete_failed')))
  }
}

async function loadProjects() {
  projectsLoading.value = true
  projectLoadError.value = ''
  try {
    projects.value = await projectApi.list()
    selectedProjectId.value = selectAvailableProjectId(projectIdFromQuery(route.query.project_id), projects.value)
    applyRequestedTab(route.query.tab)
    await loadAll()
  } catch (error: unknown) {
    const msg = extractApiError(error, t('web_assets.load_failed'))
    projectLoadError.value = msg
    message.error(msg)
  } finally {
    projectsLoading.value = false
  }
}

onMounted(() => {
  void loadProjects()
})

watch(() => route.query.tab, applyRequestedTab)
</script>

<style scoped>
.web-assets-heading-main {
  min-width: 0;
}
.web-assets-title-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.view-subtitle {
  margin: var(--space-1) 0 0;
  color: var(--c-text-secondary);
  font-size: 13px;
  line-height: 1.5;
  max-width: 68ch;
  overflow-wrap: anywhere;
}
.readonly-badge {
  margin-inline-end: 0;
}
.project-select-dropdown {
  width: 220px;
}
.readonly-alert {
  margin-bottom: var(--space-3);
}
.assets-content {
  min-width: 0;
}
.tab-label {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
}
.tab-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 18px;
  padding-inline: 6px;
  border-radius: var(--radius-full);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  color: var(--c-text-secondary);
  font-size: 11px;
  font-weight: 500;
}
.assets-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
  padding: var(--space-2) var(--space-3);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}
.assets-toolbar-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}
.assets-search {
  width: clamp(190px, 24cqi, 260px);
}
.toolbar-hint {
  color: var(--c-text-secondary);
  font-size: 12px;
  line-height: 1.45;
  margin-left: auto;
  overflow-wrap: anywhere;
}
.assets-state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-6) var(--space-4);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  text-align: center;
}
.assets-state-panel.is-compact {
  margin-top: var(--space-3);
  padding: var(--space-4) var(--space-3);
}
.assets-state-panel.is-error {
  border-color: var(--c-error);
  background: var(--c-error-soft);
}
.assets-state-title {
  color: var(--c-text);
  font-size: 14px;
  font-weight: 600;
}
.assets-state-desc {
  margin: 0;
  color: var(--c-text-secondary);
  font-size: 13px;
  max-width: 56ch;
  overflow-wrap: anywhere;
}
.assets-table {
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  overflow: hidden;
}
.asset-name-text {
  font-weight: 500;
  color: var(--c-text);
}
.muted-cell {
  color: var(--c-text-secondary);
}
.mono {
  font-family: var(--font-mono);
}
.locator-cell {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  max-width: 340px;
}
.locator-text {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-all;
  line-height: 1.45;
  font-size: 12px;
}
.locator-text.is-expanded {
  display: block;
  -webkit-line-clamp: unset;
  overflow: visible;
}
.locator-meta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.locator-toggle-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--c-primary);
  font-size: 12px;
  line-height: 1.2;
  cursor: pointer;
}
.locator-toggle-btn:hover {
  text-decoration: underline;
}
.repair-radio-group,
.repair-radio-list {
  width: 100%;
  margin-top: var(--space-3);
}
.repair-reason {
  color: var(--c-text-secondary);
  font-size: 12px;
}
@container business (max-width: 680px) {
  .project-select-dropdown,
  .assets-search {
    width: 100%;
  }
  .toolbar-hint {
    margin-left: 0;
    width: 100%;
  }
}
</style>

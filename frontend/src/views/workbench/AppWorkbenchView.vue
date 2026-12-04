<template>
  <div class="page-shell app-workbench">
    <header class="app-toolbar">
      <div class="toolbar-left">
        <div class="toolbar-identity">
          <MobileOutlined class="toolbar-icon" />
          <span class="toolbar-name">{{ t('app_workbench.title') }}</span>
        </div>
        <div class="toolbar-project">
          <label class="sr-only">{{ t('app_workbench.project_label') }}</label>
          <a-select
            v-model:value="projectSelectId"
            :options="projectOptions"
            allow-clear
            size="small"
            class="project-select-dropdown"
            :disabled="Boolean(lease)"
            :placeholder="t('app_workbench.project_placeholder')"
            @change="handleProjectChange"
          />
        </div>
        <div class="toolbar-status">
          <a-tooltip :title="isDesktopClient ? `当前桌面客户端已连接本机内置 ADB（在线 ${localDeviceCount} 台设备），点击查看或连接 WiFi 设备` : '点击管理执行节点或连接 WiFi 真机'">
            <button
              type="button"
              class="worker-status-pill"
              :class="{ active: hasLocalEngine || workers.length, offline: !hasLocalEngine && !workers.length }"
              @click="nodeModalOpen = true"
            >
              <span class="live-dot" :class="{ muted: !hasLocalEngine && !workers.length }" />
              <span v-if="isDesktopClient">内置 ADB 就绪 · {{ localDeviceCount }} 台</span>
              <span v-else-if="localMode">{{ t('app_workbench.local_execution') }}</span>
              <span v-else>{{ workers.length ? t('app_workbench.worker_online', { count: workers.length }) : t('app_workbench.worker_offline') }}</span>
              <span class="pill-action-hint">接入 ↗</span>
            </button>
          </a-tooltip>
        </div>
      </div>

      <div class="toolbar-right">
        <div class="inline-telemetry-strip" aria-label="Android workspace summary">
          <span class="telemetry-pill">{{ t('app_workbench.device_label_short') }} <b>{{ onlineDeviceCount }}/{{ devices.length }}</b></span>
          <span class="telemetry-pill">{{ t('app_workbench.case_label_short') }} <b>{{ androidCases.length }}</b><small> ({{ t('app_workbench.ready_count', { count: readyAndroidCaseCount }) }})</small></span>
          <span class="telemetry-pill">APK <b>{{ apks.length }}</b></span>
          <span class="telemetry-pill" :class="{ 'is-active': activeRunCount > 0 }">{{ t('app_workbench.running') }} <b>{{ activeRunCount }}</b></span>
        </div>
        <a-button size="small" class="toolbar-btn" data-test="toggle-device-pool" @click="toggleDevicePool">
          <MobileOutlined /> {{ devicePoolVisible ? t('app_workbench.collapse_device_pool') : t('app_workbench.expand_device_pool') }}
        </a-button>
        <a-button size="small" :loading="loading" class="toolbar-btn" @click="refreshAll">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
        <a-button
          v-if="selectedProjectId"
          size="small"
          class="toolbar-btn"
          @click="historyDrawerOpen = true"
        >
          <HistoryOutlined />
          {{ appDraftCount ? t('recording_history.open_button_with_count', { count: appDraftCount }) : t('recording_history.open_button') }}
        </a-button>
        <a-button
          v-if="selectedProjectId"
          type="primary"
          size="small"
          class="toolbar-btn"
          :disabled="!canModify"
          @click="openCreateCase"
        >
          <PlusOutlined /> {{ t('app_workbench.new_android_case') }}
        </a-button>
        <a-dropdown :trigger="['click']">
          <a-button size="small" class="toolbar-btn">
            <ToolOutlined /> 更多工具 <DownOutlined />
          </a-button>
          <template #overlay>
            <a-menu @click="handleToolbarToolAction">
              <a-menu-item key="node">
                <DesktopOutlined /> 节点与接入模式
              </a-menu-item>
              <a-menu-item key="devices">
                <ToolOutlined /> {{ t('app_workbench.device_management') }}
              </a-menu-item>
              <a-menu-item v-if="selectedProjectId" key="compat">
                <AppstoreOutlined /> {{ t('compat_page_sets.nav_btn') }}
              </a-menu-item>
              <a-menu-item v-if="!localMode" key="ios">
                <MobileOutlined /> {{ t('app_workbench.ios_preview') }}
              </a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
      </div>
    </header>

    <a-alert
      v-if="selectedProjectId && !canModify"
      class="readonly-alert"
      type="info"
      show-icon
      :message="t('app_workbench.readonly_title')"
      :description="t('app_workbench.readonly_description')"
    />
    <a-empty v-if="!selectedProjectId" class="project-empty" :description="t('app_workbench.select_project_hint')" />

    <template v-else>
      <section class="app-workspace" :class="{ 'pool-collapsed': !devicePoolVisible }">
        <!-- 左侧：可收起的设备池与实时控制 -->
        <aside v-show="devicePoolVisible" class="device-panel panel">
          <div class="panel-head">
            <div class="panel-title-row">
              <h2>{{ t('app_workbench.device_pool') }}</h2>
              <div class="panel-head-actions">
                <a-popconfirm
                  v-if="offlineDeviceCount > 0"
                  :disabled="!canManageDevices"
                  title="确定清理所有已离线的设备记录吗？"
                  ok-text="清理"
                  cancel-text="取消"
                  @confirm="purgeOfflineDevices"
                >
                  <a-button size="small" type="link" danger :disabled="!canManageDevices" :loading="purgingOffline" class="purge-offline-btn">
                    清理离线 ({{ offlineDeviceCount }})
                  </a-button>
                </a-popconfirm>
                <a-button size="small" :loading="scanning" :disabled="!canManageDevices" @click="scanDevices">
                  <ReloadOutlined />
                </a-button>
              </div>
            </div>
            <div class="device-filter-bar">
              <a-radio-group v-model:value="deviceFilter" size="small" button-style="solid">
                <a-radio-button value="all">全部 ({{ devices.length }})</a-radio-button>
                <a-radio-button value="online">在线 ({{ onlineDeviceCount }})</a-radio-button>
              </a-radio-group>
            </div>
          </div>

          <div v-if="displayDevices.length" class="device-list">
            <button
              v-for="device in displayDevices"
              :key="device.id"
              type="button"
              class="device-row"
              :class="{
                selected: device.id === selectedDeviceId,
                locked: lease && lease.device_id !== device.id,
                offline: effectiveDeviceStatus(device) === 'offline'
              }"
              @click="selectDevice(device)"
            >
              <span class="device-status-dot" :class="`status-${effectiveDeviceStatus(device)}`" />
              <div class="device-row-main">
                <div class="device-name-row">
                  <strong class="device-title">{{ device.name || device.model || device.serial }}</strong>
                  <span class="device-status-badge" :class="effectiveDeviceStatus(device)">
                    {{ deviceStatusLabel(effectiveDeviceStatus(device)) }}
                  </span>
                </div>
                <div class="device-meta-row">
                  <span class="conn-tag" :class="isWifiDevice(device) ? 'wifi' : 'usb'">
                    {{ isWifiDevice(device) ? 'WiFi' : 'USB' }}
                  </span>
                  <span v-if="device.brand" class="device-brand">{{ device.brand }}</span>
                  <span v-if="device.os_version" class="device-os">v{{ device.os_version }}</span>
                  <span class="device-serial">{{ device.serial }}</span>
                </div>
              </div>
            </button>
          </div>
          <div v-else-if="deviceFilter === 'online' && devices.length > 0" class="device-empty-filter">
            <span>暂无在线设备（共 {{ devices.length }} 台设备处于离线状态）</span>
            <div class="empty-filter-actions">
              <a-button size="small" type="link" @click="deviceFilter = 'all'">查看全部设备</a-button>
              <a-popconfirm
                v-if="offlineDeviceCount > 0"
                :disabled="!canManageDevices"
                title="确定清理所有已离线的设备记录吗？"
                ok-text="清理"
                cancel-text="取消"
                @confirm="purgeOfflineDevices"
              >
                <a-button size="small" type="link" danger :disabled="!canManageDevices" :loading="purgingOffline">一键清理离线设备</a-button>
              </a-popconfirm>
            </div>
          </div>
          <a-empty v-else :description="emptyDeviceDescription" />

          <div v-if="selectedDevice" class="device-focus" :class="{ 'focus-offline': effectiveDeviceStatus(selectedDevice) === 'offline' }">
            <div class="focus-heading">
              <div class="focus-identity">
                <span class="focus-kicker">当前选中设备</span>
                <strong class="focus-name">{{ selectedDevice.name || selectedDevice.model || selectedDevice.serial }}</strong>
              </div>
              <a-tag :color="effectiveDeviceStatus(selectedDevice) === 'online' ? 'green' : effectiveDeviceStatus(selectedDevice) === 'busy' ? 'blue' : 'default'">{{ deviceStatusLabel(effectiveDeviceStatus(selectedDevice)) }}</a-tag>
            </div>
            <div class="device-specs">
              <span>分辨率: {{ selectedDevice.resolution || '—' }}</span>
              <span>API: {{ selectedDevice.sdk_version || '—' }}</span>
              <span>IP: {{ selectedDevice.ip_address || t('app_workbench.local_adb') }}</span>
            </div>

            <div v-if="effectiveDeviceStatus(selectedDevice) === 'offline'" class="offline-guidance">
              <span class="offline-hint">⚠️ 设备已离线。请检查 USB 连线、开启调试授权，或点击重新扫描。</span>
              <div class="offline-actions-row">
                <a-button size="small" :loading="scanning" :disabled="!canManageDevices" class="offline-scan-btn" @click="scanDevices">
                  <ReloadOutlined /> 重新扫描
                </a-button>
                <a-popconfirm
                  :disabled="!canManageDevices"
                  title="确定删除此离线设备记录？删除后可重新接入并扫描发现。"
                  ok-text="删除"
                  cancel-text="取消"
                  @confirm="deleteOfflineDevice(selectedDevice)"
                >
                  <a-button size="small" danger :disabled="!canManageDevices" :loading="deletingDeviceId === selectedDevice.id" class="offline-del-btn">
                    <DeleteOutlined /> 删除记录
                  </a-button>
                </a-popconfirm>
              </div>
            </div>

            <div v-if="lease" class="lease-banner">
              <SafetyCertificateOutlined />
              <span>{{ t('app_workbench.lease_active', { time: formatTime(lease.expires_at) }) }}</span>
            </div>

            <div v-if="effectiveDeviceStatus(selectedDevice) !== 'offline'" class="focus-actions">
              <a-button
                v-if="!lease"
                size="small"
                type="primary"
                :disabled="!canManageDevices"
                :loading="leaseLoading"
                @click="acquireLease"
              >{{ t('app_workbench.reserve') }}</a-button>
              <a-button v-else size="small" danger :disabled="!canManageDevices" :loading="leaseLoading" @click="() => releaseLease()">{{ t('app_workbench.release') }}</a-button>
              <a-button size="small" @click="openPreview">
                <EyeOutlined /> {{ t('app_workbench.preview') }}
              </a-button>
              <a-button v-if="recordedDraftSteps.length && recordedDraftProjectId === selectedProjectId" size="small" :disabled="!canModify" @click="openRecordedDraft">
                {{ t('app_workbench.edit_recorded_draft', { count: recordedDraftSteps.length }) }}
              </a-button>
            </div>
          </div>
        </aside>

        <!-- 右侧：分 Tab 主工作区 -->
        <main class="main-panel panel">
          <div class="workspace-tabs" role="tablist">
            <button type="button" class="tab-btn" :class="{ active: activeTab === 'case' }" @click="switchMainTab('case')">
              <MobileOutlined /> {{ t('app_workbench.android_case') }}
              <span v-if="androidCases.length" class="tab-badge">{{ androidCases.length }}</span>
            </button>
            <button type="button" class="tab-btn" :class="{ active: activeTab === 'mirror' }" data-testid="app-tab-mirror" @click="switchMainTab('mirror')">
              <EyeOutlined /> {{ t('app_workbench.mirror_tab') }}
            </button>
            <button type="button" class="tab-btn" :class="{ active: activeTab === 'special' }" @click="switchMainTab('special')">
              <ThunderboltOutlined /> {{ t('app_workbench.special_task') }}
              <span v-if="specialTasks.length" class="tab-badge">{{ specialTasks.length }}</span>
            </button>
            <button type="button" class="tab-btn" :class="{ active: activeTab === 'agent' }" @click="switchMainTab('agent')">
              <RobotOutlined /> {{ t('app_workbench.ai_explore') }}
            </button>
            <button type="button" class="tab-btn" :class="{ active: activeTab === 'activity' }" @click="switchMainTab('activity')">
              <HistoryOutlined /> {{ t('app_workbench.activity_title') }}
              <span v-if="recentActivities.length" class="tab-badge">{{ recentActivities.length }}</span>
            </button>
            <button type="button" class="tab-btn" :class="{ active: activeTab === 'assets' }" @click="switchMainTab('assets')">
              <AndroidOutlined /> {{ t('app_workbench.asset_title') }}
              <span v-if="apks.length" class="tab-badge">{{ apks.length }}</span>
            </button>
          </div>

          <!-- Tab 1: 高密度 Android 用例列表与快捷调度 -->
          <div v-show="activeTab === 'case'" class="tab-pane case-tab-pane">
            <div v-if="!androidCases.length && !loading" class="case-empty-card empty-guide-hero">
              <div class="empty-card-content">
                <MobileOutlined class="empty-card-icon" />
                <div class="empty-card-text">
                  <strong>{{ t('app_workbench.no_cases_title') }}</strong>
                  <p>当前项目暂无 Android 测试用例，你可以直接新建用例或在左侧连接设备投屏录制。</p>
                </div>
              </div>
              <a-button
                type="primary"
                size="small"
                :disabled="!canModify"
                @click="openCreateCase"
              >
                <PlusOutlined /> {{ t('app_workbench.create_first_case') }}
              </a-button>
            </div>

            <div v-else class="dense-case-workspace">
              <div class="dense-case-toolbar">
                <div class="dense-toolbar-left">
                  <input
                    v-model="caseSearchKeyword"
                    type="search"
                    class="dense-search-input"
                    placeholder="搜索 Android 用例名称或编号..."
                  />
                  <span class="target-device-chip" :class="{ 'is-offline': !selectedDevice || effectiveDeviceStatus(selectedDevice) === 'offline' }">
                    目标设备:
                    <template v-if="selectedDevice">
                      <b>{{ selectedDevice.name || selectedDevice.model || selectedDevice.serial }}</b>
                      ({{ deviceStatusLabel(effectiveDeviceStatus(selectedDevice)) }})
                    </template>
                    <template v-else>未选中（请在左侧设备池点选）</template>
                  </span>
                </div>
                <div class="dense-toolbar-right">
                  <a-button type="link" size="small" class="quick-create-btn" @click="openAndroidCases">
                    {{ t('app_workbench.manage_cases') }}
                  </a-button>
                  <a-button
                    v-if="selectedProjectId"
                    type="primary"
                    size="small"
                    :disabled="!canModify"
                    @click="openCreateCase"
                  >
                    <PlusOutlined /> 新建用例
                  </a-button>
                </div>
              </div>

              <div class="dense-table-scroll">
                <table class="atp-dense-table">
                  <thead>
                    <tr>
                      <th>用例名称</th>
                      <th style="width: 110px">编号</th>
                      <th style="width: 112px">分级</th>
                      <th style="width: 96px">可执行状态</th>
                      <th style="width: 148px; text-align: right">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="c in filteredAndroidCases"
                      :key="c.id"
                      class="dense-case-row"
                      :class="{ 'is-selected': selectedCaseId === c.id }"
                      @click="selectedCaseId = c.id"
                    >
                      <td class="col-name" :title="c.name">
                        <span class="dense-name-text">{{ c.name }}</span>
                      </td>
                      <td><code class="dense-code">{{ c.case_code }}</code></td>
                      <td>
                        <a-tag size="small">{{ c.priority }}</a-tag>
                        <span class="dense-level">{{ t(`case.levels.${c.case_level}`) }}</span>
                      </td>
                      <td>
                        <a-tag :color="c.is_ready_for_execution ? 'green' : 'orange'" size="small">
                          {{ c.is_ready_for_execution ? t('app_workbench.ready') : t('app_workbench.not_ready') }}
                        </a-tag>
                      </td>
                      <td style="text-align: right">
                        <div class="dense-row-actions" @click.stop>
                          <a-button
                            type="link"
                            size="small"
                            :disabled="!canModify || !selectedDevice || effectiveDeviceStatus(selectedDevice) !== 'online' || !c.is_ready_for_execution || Boolean(lease) || runLoading"
                            @click="runAndroidCaseById(c.id)"
                          >
                            运行
                          </a-button>
                          <a-button
                            type="link"
                            size="small"
                            :disabled="!canModify"
                            @click="openEditCaseById(c.id)"
                          >
                            编排步骤
                          </a-button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
                <div v-if="!filteredAndroidCases.length" class="empty-inline-box">
                  <span>没有匹配 “{{ caseSearchKeyword }}” 的 Android 用例</span>
                </div>
              </div>

              <div v-if="selectedAndroidCase" class="selected-case-footer-bar">
                <div class="footer-case-info">
                  <strong>{{ selectedAndroidCase.name }}</strong>
                  <code>{{ selectedAndroidCase.case_code }}</code>
                  <span>{{ selectedAndroidCase.script_status === 'generated' ? t('app_workbench.script_generated') : t('app_workbench.script_missing') }}</span>
                </div>
                <div class="footer-case-actions">
                  <a-tooltip :title="runAndroidCaseDisabledReason">
                    <a-button type="primary" size="small" :disabled="!canRunAndroidCase" :loading="runLoading" @click="runAndroidCase">
                      <PlayCircleOutlined /> {{ t('app_workbench.run_case') }}
                    </a-button>
                  </a-tooltip>
                  <a-button size="small" :disabled="!canModify" @click="openEditCase">
                    <EditOutlined /> {{ t('app_workbench.edit_case') }}
                  </a-button>
                </div>
              </div>
            </div>
          </div>

          <!-- Tab 2: 专项任务 -->
          <div v-show="activeTab === 'special'" class="tab-pane">
            <div class="runner-card">
              <div v-if="!specialTasks.length && !loading" class="case-empty-card empty-guide-hero">
                <div class="empty-card-content">
                  <ThunderboltOutlined class="empty-card-icon" />
                  <div class="empty-card-text">
                    <strong>当前项目暂无专项任务</strong>
                    <p>专项任务支持随机 Monkey 压力测试、启动流畅度分析与长时间稳定性测试。</p>
                  </div>
                </div>
                <a-button
                  type="primary"
                  size="small"
                  :disabled="!canModify"
                  @click="openSpecialTasks"
                >
                  <PlusOutlined /> 新建专项任务
                </a-button>
              </div>

              <div v-else class="launch-form">
                <div class="form-header-row">
                  <label>{{ t('app_workbench.task_label') }}</label>
                  <a-button type="link" size="small" class="quick-create-btn" @click="openSpecialTasks">
                    {{ t('app_workbench.manage_tasks') }}
                  </a-button>
                </div>
                <a-select
                  v-model:value="selectedSpecialTaskId"
                  :options="specialTaskOptions"
                  allow-clear
                  :placeholder="t('app_workbench.task_placeholder')"
                  :loading="loading"
                />
                <div class="launch-two-col">
                  <div>
                    <label>{{ t('app_workbench.target_device') }}</label>
                    <a-select v-model:value="launchDeviceSelectId" :options="onlineDeviceOptions" allow-clear :placeholder="t('app_workbench.device_placeholder')" />
                  </div>
                  <div>
                    <label>{{ t('app_workbench.override_apk') }}</label>
                    <a-select v-model:value="selectedApkId" :options="apkOptions" allow-clear :placeholder="t('app_workbench.apk_placeholder')" />
                  </div>
                </div>
                <div v-if="selectedSpecialTask" class="selection-card">
                  <div class="selection-title">
                    <strong>{{ selectedSpecialTask.name }}</strong>
                    <a-tag :color="taskTypeColor(selectedSpecialTask.task_type)">{{ taskTypeLabel(selectedSpecialTask.task_type) }}</a-tag>
                  </div>
                  <div class="selection-meta">
                    <span>{{ sourceTypeLabel(selectedSpecialTask.source_type) }}</span>
                    <span>{{ deviceScopeLabel(selectedSpecialTask.device_scope_type) }}</span>
                    <span>{{ selectedSpecialTask.config_json.capture_replay ? t('app_workbench.replay_enabled') : t('app_workbench.replay_disabled') }}</span>
                  </div>
                </div>
                <div class="launch-actions">
                  <a-tooltip :title="runSpecialTaskDisabledReason">
                    <a-button type="primary" :disabled="!canRunSpecialTask" :loading="runLoading" @click="runSpecialTask">
                      <PlayCircleOutlined /> {{ t('app_workbench.run_special') }}
                    </a-button>
                  </a-tooltip>
                </div>
              </div>
            </div>
          </div>

          <!-- Tab 3: AI 探索 -->
          <div v-show="activeTab === 'agent'" class="tab-pane">
            <AndroidAgentPanel
              :project-id="selectedProjectId"
              :devices="devices"
              :modules="agentModuleOptions"
              :apks="apks"
              :can-modify="canModify"
            />
          </div>

          <!-- Tab 4: 最近执行记录 -->
          <div v-show="activeTab === 'activity'" class="tab-pane">
            <div class="sub-deck-card" style="height: 100%; overflow-y: auto">
              <div class="sub-deck-head">
                <span class="sub-deck-title"><HistoryOutlined /> {{ t('app_workbench.activity_title') }}</span>
                <a-button type="link" size="small" @click="openSpecialReports">{{ t('app_workbench.view_all_runs') }}</a-button>
              </div>
              <div v-if="recentActivities.length" class="activity-list">
                <button v-for="activity in recentActivities" :key="activity.key" type="button" class="activity-row" @click="openActivity(activity)">
                  <span class="activity-mark" :class="`activity-${activity.kind}`"><MobileOutlined v-if="activity.kind === 'case'" /><ThunderboltOutlined v-else /></span>
                  <span class="activity-main">
                    <strong>{{ activity.name }}</strong>
                    <small>{{ activity.device || t('app_workbench.device_unassigned') }} · {{ formatTime(activity.created_at) }}</small>
                  </span>
                  <span class="activity-status" :class="`activity-status-${activity.status}`">{{ runStatusLabel(activity.status) }}</span>
                </button>
              </div>
              <div v-else class="empty-inline-box">
                <HistoryOutlined class="empty-inline-icon" />
                <span class="empty-inline-hint">暂无运行记录，执行用例或专项任务后将在此展示</span>
              </div>
            </div>
          </div>

          <!-- Tab 5: APK 与兼容 -->
          <div v-show="activeTab === 'assets'" class="tab-pane">
            <div class="sub-deck-card" style="height: 100%; overflow-y: auto">
              <div class="sub-deck-head">
                <span class="sub-deck-title"><AndroidOutlined /> {{ t('app_workbench.asset_title') }}</span>
                <a-button type="link" size="small" @click="openApks">{{ t('app_workbench.manage_apks') }}</a-button>
              </div>
              <div v-if="apks.length" class="apk-list">
                <div v-for="apk in apks" :key="apk.id" class="apk-row">
                  <span class="apk-mark"><AndroidOutlined /></span>
                  <span class="apk-main">
                    <strong>{{ apk.package_name || apk.filename }}</strong>
                    <small>{{ apk.version_name ? `v${apk.version_name}` : t('app_workbench.version_unknown') }} · {{ formatSize(apk.file_size) }}</small>
                  </span>
                  <span class="apk-code">#{{ apk.id }}</span>
                </div>
              </div>
              <div v-else class="empty-inline-box">
                <AndroidOutlined class="empty-inline-icon" />
                <div class="empty-inline-text">
                  <span class="empty-inline-hint">当前项目暂无 APK 资产</span>
                  <a-button type="link" size="small" class="empty-inline-link" @click="openApks">+ 上传应用安装包</a-button>
                </div>
              </div>
              <div v-if="deviceFamilies.length" class="compatibility-strip">
                <div class="strip-label"><AppstoreOutlined /> {{ t('app_workbench.compatibility_title') }}</div>
                <span v-for="family in deviceFamilies" :key="family" class="compatibility-chip">{{ family }}</span>
              </div>
            </div>
          </div>
          <!-- Tab 6: 内嵌式真机操控台（仿 AutoDroid DeviceStage，无遮罩弹窗） -->
          <div v-show="activeTab === 'mirror'" class="tab-pane mirror-tab-pane">
            <DeviceMirrorStage
              :open="Boolean(selectedProjectId && activeTab === 'mirror' && selectedDevice)"
              :device="selectedDevice"
              :project-id="selectedProjectId"
              :can-modify="canModify"
              :lease-token="lease?.lease_token"
              recordable
              @recorded="handleMirrorRecorded"
              @draft-captured="handleMirrorDraftCaptured"
              @popout="handleMirrorPopout"
            />
          </div>
        </main>
      </section>
    </template>

    <AndroidCaseDrawer
      :open="caseDrawerOpen"
      :module-id="defaultModuleId"
      :project-id="selectedProjectId"
      :edit-case="editingCase"
      :initial-steps="usingRecordedDraft ? recordedDraftSteps : null"
      :initial-device-serial="usingRecordedDraft ? recordedDeviceSerial : null"
      :recording-record-id="usingRecordedDraft ? activeRecordingRecordId : null"
      :external-lease-token="lease?.lease_token ?? null"
      :external-lease-device-id="lease?.device_id ?? null"
      @close="closeCaseDrawer"
      @saved="handleCaseSaved"
    />
    <RecordingHistoryDrawer
      v-model:open="historyDrawerOpen"
      :project-id="selectedProjectId"
      kind="android"
      mode="manage"
      :can-modify="canModify"
      @restore="handleRestoreFromHistory"
      @open-case="openCaseById"
      @loaded="syncRecordingRecords"
      @deleted="handleRecordDeleted"
    />

    <!-- Android 执行节点管理与快速接入助手 Modal -->
    <a-modal
      v-model:open="nodeModalOpen"
      title="Android 执行节点管理与接入助手"
      width="680px"
      :footer="null"
      destroy-on-close
    >
      <div class="node-modal-content">
        <a-tabs v-model:activeKey="nodeModalTab">
          <!-- Tab 0: 桌面端内置引擎（仅 Electron 客户端显示） -->
          <a-tab-pane v-if="isDesktopClient" key="desktop" tab="桌面端内置引擎">
            <div class="mode-summary-banner">
              <div class="mode-icon-wrap">
                <DesktopOutlined class="mode-icon" />
              </div>
              <div class="mode-info">
                <strong>桌面客户端本地直连模式</strong>
                <p>当前客户端已内置 ADB 与本地执行网关，插入本机 USB 真机即可直接投屏、录制并执行用例，无需额外启动命令行 Worker。</p>
              </div>
              <a-tag :color="localDeviceCount > 0 ? 'green' : 'blue'">
                {{ localDeviceCount > 0 ? `${localDeviceCount} 台本机设备在线` : '内置 ADB 就绪' }}
              </a-tag>
            </div>
            <div class="quick-action-row">
              <a-button type="primary" :loading="clientSyncing" @click="syncDesktopDevices">
                <ReloadOutlined /> 立即同步本机设备
              </a-button>
              <a-button @click="refreshWorkers">
                <ReloadOutlined /> 刷新远程节点
              </a-button>
            </div>
          </a-tab-pane>

          <!-- Tab 1: Windows 本地 Worker 快速接入 -->
          <a-tab-pane v-if="!localMode && !isDesktopClient" key="worker" tab="Windows Worker 本地接入">
            <div class="mode-summary-banner">
              <div class="mode-icon-wrap">
                <DesktopOutlined class="mode-icon" />
              </div>
              <div class="mode-info">
                <strong>Windows 本地真机节点模式</strong>
                <p>将测试手机插在您当前的 Windows 办公电脑上，通过运行本地 Worker 将手机接入云端平台调度。</p>
              </div>
              <a-tag :color="workers.length ? 'green' : 'orange'">
                {{ workers.length ? `${workers.length} 个节点在线` : '等待心跳中' }}
              </a-tag>
            </div>

            <!-- 在线 Worker 列表 -->
            <div v-if="workers.length" class="worker-online-card">
              <div class="worker-online-title">已就绪的执行节点：</div>
              <div v-for="w in workers" :key="w.worker_id" class="worker-node-item">
                <div class="worker-node-header">
                  <strong>{{ w.worker_id }}</strong>
                  <span class="node-host">{{ w.hostname || 'Windows' }} (PID: {{ w.pid || '—' }})</span>
                </div>
                <div class="worker-node-meta">
                  <span>队列: {{ (w.queues || []).join(', ') || 'android' }}</span>
                  <span>心跳时间: {{ formatTime(new Date(w.updated_at * 1000).toISOString()) }}</span>
                </div>
              </div>
            </div>

            <!-- 极简启动方式 -->
            <div class="quick-launch-section">
              <div class="quick-action-row" style="margin-bottom: 12px">
                <a-radio-group v-model:value="workerScriptPlatform" size="small" data-test="worker-platform-switch">
                  <a-radio-button value="windows">Windows</a-radio-button>
                  <a-radio-button value="unix">macOS / Linux</a-radio-button>
                </a-radio-group>
              </div>
              <div class="quick-step-title">
                {{ workerScriptPlatform === 'windows' ? t('app_workbench.worker_quick_title_windows') : t('app_workbench.worker_quick_title_unix') }}
              </div>
              <p v-if="workerScriptPlatform === 'windows'" class="quick-step-desc">
                {{ t('app_workbench.worker_quick_desc_windows') }}
              </p>
              <p v-else class="quick-step-desc">
                {{ t('app_workbench.worker_quick_desc_unix') }}
              </p>
              <div class="quick-action-row">
                <a-button v-if="workerScriptPlatform === 'windows'" type="primary" data-test="download-start-worker-bat" @click="downloadStartWorkerBat">
                  <DownloadOutlined /> {{ t('app_workbench.download_worker_bat') }}
                </a-button>
                <a-button v-else type="primary" data-test="download-start-worker-command" @click="downloadStartWorkerCommand">
                  <DownloadOutlined /> {{ t('app_workbench.download_worker_command') }}
                </a-button>
                <a-button @click="refreshWorkers">
                  <ReloadOutlined /> {{ t('app_workbench.refresh_worker_heartbeat') }}
                </a-button>
              </div>

              <div class="quick-step-title" style="margin-top: 18px;">
                {{ workerScriptPlatform === 'windows' ? t('app_workbench.worker_cmd_title_windows') : t('app_workbench.worker_cmd_title_unix') }}
              </div>
              <p class="quick-step-desc">
                {{ workerScriptPlatform === 'windows' ? t('app_workbench.worker_cmd_desc_windows') : t('app_workbench.worker_cmd_desc_unix') }}
              </p>
              <div class="code-box">
                <code>{{ workerStartCommand }}</code>
                <a-button size="small" type="link" @click="copyWorkerCommand(workerStartCommand)">
                  <CopyOutlined /> {{ t('app_workbench.copy') }}
                </a-button>
              </div>

              <div class="worker-ops-row">
                <span>{{ t('app_workbench.worker_ops') }}</span>
                <a-button size="small" type="dashed" @click="copyWorkerCommand(workerStatusCommand)">{{ t('app_workbench.copy_status') }}</a-button>
                <a-button size="small" type="dashed" @click="copyWorkerCommand(workerDoctorCommand)">{{ t('app_workbench.copy_doctor') }}</a-button>
                <a-button size="small" type="dashed" danger @click="copyWorkerCommand(workerDownCommand)">{{ t('app_workbench.copy_stop') }}</a-button>
              </div>
            </div>
          </a-tab-pane>

          <!-- Tab 2: 云端/局域网直连模式 (WiFi ADB) -->
          <a-tab-pane key="direct" tab="云端直连 / WiFi 真机模式">
            <div class="mode-summary-banner">
              <div class="mode-icon-wrap wifi">
                <WifiOutlined class="mode-icon" />
              </div>
              <div class="mode-info">
                <strong>局域网 WiFi / 服务端直连模式</strong>
                <p>测试机与云端在同一局域网（开启 <code>adb tcpip 5555</code>），或者直接物理插在云端服务器机房，由服务器自主调度，<strong>完全不需要本地 Windows 电脑常驻开机</strong>。</p>
              </div>
            </div>

            <div class="wifi-connect-box">
              <div class="quick-step-title">快速接入 WiFi 局域网真机</div>
              <p class="quick-step-desc">确保手机与云端服务器网络互通并开启了网络调试，在此输入手机 IP 地址即可建立直连：</p>
              <div class="wifi-input-row">
                <a-select
                  v-if="!localMode && workers.length"
                  v-model:value="wifiWorkerId"
                  placeholder="选择执行节点"
                  allow-clear
                  style="width: 170px;"
                >
                  <a-select-option v-for="w in workers" :key="w.worker_id" :value="w.worker_id">
                    {{ w.hostname || w.worker_id }}
                  </a-select-option>
                </a-select>
                <a-input v-model:value="wifiHostInput" placeholder="输入手机局域网 IP" style="flex: 2;" />
                <a-input-number v-model:value="wifiPortInput" :min="1024" :max="65535" placeholder="端口 5555" style="width: 100px;" />
                <a-button type="primary" :loading="connectingWifi" :disabled="!canManageDevices" @click="quickConnectWifiDevice">
                  连接 WiFi 设备
                </a-button>
              </div>
              <div class="wifi-tip">
                💡 手机开启 WiFi 调试步骤：插线执行 <code>adb tcpip 5555</code>，拔线并在上方输入手机 WLAN 的 IP 地址点击连接。
              </div>
            </div>
          </a-tab-pane>
        </a-tabs>
      </div>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { message } from 'ant-design-vue'
import {
  AndroidOutlined,
  AppstoreOutlined,
  CopyOutlined,
  DeleteOutlined,
  DesktopOutlined,
  DownOutlined,
  DownloadOutlined,
  EditOutlined,
  EyeOutlined,
  HistoryOutlined,
  MobileOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
  RobotOutlined,
  SafetyCertificateOutlined,
  ThunderboltOutlined,
  ToolOutlined,
  WifiOutlined,
} from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import {
  apkApi,
  caseApi,
  deviceApi,
  mobileSpecialApi,
  projectApi,
  recordingRecordApi,
  runApi,
  type ApkItem,
  type AndroidWorkerItem,
  type CaseDetailItem,
  type CaseSummaryItem,
  type CaseType,
  type DeviceItem,
  type DeviceLeaseItem,
  type MobileSpecialRunItem,
  type MobileSpecialTaskItem,
  type ModuleTreeItem,
  type ProjectItem,
  type RecordingRecordItem,
  type RecordingSource,
  type RunDetailItem,
  type TaskType,
} from '@/api'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { canEditProjectAssets, canEditProjectByRole } from '@/utils/permissions'
import {
  clearLocalRecordingDraft,
  loadLocalRecordingDraft,
  saveLocalRecordingDraft,
} from '@/utils/recordingDraft'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { getRuntimeMode } from '@/runtimeMode'
import { useClientApp } from '@/composables/useClientApp'
import DeviceMirrorStage from '@/views/device/components/DeviceMirrorStage.vue'
import AndroidCaseDrawer from '@/views/case/AndroidCaseDrawer.vue'
import AndroidAgentPanel from '@/views/workbench/AndroidAgentPanel.vue'
import RecordingHistoryDrawer from '@/components/common/RecordingHistoryDrawer.vue'
import type { AndroidRecordedStepDraft } from '@/utils/androidRecording'
import { subscribeMirrorSyncEvent } from '@/utils/mirrorSync'

type LaunchMode = 'case' | 'special'
const localMode = getRuntimeMode()?.mode === 'local'
const {
  isClientMode: isDesktopClient,
  isLocalDevice,
  localDeviceCount,
  clientSyncing,
  syncLocalDevicesNow,
  refreshClientInfo,
} = useClientApp()
const hasLocalEngine = computed(() => localMode || isDesktopClient.value)
const emptyDeviceDescription = computed(() => {
  if (isDesktopClient.value) {
    return '暂无本机 ADB 设备，请通过 USB 连接手机并开启调试授权，或点击右上角扫描 / 接入 WiFi 设备'
  }
  return t(localMode ? 'app_workbench.no_devices_local' : 'app_workbench.no_devices')
})

const recordingRecords = ref<RecordingRecordItem[]>([])
const historyDrawerOpen = ref(false)
const activeRecordingRecordId = ref<number | null>(null)
const appDraftCount = computed(() => {
  const serverDrafts = recordingRecords.value.filter((item) => item.status === 'draft' && item.steps_count > 0).length
  if (serverDrafts > 0) return serverDrafts
  return recordedDraftSteps.value.length > 0 && recordedDraftProjectId.value === selectedProjectId.value ? 1 : 0
})
type SelectOption<T extends string | number> = { label: string; value: T }
type ActivityItem = {
  key: string
  kind: 'case' | 'special'
  id: number
  name: string
  status: string
  device?: string | null
  created_at: string
}

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const projects = ref<ProjectItem[]>([])
const selectedProjectId = ref<number | null>(positiveInt(route.query.project_id))
const projectSelectId = computed<number | undefined>({
  get: () => selectedProjectId.value ?? undefined,
  set: (value) => { selectedProjectId.value = positiveInt(value) },
})
const devices = ref<DeviceItem[]>([])
const workers = ref<AndroidWorkerItem[]>([])
const apks = ref<ApkItem[]>([])
const androidCases = ref<CaseSummaryItem[]>([])
const specialTasks = ref<MobileSpecialTaskItem[]>([])
const specialRuns = ref<MobileSpecialRunItem[]>([])
const androidRuns = ref<RunDetailItem[]>([])
const selectedDeviceId = ref<number | null>(null)
const deviceFilter = ref<'all' | 'online'>('all')
function effectiveDeviceStatus(device: DeviceItem): DeviceItem['status'] {
  if (device.status === 'offline' && isDesktopClient.value && isLocalDevice(device)) {
    return 'online'
  }
  return device.status
}

const displayDevices = computed(() => {
  if (deviceFilter.value === 'online') {
    return devices.value.filter((d) => effectiveDeviceStatus(d) !== 'offline')
  }
  return devices.value
})
const launchDeviceId = ref<number | null>(null)
const launchDeviceSelectId = computed<number | undefined>({
  get: () => launchDeviceId.value ?? undefined,
  set: (value) => { launchDeviceId.value = positiveInt(value) },
})
const selectedCaseId = ref<number | undefined>(undefined)
const caseSearchKeyword = ref('')
const devicePoolVisible = ref<boolean>(
  typeof window === 'undefined' ? true : window.localStorage?.getItem('atp.appWorkbench.devicePoolVisible') !== '0',
)
function toggleDevicePool() {
  devicePoolVisible.value = !devicePoolVisible.value
  try {
    window.localStorage?.setItem('atp.appWorkbench.devicePoolVisible', devicePoolVisible.value ? '1' : '0')
  } catch {
    // ignore storage errors
  }
}
const filteredAndroidCases = computed(() => {
  const kw = caseSearchKeyword.value.trim().toLowerCase()
  if (!kw) return androidCases.value
  return androidCases.value.filter(
    (c) => c.name.toLowerCase().includes(kw) || c.case_code.toLowerCase().includes(kw),
  )
})
const selectedSpecialTaskId = ref<number | undefined>(undefined)
const selectedApkId = ref<number | undefined>(undefined)
const activeTab = ref<'case' | 'mirror' | 'special' | 'agent' | 'activity' | 'assets'>('case')
const launchMode = ref<LaunchMode>('case')

function switchMainTab(tab: 'case' | 'mirror' | 'special' | 'agent' | 'activity' | 'assets') {
  activeTab.value = tab
  if (tab === 'case' || tab === 'special') {
    launchMode.value = tab
  }
}
const loading = ref(false)
const scanning = ref(false)
const runLoading = ref(false)
const leaseLoading = ref(false)
const lease = ref<DeviceLeaseItem | null>(null)
const previewOpen = computed({
  get: () => activeTab.value === 'mirror',
  set: (val: boolean) => {
    activeTab.value = val ? 'mirror' : 'case'
  },
})
const caseDrawerOpen = ref(false)
const editingCase = ref<CaseDetailItem | { id: number } | null>(null)
const recordedDraftSteps = ref<AndroidRecordedStepDraft[]>([])
const recordedDeviceSerial = ref<string | null>(null)
const recordedDraftProjectId = ref<number | null>(null)
const usingRecordedDraft = ref(false)
const projectModules = ref<ModuleTreeItem[]>([])
const defaultModuleId = computed<number | null>(() => projectModules.value[0]?.id ?? null)
// Agent 草稿保存正式用例时需要显式指定模块归属，这里把模块树摊平成选择项
const agentModuleOptions = computed(() => {
  const flatten = (nodes: ModuleTreeItem[], prefix = ''): ModuleTreeItem[] =>
    nodes.flatMap((node) => [
      { ...node, name: prefix ? prefix + node.name : node.name },
      ...flatten(node.children ?? [], (prefix ? prefix : '') + node.name + ' / '),
    ])
  return flatten(projectModules.value)
})
let leaseHeartbeatTimer: number | null = null
let projectSequence = 0
let projectDataSequence = 0

const projectOptions = computed<SelectOption<number>[]>(() => projects.value.map((project) => ({ label: project.name, value: project.id })))
const selectedProject = computed(() => projects.value.find((project) => project.id === selectedProjectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, selectedProject.value?.current_user_role))
const canManageDevices = computed(() => canEditProjectAssets(auth.user?.role))
const selectedDevice = computed(() => devices.value.find((device) => device.id === selectedDeviceId.value) || null)
const selectedAndroidCase = computed(() => androidCases.value.find((item) => item.id === selectedCaseId.value) || null)
const selectedSpecialTask = computed(() => specialTasks.value.find((task) => task.id === selectedSpecialTaskId.value) || null)
const selectedApk = computed(() => apks.value.find((apk) => apk.id === selectedApkId.value) || null)
const onlineDevices = computed(() => devices.value.filter((device) => effectiveDeviceStatus(device) !== 'offline'))
const onlineDeviceCount = computed(() => onlineDevices.value.length)
const offlineDeviceCount = computed(() => devices.value.filter((device) => effectiveDeviceStatus(device) === 'offline').length)
const deletingDeviceId = ref<number | null>(null)
const purgingOffline = ref(false)

const nodeModalOpen = ref(false)
const nodeModalTab = ref<'desktop' | 'worker' | 'direct'>(isDesktopClient.value ? 'desktop' : (localMode ? 'direct' : 'worker'))
const workerScriptPlatform = ref<'windows' | 'unix'>(
  typeof navigator !== 'undefined' && /mac|linux/i.test(`${navigator.platform || ''} ${navigator.userAgent || ''}`) && !/windows/i.test(navigator.userAgent || '')
    ? 'unix'
    : 'windows',
)
const workerStartCommand = computed(() =>
  workerScriptPlatform.value === 'windows'
    ? 'powershell -ExecutionPolicy Bypass -File .\\scripts\\windows-android-worker.ps1 -Action up'
    : 'bash ./scripts/unix-android-worker.sh up',
)
const workerStatusCommand = computed(() =>
  workerScriptPlatform.value === 'windows'
    ? '.\\scripts\\windows-android-worker.ps1 -Action status'
    : 'bash ./scripts/unix-android-worker.sh status',
)
const workerDoctorCommand = computed(() =>
  workerScriptPlatform.value === 'windows'
    ? '.\\scripts\\windows-android-worker.ps1 -Action doctor'
    : 'bash ./scripts/unix-android-worker.sh doctor',
)
const workerDownCommand = computed(() =>
  workerScriptPlatform.value === 'windows'
    ? '.\\scripts\\windows-android-worker.ps1 -Action down'
    : 'bash ./scripts/unix-android-worker.sh down',
)
const wifiHostInput = ref('')
const wifiWorkerId = ref<string | undefined>(undefined)
const wifiPortInput = ref(5555)
const connectingWifi = ref(false)
let workbenchUnmounted = false

function isWifiDevice(device: DeviceItem): boolean {
  return Boolean(device.ip_address || (device.serial && device.serial.includes(':')))
}

function buildStartWorkerBatContent(): string {
  const lines = [
    '@echo off',
    'setlocal',
    'title ATP - Windows Android Worker Launcher',
    'echo ========================================================',
    'echo   ATP Windows Android Worker Launcher',
    'echo ========================================================',
    'echo.',
    'cd /d "%~dp0"',
    'if not exist "scripts\\windows-android-worker.ps1" (',
    '  if exist "..\\scripts\\windows-android-worker.ps1" (',
    '    cd ..',
    '  )',
    ')',
    'if not exist "scripts\\windows-android-worker.ps1" (',
    '  echo [ERROR] scripts\\windows-android-worker.ps1 not found.',
    '  echo Please place start-worker.bat in the ATP project root directory and try again.',
    '  pause',
    '  exit /b 1',
    ')',
    'echo [OK] Found scripts\\windows-android-worker.ps1, starting Worker...',
    'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\\windows-android-worker.ps1" -Action up',
    'set "EXIT_CODE=%ERRORLEVEL%"',
    'if %EXIT_CODE% NEQ 0 (',
    '  echo.',
    '  echo [ERROR] Worker failed to start ^(exit code %EXIT_CODE%^).',
    '  pause',
    '  exit /b %EXIT_CODE%',
    ')',
    'echo.',
    'echo Worker start command finished. Refresh the ATP web workbench to check online node status.',
    'echo To stop Worker later, run: powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\\windows-android-worker.ps1 -Action down',
    'pause',
    '',
  ]
  return lines.join('\r\n')
}

function buildStartWorkerCommandContent(): string {
  const lines = [
    '#!/usr/bin/env bash',
    'set -euo pipefail',
    'SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"',
    'cd "$SCRIPT_DIR"',
    'if [[ ! -f "scripts/unix-android-worker.sh" && -f "../scripts/unix-android-worker.sh" ]]; then',
    '  cd ..',
    'fi',
    'if [[ ! -f "scripts/unix-android-worker.sh" ]]; then',
    '  echo "[ERROR] scripts/unix-android-worker.sh not found."',
    '  echo "Please place start-worker.command in the ATP project root directory and try again."',
    '  exit 1',
    'fi',
    'chmod +x scripts/unix-android-worker.sh 2>/dev/null || true',
    'bash "./scripts/unix-android-worker.sh" up',
    'echo',
    'echo "Worker start command finished. Refresh the ATP web workbench to check online node status."',
    'echo "To stop Worker later, run: bash ./scripts/unix-android-worker.sh down"',
    '',
  ]
  return lines.join('\n')
}

function triggerTextDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

function downloadStartWorkerBat() {
  triggerTextDownload('start-worker.bat', buildStartWorkerBatContent(), 'application/x-bat;charset=ascii')
  message.success('已下载 start-worker.bat，请放置在 ATP 项目根目录下双击运行')
}

function downloadStartWorkerCommand() {
  triggerTextDownload('start-worker.command', buildStartWorkerCommandContent(), 'application/x-sh;charset=utf-8')
  message.success('已下载 start-worker.command，请放置在 ATP 项目根目录下运行 bash start-worker.command（或 chmod +x 后双击）')
}

async function copyWorkerCommand(cmd: string) {
  try {
    await navigator.clipboard.writeText(cmd)
    message.success('命令已复制到剪贴板')
  } catch {
    message.info(cmd)
  }
}

async function refreshWorkers() {
  if (selectedProjectId.value) {
    await loadWorkers(selectedProjectId.value, projectSequence)
    if (workers.value.length) {
      message.success(`检测到 ${workers.value.length} 个 Worker 在线`)
    } else {
      message.info('当前暂无在线 Worker，请确认本地脚本已启动')
    }
  }
}

async function syncDesktopDevices() {
  await scanDevices()
}

async function quickConnectWifiDevice() {
  if (!canManageDevices.value) return
  if (!wifiHostInput.value.trim()) {
    message.warning('请输入设备 IP 地址')
    return
  }
  connectingWifi.value = true
  try {
    const wid = wifiWorkerId.value || workers.value[0]?.worker_id
    const res = await deviceApi.connect({
      host: wifiHostInput.value.trim(),
      port: Number(wifiPortInput.value) || 5555,
      ...(!localMode && wid ? { worker_id: wid } : {}),
    })
    if (res.success) {
      message.success(`WiFi 设备 ${res.serial} 连接成功！已接入云端设备池`)
      await scanDevices()
      nodeModalOpen.value = false
    } else {
      message.error(res.message || '连接失败，请确认手机已开启 adb tcpip 5555')
    }
  } catch (err: unknown) {
    message.error(errorMessage(err, '连接 WiFi 设备失败'))
  } finally {
    connectingWifi.value = false
  }
}
const readyAndroidCaseCount = computed(() => androidCases.value.filter((item) => item.is_ready_for_execution).length)
const activeRunCount = computed(() =>
  specialRuns.value.filter((run) => run.status === 'pending' || run.status === 'running').length
  + androidRuns.value.filter((run) => run.status === 'pending' || run.status === 'running').length,
)
const compatibilityFamilies = computed(() => Array.from(new Set(
  devices.value
    .map((device) => [device.brand, device.model].filter(Boolean).join(' '))
    .filter(Boolean),
)).slice(0, 5))
const specialTaskOptions = computed<SelectOption<number>[]>(() => specialTasks.value.map((task) => ({
  label: `${task.name} · ${taskTypeLabel(task.task_type)}`,
  value: task.id,
})))
const onlineDeviceOptions = computed<SelectOption<number>[]>(() => onlineDevices.value.map((device) => ({
  label: `${device.name || device.model || device.serial} · ${device.serial}`,
  value: device.id,
})))
const apkOptions = computed<SelectOption<number>[]>(() => [
  { label: t('app_workbench.no_apk_override'), value: 0 },
  ...apks.value.map((apk) => ({ label: `${apk.package_name || apk.filename}${apk.version_name ? ` · v${apk.version_name}` : ''}`, value: apk.id })),
])
const canRunAndroidCase = computed(() => Boolean(canModify.value && selectedDevice.value && effectiveDeviceStatus(selectedDevice.value) === 'online' && selectedAndroidCase.value?.is_ready_for_execution && !lease.value && !runLoading.value))
const canRunSpecialTask = computed(() => Boolean(canModify.value && selectedSpecialTask.value && !lease.value && !runLoading.value))
const runAndroidCaseDisabledReason = computed(() => {
  if (canRunAndroidCase.value || runLoading.value) return ''
  if (!canModify.value) return '当前项目为只读权限，无法触发执行'
  if (lease.value) return '当前已占用设备，请先释放占用再执行'
  if (!selectedDevice.value) return '请先在左侧设备列表选择一台在线设备'
  const devStatus = effectiveDeviceStatus(selectedDevice.value)
  if (devStatus === 'offline') return '当前选中设备处于离线状态，无法执行'
  if (devStatus === 'busy') return '当前选中设备正被占用（执行中/投屏控制），请先释放后再运行'
  if (!selectedAndroidCase.value) return '请先选择要执行的 Android 用例'
  if (!selectedAndroidCase.value.is_ready_for_execution) return '当前用例尚未配置可执行步骤或脚本'
  return ''
})
const runSpecialTaskDisabledReason = computed(() => {
  if (canRunSpecialTask.value || runLoading.value) return ''
  if (!canModify.value) return '当前项目为只读权限，无法触发执行'
  if (lease.value) return '当前已占用设备，请先释放占用再执行'
  if (!selectedSpecialTask.value) return '请先选择专项任务'
  return ''
})
const deviceFamilies = compatibilityFamilies

const recentActivities = computed<ActivityItem[]>(() => {
  const items: ActivityItem[] = [
    ...specialRuns.value.map((run) => ({
      key: `special-${run.id}`,
      kind: 'special' as const,
      id: run.id,
      name: run.task_name || t('app_workbench.special_run', { id: run.id }),
      status: run.status,
      device: run.device_serial,
      created_at: run.created_at,
    })),
    ...androidRuns.value.map((run) => {
      const summaryDevice = typeof (run.result_summary as Record<string, unknown> | null | undefined)?.device_serial === 'string'
        ? String((run.result_summary as Record<string, unknown>).device_serial)
        : null
      return {
        key: `case-${run.id}`,
        kind: 'case' as const,
        id: run.id,
        name: run.case_name || t('app_workbench.case_run', { id: run.id }),
        status: run.status,
        device: summaryDevice || run.environment,
        created_at: run.created_at,
      }
    }),
  ]
  return items.sort((left, right) => right.created_at.localeCompare(left.created_at)).slice(0, 8)
})

function positiveInt(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value, '—')
}

function formatSize(bytes: number) {
  if (!bytes) return '0 B'
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function deviceStatusLabel(status: DeviceItem['status']) {
  return t(`app_workbench.device_status.${status}`)
}

function taskTypeLabel(type: TaskType) {
  return t(`mobile_special.task_types.${type}`)
}

function taskTypeColor(type: TaskType) {
  return ({ performance: 'blue', stability: 'orange', fluency: 'purple' } as Record<string, string>)[type] || 'default'
}

function sourceTypeLabel(source: string) {
  return t(`mobile_special.source_types.${source}`)
}

function deviceScopeLabel(scope: string) {
  return t(`mobile_special.device_scopes.${scope}`)
}

function runStatusLabel(status?: string | null) {
  if (!status) return t('app_workbench.status.unknown')
  const key = ['pending', 'running', 'completed', 'passed', 'failed', 'error', 'stopped', 'cancelled'].includes(status) ? status : 'unknown'
  return t(`app_workbench.status.${key}`)
}

function syncRoute() {
  void router.replace({
    query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {},
  })
}

async function loadProjects() {
  const sequence = ++projectSequence
  try {
    const result = await projectApi.list()
    if (sequence !== projectSequence) return
    projects.value = result
    if (!selectedProjectId.value || !projects.value.some((project) => project.id === selectedProjectId.value)) {
      selectedProjectId.value = projects.value[0]?.id ?? null
    }
    syncRoute()
    await loadProjectData()
    if (sequence !== projectSequence) return
  } catch (error: unknown) {
    if (sequence === projectSequence) {
      if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA !== 'true') {
        message.error(errorMessage(error, t('app_workbench.load_failed')))
      }
    }
  }
}

function isCurrentProjectData(sequence: number, projectId: number) {
  return sequence === projectDataSequence && selectedProjectId.value === projectId
}

async function loadProjectData() {
  const projectId = selectedProjectId.value
  const sequence = ++projectDataSequence
  if (!projectId) {
    devices.value = []
    workers.value = []
    apks.value = []
    androidCases.value = []
    specialTasks.value = []
    specialRuns.value = []
    androidRuns.value = []
    projectModules.value = []
    recordingRecords.value = []
    activeRecordingRecordId.value = null
    selectedDeviceId.value = null
    loading.value = false
    return
  }
  loading.value = true
  try {
    await Promise.all([
      loadDevices(projectId, sequence),
      loadWorkers(projectId, sequence),
      loadApks(projectId, sequence),
      loadAndroidCases(projectId, sequence),
      loadSpecialTasks(projectId, sequence),
      loadSpecialRuns(projectId, sequence),
      loadProjectModules(projectId, sequence),
      loadRecordingRecords(projectId, sequence),
    ])
    if (!isCurrentProjectData(sequence, projectId)) return
    await loadAndroidRuns(projectId, sequence)
    if (!isCurrentProjectData(sequence, projectId)) return
    if (!selectedDeviceId.value || !devices.value.some((device) => device.id === selectedDeviceId.value)) {
      selectedDeviceId.value = onlineDevices.value[0]?.id ?? devices.value[0]?.id ?? null
    }
    if (!selectedCaseId.value || !androidCases.value.some((item) => item.id === selectedCaseId.value)) {
      selectedCaseId.value = androidCases.value[0]?.id
    }
    if (!selectedSpecialTaskId.value || !specialTasks.value.some((task) => task.id === selectedSpecialTaskId.value)) {
      selectedSpecialTaskId.value = specialTasks.value[0]?.id
    }
  } finally {
    if (isCurrentProjectData(sequence, projectId)) {
      loading.value = false
    }
  }
}

async function loadDevices(projectId: number, sequence: number) {
  try {
    const result = await deviceApi.list()
    if (isCurrentProjectData(sequence, projectId)) devices.value = result
  } catch {
    if (isCurrentProjectData(sequence, projectId)) devices.value = []
  }
}

// 后台已定时扫描 ADB，页面可见期间静默重读设备列表；失败时保留当前列表等下一轮
const DEVICE_POLL_INTERVAL_MS = 15000

async function refreshDevicesSilently() {
  const projectId = selectedProjectId.value
  const sequence = projectDataSequence
  if (!projectId || loading.value || scanning.value) return
  const result = await deviceApi.list()
  if (isCurrentProjectData(sequence, projectId) && !scanning.value) devices.value = result
}

const devicePolling = useVisiblePolling(refreshDevicesSilently, DEVICE_POLL_INTERVAL_MS)

async function loadWorkers(projectId: number, sequence: number) {
  if (localMode) {
    if (isCurrentProjectData(sequence, projectId)) workers.value = []
    return
  }
  try {
    const result = await deviceApi.workers()
    if (isCurrentProjectData(sequence, projectId)) workers.value = result
  } catch {
    if (isCurrentProjectData(sequence, projectId)) workers.value = []
  }
}

async function loadApks(projectId: number, sequence: number) {
  try {
    const result = await apkApi.list({ project_id: projectId })
    if (isCurrentProjectData(sequence, projectId)) apks.value = result
  } catch {
    if (isCurrentProjectData(sequence, projectId)) apks.value = []
  }
}

async function loadAndroidCases(projectId: number, sequence: number) {
  try {
    const result = await caseApi.list({ project_id: projectId, case_type: 'android' as CaseType })
    if (isCurrentProjectData(sequence, projectId)) {
      androidCases.value = result.filter((item) => item.case_type === 'android')
    }
  } catch {
    if (isCurrentProjectData(sequence, projectId)) androidCases.value = []
  }
}

async function loadSpecialTasks(projectId: number, sequence: number) {
  try {
    const result = await mobileSpecialApi.listTasks({ project_id: projectId })
    if (isCurrentProjectData(sequence, projectId)) specialTasks.value = result
  } catch {
    if (isCurrentProjectData(sequence, projectId)) specialTasks.value = []
  }
}

async function loadSpecialRuns(projectId: number, sequence: number) {
  try {
    const result = await mobileSpecialApi.listRuns({ project_id: projectId, limit: 8 })
    if (isCurrentProjectData(sequence, projectId)) specialRuns.value = result
  } catch {
    if (isCurrentProjectData(sequence, projectId)) specialRuns.value = []
  }
}
async function loadProjectModules(projectId: number, sequence: number) {
  try {
    const tree = await projectApi.getModules(projectId)
    if (isCurrentProjectData(sequence, projectId)) {
      projectModules.value = tree
    }
  } catch {
    if (isCurrentProjectData(sequence, projectId)) {
      projectModules.value = []
    }
  }
}


async function loadAndroidRuns(projectId: number, sequence: number) {
  if (!isCurrentProjectData(sequence, projectId)) return
  const caseIds = new Set(androidCases.value.map((item) => item.id))
  if (!caseIds.size) {
    androidRuns.value = []
    return
  }
  try {
    const result = await runApi.list({
      project_id: projectId,
      case_type: 'android' as CaseType,
      page: 1,
      page_size: 20,
    })
    if (isCurrentProjectData(sequence, projectId)) {
      androidRuns.value = result.items
        .filter((run) => caseIds.has(run.case_id))
        .sort((left, right) => right.created_at.localeCompare(left.created_at))
        .slice(0, 8)
    }
  } catch {
    if (isCurrentProjectData(sequence, projectId)) androidRuns.value = []
  }
}

async function handleProjectChange(value: unknown) {
  const sequence = ++projectSequence
  selectedProjectId.value = positiveInt(value)
  selectedCaseId.value = undefined
  selectedSpecialTaskId.value = undefined
  selectedApkId.value = undefined
  launchDeviceId.value = null
  await loadProjectData()
  if (sequence === projectSequence) syncRoute()
}

async function refreshAll() {
  if (isDesktopClient.value) {
    await syncLocalDevicesNow().catch(() => null)
  }
  await loadProjects()
}

function selectDevice(device: DeviceItem) {
  if (lease.value && lease.value.device_id !== device.id) {
    message.warning(t('app_workbench.release_device_first'))
    return
  }
  selectedDeviceId.value = device.id
}

async function scanDevices() {
  if (!canManageDevices.value) return
  scanning.value = true
  try {
    if (isDesktopClient.value) {
      await syncLocalDevicesNow()
      if (selectedProjectId.value) {
        await loadWorkers(selectedProjectId.value, projectDataSequence)
      }
      if (workers.value.length === 0) {
        if (selectedProjectId.value) {
          await loadDevices(selectedProjectId.value, projectDataSequence)
        } else {
          devices.value = await deviceApi.list()
        }
        message.success(t('app_workbench.scan_success', { count: devices.value.length }))
        return
      }
    }
    const result = await deviceApi.scan()
    devices.value = result.devices
    if (result.status === 'failed') {
      if (
        typeof result.error === 'string'
        && result.error.includes('no_online_android_worker')
        && devices.value.some((d) => d.status === 'online' && Boolean(d.client_id))
      ) {
        message.success(t('app_workbench.scan_success', { count: devices.value.length }))
        return
      }
      throw new Error(result.error || t('app_workbench.scan_failed'))
    }
    if (result.status === 'queued' || result.status === 'running') {
      if (!result.scan_id) throw new Error(t('app_workbench.scan_pending'))
      message.info(t('app_workbench.scan_queued'))
      await waitForScan(result.scan_id)
    } else {
      message.success(t('app_workbench.scan_success', { count: devices.value.length }))
    }
  } catch (error: unknown) {
    message.error(errorMessage(error, t('app_workbench.scan_failed')))
  } finally {
    scanning.value = false
  }
}

async function deleteOfflineDevice(device: DeviceItem) {
  if (!canManageDevices.value) return
  deletingDeviceId.value = device.id
  try {
    await deviceApi.delete(device.id)
    message.success('已删除离线设备记录')
    devices.value = devices.value.filter((d) => d.id !== device.id)
    if (selectedDeviceId.value === device.id) {
      selectedDeviceId.value = displayDevices.value[0]?.id ?? null
    }
  } catch (err: unknown) {
    message.error(errorMessage(err, '删除设备失败'))
  } finally {
    deletingDeviceId.value = null
  }
}

async function purgeOfflineDevices() {
  if (!canManageDevices.value) return
  purgingOffline.value = true
  try {
    const res = await deviceApi.purgeOffline()
    message.success(`已清理 ${res.deleted_count} 台离线设备`)
    devices.value = devices.value.filter((d) => effectiveDeviceStatus(d) !== 'offline')
    if (selectedDevice.value && effectiveDeviceStatus(selectedDevice.value) === 'offline') {
      selectedDeviceId.value = devices.value[0]?.id ?? null
    }
  } catch (err: unknown) {
    message.error(errorMessage(err, '清理离线设备失败'))
  } finally {
    purgingOffline.value = false
  }
}

async function waitForScan(scanId: string) {
  for (let attempt = 0; attempt < 20; attempt += 1) {
    if (workbenchUnmounted) return
    await new Promise((resolve) => window.setTimeout(resolve, 500))
    if (workbenchUnmounted) return
    const result = await deviceApi.scanStatus(scanId)
    if (workbenchUnmounted) return
    devices.value = result.devices
    if (result.status === 'completed') {
      message.success(t('app_workbench.scan_success', { count: devices.value.length }))
      return
    }
    if (result.status === 'partial_failed') {
      message.warning(`部分节点扫描失败（失败 ${result.failed_workers ?? 1}/${result.total_workers ?? 1}），已同步在线节点设备`)
      return
    }
    if (result.status === 'failed') throw new Error(result.error || t('app_workbench.scan_failed'))
  }
  message.info(t('app_workbench.scan_pending'))
}

async function acquireLease() {
  const device = selectedDevice.value
  if (!device || !canManageDevices.value) return
  leaseLoading.value = true
  try {
    const result = await deviceApi.acquireLease(device.id, { ttl_seconds: 120, owner_label: 'app-workbench' })
    if (!result.lease_token) throw new Error(t('app_workbench.lease_token_missing'))
    lease.value = result
    startLeaseHeartbeat()
    message.success(t('app_workbench.reserve_success'))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('app_workbench.reserve_failed')))
  } finally {
    leaseLoading.value = false
  }
}

function startLeaseHeartbeat() {
  stopLeaseHeartbeat()
  leaseHeartbeatTimer = window.setInterval(() => { void heartbeatLease() }, 30000)
}

function stopLeaseHeartbeat() {
  if (leaseHeartbeatTimer !== null) {
    window.clearInterval(leaseHeartbeatTimer)
    leaseHeartbeatTimer = null
  }
}

async function heartbeatLease() {
  const current = lease.value
  if (!current?.lease_token) return
  try {
    const result = await deviceApi.heartbeatLease(current.device_id, current.lease_token, 120)
    lease.value = { ...result, lease_token: current.lease_token }
  } catch {
    stopLeaseHeartbeat()
    lease.value = null
    message.warning(t('app_workbench.lease_expired'))
  }
}

async function releaseLease(silent = false) {
  if (!canManageDevices.value && !silent) return
  const current = lease.value
  if (!current?.lease_token) return
  leaseLoading.value = true
  try {
    await deviceApi.releaseLease(current.device_id, current.lease_token)
    lease.value = null
    stopLeaseHeartbeat()
    if (!silent) message.success(t('app_workbench.release_success'))
  } catch (error: unknown) {
    if (!silent) message.error(errorMessage(error, t('app_workbench.release_failed')))
  } finally {
    leaseLoading.value = false
  }
}

async function runAndroidCase() {
  const current = selectedAndroidCase.value
  const device = selectedDevice.value
  if (!current || !device || !canRunAndroidCase.value) return
  runLoading.value = true
  try {
    const detail = await Promise.resolve(caseApi.get(current.id)).catch(() => null)
    const isScriptMode = detail
      ? !Array.isArray((detail.config as Record<string, unknown> | undefined)?.steps)
      : (current.step_count === 0 && current.script_status === 'generated')
    if (!isScriptMode) {
      const precheck = await caseApi.precheck(current.id, {
        device_id: device.id,
        device_serial: device.serial,
      })
      if (precheck.device_serial && precheck.device_serial !== device.serial) {
        message.warning(t('app_workbench.run_device_mismatch'))
        return
      }
      if (!precheck.ok) {
        const failure = precheck.items.find((item) => item.status === 'FAIL')
        message.warning(failure ? `${failure.code}: ${failure.message}` : t('app_workbench.run_precheck_failed'))
        return
      }
    }
    const result = await caseApi.run(current.id, {
      extra_vars: { device_id: device.id, device_serial: device.serial },
    })
    message.success(t('app_workbench.run_started'))
    await router.push({ name: 'run-detail', params: { runId: String(result.id) } })
  } catch (error: unknown) {
    message.error(errorMessage(error, t('app_workbench.run_failed')))
  } finally {
    runLoading.value = false
  }
}

async function runSpecialTask() {
  const task = selectedSpecialTask.value
  if (!task || !canRunSpecialTask.value) return
  runLoading.value = true
  try {
    const result = await mobileSpecialApi.triggerTask(task.id, {
      device_id: launchDeviceId.value ?? undefined,
      apk_id: selectedApkId.value || undefined,
      app_package: selectedApk.value?.package_name ?? undefined,
    })
    message.success(t('app_workbench.run_started'))
    await router.push(`/mobile-special/reports/${result.id}`)
  } catch (error: unknown) {
    message.error(errorMessage(error, t('app_workbench.run_failed')))
  } finally {
    runLoading.value = false
  }
}

function openActivity(activity: ActivityItem) {
  if (activity.kind === 'case') {
    void router.push({ name: 'run-detail', params: { runId: String(activity.id) } })
  } else {
    void router.push(`/mobile-special/reports/${activity.id}`)
  }
}

function openDevices() { void router.push('/devices') }
function openApks() {
  void router.push({ path: '/apks', query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {} })
}
function openIosAssets() {
  void router.push({ path: '/ios-assets', query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {} })
}
function handleToolbarToolAction(info: { key: string | number }) {
  const key = String(info.key)
  if (key === 'node') nodeModalOpen.value = true
  else if (key === 'devices') openDevices()
  else if (key === 'compat' && selectedProjectId.value) {
    void router.push({ path: '/mobile-special/compat-page-sets', query: { project_id: String(selectedProjectId.value) } })
  } else if (key === 'ios') openIosAssets()
}
function openSpecialTasks() {
  void router.push({ path: '/mobile-special/tasks', query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {} })
}
function openSpecialReports() {
  void router.push({ path: '/mobile-special/reports', query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {} })
}
function openAndroidCases() {
  void router.push({ path: '/cases', query: selectedProjectId.value ? { project_id: String(selectedProjectId.value), case_type: 'android' } : {} })
}
function openCreateCase() {
  if (!canModify.value) return
  if (!selectedProjectId.value) {
    message.warning(t('app_workbench.select_project_first'))
    return
  }
  editingCase.value = null
  usingRecordedDraft.value = false
  activeRecordingRecordId.value = null
  caseDrawerOpen.value = true
}

function hydrateRecoverableAppDraft(projectId: number) {
  const canRefreshOpenDraft = !caseDrawerOpen.value && !previewOpen.value
  const serverDraft = recordingRecords.value.find((item) => item.status === 'draft' && item.steps_count > 0)
  if (recordedDraftSteps.value.length && recordedDraftProjectId.value === projectId && !canRefreshOpenDraft) return
  if (serverDraft) {
    recordedDraftSteps.value = serverDraft.steps.map((step) => ({
      action: step.action,
      name: step.name,
      params: { ...(step.params || {}) },
    }))
    recordedDeviceSerial.value = serverDraft.device_serial ?? null
    recordedDraftProjectId.value = projectId
    activeRecordingRecordId.value = serverDraft.id
    return
  }
  if (recordedDraftSteps.value.length && recordedDraftProjectId.value === projectId) return
  const localDraft = loadLocalRecordingDraft(projectId, 'android', auth.user?.id)
  if (localDraft?.steps.length) {
    recordedDraftSteps.value = localDraft.steps.map((step) => ({
      action: step.action,
      name: step.name,
      params: { ...(step.params || {}) },
    }))
    recordedDeviceSerial.value = localDraft.deviceSerial ?? null
    recordedDraftProjectId.value = projectId
    activeRecordingRecordId.value = localDraft.recordId ?? null
  }
}

async function loadRecordingRecords(projectId: number, sequence: number) {
  try {
    const result = await recordingRecordApi.list({ project_id: projectId, kind: 'android', limit: 30 })
    if (!isCurrentProjectData(sequence, projectId)) return
    recordingRecords.value = Array.isArray(result) ? result : []
    hydrateRecoverableAppDraft(projectId)
  } catch {
    if (isCurrentProjectData(sequence, projectId)) {
      recordingRecords.value = []
      hydrateRecoverableAppDraft(projectId)
    }
  }
}

async function persistAndroidRecordingDraft(
  steps: AndroidRecordedStepDraft[],
  source: RecordingSource,
  device: DeviceItem | null,
): Promise<number | null> {
  const projectId = selectedProjectId.value
  if (!projectId || !steps.length) return null
  const cloned = steps.map((step) => ({ ...step, params: { ...step.params } }))
  saveLocalRecordingDraft({
    kind: 'android',
    projectId,
    deviceId: device?.id ?? null,
    deviceSerial: device?.serial ?? null,
    steps: cloned,
  }, auth.user?.id)
  if (!canModify.value) return null
  try {
    const saved = await recordingRecordApi.create({
      project_id: projectId,
      kind: 'android',
      source,
      device_id: device?.id ?? null,
      device_serial: device?.serial ?? null,
      status: 'draft',
      steps: cloned,
      summary: device ? { device_name: device.model || device.name || device.serial } : {},
    })
    activeRecordingRecordId.value = saved.id
    saveLocalRecordingDraft({
      kind: 'android',
      projectId,
      recordId: saved.id,
      deviceId: device?.id ?? null,
      deviceSerial: device?.serial ?? null,
      steps: cloned,
    }, auth.user?.id)
    recordingRecords.value = [saved, ...recordingRecords.value.filter((item) => item.id !== saved.id)]
    return saved.id
  } catch {
    return null
  }
}

async function handleMirrorRecorded(steps: AndroidRecordedStepDraft[]) {
  if (!canModify.value || !selectedDevice.value || !steps.length) return
  recordedDraftSteps.value = steps.map((step) => ({ ...step, params: { ...step.params } }))
  recordedDeviceSerial.value = selectedDevice.value.serial
  recordedDraftProjectId.value = selectedProjectId.value
  await persistAndroidRecordingDraft(steps, 'mirror', selectedDevice.value)
  closePreview()
  await openRecordedDraft()
}

async function handleMirrorDraftCaptured(steps: AndroidRecordedStepDraft[], device: DeviceItem | null) {
  if (!canModify.value || !steps.length || !selectedProjectId.value) return
  const targetDevice = device ?? selectedDevice.value ?? null
  recordedDraftSteps.value = steps.map((step) => ({ ...step, params: { ...step.params } }))
  recordedDeviceSerial.value = targetDevice?.serial ?? null
  recordedDraftProjectId.value = selectedProjectId.value
  await persistAndroidRecordingDraft(steps, 'mirror', targetDevice)
  message.info(t('recording_history.draft_saved_on_close', { count: steps.length }))
}

async function openRecordedDraft() {
  if (!canModify.value || !recordedDraftSteps.value.length || !selectedProjectId.value
    || recordedDraftProjectId.value !== selectedProjectId.value) return
  if (lease.value) await releaseLease(true)
  if (lease.value) {
    message.error(t('app_workbench.release_failed'))
    return
  }
  editingCase.value = null
  usingRecordedDraft.value = true
  caseDrawerOpen.value = true
}

function handleRestoreFromHistory(record: RecordingRecordItem) {
  if (!selectedProjectId.value) return
  historyDrawerOpen.value = false
  if (record.case_id && !record.steps.length) {
    void openCaseById(record.case_id)
    return
  }
  if (!canModify.value) return
  const recoverableRecordId = record.status !== 'saved' && !record.case_id ? record.id : null
  recordedDraftSteps.value = record.steps.map((step) => ({
    action: step.action,
    name: step.name,
    params: { ...(step.params || {}) },
  }))
  recordedDeviceSerial.value = record.device_serial ?? null
  recordedDraftProjectId.value = selectedProjectId.value
  activeRecordingRecordId.value = recoverableRecordId
  void openRecordedDraft()
}

async function openCaseById(caseId: number) {
  if (!canModify.value) return
  historyDrawerOpen.value = false
  try {
    const detail = await caseApi.get(caseId)
    editingCase.value = detail
    usingRecordedDraft.value = false
    activeRecordingRecordId.value = null
    caseDrawerOpen.value = true
  } catch (err: unknown) {
    message.error(errorMessage(err, t('app_workbench.load_case_failed')))
  }
}

function syncRecordingRecords(items: RecordingRecordItem[]) {
  recordingRecords.value = items
}

function handleRecordDeleted(recordId: number) {
  recordingRecords.value = recordingRecords.value.filter((item) => item.id !== recordId)
  if (activeRecordingRecordId.value === recordId) {
    recordedDraftSteps.value = []
    recordedDeviceSerial.value = null
    recordedDraftProjectId.value = null
    activeRecordingRecordId.value = null
    clearLocalRecordingDraft(selectedProjectId.value, 'android', auth.user?.id)
  }
}

function closeCaseDrawer() {
  caseDrawerOpen.value = false
  usingRecordedDraft.value = false
  if (selectedProjectId.value) {
    void loadRecordingRecords(selectedProjectId.value, projectDataSequence)
  }
}

async function openEditCaseById(caseId: number) {
  selectedCaseId.value = caseId
  await openEditCase()
}

async function runAndroidCaseById(caseId: number) {
  selectedCaseId.value = caseId
  await runAndroidCase()
}

async function openEditCase() {
  if (!canModify.value || !selectedAndroidCase.value) return
  try {
    const detail = await caseApi.get(selectedAndroidCase.value.id)
    editingCase.value = detail
    usingRecordedDraft.value = false
    activeRecordingRecordId.value = null
    caseDrawerOpen.value = true
  } catch (err: unknown) {
    message.error(errorMessage(err, t('app_workbench.load_case_failed')))
  }
}

async function handleCaseSaved() {
  caseDrawerOpen.value = false
  const wasEdit = Boolean(editingCase.value)
  editingCase.value = null
  if (usingRecordedDraft.value) {
    recordedDraftSteps.value = []
    recordedDeviceSerial.value = null
    recordedDraftProjectId.value = null
    clearLocalRecordingDraft(selectedProjectId.value, 'android', auth.user?.id)
  }
  activeRecordingRecordId.value = null
  usingRecordedDraft.value = false
  if (selectedProjectId.value) {
    if (!wasEdit) {
      selectedCaseId.value = undefined
    }
    await loadProjectData()
  }
}


function openPreview() {
  if (!selectedDevice.value) {
    message.warning(t('app_workbench.select_device_for_mirror'))
    return
  }
  activeTab.value = 'mirror'
}

function closePreview() {
  if (activeTab.value === 'mirror') {
    activeTab.value = 'case'
  }
}

function handleMirrorPopout() {
  closePreview()
  void refreshDevicesSilently()
}

function releaseLeaseOnPageHide() {
  const current = lease.value
  if (!current?.lease_token || typeof fetch !== 'function') return
  lease.value = null
  stopLeaseHeartbeat()
  void fetch(`/api/v1/devices/${current.device_id}/lease`, {
    method: 'DELETE',
    credentials: 'include',
    keepalive: true,
    headers: {
      'Content-Type': 'application/json',
      'X-Requested-With': 'XMLHttpRequest',
      'X-ATP-Client-Mode': localMode ? 'local' : 'server',
    },
    body: JSON.stringify({ lease_token: current.lease_token }),
  }).catch(() => undefined)
}

let unsubscribeMirrorSync: (() => void) | null = null

onMounted(() => {
  void refreshClientInfo().then(() => {
    if (isDesktopClient.value && nodeModalTab.value === 'worker') {
      nodeModalTab.value = 'desktop'
    }
  })
  void loadProjects()
  devicePolling.start()
  unsubscribeMirrorSync = subscribeMirrorSyncEvent((evt) => {
    if (evt.type === 'lease-acquired' && lease.value && lease.value.device_id === evt.deviceId) {
      lease.value = null
      stopLeaseHeartbeat()
    }
    if (evt.type === 'popout-opened' && activeTab.value === 'mirror') {
      closePreview()
    }
    void refreshDevicesSilently()
  })
  if (typeof window !== 'undefined') {
    window.addEventListener('pagehide', releaseLeaseOnPageHide)
  }
})
onUnmounted(() => {
  workbenchUnmounted = true
  unsubscribeMirrorSync?.()
  unsubscribeMirrorSync = null
  if (typeof window !== 'undefined') {
    window.removeEventListener('pagehide', releaseLeaseOnPageHide)
  }
  closePreview()
  stopLeaseHeartbeat()
  const current = lease.value
  lease.value = null
  if (current?.lease_token) {
    void deviceApi.releaseLease(current.device_id, current.lease_token).catch(() => undefined)
  }
})
</script>

<style scoped>
.app-workspace {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 272px minmax(0, 1fr);
  gap: 12px;
  align-items: stretch;
}
.app-workspace.pool-collapsed {
  grid-template-columns: minmax(0, 1fr);
}

.inline-telemetry-strip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.telemetry-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  font-size: 12px;
  color: var(--c-text-secondary);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  white-space: nowrap;
}
.telemetry-pill b {
  color: var(--c-text);
  font-family: 'JetBrains Mono', monospace;
}
.telemetry-pill small {
  color: var(--c-text-tertiary);
}
.telemetry-pill.is-active {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
  color: var(--c-primary);
}

.case-tab-pane {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.dense-case-workspace {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}
.dense-case-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
  flex-shrink: 0;
}
.dense-toolbar-left,
.dense-toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.dense-search-input {
  width: 240px;
  height: 28px;
  padding: 0 10px;
  font-size: 12.5px;
  color: var(--c-text);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  outline: none;
}
.dense-search-input:focus {
  border-color: var(--c-primary);
  background: var(--c-bg-elevated);
}
.target-device-chip {
  font-size: 12px;
  color: var(--c-text-secondary);
  padding: 3px 8px;
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
}
.target-device-chip.is-offline {
  color: var(--c-warning);
  border-color: var(--c-warning);
  background: var(--c-warning-soft);
}
.dense-table-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}
.atp-dense-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}
.atp-dense-table thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-weight: 600;
  font-size: 12px;
  text-align: left;
  padding: 7px 10px;
  border-bottom: 1px solid var(--c-border);
}
.dense-case-row {
  cursor: pointer;
  border-bottom: 1px solid var(--c-border-subtle);
  transition: background-color 0.12s ease;
}
.dense-case-row:hover {
  background: var(--c-bg-subtle);
}
.dense-case-row.is-selected {
  background: var(--c-primary-soft);
}
.dense-case-row td {
  padding: 6px 10px;
  height: 36px;
  vertical-align: middle;
}
.dense-name-text {
  font-weight: 600;
  color: var(--c-text);
}
.dense-case-row.is-selected .dense-name-text {
  color: var(--c-primary);
}
.dense-code {
  font-size: 11px;
  color: var(--c-text-tertiary);
}
.dense-level {
  margin-left: 4px;
  font-size: 11px;
  color: var(--c-text-tertiary);
}
.dense-row-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.selected-case-footer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 10px;
  padding: 8px 12px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  flex-shrink: 0;
}
.footer-case-info {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  min-width: 0;
}
.footer-case-info strong {
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.footer-case-info span {
  color: var(--c-text-tertiary);
  font-size: 11.5px;
}
.footer-case-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.app-workspace > .device-panel,
.app-workspace > .main-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.app-workspace > .device-panel .device-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.panel-head-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.main-panel {
  padding: 16px;
  min-width: 0;
}

.workspace-tabs {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 6px;
  padding-bottom: 12px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--c-border-subtle);
  flex-wrap: wrap;
}

.tab-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--c-text-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.tab-btn:hover {
  background: var(--c-bg-subtle);
  color: var(--c-text);
}

.tab-btn.active {
  background: var(--c-primary-soft);
  color: var(--c-primary);
  border-color: var(--c-border);
  font-weight: 600;
}

.tab-badge {
  font-size: 11px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--c-bg-elevated);
  color: var(--c-text-secondary);
}

.tab-pane {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
}

.subpane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
  font-size: 14px;
}

.app-workbench {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 88px);
  min-height: 540px;
  --app-ink: var(--c-text);
  --app-muted: var(--c-text-secondary);
  --app-line: var(--c-border);
  --app-cyan: var(--c-primary);
  --app-copper: var(--c-warning);
  color: var(--app-ink);
}

.app-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  row-gap: 8px;
  column-gap: 12px;
  min-height: 48px;
  height: auto;
  padding: 8px 16px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--app-line);
  border-radius: 10px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
  margin-bottom: 14px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  min-width: 0;
  flex: 1 1 auto;
}

.toolbar-identity {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.toolbar-icon {
  font-size: 16px;
  color: var(--c-primary);
  background: var(--c-primary-soft);
  padding: 5px;
  border-radius: 6px;
}

.toolbar-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text);
}

.toolbar-sep {
  color: var(--c-text-tertiary);
  font-size: 13px;
}

.project-select-dropdown {
  width: 200px;
}

.toolbar-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--c-text-secondary);
  margin-left: 6px;
}

.toolbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
}

.toolbar-btn {
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}

.live-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--c-success);
}
.live-dot.muted { background: var(--c-warning); }

.device-status-dot {
  flex: 0 0 8px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.device-status-dot.status-online {
  background: #10b981 !important;
  box-shadow: 0 0 6px rgba(16, 185, 129, 0.4);
}
.device-status-dot.status-offline {
  background: #94a3b8 !important;
}
.device-status-dot.status-busy {
  background: #f59e0b !important;
}

.readonly-alert { margin-top: 16px; }
.project-empty { min-height: 320px; padding: 100px 0; }

.signal-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
  flex-shrink: 0;
}
.signal-card {
  padding: 12px 16px;
  border: 1px solid var(--c-border);
  border-radius: 10px;
  background: var(--c-bg-elevated);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.02);
}
.signal-label {
  display: block;
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 500;
}
.signal-card strong {
  display: block;
  margin-top: 4px;
  color: var(--c-text);
  font-size: 22px;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}
.signal-card strong small {
  margin-left: 2px;
  color: var(--c-text-tertiary);
  font-size: 12px;
  font-weight: 400;
}
.signal-note {
  display: block;
  margin-top: 3px;
  color: var(--c-text-tertiary);
  font-size: 11px;
}

.sub-deck-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 16px;
}
.sub-deck-card {
  padding: 14px 16px;
  border: 1px solid var(--c-border);
  border-radius: 10px;
  background: var(--c-bg-elevated);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.02);
}
.sub-deck-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.sub-deck-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
}

.empty-inline-box {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 28px 16px;
  color: var(--c-text-tertiary);
  font-size: 13px;
}
.empty-inline-icon {
  font-size: 20px;
  color: var(--c-text-tertiary);
}
.empty-inline-text {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}
.empty-inline-hint {
  color: var(--c-text-tertiary);
  font-size: 12px;
}
.empty-inline-link {
  padding: 0;
  height: auto;
  font-size: 12px;
}

.workspace-grid { display: grid; grid-template-columns: minmax(260px, 330px) minmax(0, 1fr); gap: 16px; }
.lower-grid { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(320px, .85fr); gap: 16px; margin-top: 16px; }
.panel { border: 1px solid var(--app-line); border-radius: var(--radius-lg); background: var(--c-bg-elevated); box-shadow: var(--shadow-xs); }

.device-panel {
  padding: 16px;
  display: flex;
  flex-direction: column;
  height: 100%;
}

.panel-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}
.panel-head-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
.purge-offline-btn {
  font-size: 11px;
  padding: 0 4px;
  height: 24px;
}
.panel-title-row h2 {
  margin: 0;
  color: var(--c-text);
  font-size: 16px;
  font-weight: 600;
}

.device-filter-bar {
  margin-top: 10px;
  width: 100%;
}
.device-filter-bar :deep(.ant-radio-group) {
  display: flex;
  width: 100%;
}
.device-filter-bar :deep(.ant-radio-button-wrapper) {
  flex: 1;
  text-align: center;
  font-size: 12px;
}

.device-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-right: 2px;
  margin-top: 10px;
}

.device-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  background: var(--c-bg-subtle);
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: all 150ms ease;
}

.device-row:hover {
  border-color: var(--app-cyan);
  background: var(--c-primary-soft);
}

.device-row.selected {
  border-color: var(--app-cyan);
  background: var(--c-primary-soft);
  box-shadow: 0 0 0 1px var(--app-cyan);
}

.device-row.offline {
  opacity: 0.65;
}

.device-row-main {
  display: flex;
  flex-direction: column;
  gap: 3px;
  flex: 1;
  min-width: 0;
}

.device-name-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.device-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.device-status-badge {
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 4px;
}
.device-status-badge.online {
  color: #10b981;
  background: rgba(16, 185, 129, 0.1);
}
.device-status-badge.offline {
  color: #94a3b8;
  background: rgba(148, 163, 184, 0.12);
}

.device-meta-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--c-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.device-brand {
  color: var(--c-text-secondary);
}

.conn-tag {
  display: inline-flex;
  align-items: center;
  padding: 0 4px;
  border-radius: 3px;
  font-size: 10px;
  font-weight: 600;
  line-height: 15px;
  flex-shrink: 0;
}
.conn-tag.wifi {
  color: #0284c7;
  background: rgba(2, 132, 199, 0.12);
}
.conn-tag.usb {
  color: #6366f1;
  background: rgba(99, 102, 241, 0.12);
}

.device-empty-filter {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 32px 16px;
  color: var(--c-text-tertiary);
  font-size: 12px;
  text-align: center;
}
.empty-filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.device-focus {
  flex-shrink: 0;
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
}
.focus-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.focus-identity {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.focus-kicker {
  font-size: 10px;
  color: var(--c-text-tertiary);
}
.focus-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.device-specs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-top: 8px;
  color: var(--c-text-secondary);
  font-size: 11px;
}
.offline-guidance {
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  background: rgba(148, 163, 184, 0.08);
  border: 1px dashed var(--c-border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.offline-hint {
  font-size: 11px;
  color: var(--c-text-secondary);
  line-height: 1.4;
}
.offline-actions-row {
  display: flex;
  gap: 6px;
  width: 100%;
}
.offline-scan-btn {
  flex: 1;
}
.offline-del-btn {
  flex-shrink: 0;
}
.lease-banner {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 11px;
  padding: 8px 9px;
  border: 1px solid var(--c-warning);
  border-radius: 7px;
  background: var(--c-warning-soft);
  color: var(--c-warning);
  font-size: 10px;
}
.focus-actions {
  display: flex;
  gap: 7px;
  margin-top: 13px;
}

.launch-panel { min-width: 0; }.launch-head p { max-width: 630px; margin: 8px 0 0; color: var(--c-text-secondary); font-size: 12px; line-height: 1.6; }.launch-signal { color: var(--c-text-tertiary); font-size: 11px; white-space: nowrap; }
.mode-switch {
  display: inline-flex;
  gap: 4px;
  margin: 24px 0 20px;
  padding: 4px;
  border-radius: 8px;
  background: var(--c-bg-subtle);
}
.mode-switch button {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 8px 13px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
}
.mode-switch button.active {
  background: var(--c-bg-elevated);
  color: var(--app-cyan);
  box-shadow: var(--shadow-sm);
}
.launch-form {
  max-width: 730px;
}
.form-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 7px;
}
.form-header-row label {
  margin-bottom: 0;
  color: var(--c-text-secondary);
  font-size: 11px;
  font-weight: 600;
}
.quick-create-btn {
  padding: 0;
  height: auto;
  font-size: 11px;
  cursor: pointer;
}
.case-empty-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 16px;
  margin-top: 24px;
  padding: 40px 24px;
  border: 1px dashed var(--c-border);
  border-radius: 12px;
  background: var(--c-bg-subtle);
  transition: border-color 0.2s ease;
}
.case-empty-card:hover {
  border-color: var(--app-cyan);
}
.empty-card-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}
.empty-card-icon {
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  font-size: 24px;
  color: var(--app-cyan);
  border-radius: 12px;
  background: var(--c-primary-soft);
}
.empty-card-text strong {
  display: block;
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text);
  margin-bottom: 4px;
}
.empty-card-text p {
  margin: 0;
  font-size: 12px;
  color: var(--c-text-tertiary);
  line-height: 1.5;
}
.target-device-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding: 8px 12px;
  border-radius: 6px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border-subtle);
  font-size: 12px;
}
.target-label {
  color: var(--c-text-secondary);
}
.target-none {
  color: var(--c-warning);
}
.launch-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
}
.launch-two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin: 12px 0 16px;
}
.launch-form > label,
.launch-two-col label {
  display: block;
  margin-bottom: 7px;
  color: var(--c-text-secondary);
  font-size: 11px;
  font-weight: 600;
}
.launch-form > .ant-select {
  width: 100%;
}
.selection-card {
  margin-top: 16px;
  padding: 16px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  background: var(--c-bg-subtle);
}
.selection-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 9px;
}
.selection-title strong {
  color: var(--c-text);
  font-size: 13px;
}
.selection-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 8px;
  color: var(--c-text-secondary);
  font-size: 11px;
}
.selection-meta span + span {
  position: relative;
}
.selection-meta span + span::before {
  position: absolute;
  left: -9px;
  color: var(--c-border-strong);
  content: '·';
}

.activity-list,
.apk-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-top: 15px;
}
.activity-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 9px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
}
.activity-row:hover {
  background: var(--c-bg-subtle);
}
.activity-mark,
.apk-mark {
  display: grid;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 8px;
  background: var(--c-primary-soft);
  color: var(--app-cyan);
  font-size: 13px;
}
.activity-mark.activity-special {
  background: rgba(238, 117, 87, 0.12);
  color: var(--app-copper);
}
.activity-main,
.apk-main {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 3px;
}
.activity-main strong,
.apk-main strong {
  overflow: hidden;
  color: var(--c-text);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.activity-main small,
.apk-main small {
  overflow: hidden;
  color: var(--c-text-tertiary);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.apk-row { display: flex; align-items: center; gap: 10px; padding: 8px; border-bottom: 1px solid var(--c-border-subtle); }.apk-row:last-child { border-bottom: 0; }.apk-mark { background: var(--c-primary-soft); color: var(--c-primary); }.apk-code { color: var(--c-text-tertiary); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 10px; }.compatibility-strip { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--c-border-subtle); }.strip-label { display: inline-flex; align-items: center; gap: 5px; margin-right: 4px; color: var(--c-text-secondary); font-size: 10px; font-weight: 600; }.compatibility-chip { padding: 4px 8px; border-radius: var(--radius-xs); background: var(--c-bg-subtle); color: var(--c-text-secondary); font-size: 10px; }.compatibility-empty { color: var(--c-text-tertiary); font-size: 10px; }


@media (max-width: 1050px) { .app-hero { flex-direction: column; }.hero-controls { flex-basis: auto; width: min(100%, 360px); }.signal-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }.lower-grid { grid-template-columns: 1fr; } }
@media (max-width: 760px) { .workspace-grid { display: block; }.launch-panel { margin-top: 16px; }.app-hero { padding: 16px 20px; }.device-panel, .launch-panel, .activity-panel, .asset-panel { padding: 16px; }.launch-two-col { grid-template-columns: 1fr; }.signal-grid { gap: 8px; }.signal-card { min-height: 96px; padding: 16px; }.signal-card strong { font-size: 24px; }.launch-signal { display: none; } }
@media (prefers-reduced-motion: reduce) { .device-row { transition: none; } }

.device-panel :deep(.ant-empty-image),
.activity-panel :deep(.ant-empty-image),
.asset-panel :deep(.ant-empty-image) {
  display: none;
}

.device-panel :deep(.ant-empty-description),
.activity-panel :deep(.ant-empty-description),
.asset-panel :deep(.ant-empty-description) {
  margin-top: 0;
  color: var(--c-text-tertiary);
}

.worker-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  padding: 4px 10px;
  border-radius: 14px;
  cursor: pointer;
  font-size: 11px;
  white-space: nowrap;
  flex-shrink: 0;
  color: var(--c-text-secondary);
  transition: all 0.2s ease;
}
.worker-status-pill:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-soft);
}
.worker-status-pill .pill-action-hint {
  font-size: 10px;
  color: var(--c-primary);
  opacity: 0.85;
  margin-left: 2px;
}

.node-modal-content {
  padding: 4px 0;
}
.mode-summary-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-radius: 8px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  margin-bottom: 16px;
}
.mode-icon-wrap {
  width: 38px;
  height: 38px;
  border-radius: 8px;
  background: rgba(99, 102, 241, 0.1);
  color: #6366f1;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  flex-shrink: 0;
}
.mode-icon-wrap.wifi {
  background: rgba(16, 185, 129, 0.1);
  color: #10b981;
}
.mode-info {
  flex: 1;
  min-width: 0;
}
.mode-info strong {
  display: block;
  font-size: 13px;
  color: var(--c-text);
  margin-bottom: 2px;
}
.mode-info p {
  margin: 0;
  font-size: 11px;
  color: var(--c-text-secondary);
  line-height: 1.4;
}

.quick-launch-section {
  padding: 4px 0;
}
.quick-step-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text);
  margin-bottom: 4px;
}
.quick-step-desc {
  font-size: 11px;
  color: var(--c-text-secondary);
  margin-bottom: 10px;
  line-height: 1.4;
}
.quick-action-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.code-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: #1e293b;
  color: #f1f5f9;
  border-radius: 6px;
  font-family: Consolas, Monaco, monospace;
  font-size: 11px;
  margin-bottom: 12px;
}
.code-box code {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #38bdf8;
}

.worker-ops-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 11px;
  color: var(--c-text-tertiary);
  margin-top: 10px;
}

.wifi-connect-box {
  padding: 14px 16px;
  background: var(--c-bg-subtle);
  border: 1px dashed var(--c-border);
  border-radius: 8px;
}
.wifi-input-row {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}
.wifi-tip {
  font-size: 11px;
  color: var(--c-text-tertiary);
  line-height: 1.4;
}

.worker-online-card {
  padding: 10px 14px;
  background: rgba(16, 185, 129, 0.05);
  border: 1px solid rgba(16, 185, 129, 0.2);
  border-radius: 8px;
  margin-bottom: 16px;
}
.worker-online-title {
  font-size: 12px;
  font-weight: 600;
  color: #10b981;
  margin-bottom: 6px;
}
.worker-node-item {
  font-size: 11px;
  padding: 4px 0;
  border-bottom: 1px dashed rgba(16, 185, 129, 0.15);
}
.worker-node-item:last-child {
  border-bottom: none;
}
.worker-node-header {
  display: flex;
  justify-content: space-between;
  color: var(--c-text);
  font-weight: 500;
}
.worker-node-meta {
  display: flex;
  gap: 12px;
  color: var(--c-text-secondary);
  font-size: 10px;
}
</style>

<template>
  <div class="graphite-page app-workbench">
    <header class="view-heading">
      <h1>{{ t('app_workbench.title') }}</h1>
      <div class="view-actions">
        <a-button :loading="loading" @click="refreshAll">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
        <a-button
          v-if="selectedProjectId"
          @click="historyDrawerOpen = true"
        >
          <HistoryOutlined />
          {{ appDraftCount ? t('recording_history.open_button_with_count', { count: appDraftCount }) : t('recording_history.open_button') }}
        </a-button>
        <a-dropdown :trigger="['click']">
          <a-button>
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
              <a-menu-item key="ios">
                <MobileOutlined /> {{ t('app_workbench.ios_preview') }}
              </a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
        <a-button
          v-if="selectedProjectId && activeTab === 'case' && androidCases.length > 0"
          type="primary"
          data-testid="header-create-android-case"
          :disabled="!canModify || loading || positiveInt(route.query.project_id) !== selectedProjectId"
          @click="openCreateCase"
        >
          <PlusOutlined /> {{ t('app_workbench.new_android_case') }}
        </a-button>
      </div>
    </header>

    <div class="device-context view-actions">
      <a-tooltip
        :title="
          !adbAvailable
            ? `ADB 不可用：${adbUnavailableReason}`
            : isDesktopClient
              ? `当前桌面客户端内置 ADB 已就绪（已连接 ${localDeviceCount} 台设备）`
              : workers.length
                ? `当前已有 ${workers.length} 个远程执行节点在线`
                : '暂未检测到在线执行节点'
        "
      >
        <div
          class="worker-status-pill"
          data-testid="adb-status-pill"
          :class="{
            active: adbAvailable && (hasLocalEngine || workers.length > 0),
            offline: !adbAvailable || (!hasLocalEngine && workers.length === 0),
          }"
        >
          <span class="live-dot" :class="{ muted: !adbAvailable || (!hasLocalEngine && workers.length === 0) }" />
          <span v-if="!adbAvailable">ADB 不可用 · {{ adbUnavailableReason }}</span>
          <span v-else-if="isDesktopClient">内置 ADB 就绪 · {{ localDeviceCount }} 台已连接</span>
          <span v-else-if="workers.length">{{ t('app_workbench.worker_online', { count: workers.length }) }} · {{ onlineDeviceCount }} 台已连接</span>
          <span v-else>{{ t('app_workbench.worker_offline') }}</span>
        </div>
      </a-tooltip>
      <div class="inline-telemetry-strip" aria-label="Android workspace summary">
        <span class="telemetry-pill">{{ t('app_workbench.device_label_short') }} <b>{{ onlineDeviceCount }}/{{ devices.length }}</b></span>
        <span class="telemetry-pill">{{ t('app_workbench.case_label_short') }} <b>{{ androidCases.length }}</b><small> ({{ t('app_workbench.ready_count', { count: readyAndroidCaseCount }) }})</small></span>
        <span class="telemetry-pill">APK <b>{{ apks.length }}</b></span>
        <span class="telemetry-pill" :class="{ 'is-active': activeRunCount > 0 }">{{ t('app_workbench.running') }} <b>{{ activeRunCount }}</b></span>
      </div>
      <button
        type="button"
        class="device-pool-toggle-btn"
        :class="{ 'is-primary': devices.length === 0 && !devicePoolVisible }"
        :aria-expanded="devicePoolVisible"
        data-test="toggle-device-pool"
        @click="toggleDevicePool"
      >
        <MobileOutlined /> {{ devicePoolToggleLabel }}
      </button>
    </div>

    <div
      v-if="selectedProjectId && !adbAvailable"
      class="adb-unavailable-alert"
      data-testid="adb-unavailable-alert"
      role="alert"
    >
      <div class="adb-unavailable-text">
        <strong>ADB 不可用</strong>
        <span>原因：{{ adbUnavailableReason }}。请检查本机 ADB 安装与环境变量，或改用 WiFi / 远程节点接入设备。</span>
      </div>
      <div class="adb-unavailable-actions">
        <a-button size="small" :loading="recheckingAdb" data-testid="adb-recheck-btn" @click="recheckAdb">
          <ReloadOutlined /> 重新检测 ADB
        </a-button>
        <a-button size="small" type="link" data-testid="adb-fallback-node-btn" @click="() => openNodeModal('direct')">
          <WifiOutlined /> 配置 WiFi / 远程节点
        </a-button>
      </div>
    </div>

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
              </div>
            </div>
            <div class="device-pool-connect-bar" data-testid="device-pool-connect-bar">
              <a-button
                size="small"
                :loading="scanning"
                :disabled="!canUsbScan"
                data-testid="pool-usb-scan-btn"
                :title="!canManageDevices ? '只读权限无法扫描设备' : (!adbAvailable ? `ADB 不可用：${adbUnavailableReason}` : '扫描本机或在线节点的 USB 设备')"
                @click="scanDevices"
              >
                <ReloadOutlined /> {{ isDesktopClient ? 'USB 扫描' : '扫描设备' }}
              </a-button>
              <a-button
                size="small"
                :disabled="!canManageDevices || !hasWifiConnectTarget"
                data-testid="pool-wifi-connect-btn"
                @click="() => openNodeModal('direct')"
              >
                <WifiOutlined /> WiFi 连接
              </a-button>
              <a-button
                size="small"
                data-testid="pool-remote-node-btn"
                @click="() => openNodeModal('desktop')"
              >
                <DesktopOutlined /> {{ workers.length ? `远程节点 (${workers.length})` : '远程节点' }}
              </a-button>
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
          <div v-else class="device-onboarding-empty" data-testid="device-pool-onboarding">
            <MobileOutlined class="onboarding-empty-icon" />
            <p class="onboarding-empty-desc">{{ emptyDeviceDescription }}</p>
            <div v-if="!adbAvailable" class="onboarding-empty-actions">
              <a-button size="small" :loading="recheckingAdb" @click="recheckAdb">
                <ReloadOutlined /> 重新检测 ADB
              </a-button>
            </div>
          </div>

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
              <span class="offline-hint"><ExclamationCircleOutlined /> 设备已离线。请检查 USB 连线、开启调试授权，或点击重新扫描。</span>
              <div class="offline-actions-row">
                <a-button size="small" :loading="scanning" :disabled="!canUsbScan" class="offline-scan-btn" @click="scanDevices">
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
            </div>
          </div>
        </aside>

        <!-- 右侧：分 Tab 主工作区 -->
        <main class="main-panel panel">
          <div class="workspace-tabs" role="tablist">
            <button type="button" class="tab-btn" :disabled="!projectReady" :class="{ active: activeTab === 'case' }" @click="switchMainTab('case')">
              <MobileOutlined /> {{ t('app_workbench.android_case') }}
              <span v-if="androidCases.length" class="tab-badge">{{ androidCases.length }}</span>
            </button>
            <button type="button" class="tab-btn" :disabled="!projectReady" :class="{ active: activeTab === 'mirror' }" data-testid="app-tab-mirror" @click="switchMainTab('mirror')">
              <EyeOutlined /> {{ t('app_workbench.mirror_tab') }}
            </button>
            <button type="button" class="tab-btn" :disabled="!projectReady" :class="{ active: activeTab === 'special' }" @click="switchMainTab('special')">
              <ThunderboltOutlined /> {{ t('app_workbench.special_task') }}
              <span v-if="specialTasks.length" class="tab-badge">{{ specialTasks.length }}</span>
            </button>
            <button type="button" class="tab-btn" :disabled="!projectReady" :class="{ active: activeTab === 'agent' }" @click="switchMainTab('agent')">
              <RobotOutlined /> {{ t('app_workbench.ai_explore') }}
            </button>
            <button type="button" class="tab-btn" :disabled="!projectReady" :class="{ active: activeTab === 'activity' }" @click="switchMainTab('activity')">
              <HistoryOutlined /> {{ t('app_workbench.activity_title') }}
              <span v-if="recentActivities.length" class="tab-badge">{{ recentActivities.length }}</span>
            </button>
            <button type="button" class="tab-btn" :disabled="!projectReady" :class="{ active: activeTab === 'assets' }" @click="switchMainTab('assets')">
              <AndroidOutlined /> {{ t('app_workbench.asset_title') }}
              <span v-if="apks.length" class="tab-badge">{{ apks.length }}</span>
            </button>
          </div>

          <!-- Tab 1: 高密度 Android 用例列表、选中用例明细与运行观察（三栏结构） -->
          <div v-show="activeTab === 'case'" class="tab-pane case-tab-pane">
            <div class="app-case-split">
              <aside v-if="selectedProjectId" class="app-module-rail">
                <ModuleTree
                  :key="selectedProjectId"
                  :project-id="selectedProjectId"
                  :selected-module-id="selectedModuleId"
                  module-type="app"
                  show-reset
                  :reset-disabled="!selectedModuleId"
                  :editable="canModify"
                  @select="handleModuleSelect"
                  @reset="handleModuleReset"
                  @changed="loadProjectModules(selectedProjectId, projectDataSequence)"
                />
                <div class="app-rail-divider" />
                <div class="app-rail-links">
                  <button type="button" @click="switchMainTab('assets')">
                    <span>APK 资产</span><strong>{{ apks.length }}</strong>
                  </button>
                  <button type="button" @click="historyDrawerOpen = true">
                    <span>录制记录</span><strong>{{ recordingRecords.length }}</strong>
                  </button>
                  <button type="button" @click="switchMainTab('special')">
                    <span>专项任务</span><strong>{{ specialTasks.length }}</strong>
                  </button>
                </div>
              </aside>
              <div class="app-case-main">
                <div
                  v-if="onlineDeviceCount === 0 && !loading && positiveInt(route.query.project_id) === selectedProjectId"
                  class="device-onboarding-banner"
                  :class="{ 'is-disconnected': disconnectedRecoveryNotice || devices.length > 0 }"
                  data-testid="device-onboarding-banner"
                >
                  <div class="onboarding-banner-text">
                    <strong>
                      {{
                        disconnectedRecoveryNotice || devices.length > 0
                          ? '设备已离线 · 未保存步骤已保留'
                          : '暂无在线设备 · 可直接手动编排用例'
                      }}
                    </strong>
                    <span>{{ caseBannerDeviceHint }}</span>
                  </div>
                </div>
                <div
                  v-if="disconnectedRecoveryNotice && ((recordedDraftSteps.length > 0 && recordedDraftProjectId === selectedProjectId) || caseDrawerOpen)"
                  class="disconnect-recovery-banner"
                  data-testid="device-disconnect-recovery"
                >
                  <span>设备在编辑期间已断开，未保存的编排步骤与草稿已保留；依赖真机的录制与执行已禁用，重新连接并扫描设备后即可恢复操作。</span>
                </div>
                <div v-if="recordedDraftSteps.length && recordedDraftProjectId === selectedProjectId" class="draft-row">
                  <a-button type="link" :disabled="!canModify" @click="openRecordedDraft">
                    {{ t('app_workbench.edit_recorded_draft', { count: recordedDraftSteps.length }) }}
                  </a-button>
                </div>
                <div v-if="!androidCases.length && !loading && positiveInt(route.query.project_id) === selectedProjectId" class="case-empty-card empty-guide-hero">
                  <div class="empty-card-content">
                    <MobileOutlined class="empty-card-icon" />
                    <div class="empty-card-text">
                      <strong>{{ t('app_workbench.no_cases_title') }}</strong>
                      <p>{{ emptyCaseGuidance }}</p>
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
                      <div class="readiness-filter-pills" role="group" aria-label="用例就绪度筛选">
                        <button type="button" :class="{ active: readinessFilter === 'all' }" @click="readinessFilter = 'all'">
                          全部 {{ moduleScopedCases.length }}
                        </button>
                        <button type="button" :class="{ active: readinessFilter === 'ready' }" @click="readinessFilter = 'ready'">
                          已就绪 {{ moduleReadyCount }}
                        </button>
                        <button type="button" :class="{ active: readinessFilter === 'pending' }" @click="readinessFilter = 'pending'">
                          待完善 {{ moduleScopedCases.length - moduleReadyCount }}
                        </button>
                      </div>
                    </div>
                    <div class="dense-toolbar-right">
                      <button
                        type="button"
                        class="target-device-chip"
                        :aria-expanded="devicePoolVisible"
                        @click="toggleDevicePool"
                      >
                        <span v-if="selectedDevice" class="record-state" :data-status="effectiveDeviceStatus(selectedDevice) === 'online' ? 'passed' : 'pending'">
                          {{ selectedDevice.name || selectedDevice.model || selectedDevice.serial }} · {{ deviceStatusLabel(effectiveDeviceStatus(selectedDevice)) }}
                        </span>
                        <span v-else>{{ t('case.studio.choose_device') }}</span>
                        <DownOutlined />
                      </button>
                      <a-button type="link" size="small" class="quick-create-btn" @click="openAndroidCases">
                        {{ t('app_workbench.manage_cases') }}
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
                            <button class="dense-name-text" type="button" :aria-pressed="selectedCaseId === c.id">{{ c.name }}</button>
                          </td>
                          <td><code class="dense-code">{{ c.case_code }}</code></td>
                          <td>
                            {{ c.priority }}
                            <span class="dense-level">{{ t(`case.levels.${c.case_level}`) }}</span>
                          </td>
                          <td>
                            <span class="record-state" :data-status="c.is_ready_for_execution ? 'passed' : 'pending'">
                              {{ t(c.is_ready_for_execution ? 'case.studio.ready' : 'case.studio.missing') }}
                            </span>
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
                      <span>{{ caseSearchKeyword ? `没有匹配 “${caseSearchKeyword}” 的 Android 用例` : '当前模块暂无 Android 用例' }}</span>
                    </div>
                  </div>

                  <!-- 选中用例详细信息面板（内联展示步骤管道与执行配置） -->
                  <section v-if="selectedAndroidCase" class="selected-case-inspector" aria-label="选中用例详情">
                    <div class="inspector-head">
                      <div class="inspector-title-group">
                        <code class="inspector-code">{{ selectedAndroidCase.case_code }}</code>
                        <h3 class="inspector-title">{{ selectedAndroidCase.name }}</h3>
                        <span class="inspector-pill">{{ selectedAndroidCase.priority }} · {{ t(`case.levels.${selectedAndroidCase.case_level}`) }}</span>
                        <span class="record-state" :data-status="selectedAndroidCase.is_ready_for_execution ? 'passed' : 'pending'">
                          {{ t(selectedAndroidCase.is_ready_for_execution ? 'case.studio.ready' : 'case.studio.missing') }}
                        </span>
                      </div>
                      <div class="inspector-actions">
                        <a-button
                          type="primary"
                          size="small"
                          :disabled="!canRunAndroidCase || runLoading"
                          :loading="runLoading"
                          @click="runAndroidCase"
                        >
                          <PlayCircleOutlined /> {{ selectedDevice ? `在 ${selectedDevice.name || selectedDevice.model || selectedDevice.serial} 上运行` : '运行用例' }}
                        </a-button>
                        <a-button size="small" :disabled="!canModify" @click="openEditCaseById(selectedAndroidCase.id)">
                          编排步骤
                        </a-button>
                        <a-button size="small" data-testid="inspector-mirror-btn" :disabled="!canMirrorSelectedDevice" @click="openPreview">
                          <EyeOutlined /> 投屏录制
                        </a-button>
                      </div>
                    </div>

                    <p v-if="selectedAndroidCase.summary" class="inspector-summary">{{ selectedAndroidCase.summary }}</p>

                    <div class="inspector-steps">
                      <div class="inspector-section-head">
                        <span>低代码步骤预览</span>
                        <small>{{ selectedCaseSteps.length || selectedAndroidCase.step_count || 0 }} 个步骤</small>
                      </div>
                      <a-spin :spinning="caseDetailLoading" size="small">
                        <div v-if="selectedCaseSteps.length" class="inspector-step-chips">
                          <span
                            v-for="(step, idx) in selectedCaseSteps.slice(0, 8)"
                            :key="idx"
                            class="inspector-step-chip"
                            :class="{ 'is-disabled': step.disabled }"
                          >
                            <b>{{ idx + 1 }}</b>
                            <span class="chip-action">{{ step.action }}</span>
                            <span v-if="step.name" class="chip-name">{{ step.name }}</span>
                          </span>
                          <span v-if="selectedCaseSteps.length > 8" class="inspector-step-more">
                            +{{ selectedCaseSteps.length - 8 }} 更多步骤
                          </span>
                        </div>
                        <div v-else class="inspector-step-empty">
                          {{ selectedAndroidCase.script_status === 'generated' ? '当前用例为脚本模式（uiautomator2 + pytest）' : '暂无低代码步骤，点击「编排步骤」或「投屏录制」添加步骤' }}
                        </div>
                      </a-spin>
                    </div>

                    <div class="inspector-meta-grid">
                      <div>
                        <span>目标应用包名</span>
                        <strong>{{ selectedCaseConfigSummary.packageName }}</strong>
                      </div>
                      <div>
                        <span>执行录屏</span>
                        <strong>{{ selectedCaseConfigSummary.recordVideo }}</strong>
                      </div>
                      <div>
                        <span>严格回放模式</span>
                        <strong>{{ selectedCaseConfigSummary.strictReplay }}</strong>
                      </div>
                      <div>
                        <span>最近更新</span>
                        <strong>{{ formatTime(selectedCaseDetail?.updated_at || selectedAndroidCase.updated_at) }}</strong>
                      </div>
                    </div>
                  </section>

                  <div v-if="runAndroidCaseDisabledReason" class="run-guidance">
                    {{ runAndroidCaseDisabledReason }}
                  </div>
                </div>
              </div>

              <!-- 右侧：运行观察与当前真机快捷态 -->
              <aside class="app-observe-rail">
                <div class="observe-head">
                  <h3>运行观察</h3>
                  <a-button type="link" size="small" @click="switchMainTab('activity')">全部记录</a-button>
                </div>
                <div class="observe-kpi-row">
                  <div>
                    <strong>{{ androidRunStats.passRate }}</strong>
                    <span>通过率</span>
                  </div>
                  <div>
                    <strong>{{ androidRunStats.failedCount }}</strong>
                    <span>失败/异常</span>
                  </div>
                  <div>
                    <strong>{{ androidRunStats.avgDuration }}</strong>
                    <span>平均耗时</span>
                  </div>
                </div>
                <div v-if="androidRuns.length" class="observe-run-list">
                  <button
                    v-for="run in androidRuns.slice(0, 6)"
                    :key="run.id"
                    type="button"
                    class="observe-run-row"
                    @click="openActivity({ key: `case-${run.id}`, kind: 'case', id: run.id, name: run.case_name || `#${run.id}`, status: run.status, device: run.environment, created_at: run.created_at })"
                  >
                    <span class="observe-dot" :class="`status-${run.status}`" />
                    <span class="observe-run-main">
                      <strong>{{ run.case_name || `Run #${run.id}` }}</strong>
                      <small>{{ runStatusLabel(run.status) }} · {{ run.duration_ms != null ? `${(run.duration_ms / 1000).toFixed(1)}s` : '—' }}</small>
                    </span>
                  </button>
                </div>
                <div v-else class="observe-empty">暂无最近运行记录</div>

                <div v-if="selectedDevice" class="observe-device-card">
                  <div class="observe-device-top">
                    <span class="observe-device-dot" :class="`status-${effectiveDeviceStatus(selectedDevice)}`" />
                    <strong>{{ selectedDevice.name || selectedDevice.model || selectedDevice.serial }}</strong>
                  </div>
                  <div class="observe-device-meta">
                    <span>{{ selectedDevice.os_version ? `Android ${selectedDevice.os_version}` : 'Android 真机' }}</span>
                    <span>{{ selectedDevice.resolution || '—' }}</span>
                  </div>
                  <a-button block size="small" :disabled="effectiveDeviceStatus(selectedDevice) === 'offline'" @click="openPreview">
                    <EyeOutlined /> 打开真机投屏
                  </a-button>
                </div>
                <div v-else class="observe-device-card observe-device-onboarding" data-testid="observe-device-onboarding">
                  <div class="observe-device-top">
                    <span class="observe-device-dot status-offline" />
                    <strong>{{ devices.length > 0 ? '设备当前离线' : '暂无在线设备' }}</strong>
                  </div>
                  <p class="observe-onboarding-hint">{{ observeDeviceHint }}</p>
                </div>
              </aside>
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
            <div class="sub-deck-card natural-deck-card" data-testid="recent-runs-section">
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
            <div class="sub-deck-card natural-deck-card" data-testid="apk-assets-section">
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
            <div
              v-if="!selectedDevice || effectiveDeviceStatus(selectedDevice) === 'offline'"
              class="mirror-onboarding-state"
              data-testid="mirror-device-onboarding"
            >
              <MobileOutlined class="empty-card-icon" />
              <strong class="mirror-onboarding-title">
                {{ selectedDevice ? `${selectedDevice.name || selectedDevice.model || selectedDevice.serial} 当前离线` : '暂无在线设备' }}
              </strong>
              <p class="mirror-onboarding-desc">{{ mirrorOnboardingDescription }}</p>
              <div class="mirror-onboarding-actions">
                <a-button size="small" @click="switchMainTab('case')">
                  返回编排用例
                </a-button>
              </div>
            </div>
            <DeviceMirrorStage
              v-else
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
      :module-id="usingRecordedDraft ? draftModuleId : (selectedModuleId ?? defaultModuleId)"
      :project-id="selectedProjectId"
      :edit-case="editingCase"
      :initial-steps="usingRecordedDraft ? recordedDraftSteps : null"
      :initial-device-serial="usingRecordedDraft ? recordedDeviceSerial : null"
      :initial-name="usingRecordedDraft ? recordedDraftName : undefined"
      :allow-run="canModify && !lease && !runLoading && devices.some((d) => effectiveDeviceStatus(d) === 'online')"
      :suggested-device="!editingCase && !usingRecordedDraft && selectedDevice && effectiveDeviceStatus(selectedDevice) === 'online' ? selectedDevice : null"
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
          <!-- Tab 0: 桌面端客户端模式 -->
          <a-tab-pane key="desktop" tab="ATP-Desktop 客户端模式">
            <div v-if="isDesktopClient" class="mode-summary-banner">
              <div class="mode-icon-wrap">
                <DesktopOutlined class="mode-icon" />
              </div>
              <div class="mode-info">
                <strong>桌面客户端本地直连模式</strong>
                <p>当前客户端已内置 ADB 与本地执行网关，插入本机 USB 真机即可直接投屏、录制并执行用例，无需额外启动命令行 Worker。</p>
              </div>
              <a-tag v-if="adbAvailable" :color="localDeviceCount > 0 ? 'green' : 'blue'">
                {{ localDeviceCount > 0 ? `${localDeviceCount} 台本机设备在线` : '内置 ADB 就绪' }}
              </a-tag>
              <a-tag v-else color="orange">
                ADB 不可用
              </a-tag>
            </div>
            <div v-else class="mode-summary-banner">
              <div class="mode-icon-wrap">
                <DesktopOutlined class="mode-icon" />
              </div>
              <div class="mode-info">
                <strong>使用 ATP-Desktop 桌面客户端接入本地 USB 真机</strong>
                <p>旧版外置命令行 Worker 已下线。请在连接 USB 手机的 Windows / macOS 电脑上运行 <code>ATP-Desktop</code> 客户端登录当前平台，设备会自动认领并支持本地 60FPS 投屏与执行。</p>
              </div>
            </div>
            <div class="quick-action-row">
              <a-button v-if="isDesktopClient" type="primary" :loading="clientSyncing" @click="syncDesktopDevices">
                <ReloadOutlined /> 立即同步本机设备
              </a-button>
              <a-button @click="refreshWorkers">
                <ReloadOutlined /> 刷新远程节点
              </a-button>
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
              <p v-if="!hasWifiConnectTarget" class="quick-step-desc" style="color: var(--c-warning)">
                {{
                  isDesktopClient && !adbAvailable
                    ? `本机 ADB 不可用（${adbUnavailableReason}），且当前未检测到在线的远端 Worker，请先修复本机 ADB 或启动远端 Worker。`
                    : '当前未检测到在线的远端 Worker 且未在 ATP-Desktop 客户端内运行，请先启动远端 Worker 或使用 ATP-Desktop 客户端连接。'
                }}
              </p>
              <p v-else-if="isDesktopClient && adbAvailable && (!wifiWorkerId || wifiWorkerId === localClientWorkerId)" class="quick-step-desc">
                将通过当前电脑的 ATP-Desktop 内置 ADB 直连该局域网手机（无需远端 Worker）：
              </p>
              <p v-else class="quick-step-desc">确保手机与目标执行节点网络互通并开启了网络调试，在此输入手机 IP 地址即可建立直连：</p>
              <div class="wifi-input-row">
                <a-select
                  v-if="hasWifiConnectTarget"
                  v-model:value="wifiWorkerId"
                  placeholder="选择连接载体"
                  :allow-clear="!(isDesktopClient && adbAvailable)"
                  style="width: 190px;"
                >
                  <a-select-option
                    v-if="isDesktopClient && adbAvailable"
                    :key="localClientWorkerId || '__local_desktop__'"
                    :value="localClientWorkerId || '__local_desktop__'"
                  >
                    本机桌面端 · 本地 ADB
                  </a-select-option>
                  <a-select-option v-for="w in workers" :key="w.worker_id" :value="w.worker_id">
                    Worker: {{ w.hostname || w.worker_id }}
                  </a-select-option>
                </a-select>
                <a-input v-model:value="wifiHostInput" placeholder="输入手机局域网 IP" style="flex: 2;" />
                <a-input-number v-model:value="wifiPortInput" :min="1024" :max="65535" placeholder="端口 5555" style="width: 100px;" />
                <a-button type="primary" :loading="connectingWifi" :disabled="!canManageDevices || !hasWifiConnectTarget" @click="quickConnectWifiDevice">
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
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import {
  AndroidOutlined,
  AppstoreOutlined,
  DeleteOutlined,
  DesktopOutlined,
  DownOutlined,
  ExclamationCircleOutlined,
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
import { useClientApp } from '@/composables/useClientApp'
import DeviceMirrorStage from '@/views/device/components/DeviceMirrorStage.vue'
import AndroidCaseDrawer from '@/views/case/AndroidCaseDrawer.vue'
import AndroidAgentPanel from '@/views/workbench/AndroidAgentPanel.vue'
import ModuleTree from '@/components/common/ModuleTree.vue'
import RecordingHistoryDrawer from '@/components/common/RecordingHistoryDrawer.vue'
import {
  collectModuleIds,
  errorMessage,
  formatDeviceScopeLabel,
  formatDeviceStatusLabel,
  formatRunStatusLabel,
  formatSize,
  formatSourceTypeLabel,
  formatTaskTypeLabel,
  formatTime,
  positiveInt,
  taskTypeColor,
} from './appWorkbenchHelpers'
import { useAppDeviceLease } from './useAppDeviceLease'
import type { AndroidRecordedStepDraft } from '@/utils/androidRecording'
import { subscribeMirrorSyncEvent } from '@/utils/mirrorSync'
import { filterCompatibleModuleTree } from '@/utils/moduleTree'

type LaunchMode = 'case' | 'special'
const {
  clientInfo,
  isClientMode: isDesktopClient,
  isLocalUsbConnected,
  localDeviceCount,
  clientSyncing,
  syncLocalDevicesNow,
  refreshClientInfo,
} = useClientApp()
const localClientWorkerId = computed(() =>
  isDesktopClient.value && clientInfo.value?.client_id ? `client:${clientInfo.value.client_id}` : undefined,
)
const hasLocalEngine = computed(() => isDesktopClient.value)
const adbAvailable = computed(() => clientInfo.value?.adb_available !== false)
const hasWifiConnectTarget = computed(() => (isDesktopClient.value && adbAvailable.value) || workers.value.length > 0)
const adbUnavailableReason = computed(() => {
  if (adbAvailable.value) return ''
  return clientInfo.value?.last_error?.trim() || '未检测到可用 ADB 工具或本地驱动未就绪'
})
const recheckingAdb = ref(false)
const emptyDeviceDescription = computed(() => {
  if (!adbAvailable.value) {
    return `本机 ADB 不可用（${adbUnavailableReason.value}）。可使用上方「WiFi 连接」或「远程节点」，或在排查后重新检测 ADB。`
  }
  if (isDesktopClient.value) {
    return '暂无本机 ADB 设备。请通过上方「USB 扫描」、「WiFi 连接」或「远程节点」接入真机，当前仍可直接编排用例。'
  }
  return '暂无在线设备。请通过上方「USB 扫描」、「WiFi 连接」或「远程节点」接入设备，当前仍可直接编排用例。'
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
  if (device.status === 'offline' && isDesktopClient.value && isLocalUsbConnected(device)) {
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
const DEVICE_POOL_PREF_KEY = 'atp.appWorkbench.devicePoolVisible'
function loadDevicePoolPreference(): boolean {
  try {
    return typeof window !== 'undefined' && window.localStorage?.getItem(DEVICE_POOL_PREF_KEY) === '1'
  } catch {
    return false
  }
}
const devicePoolVisible = ref<boolean>(loadDevicePoolPreference())
function toggleDevicePool() {
  devicePoolVisible.value = !devicePoolVisible.value
  try {
    window.localStorage?.setItem(DEVICE_POOL_PREF_KEY, devicePoolVisible.value ? '1' : '0')
  } catch {
    // ignore storage errors
  }
}
const selectedModuleId = ref<number | null>(null)



const readinessFilter = ref<'all' | 'ready' | 'pending'>('all')
const selectedCaseDetail = ref<CaseDetailItem | null>(null)
const caseDetailLoading = ref(false)
let selectedCaseDetailSeq = 0

function handleModuleSelect(moduleId: number | null) {
  selectedModuleId.value = moduleId
}

function handleModuleReset() {
  selectedModuleId.value = null
}

const moduleScopedCases = computed(() => {
  const modIds = selectedModuleId.value != null ? collectModuleIds(projectModules.value, selectedModuleId.value) : null
  if (!modIds) return androidCases.value
  return androidCases.value.filter((c) => Boolean(c.module_id && modIds.has(c.module_id)))
})

const moduleReadyCount = computed(() => moduleScopedCases.value.filter((c) => c.is_ready_for_execution).length)

const filteredAndroidCases = computed(() => {
  const kw = caseSearchKeyword.value.trim().toLowerCase()
  return moduleScopedCases.value.filter((c) => {
    if (readinessFilter.value === 'ready' && !c.is_ready_for_execution) return false
    if (readinessFilter.value === 'pending' && c.is_ready_for_execution) return false
    if (!kw) return true
    return c.name.toLowerCase().includes(kw) || c.case_code.toLowerCase().includes(kw)
  })
})

type PreviewStep = { action: string; name?: string; disabled?: boolean }

const selectedCaseSteps = computed<PreviewStep[]>(() => {
  const cfg = selectedCaseDetail.value?.config as Record<string, unknown> | undefined
  if (!Array.isArray(cfg?.steps)) return []
  return cfg.steps
    .filter((s): s is Record<string, unknown> => Boolean(s && typeof s === 'object'))
    .map((s) => ({
      action: String(s.action || 'step'),
      name: typeof s.name === 'string' && s.name.trim() ? s.name.trim() : undefined,
      disabled: s.disabled === true,
    }))
})

const selectedCaseConfigSummary = computed(() => {
  const cfg = (selectedCaseDetail.value?.config || {}) as Record<string, unknown>
  const apkId = typeof cfg.apk_id === 'number' ? cfg.apk_id : undefined
  const matchedApk = apkId ? apks.value.find((a) => a.id === apkId) : undefined
  const pkg =
    (typeof cfg.app_package === 'string' && cfg.app_package.trim()) ||
    matchedApk?.package_name ||
    matchedApk?.filename ||
    '未指定'
  return {
    packageName: pkg,
    recordVideo: cfg.record_video ? '已开启' : '未开启',
    strictReplay: cfg.strict_replay ? '严格回放' : '标准执行',
  }
})

const androidRunStats = computed(() => {
  const total = androidRuns.value.length
  if (!total) {
    return { passRate: '—', failedCount: 0, avgDuration: '—' }
  }
  const passed = androidRuns.value.filter((r) => r.status === 'passed').length
  const failedCount = androidRuns.value.filter((r) => r.status === 'failed' || r.status === 'error').length
  const durations = androidRuns.value
    .map((r) => r.duration_ms)
    .filter((d): d is number => typeof d === 'number' && Number.isFinite(d) && d >= 0)
  const avgMs = durations.length ? durations.reduce((a, b) => a + b, 0) / durations.length : null
  return {
    passRate: `${Math.round((passed / total) * 100)}%`,
    failedCount,
    avgDuration: avgMs != null ? `${(avgMs / 1000).toFixed(1)}s` : '—',
  }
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
const runLoading = ref(false)
const previewOpen = computed({
  get: () => activeTab.value === 'mirror',
  set: (val: boolean) => {
    activeTab.value = val ? 'mirror' : 'case'
  },
})
const caseDrawerOpen = ref(false)
const editingCase = ref<CaseDetailItem | { id: number } | null>(null)
const recordedDraftName = ref('')
const restoredModuleId = ref<number | null>(null)
const draftModuleId = computed(() => agentModuleOptions.value.find(item => item.id === restoredModuleId.value)?.id ?? defaultModuleId.value)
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
let projectSequence = 0
let projectDataSequence = 0

const selectedProject = computed(() => projects.value.find((project) => project.id === selectedProjectId.value))
// 补齐 project_id 时主布局会重建工作台，避免在旧实例上响应第一次点选。
const projectReady = computed(() => Boolean(selectedProject.value && positiveInt(route.query.project_id) === selectedProjectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, selectedProject.value?.current_user_role))
const canManageDevices = computed(() => canEditProjectAssets(auth.user?.role))
const selectedDevice = computed(() => devices.value.find((device) => device.id === selectedDeviceId.value) || null)
const selectedAndroidCase = computed(() => filteredAndroidCases.value.find((item) => item.id === selectedCaseId.value) || null)

async function loadSelectedCaseDetail(caseId: number | null) {
  const seq = ++selectedCaseDetailSeq
  if (!caseId) {
    selectedCaseDetail.value = null
    caseDetailLoading.value = false
    return
  }
  if (typeof caseApi?.get !== 'function') {
    selectedCaseDetail.value = null
    return
  }
  caseDetailLoading.value = true
  try {
    const detail = await caseApi.get(caseId)
    if (seq !== selectedCaseDetailSeq || workbenchUnmounted) return
    selectedCaseDetail.value = detail ?? null
  } catch {
    if (seq !== selectedCaseDetailSeq || workbenchUnmounted) return
    selectedCaseDetail.value = null
  } finally {
    if (seq === selectedCaseDetailSeq) {
      caseDetailLoading.value = false
    }
  }
}

watch(
  filteredAndroidCases,
  (list) => {
    if (!list.length) {
      selectedCaseId.value = undefined
      return
    }
    if (!selectedCaseId.value || !list.some((item) => item.id === selectedCaseId.value)) {
      selectedCaseId.value = list[0]?.id
    }
  },
)

watch(
  () => selectedAndroidCase.value?.id ?? null,
  (nextId) => {
    void loadSelectedCaseDetail(nextId)
  },
  { immediate: true },
)
const selectedSpecialTask = computed(() => specialTasks.value.find((task) => task.id === selectedSpecialTaskId.value) || null)
const selectedApk = computed(() => apks.value.find((apk) => apk.id === selectedApkId.value) || null)
const onlineDevices = computed(() => devices.value.filter((device) => effectiveDeviceStatus(device) !== 'offline'))
const onlineDeviceCount = computed(() => onlineDevices.value.length)
const offlineDeviceCount = computed(() => devices.value.filter((device) => effectiveDeviceStatus(device) === 'offline').length)
const disconnectedRecoveryNotice = ref(false)
let switchingProject = false
watch(
  onlineDeviceCount,
  (nextCount, prevCount) => {
    if (switchingProject || !selectedProjectId.value) {
      disconnectedRecoveryNotice.value = false
      return
    }
    if (prevCount > 0 && nextCount === 0) {
      disconnectedRecoveryNotice.value = true
    } else if (nextCount > 0) {
      disconnectedRecoveryNotice.value = false
    }
  },
  { flush: 'sync' },
)
const devicePoolToggleLabel = computed(() => {
  if (devicePoolVisible.value) return t('app_workbench.collapse_device_pool')
  if (devices.value.length === 0) return '接入设备'
  return t('app_workbench.expand_device_pool')
})
const canUsbScan = computed(() => Boolean(canManageDevices.value && (isDesktopClient.value ? adbAvailable.value : workers.value.length > 0)))
const caseBannerDeviceHint = computed(() => {
  if (devices.value.length > 0 || disconnectedRecoveryNotice.value) {
    return devicePoolVisible.value
      ? '依赖真机的录制与执行已禁用，未保存步骤已保留。请在左侧已展开的设备池面板重连或重新扫描设备以恢复操作，也可继续编排用例。'
      : '依赖真机的录制与执行已禁用，未保存步骤已保留。可从上方展开设备池重连或重新扫描恢复，也可直接编排用例。'
  }
  return devicePoolVisible.value
    ? '暂无在线设备。请在左侧已展开的设备池面板选择 USB 扫描、WiFi 连接或远程节点，也可直接编排用例。'
    : '暂无在线设备。可从上方接入设备，也可直接编排用例。'
})
const emptyCaseGuidance = computed(() => {
  if (onlineDeviceCount.value > 0) {
    return devicePoolVisible.value
      ? '当前项目暂无 Android 测试用例，你可以直接新建用例或在左侧设备池选择设备投屏录制。'
      : '当前项目暂无 Android 测试用例，你可以直接新建用例，或打开「真机操控台」投屏录制。'
  }
  return devicePoolVisible.value
    ? '当前项目暂无 Android 测试用例。请在左侧已展开的设备池面板接入设备后投屏录制，也可直接新建并编排用例。'
    : '当前项目暂无 Android 测试用例。暂无在线设备。可从上方接入设备，也可直接编排用例。'
})
const observeDeviceHint = computed(() => {
  if (devices.value.length > 0 || disconnectedRecoveryNotice.value) {
    return devicePoolVisible.value
      ? '当前设备已离线，未保存步骤已保留；请在左侧已展开的设备池面板重连或扫描恢复，当前仍可手动编排步骤。'
      : '当前设备已离线，未保存步骤已保留；可从上方展开设备池重连恢复，当前仍可手动编排步骤。'
  }
  return devicePoolVisible.value
    ? '请在左侧已展开的设备池面板通过 USB 扫描、WiFi 连接或远程节点接入真机；当前仍可手动编排步骤。'
    : '暂无在线设备。可从上方接入设备，也可直接编排用例。'
})
const mirrorOnboardingDescription = computed(() => {
  if (selectedDevice.value) {
    return devicePoolVisible.value
      ? '当前设备已离线，真机投屏与实时录制已暂停（未保存步骤已保留）。请在左侧已展开的设备池面板重新扫描或切换其他在线设备，也可返回「Android 用例」继续编排。'
      : '当前设备已离线，真机投屏与实时录制已暂停（未保存步骤已保留）。可从上方展开设备池检查连接并重新扫描恢复，也可返回「Android 用例」手动编排。'
  }
  return devicePoolVisible.value
    ? '暂无在线设备。请在左侧已展开的设备池面板选择 USB 扫描、WiFi 连接或远程节点接入真机，也可返回「Android 用例」直接编排用例。'
    : '暂无在线设备。可从上方接入设备，也可直接编排用例。'
})
const {
  scanning,
  leaseLoading,
  lease,
  deletingDeviceId,
  purgingOffline,
  scanDevices,
  deleteOfflineDevice,
  purgeOfflineDevices,
  acquireLease,
  stopLeaseHeartbeat,
  releaseLease,
  releaseLeaseOnPageHide,
} = useAppDeviceLease({
  devices,
  displayDevices,
  workers,
  selectedProjectId,
  selectedDeviceId,
  selectedDevice,
  canManageDevices,
  isDesktopClient,
  effectiveDeviceStatus,
  syncLocalDevicesNow,
  loadWorkers,
  loadDevices,
  getProjectDataSequence: () => projectDataSequence,
  isUnmounted: () => workbenchUnmounted,
  t,
})

const nodeModalOpen = ref(false)
const nodeModalTab = ref<'desktop' | 'direct'>('desktop')
const wifiHostInput = ref('')
const wifiWorkerId = ref<string | undefined>(undefined)
const wifiPortInput = ref(5555)
const connectingWifi = ref(false)
let workbenchUnmounted = false

function isWifiDevice(device: DeviceItem): boolean {
  return Boolean(device.ip_address || (device.serial && device.serial.includes(':')))
}

async function refreshWorkers() {
  if (selectedProjectId.value) {
    const projectId = selectedProjectId.value
    const sequence = projectDataSequence
    await loadWorkers(projectId, sequence)
    if (!isCurrentProjectData(sequence, projectId) || workbenchUnmounted) return
    if (workers.value.length) {
      message.success(`检测到 ${workers.value.length} 个节点在线`)
    } else {
      message.info('当前暂无在线远程节点')
    }
  }
}

async function syncDesktopDevices() {
  await scanDevices()
}

async function quickConnectWifiDevice() {
  if (!canManageDevices.value) return
  if (!hasWifiConnectTarget.value) {
    message.warning('当前没有可用的远端 Worker 或本地桌面端，请先启动远端 Worker 或使用 ATP-Desktop 客户端')
    return
  }
  if (!wifiHostInput.value.trim()) {
    message.warning('请输入设备 IP 地址')
    return
  }
  connectingWifi.value = true
  try {
    const localDesktopReady = isDesktopClient.value && adbAvailable.value
    const rawWid = wifiWorkerId.value
      || (localDesktopReady ? (localClientWorkerId.value || '__local_desktop__') : workers.value[0]?.worker_id)
    const wid = rawWid === '__local_desktop__' ? localClientWorkerId.value : rawWid
    const res = await deviceApi.connect({
      host: wifiHostInput.value.trim(),
      port: Number(wifiPortInput.value) || 5555,
      ...(wid ? { worker_id: wid } : {}),
    })
    if (res.success) {
      message.success(`WiFi 设备 ${res.serial} 连接成功！`)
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
const canMirrorSelectedDevice = computed(() => Boolean(selectedDevice.value && effectiveDeviceStatus(selectedDevice.value) !== 'offline'))
const canRunAndroidCase = computed(() => Boolean(canModify.value && selectedDevice.value && effectiveDeviceStatus(selectedDevice.value) === 'online' && selectedAndroidCase.value?.is_ready_for_execution && !lease.value && !runLoading.value))
const canRunSpecialTask = computed(() => Boolean(canModify.value && selectedSpecialTask.value && !lease.value && !runLoading.value))
const runAndroidCaseDisabledReason = computed(() => {
  if (canRunAndroidCase.value || runLoading.value) return ''
  if (!canModify.value) return '当前项目为只读权限，无法触发执行'
  if (lease.value) return '当前已占用设备，请先释放占用再执行'
  if (!selectedDevice.value) return t('case.studio.offline')
  const devStatus = effectiveDeviceStatus(selectedDevice.value)
  if (devStatus === 'offline') return '当前选中设备已离线（未保存步骤已保留），依赖真机的录制与执行已禁用；请在设备池重新连接或扫描后恢复操作。'
  if (devStatus === 'busy') return '当前选中设备正被占用（执行中/投屏控制），请先释放后再运行'
  if (!selectedAndroidCase.value) return ''
  if (!selectedAndroidCase.value.is_ready_for_execution) return t('case.studio.missing')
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

function deviceStatusLabel(status: DeviceItem['status']) {
  return formatDeviceStatusLabel(status, t)
}

function taskTypeLabel(type: TaskType) {
  return formatTaskTypeLabel(type, t)
}

function sourceTypeLabel(source: string) {
  return formatSourceTypeLabel(source, t)
}

function deviceScopeLabel(scope: string) {
  return formatDeviceScopeLabel(scope, t)
}

function runStatusLabel(status?: string | null) {
  return formatRunStatusLabel(status, t)
}

function syncRoute() {
  return router.replace({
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
    if (positiveInt(route.query.project_id) !== selectedProjectId.value) await syncRoute()
    if (sequence !== projectSequence || workbenchUnmounted) return
    await loadProjectData()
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

async function loadProjectData(options: { autoSelectDevice?: boolean } = {}) {
  const { autoSelectDevice = true } = options
  const projectId = selectedProjectId.value
  const sequence = ++projectDataSequence
  if (!projectId) {
    disconnectedRecoveryNotice.value = false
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
    if (autoSelectDevice) {
      if (!selectedDeviceId.value || !devices.value.some((device) => device.id === selectedDeviceId.value)) {
        selectedDeviceId.value = onlineDevices.value[0]?.id ?? devices.value[0]?.id ?? null
      }
    } else if (selectedDeviceId.value && !devices.value.some((device) => device.id === selectedDeviceId.value)) {
      selectedDeviceId.value = null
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
    const fullTree = await projectApi.getModules(projectId)
    if (isCurrentProjectData(sequence, projectId)) {
      projectModules.value = filterCompatibleModuleTree(Array.isArray(fullTree) ? fullTree : [], 'app')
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

async function applyProjectSelection(nextProjectId: number | null) {
  const sequence = ++projectSequence
  switchingProject = true
  disconnectedRecoveryNotice.value = false
  selectedProjectId.value = nextProjectId
  selectedModuleId.value = null
  selectedCaseId.value = undefined
  selectedSpecialTaskId.value = undefined
  selectedApkId.value = undefined
  launchDeviceId.value = null
  try {
    if (sequence === projectSequence && !workbenchUnmounted) await loadProjectData()
  } finally {
    if (sequence === projectSequence) switchingProject = false
  }
}

watch(
  () => positiveInt(route.query.project_id),
  (nextProjectId) => {
    if (nextProjectId === selectedProjectId.value) return
    void applyProjectSelection(nextProjectId)
  },
)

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

async function executeAndroidCase(current: CaseSummaryItem, device: DeviceItem) {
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

async function runAndroidCase() {
  const current = selectedAndroidCase.value
  const device = selectedDevice.value
  if (!current || !device || !canRunAndroidCase.value) return
  await executeAndroidCase(current, device)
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
async function recheckAdb() {
  recheckingAdb.value = true
  try {
    await refreshClientInfo()
    if (adbAvailable.value) {
      message.success('本机 ADB 已就绪')
      if (isDesktopClient.value && canManageDevices.value) {
        await scanDevices()
      }
    } else {
      message.warning(`ADB 仍不可用：${adbUnavailableReason.value}`)
    }
  } finally {
    recheckingAdb.value = false
  }
}

function openNodeModal(tab: 'desktop' | 'direct' = 'desktop') {
  nodeModalTab.value = tab
  const localDesktopReady = isDesktopClient.value && adbAvailable.value
  const localId = localClientWorkerId.value || '__local_desktop__'
  if (!wifiWorkerId.value || (!localDesktopReady && wifiWorkerId.value === localId)) {
    wifiWorkerId.value = localDesktopReady
      ? localId
      : workers.value[0]?.worker_id
  }
  nodeModalOpen.value = true
}

function handleToolbarToolAction(info: { key: string | number }) {
  const key = String(info.key)
  if (key === 'node') openNodeModal()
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
  const localDraft = loadLocalRecordingDraft(projectId, 'android', auth.user?.id)
  if (recordedDraftSteps.value.length && recordedDraftProjectId.value === projectId && !canRefreshOpenDraft) return
  if (serverDraft) {
    recordedDraftSteps.value = serverDraft.steps.map((step) => ({
      action: step.action,
      name: step.name,
      params: { ...(step.params || {}) },
    }))
    restoredModuleId.value = localDraft?.recordId === serverDraft.id ? localDraft.moduleId ?? null : null
    recordedDraftName.value = serverDraft.title || ''
    recordedDeviceSerial.value = serverDraft.device_serial ?? null
    recordedDraftProjectId.value = projectId
    activeRecordingRecordId.value = serverDraft.id
    return
  }
  if (recordedDraftSteps.value.length && recordedDraftProjectId.value === projectId) return
  if (localDraft?.steps.length) {
    restoredModuleId.value = localDraft.moduleId ?? null
    recordedDraftSteps.value = localDraft.steps.map((step) => ({
      action: step.action,
      name: step.name,
      params: { ...(step.params || {}) },
    }))
    recordedDraftName.value = localDraft.title || ''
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
  restoredModuleId.value = null
  recordedDraftName.value = ''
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
  restoredModuleId.value = null
  recordedDraftName.value = ''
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
  restoredModuleId.value = null
  recordedDraftName.value = record.title || ''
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
  const targetId = selectedAndroidCase.value.id
  try {
    const detail =
      selectedCaseDetail.value?.id === targetId
        ? selectedCaseDetail.value
        : await caseApi.get(targetId)
    if (!detail) {
      message.error(t('app_workbench.load_case_failed'))
      return
    }
    editingCase.value = detail
    usingRecordedDraft.value = false
    activeRecordingRecordId.value = null
    caseDrawerOpen.value = true
  } catch (err: unknown) {
    message.error(errorMessage(err, t('app_workbench.load_case_failed')))
  }
}

async function handleCaseSaved(caseId?: number, runTarget?: { deviceId: number; projectId: number }) {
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
    const isSaveAndRun = Boolean(runTarget && caseId && runTarget.projectId === selectedProjectId.value)
    await loadProjectData({ autoSelectDevice: !isSaveAndRun })
    if (caseId) selectedCaseId.value = caseId
    else if (!wasEdit) selectedCaseId.value = undefined
    const activeId = selectedCaseId.value ?? null
    if (activeId) {
      void loadSelectedCaseDetail(activeId)
    }
    if (!isSaveAndRun || !runTarget || !caseId) return
    const target = devices.value.find((device) => device.id === runTarget.deviceId)
    const targetCase = androidCases.value.find((item) => item.id === caseId) ?? selectedAndroidCase.value
    if (
      !target
      || !targetCase
      || targetCase.id !== caseId
      || !targetCase.is_ready_for_execution
      || effectiveDeviceStatus(target) !== 'online'
      || !canModify.value
      || lease.value
      || runLoading.value
    ) {
      message.warning(t('case.studio.run_blocked'))
      return
    }
    selectedDeviceId.value = target.id
    await executeAndroidCase(targetCase, target)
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

let unsubscribeMirrorSync: (() => void) | null = null

onMounted(() => {
  void refreshClientInfo()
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

<style scoped src="./AppWorkbenchView.css"></style>

<template>
  <div v-if="isStandaloneMirrorWindow" class="standalone-mirror-host">
    <DeviceMirrorStage
      v-if="mirrorDevice"
      :open="mirrorOpen"
      :device="mirrorDevice"
      :can-modify="canOperateDevices"
      show-close
      @close="closeMirror(true)"
    />
    <div v-else class="standalone-mirror-loading">
      <a-spin :tip="t('device.connecting')" />
    </div>
  </div>
  <div v-else class="page-shell device-page">
    <!-- 顶部场景化上下文与二级导航条 (对齐参考图：首页 / APP 自动化 / 设备管理 + 二级功能Tab) -->
    <!-- 页面标题与全局操作栏 -->
    <header class="page-header-row page-header">
      <div class="header-titles">
        <h1 class="main-title toolbar-title">{{ t('device.title') }}</h1>
      </div>
      <div class="header-actions">
        <!-- 第一个按钮为 handleScan，保证既有测试 wrapper.findAll('button')[0] 行为一致 -->
        <a-tooltip title="刷新设备状态">
          <a-button class="action-icon-btn" :loading="scanning" @click="handleScan">
            <ReloadOutlined />
          </a-button>
        </a-tooltip>
        <a-button class="action-btn" :loading="scanning" @click="handleScan">
          <SyncOutlined /> 同步 ADB
        </a-button>
        <a-button
          v-if="canOperateDevices"
          class="action-btn"
          :disabled="prototypeData || !metricTargets.length"
          :loading="collecting"
          @click="collectMetrics"
        ><ThunderboltOutlined /> {{ t('device.collect_metrics', { count: metricTargets.length }) }}</a-button>
        <a-button type="primary" class="action-btn add-btn" @click="openRemoteConnectModal">
          <LinkOutlined /> 接入远程设备
        </a-button>
        <div class="view-mode-toggle">
          <a-tooltip title="卡片矩阵视图">
            <button
              :class="['view-toggle-btn', { active: viewMode === 'card' }]"
              @click="viewMode = 'card'"
            >
              <AppstoreOutlined />
            </button>
          </a-tooltip>
          <a-tooltip title="数据表格视图">
            <button
              :class="['view-toggle-btn', { active: viewMode === 'table' }]"
              @click="viewMode = 'table'"
            >
              <BarsOutlined />
            </button>
          </a-tooltip>
        </div>
      </div>
    </header>

    <a-modal v-model:open="metricsOpen" :title="t('device.metrics_title')" :footer="null">
      <a-list :data-source="metricRows" :loading="collecting" size="small">
        <template #renderItem="{ item }">
          <a-list-item>
            <a-space direction="vertical" size="small">
              <strong>{{ item.label }}</strong>
              <span v-if="item.error">{{ item.error }}</span>
              <span v-else>{{ t('device.metrics_result', {
                battery: item.battery_pct ?? '—', temperature: item.temperature_c ?? '—',
                memory: item.available_memory_mib ?? '—',
              }) }}</span>
            </a-space>
          </a-list-item>
        </template>
      </a-list>
    </a-modal>

    <!-- Worker 状态与设备分组简报 -->
    <div class="worker-status-bar">
      <div class="worker-status-item">
        <template v-if="isDesktopClient">
          <span class="worker-label">本机桌面端:</span>
          <span class="worker-online">
            {{ localClientLabel }} · 内置 ADB 就绪 ({{ localDeviceCount }} 台本地在线)
          </span>
          <a-tag v-if="workers.length" color="blue" style="margin-left: 8px; font-size: 11px">
            远端 Worker: {{ workers.length }} 个在线
          </a-tag>
          <a-tag v-else style="margin-left: 8px; font-size: 11px">
            远端 Worker: 0（仅使用本机 ADB）
          </a-tag>
        </template>
        <template v-else>
          <span class="worker-label">{{ t('device.worker.title') }}:</span>
          <span v-if="workers.length" class="worker-online">
            {{ workers.map((worker) => worker.worker_id).join(', ') }} · {{ t('device.worker.online') }}
          </span>
          <span v-else class="worker-offline">{{ t('device.worker.offline') }}</span>
          <a-tag
            v-if="localWorkerIdentity && isLocalWorkerOnline"
            color="green"
            style="margin-left: 8px; font-size: 11px"
          >
            本机 ADB: {{ localWorkerIdentity.worker_id }}
          </a-tag>
          <a-tag
            v-else-if="localWorkerIdentity && !isLocalWorkerOnline"
            color="orange"
            style="margin-left: 8px; font-size: 11px"
          >
            本机 Worker ({{ localWorkerIdentity.worker_id }}) 未注册到当前服务端
          </a-tag>
        </template>
      </div>
      <div class="group-chips">
        <span class="group-label">设备组:</span>
        <a-space wrap size="small">
          <a-tag
            v-for="group in groups"
            :key="group.id"
            closable
            class="group-tag"
            @close.prevent="confirmDeleteGroup(group)"
            @click="openGroup(group)"
          >
            {{ group.name }} ({{ group.devices.length }})
          </a-tag>
          <a-button type="dashed" size="small" class="new-group-btn" @click="openGroup()">+ {{ t('device.groups.new') }}</a-button>
        </a-space>
      </div>
    </div>

    <!-- 状态胶囊统计过滤器 (参考图：全部 5 | 空闲 1 | 在线 0 | 已锁定 0 | 离线 4) -->
    <div class="status-pill-row">
      <div class="status-pills">
        <button
          :class="['status-pill', { active: activeStatusPill === 'all' }]"
          @click="setStatusPill('all')"
        >
          全部 <span class="pill-count">{{ devices.length }}</span>
        </button>
        <button
          :class="['status-pill', { active: activeStatusPill === 'online' }]"
          @click="setStatusPill('online')"
        >
          在线 <span class="pill-count">{{ deviceStats.online }}</span>
        </button>
        <button
          :class="['status-pill', { active: activeStatusPill === 'busy' }]"
          @click="setStatusPill('busy')"
        >
          已锁定 <span class="pill-count">{{ deviceStats.busy }}</span>
        </button>
        <button
          :class="['status-pill', { active: activeStatusPill === 'offline' }]"
          @click="setStatusPill('offline')"
        >
          离线 <span class="pill-count">{{ deviceStats.offline }}</span>
        </button>
      </div>
    </div>

    <!-- 多维属性过滤检索条 (搜索 + 平台/状态/品牌/系统版本 + 最近同步时间) -->
    <div class="filter-controls-row">
      <div class="filter-controls-left">
        <a-input-search
          v-model:value="keyword"
          placeholder="搜索设备 ID、型号或标签"
          allow-clear
          class="search-input-box"
        />
        <a-select
          v-model:value="selectedWorkerId"
          placeholder="执行节点 (全部)"
          allow-clear
          class="filter-select"
          @change="handleWorkerChange"
        >
          <a-select-option
            v-if="localClientWorkerId"
            :key="localClientWorkerId"
            :value="localClientWorkerId"
          >
            {{ localClientLabel }} [本机桌面端]
          </a-select-option>
          <a-select-option
            v-for="worker in workers"
            :key="worker.worker_id"
            :value="worker.worker_id"
          >
            {{ worker.hostname || worker.worker_id }} ({{ worker.worker_id }}){{ localWorkerIdentity?.worker_id === worker.worker_id ? ' [本机]' : '' }}
          </a-select-option>
        </a-select>
        <a-select
          v-model:value="statusFilter"
          placeholder="状态"
          allow-clear
          class="filter-select"
          @change="loadDevices"
        >
          <a-select-option value="online">{{ t('device.statuses.online') }}</a-select-option>
          <a-select-option value="offline">{{ t('device.statuses.offline') }}</a-select-option>
          <a-select-option value="busy">{{ t('device.statuses.busy') }}</a-select-option>
        </a-select>
        <a-select
          v-model:value="brandFilter"
          placeholder="品牌"
          allow-clear
          class="filter-select"
        >
          <a-select-option value="all">全部品牌</a-select-option>
          <a-select-option value="Xiaomi">小米 (Xiaomi)</a-select-option>
          <a-select-option value="OPPO">OPPO</a-select-option>
          <a-select-option value="vivo">vivo</a-select-option>
          <a-select-option value="Huawei">华为 (Huawei)</a-select-option>
          <a-select-option value="Samsung">三星 (Samsung)</a-select-option>
          <a-select-option value="Google">Google</a-select-option>
          <a-select-option value="Apple">Apple</a-select-option>
        </a-select>
        <a-select
          v-model:value="versionFilter"
          placeholder="系统版本"
          allow-clear
          class="filter-select"
        >
          <a-select-option value="all">全部版本</a-select-option>
          <a-select-option value="15">Android 15</a-select-option>
          <a-select-option value="14">Android 14</a-select-option>
          <a-select-option value="13">Android 13</a-select-option>
          <a-select-option value="10">Android 10</a-select-option>
        </a-select>
      </div>
      <div class="filter-controls-right">
        <span class="sync-time-badge">最近同步: {{ lastSyncTime }}</span>
      </div>
    </div>

    <div class="device-content-split" :class="{ 'has-inline-stage': mirrorOpen && mirrorDevice && !isStandaloneMirrorWindow }">
      <div class="device-main-list-col">
        <!-- 视图 1：高保真真机硬件卡片矩阵 -->
        <DeviceMatrixPanel
      v-show="viewMode === 'card'"
      :devices="displayDevices"
      :can-claim="isAdmin"
      :can-reboot="isAdmin && !prototypeData"
      :rebooting="rebooting"
      @reboot="confirmReboot"
      @edit="openEdit"
      @claim="openClaimModal"
      @delete="handleDelete"
      @use="openMirror"
      @disconnect="handleRemoteDisconnect"
    />

    <!-- 视图 2：数据表格视图 (并保留在 DOM 保证现有自动化与 TableStub 测试全通过) -->
    <div v-show="viewMode === 'table'" class="table-card-wrap">
      <a-table
        :columns="columns"
        :data-source="displayDevices"
        :loading="loading"
        row-key="id"
        size="middle"
        :pagination="false"
        :locale="{ emptyText: t('device.empty') }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'status'">
            <a-badge
              :status="statusBadge(record.status)"
              :text="statusLabel(record.status)"
            />
          </template>

          <template v-if="column.key === 'device_info'">
            <div>
              {{ record.brand }} {{ record.model }}
              <a-tag v-if="record.serial && record.serial.includes(':') && !isLocalDevice(asDevice(record))" color="blue" style="margin-left: 6px; font-size: 11px">
                WiFi ADB
              </a-tag>
              <a-tag v-if="isLocalDevice(asDevice(record))" color="green" style="margin-left: 4px; font-size: 11px">
                {{ record.serial && record.serial.includes(':') ? '本机桌面 · WiFi' : '本机桌面 · USB' }}
              </a-tag>
              <a-tag
                v-else-if="record.connection_mode === 'client_owned' || (record.worker_id && record.worker_id.startsWith('client:'))"
                color="cyan"
                style="margin-left: 4px; font-size: 11px"
              >
                桌面端 · {{ record.worker_hostname || record.client_id || record.worker_id }}
              </a-tag>
              <a-tag v-else-if="record.worker_hostname || record.worker_id || record.client_id" style="margin-left: 4px; font-size: 11px">
                Worker · {{ record.worker_hostname || record.worker_id || record.client_id }}
              </a-tag>
              <a-tag v-else color="orange" style="margin-left: 4px; font-size: 11px">
                待认领
              </a-tag>
            </div>
            <div style="color: var(--c-text-tertiary); font-size: 12px">{{ record.serial }}</div>
          </template>

          <template v-if="column.key === 'os'">
            Android {{ record.os_version }}
            <span v-if="record.sdk_version" style="color: var(--c-text-tertiary)">(API {{ record.sdk_version }})</span>
          </template>

          <template v-if="column.key === 'last_seen'">
            {{ record.last_seen_at ? formatTime(record.last_seen_at) : '-' }}
          </template>

          <template v-if="column.key === 'action'">
            <a-space>
              <a-button
                v-if="record.status !== 'offline'"
                type="link"
                size="small"
                @click="openMirror(asDevice(record))"
              >
                <EyeOutlined /> {{ t('device.mirror') }}
              </a-button>
              <a-button type="link" size="small" @click="openEdit(asDevice(record))">{{ t('common.edit') }}</a-button>
              <a-button
                v-if="isAdmin && !prototypeData"
                type="link"
                size="small"
                :disabled="record.status !== 'online' || rebooting"
                @click="confirmReboot(asDevice(record))"
              >{{ t('device.reboot') }}</a-button>
              <a-button
                v-if="!record.worker_id && isAdmin"
                type="link"
                size="small"
                @click="openClaimModal(asDevice(record))"
              >
                认领
              </a-button>
              <a-popconfirm
                v-if="record.serial && record.serial.includes(':')"
                title="确定要断开该远程设备的 ADB 连接吗？"
                @confirm="handleRemoteDisconnect(asDevice(record))"
              >
                <a-button type="link" size="small" style="color: #fa8c16">
                  <DisconnectOutlined /> 断开
                </a-button>
              </a-popconfirm>
              <a-popconfirm
                v-if="canOperateDevices"
                :title="t('device.recovery_confirm')"
                @confirm="handleDisconnectionRecovery(asDevice(record))"
              >
                <a-button type="link" size="small" :loading="recoveringDeviceId === record.id">
                  {{ t('device.recover_lease') }}
                </a-button>
              </a-popconfirm>
              <a-button
                v-if="isAdmin"
                type="link"
                size="small"
                @click="openForceTakeoverModal(asDevice(record))"
              >
                {{ t('device.force_takeover') }}
              </a-button>
              <a-popconfirm :title="t('device.confirm_delete')" @confirm="handleDelete(record.id)">
                <a-button type="link" size="small" danger>{{ t('common.delete') }}</a-button>
              </a-popconfirm>
            </a-space>
          </template>
        </template>
      </a-table>
    </div>
      </div>

      <!-- 嵌入式真机操控工作台（仿 AutoDroid，无弹窗遮罩） -->
      <section v-if="mirrorOpen && mirrorDevice && !isStandaloneMirrorWindow" class="inline-mirror-dock">
        <DeviceMirrorStage
          :open="mirrorOpen"
          :device="mirrorDevice"
          :can-modify="canOperateDevices"
          show-close
          @close="closeMirror"
          @popout="closeMirror(false)"
        />
      </section>
    </div>

    <!-- 编辑设备弹窗 -->
    <a-modal
      v-model:open="editOpen"
      :title="t('device.edit')"
      :ok-text="t('common.save')"
      :cancel-text="t('common.cancel')"
      :confirm-loading="saving"
      @ok="handleSave"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('device.fields.name')">
          <a-input v-model:value="editForm.name" :placeholder="t('device.placeholders.name')" />
        </a-form-item>
        <a-form-item :label="t('device.fields.description')">
          <a-textarea v-model:value="editForm.description" :placeholder="t('device.placeholders.description')" :rows="3" />
        </a-form-item>
      </a-form>
    </a-modal>

    <!-- 管理员强制接管租约弹窗 -->
    <a-modal
      v-model:open="takeoverOpen"
      :title="t('device.takeover_title')"
      :ok-text="t('common.confirm')"
      :cancel-text="t('common.cancel')"
      :confirm-loading="takingOver"
      @ok="handleForceTakeover"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('device.takeover_ttl')">
          <a-input-number v-model:value="takeoverForm.ttl_seconds" :min="30" :max="7200" style="width: 100%" />
        </a-form-item>
        <a-form-item :label="t('device.takeover_reason')">
          <a-input v-model:value="takeoverForm.reason" :placeholder="t('device.takeover_reason_placeholder')" />
        </a-form-item>
      </a-form>
    </a-modal>

    <!-- 分组弹窗 -->
    <a-modal v-model:open="groupOpen" :title="t('device.groups.edit')" :confirm-loading="groupSaving" @ok="saveGroup">
      <a-form layout="vertical">
        <a-form-item :label="t('device.groups.name')" required><a-input v-model:value="groupForm.name" /></a-form-item>
        <a-form-item :label="t('device.groups.members')">
          <a-select v-model:value="groupForm.device_ids" mode="multiple" style="width: 100%">
            <a-select-option v-for="device in devices" :key="device.id" :value="device.id">{{ device.name || device.model || device.serial }}</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item :label="t('device.fields.description')"><a-textarea v-model:value="groupForm.description" :rows="3" /></a-form-item>
      </a-form>
    </a-modal>

    <!-- 认领历史设备弹窗 -->
    <a-modal
      v-model:open="claimOpen"
      title="认领设备归属节点"
      ok-text="确认认领"
      :cancel-text="t('common.cancel')"
      :confirm-loading="claiming"
      @ok="handleClaimSubmit"
    >
      <a-form layout="vertical">
        <a-form-item label="目标设备">
          <a-input :value="claimTarget ? `${claimTarget.brand || ''} ${claimTarget.model || ''} (${claimTarget.serial})`.trim() : ''" disabled />
        </a-form-item>
        <a-form-item label="归属 Android Worker 节点" required>
          <a-select
            v-if="workers.length > 0"
            v-model:value="claimForm.worker_id"
            placeholder="请选择在线 ADB 节点"
          >
            <a-select-option v-for="w in workers" :key="w.worker_id" :value="w.worker_id">
              {{ w.hostname || w.worker_id }} ({{ w.worker_id }})
            </a-select-option>
          </a-select>
          <a-input v-else v-model:value="claimForm.worker_id" placeholder="输入目标节点 worker_id（如 android-win-PC）" />
        </a-form-item>
      </a-form>
    </a-modal>

    <!-- 接入远程设备弹窗 -->
    <a-modal
      v-model:open="remoteConnectModalVisible"
      title="接入远程设备"
      :width="640"
      :footer="null"
      destroy-on-close
    >
      <a-tabs v-model:activeKey="remoteConnectTab" class="remote-connect-tabs">
        <!-- Tab 1: 网络 ADB 直连 -->
        <a-tab-pane key="direct" tab="网络 ADB 直连（推荐）">
          <div class="remote-connect-pane">
            <a-alert
              v-if="!hasRemoteConnectTarget"
              type="warning"
              show-icon
              style="margin-bottom: 16px"
              message="当前未检测到在线的远端 Android Worker，且未在 ATP-Desktop 客户端内运行。请先启动远端 Worker，或改用 ATP-Desktop 桌面客户端直连本机局域网设备。"
            />
            <a-alert
              v-else-if="isRemoteConnectUsingLocalClient"
              type="info"
              show-icon
              style="margin-bottom: 16px"
              message="将通过当前电脑的 ATP-Desktop 内置 ADB 直接连接该局域网 WiFi 设备（无需远端 Worker）。请确认手机已开启「无线调试」或已执行 adb tcpip 5555。"
            />
            <a-alert
              v-else
              type="info"
              show-icon
              style="margin-bottom: 16px"
              message="支持连接局域网、VPN 或云端的 Android 真机、车机或模拟器。手机需在开发者选项开启「无线调试」或已在工位执行 adb tcpip 5555。"
            />
            <a-form layout="vertical">
              <a-form-item v-if="hasRemoteConnectTarget" label="连接载体（执行节点）">
                <a-select
                  v-model:value="remoteForm.worker_id"
                  placeholder="请选择发起 ADB 连接的客户端或远端 Worker"
                  :allow-clear="!isDesktopClient"
                >
                  <a-select-option
                    v-if="isDesktopClient"
                    :key="localClientWorkerId || '__local_desktop__'"
                    :value="localClientWorkerId || '__local_desktop__'"
                  >
                    本机桌面端 ({{ localClientLabel }}) · 本地 ADB
                  </a-select-option>
                  <a-select-option v-for="w in workers" :key="w.worker_id" :value="w.worker_id">
                    远端 Worker: {{ w.hostname || w.worker_id }} ({{ w.worker_id }})
                  </a-select-option>
                </a-select>
              </a-form-item>
              <a-form-item label="设备 IP 地址" required>
                <a-input
                  v-model:value="remoteForm.host"
                  placeholder="例如：192.168.1.100 或 10.0.0.5"
                  allow-clear
                >
                  <template #prefix><WifiOutlined style="color: var(--c-text-tertiary)" /></template>
                </a-input>
              </a-form-item>
              <a-form-item label="网络调试端口" required>
                <a-input-number
                  v-model:value="remoteForm.port"
                  :min="1"
                  :max="65535"
                  style="width: 100%"
                  placeholder="默认 5555"
                />
                <div class="port-hint">
                  <span>常用端口：</span>
                  <a-tag class="clickable-tag" @click="remoteForm.port = 5555">5555 (默认)</a-tag>
                  <a-tag class="clickable-tag" @click="remoteForm.port = 5556">5556</a-tag>
                  <a-tag class="clickable-tag" @click="remoteForm.port = 5557">5557</a-tag>
                </div>
              </a-form-item>
              <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 24px">
                <a-button @click="remoteConnectModalVisible = false">取消</a-button>
                <a-button
                  type="primary"
                  :loading="remoteConnecting"
                  :disabled="!hasRemoteConnectTarget"
                  @click="handleRemoteConnect"
                >
                  <LinkOutlined /> 连接设备
                </a-button>
              </div>
            </a-form>
          </div>
        </a-tab-pane>

        <!-- Tab 2: ATP-Desktop 客户端接入指引 -->
        <a-tab-pane key="workstation" tab="ATP-Desktop 客户端接入（推荐）">
          <div class="remote-connect-pane">
            <p class="guide-intro">
              旧版反向隧道与外置 Celery Worker 已下线。请在插有手机的 Windows / macOS 电脑上直接安装并运行 <strong>ATP-Desktop</strong>（内置 Python 执行引擎、adb 与 scrcpy-server），纯 HTTPS 主动对接控制面，投屏与执行全部在本地 USB 闭环完成。
            </p>
            <div class="guide-steps">
              <div class="guide-step-item">
                <div class="step-num">1</div>
                <div class="step-body">
                  <strong>安装并启动 ATP-Desktop</strong>
                  <p>运行 Windows（<code>.exe</code> / <code>.msi</code>）或 macOS（<code>.dmg</code>）桌面安装包；macOS 接入 iPhone 可配合本地 <code>pymobiledevice3</code> / WDA。</p>
                </div>
              </div>

              <div class="guide-step-item">
                <div class="step-num">2</div>
                <div class="step-body">
                  <strong>填写当前平台服务端地址并登录</strong>
                  <p>在 ATP-Desktop 设置页填写服务端地址后使用你的账号登录：</p>
                  <div class="code-box">
                    <code>{{ currentOrigin }}</code>
                    <a-button type="link" size="small" @click="copyText(currentOrigin)">
                      <CopyOutlined /> 复制地址
                    </a-button>
                  </div>
                </div>
              </div>

              <div class="guide-step-item">
                <div class="step-num">3</div>
                <div class="step-body">
                  <strong>插上 USB 手机自动注册认领</strong>
                  <p>手机开启「USB 调试」后接入本机，ATP-Desktop 会自动扫描并通过 HTTPS 认领归属到你的账号，随后即可直接在本页投屏与运行用例/专项。</p>
                </div>
              </div>
            </div>
          </div>
        </a-tab-pane>
      </a-tabs>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { message, Modal } from 'ant-design-vue'
import {
  ReloadOutlined,
  EyeOutlined,
  SyncOutlined,
  ThunderboltOutlined,
  AppstoreOutlined,
  BarsOutlined,
  LinkOutlined,
  DisconnectOutlined,
  WifiOutlined,
  CopyOutlined,
} from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { subscribeMirrorSyncEvent } from '@/utils/mirrorSync'
import { deviceApi } from '@/api'
import { useClientApp } from '@/composables/useClientApp'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import type { AndroidWorkerItem, DeviceGroupItem, DeviceItem, DeviceMetrics, DeviceStatus } from '@/api'
import { probeLocalAndroidWorker, type LocalAndroidWorkerIdentity } from '@/utils/localAndroidWorker'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import DeviceMatrixPanel from './components/DeviceMatrixPanel.vue'
import DeviceMirrorStage from './components/DeviceMirrorStage.vue'

const isStandaloneMirrorWindow = typeof window !== 'undefined'
  && new URLSearchParams(window.location.search).get('standaloneMirror') === '1'

const asDevice = (record: unknown) => record as DeviceItem

const auth = useAuthStore()
const isAdmin = computed(() => auth.user?.role === 'admin')
const canOperateDevices = computed(() => ['admin', 'engineer'].includes(auth.user?.role || ''))
const recoveringDeviceId = ref<number | null>(null)
const takeoverOpen = ref(false)
const takingOver = ref(false)
const takeoverTarget = ref<DeviceItem | null>(null)
const takeoverForm = ref({ ttl_seconds: 900, reason: '' })
let pageUnmounted = false

const { t } = useI18n()
const {
  clientInfo,
  isClientMode: isDesktopClient,
  localDeviceCount,
  isLocalDevice,
  syncLocalDevicesNow,
} = useClientApp()
const localClientWorkerId = computed(() =>
  isDesktopClient.value && clientInfo.value?.client_id ? `client:${clientInfo.value.client_id}` : undefined,
)
const localClientLabel = computed(
  () => clientInfo.value?.machine_name || clientInfo.value?.client_id || '本机桌面端',
)
const hasRemoteConnectTarget = computed(() => isDesktopClient.value || workers.value.length > 0)
const isRemoteConnectUsingLocalClient = computed(
  () =>
    isDesktopClient.value &&
    (!remoteForm.value.worker_id ||
      remoteForm.value.worker_id === '__local_desktop__' ||
      remoteForm.value.worker_id === localClientWorkerId.value),
)
let autoOpenedStandaloneMirror = false
const devices = ref<DeviceItem[]>([])
const workers = ref<AndroidWorkerItem[]>([])
const groups = ref<DeviceGroupItem[]>([])
const loading = ref(false)
const scanning = ref(false)
const SELECTED_WORKER_STORAGE_KEY = 'atp:selected_android_worker_id'
const statusFilter = ref<string | undefined>(undefined)
const selectedWorkerId = ref<string | undefined>(
  typeof window !== 'undefined' ? (window.localStorage.getItem(SELECTED_WORKER_STORAGE_KEY) || undefined) : undefined,
)
const localWorkerIdentity = ref<LocalAndroidWorkerIdentity | null>(null)
const userManuallySelectedWorker = ref(false)
const isLocalWorkerOnline = computed(
  () =>
    !!localWorkerIdentity.value &&
    workers.value.some((w) => w.worker_id === localWorkerIdentity.value?.worker_id),
)
const keyword = ref('')

// 原型交互状态
const viewMode = ref<'card' | 'table'>('card')
const activeStatusPill = ref<'all' | 'online' | 'busy' | 'offline'>('all')
const brandFilter = ref<string | undefined>(undefined)
const versionFilter = ref<string | undefined>(undefined)
const lastSyncTime = ref('--')

const editOpen = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const editForm = ref({ name: '', description: '' })

const groupOpen = ref(false)
const groupSaving = ref(false)
const editingGroupId = ref<number | null>(null)
const groupForm = ref({ name: '', description: '', device_ids: [] as number[] })

const mirrorOpen = ref(false)
const mirrorDevice = ref<DeviceItem | null>(null)

const claimOpen = ref(false)
const claiming = ref(false)
const claimTarget = ref<DeviceItem | null>(null)
const claimForm = ref({ worker_id: '' })

const remoteConnectModalVisible = ref(false)
const remoteConnectTab = ref('direct')
const remoteConnecting = ref(false)
const remoteForm = ref<{ host: string; port: number; worker_id?: string }>({ host: '', port: 5555, worker_id: undefined })

const currentOrigin = computed(() => {
  if (typeof window !== 'undefined' && window.location) {
    return window.location.origin.replace(':5174', ':8001').replace(':5173', ':8000')
  }
  return 'http://127.0.0.1:8001'
})

function openRemoteConnectModal() {
  const defaultTarget = isDesktopClient.value
    ? (selectedWorkerId.value && !selectedWorkerId.value.startsWith('client:')
      ? selectedWorkerId.value
      : (localClientWorkerId.value || '__local_desktop__'))
    : (selectedWorkerId.value || workers.value[0]?.worker_id || undefined)
  remoteForm.value = {
    host: '',
    port: 5555,
    worker_id: defaultTarget,
  }
  remoteConnectTab.value = 'direct'
  remoteConnectModalVisible.value = true
}

async function handleRemoteConnect() {
  const host = remoteForm.value.host.trim()
  if (!host) {
    message.warning('请输入设备 IP 地址')
    return
  }
  if (!hasRemoteConnectTarget.value) {
    message.warning('当前没有可用的远端 Worker 或本地桌面端，请先启动远端 Worker 或使用 ATP-Desktop 客户端')
    return
  }
  const rawWorkerId = remoteForm.value.worker_id || selectedWorkerId.value
  const workerId = rawWorkerId === '__local_desktop__' ? localClientWorkerId.value : rawWorkerId
  remoteConnecting.value = true
  try {
    const res = await deviceApi.connect({
      host,
      port: remoteForm.value.port || 5555,
      ...(workerId ? { worker_id: workerId } : {}),
    })
    message.success(res.message || '远程设备连接成功！')
    remoteConnectModalVisible.value = false
    await loadDevices()
  } catch (err: unknown) {
    message.error(extractApiError(err, '连接失败'))
  } finally {
    remoteConnecting.value = false
  }
}

async function handleRemoteDisconnect(target: DeviceItem | string) {
  const serial = typeof target === 'string' ? target : target.serial
  const deviceId = typeof target === 'string' ? undefined : target.id
  const workerId = typeof target === 'string' ? selectedWorkerId.value : (target.worker_id || selectedWorkerId.value)
  try {
    await deviceApi.disconnect({
      serial,
      ...(deviceId ? { device_id: deviceId } : {}),
      ...(workerId ? { worker_id: workerId } : {}),
    })
    message.success(`已断开远程设备 ${serial}`)
    await loadDevices()
  } catch (err: unknown) {
    message.error(`断开连接失败: ${extractApiError(err, '未知错误')}`)
  }
}

function openClaimModal(device: DeviceItem) {
  if (!isAdmin.value) return
  claimTarget.value = device
  claimForm.value = { worker_id: selectedWorkerId.value || workers.value[0]?.worker_id || '' }
  claimOpen.value = true
}

async function handleClaimSubmit() {
  if (!claimTarget.value || !isAdmin.value) return
  const wid = claimForm.value.worker_id.trim()
  if (!wid) {
    ;(message.warning ?? message.info)('请选择或输入目标 Android Worker 节点 ID')
    return
  }
  claiming.value = true
  try {
    const matched = workers.value.find((w) => w.worker_id === wid)
    await deviceApi.claim(claimTarget.value.id, {
      worker_id: wid,
      ...(matched?.hostname ? { worker_hostname: matched.hostname } : {}),
    })
    message.success(`设备 ${claimTarget.value.serial} 已认领至节点 ${wid}`)
    claimOpen.value = false
    await loadDevices()
  } catch (err: unknown) {
    message.error(extractApiError(err, '认领失败'))
  } finally {
    claiming.value = false
  }
}

function copyText(text: string) {
  if (navigator?.clipboard?.writeText) {
    navigator.clipboard.writeText(text).then(() => {
      message.success('已复制到剪贴板')
    }).catch(() => {
      message.info(text)
    })
  } else {
    message.info(text)
  }
}

const columns = computed(() => [
  { title: t('device.columns.device_info'), key: 'device_info', width: 240 },
  { title: t('device.columns.status'), key: 'status', width: 100 },
  { title: t('device.columns.os'), key: 'os', width: 200 },
  { title: t('device.columns.resolution'), dataIndex: 'resolution', key: 'resolution', width: 120 },
  { title: t('device.columns.last_seen'), key: 'last_seen', width: 170 },
  { title: t('device.columns.action'), key: 'action', width: 280, fixed: 'right' as const },
])

const filteredDevices = computed(() => {
  const needle = keyword.value.trim().toLowerCase()
  if (!needle) return devices.value
  return devices.value.filter((device) =>
    [device.name ?? '', device.brand ?? '', device.model ?? '', device.serial ?? '', device.os_version ?? '', device.resolution ?? '']
      .some((value) => value.toLowerCase().includes(needle)),
  )
})

const deviceStats = computed(() => ({
  online: devices.value.filter((device) => device.status === 'online').length,
  busy: devices.value.filter((device) => device.status === 'busy').length,
  offline: devices.value.filter((device) => device.status === 'offline').length,
}))

const displayDevices = computed(() => {
  let list = filteredDevices.value
  if (activeStatusPill.value === 'online') {
    list = list.filter((d) => d.status === 'online')
  } else if (activeStatusPill.value === 'busy') {
    list = list.filter((d) => d.status === 'busy')
  } else if (activeStatusPill.value === 'offline') {
    list = list.filter((d) => d.status === 'offline')
  }

  if (brandFilter.value && brandFilter.value !== 'all') {
    list = list.filter((d) => (d.brand || '').toLowerCase().includes(brandFilter.value!.toLowerCase()))
  }

  if (versionFilter.value && versionFilter.value !== 'all') {
    list = list.filter((d) => (d.os_version || '').includes(versionFilter.value!))
  }
  return list
})

const prototypeData = ref(false)
const collecting = ref(false)
const rebooting = ref(false)
const metricsOpen = ref(false)
const metricTargets = computed(() => displayDevices.value.filter(device => device.status !== 'offline'))
const metricRows = ref<Array<DeviceMetrics & { label: string }>>([])

async function collectMetrics() {
  if (prototypeData.value || !canOperateDevices.value || collecting.value) return
  const targets = metricTargets.value
  collecting.value = true
  metricsOpen.value = true
  metricRows.value = []
  try {
    for (let i = 0; i < targets.length; i += 6) {
      const batch = targets.slice(i, i + 6)
      const results = await deviceApi.collectMetrics(batch.map(device => device.id))
      for (const device of batch) {
        const sample = results.find(row => row.device_id === device.id)
        metricRows.value.push({
          ...(sample ?? { device_id: device.id, error: t('device.metrics_failed') }),
          label: `#${device.id} · ${device.name || device.model || device.serial}`,
        })
      }
    }
  } catch (error) {
    message.error(errorMessage(error, t('device.metrics_failed')))
  } finally {
    collecting.value = false
  }
}

function confirmReboot(device: DeviceItem) {
  if (!isAdmin.value || device.status !== 'online' || prototypeData.value || rebooting.value) return
  Modal.confirm({
    title: t('device.reboot_confirm', { id: device.id, serial: device.serial }),
    okText: t('device.reboot'),
    cancelText: t('common.cancel'),
    okButtonProps: { danger: true },
    async onOk() {
      if (rebooting.value) return
      rebooting.value = true
      try {
        await deviceApi.reboot(device.id)
        message.success(t('device.reboot_sent'))
        await loadDevices()
      } catch (error) {
        message.error(errorMessage(error, t('device.reboot_failed')))
      } finally {
        rebooting.value = false
      }
    },
  })
}

function setStatusPill(status: 'all' | 'online' | 'busy' | 'offline') {
  activeStatusPill.value = status
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

function statusBadge(s: DeviceStatus): 'success' | 'default' | 'processing' {
  const map: Record<string, 'success' | 'default' | 'processing'> = {
    online: 'success', offline: 'default', busy: 'processing',
  }
  return map[s] ?? 'default'
}

function statusLabel(s: DeviceStatus) {
  return {
    online: t('device.statuses.online'),
    offline: t('device.statuses.offline'),
    busy: t('device.statuses.busy'),
  }[s] ?? s
}

function formatTime(t: string) {
  return formatLocalDateTime(t, '')
}

// 后台已定时扫描 ADB 并更新数据库，页面可见期间定时重读列表让状态跟上
const DEVICE_POLL_INTERVAL_MS = 15000
let deviceLoadSequence = 0

function handleWorkerChange(value: unknown) {
  userManuallySelectedWorker.value = true
  selectedWorkerId.value = typeof value === 'string' && value.trim() ? value : undefined
  if (typeof window !== 'undefined') {
    if (selectedWorkerId.value) {
      window.localStorage.setItem(SELECTED_WORKER_STORAGE_KEY, selectedWorkerId.value)
    } else {
      window.localStorage.removeItem(SELECTED_WORKER_STORAGE_KEY)
    }
  }
  void loadDevices()
}

function deviceListParams() {
  const params: { status_filter?: string; worker_id?: string } = {}
  if (statusFilter.value) params.status_filter = statusFilter.value
  if (selectedWorkerId.value) params.worker_id = selectedWorkerId.value
  return Object.keys(params).length > 0 ? params : undefined
}

async function loadDevices() {
  const sequence = ++deviceLoadSequence
  loading.value = true
  try {
    const result = await deviceApi.list(deviceListParams())
    if (sequence !== deviceLoadSequence) return
    devices.value = result
    prototypeData.value = false
    if (devices.value.length === 0 && import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      devices.value = getPrototypeMockDevices()
    }
    if (!autoOpenedStandaloneMirror && typeof window !== 'undefined') {
      const searchParams = new URLSearchParams(window.location.search)
      const mirrorIdRaw = searchParams.get('mirrorDeviceId')
      if (mirrorIdRaw) {
        const targetId = Number(mirrorIdRaw)
        const targetSerial = searchParams.get('serial') || ''
        const matched = devices.value.find(
          (item) => item.id === targetId || (targetSerial && item.serial === targetSerial),
        )
        if (matched) {
          autoOpenedStandaloneMirror = true
          openMirror(matched)
        }
      }
    }
  } catch (e: unknown) {
    if (sequence !== deviceLoadSequence) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA !== 'true') {
      message.error(errorMessage(e, t('device.msg.load_failed')))
    }
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      devices.value = getPrototypeMockDevices()
    }
  } finally {
    if (sequence === deviceLoadSequence) loading.value = false
  }
}

// 静默刷新：不显示加载态、不弹错误，失败时保留当前列表等下一轮
async function refreshDevicesSilently() {
  if (loading.value || scanning.value) return
  const sequence = ++deviceLoadSequence
  const result = await deviceApi.list(deviceListParams())
  if (sequence !== deviceLoadSequence || scanning.value) return
  if (result.length === 0 && import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') return
  prototypeData.value = false
  devices.value = result
}

const devicePolling = useVisiblePolling(refreshDevicesSilently, DEVICE_POLL_INTERVAL_MS)
function getPrototypeMockDevices(): DeviceItem[] {
  prototypeData.value = true
  return [
    {
      id: 1,
      serial: 'PJX110-001',
      model: 'PJX110',
      brand: '',
      os_version: '15',
      resolution: '1080 × 2376',
      status: 'online',
      description: '',
      created_at: '2026-09-07T10:00:00Z',
      updated_at: '2026-09-07T14:52:00Z',
    },
    {
      id: 2,
      serial: 'MIX3-002',
      model: 'MIX 3',
      brand: '',
      os_version: '10',
      resolution: '1080 × 2340',
      status: 'offline',
      description: '',
      created_at: '2026-09-07T10:00:00Z',
      updated_at: '2026-09-07T14:52:00Z',
    },
    {
      id: 3,
      serial: 'PAFM00-003',
      model: 'PAFM00',
      brand: '',
      os_version: '10',
      resolution: '1080 × 2340',
      status: 'offline',
      description: '',
      created_at: '2026-09-07T10:00:00Z',
      updated_at: '2026-09-07T14:52:00Z',
    },
    {
      id: 4,
      serial: 'V1805A-004',
      model: 'vivo NEX A',
      brand: '',
      os_version: '10',
      resolution: '1080 × 2316',
      status: 'offline',
      description: '',
      created_at: '2026-09-07T10:00:00Z',
      updated_at: '2026-09-07T14:52:00Z',
    },
    {
      id: 5,
      serial: 'V1805A-005',
      model: 'vivo NEX A',
      brand: '',
      os_version: '10',
      resolution: '1080 × 2316',
      status: 'offline',
      description: '',
      created_at: '2026-09-07T10:00:00Z',
      updated_at: '2026-09-07T14:52:00Z',
    },
  ]
}

async function loadWorkers() {
  try {
    const [remoteWorkers, localIdentity] = await Promise.all([
      deviceApi.workers(),
      isDesktopClient.value ? Promise.resolve(null) : probeLocalAndroidWorker(),
    ])
    workers.value = remoteWorkers
    localWorkerIdentity.value = localIdentity

    const localOnline =
      !!localIdentity && remoteWorkers.some((w) => w.worker_id === localIdentity.worker_id)
    if (localOnline && localIdentity && !userManuallySelectedWorker.value) {
      if (selectedWorkerId.value !== localIdentity.worker_id) {
        selectedWorkerId.value = localIdentity.worker_id
        if (typeof window !== 'undefined') {
          window.localStorage.setItem(SELECTED_WORKER_STORAGE_KEY, localIdentity.worker_id)
        }
        void loadDevices()
      }
      return
    }

    const isSelectedLocalClient =
      Boolean(localClientWorkerId.value) && selectedWorkerId.value === localClientWorkerId.value
    if (
      selectedWorkerId.value &&
      !isSelectedLocalClient &&
      workers.value.length > 0 &&
      !workers.value.some((w) => w.worker_id === selectedWorkerId.value)
    ) {
      ;(message.warning ?? message.info)(`已记忆的 ADB 节点 ${selectedWorkerId.value} 当前不在线，请重新选择`)
    }
  } catch (_e) {
    workers.value = []
  }
}

async function loadGroups() {
  try { groups.value = await deviceApi.groups() } catch { groups.value = [] }
}

function openGroup(group?: DeviceGroupItem) {
  editingGroupId.value = group?.id ?? null
  groupForm.value = { name: group?.name ?? '', description: group?.description ?? '', device_ids: group?.devices.map((item) => item.id) ?? [] }
  groupOpen.value = true
}

async function saveGroup() {
  if (!groupForm.value.name.trim()) return message.warning(t('device.groups.name_required'))
  groupSaving.value = true
  try {
    if (editingGroupId.value) await deviceApi.updateGroup(editingGroupId.value, groupForm.value)
    else await deviceApi.createGroup(groupForm.value)
    groupOpen.value = false
    await loadGroups()
  } finally { groupSaving.value = false }
}

function confirmDeleteGroup(group: DeviceGroupItem) {
  Modal.confirm({
    title: t('device.groups.confirm_delete', { name: group.name }),
    okText: t('common.delete'),
    cancelText: t('common.cancel'),
    okButtonProps: { danger: true },
    onOk: () => deleteGroup(group.id),
  })
}

async function deleteGroup(id: number) { await deviceApi.deleteGroup(id); await loadGroups() }

async function handleScan() {
  ++deviceLoadSequence
  scanning.value = true
  try {
    const scanningLocalClientOnly =
      Boolean(localClientWorkerId.value) && selectedWorkerId.value === localClientWorkerId.value
    if (isDesktopClient.value && (scanningLocalClientOnly || !selectedWorkerId.value)) {
      await syncLocalDevicesNow()
      if (scanningLocalClientOnly) {
        await loadDevices()
        const onlineCount = devices.value.filter((d) => d.status !== 'offline').length
        message.success(t('device.msg.scan_success', { count: onlineCount }))
        markSynced()
        return
      }
      try {
        workers.value = await deviceApi.workers()
      } catch {
        // 节点状态读取失败时按无远端节点处理，优先完成本机设备刷新。
      }
      if (workers.value.length === 0) {
        await loadDevices()
        const onlineCount = devices.value.filter((d) => d.status !== 'offline').length
        message.success(t('device.msg.scan_success', { count: onlineCount }))
        markSynced()
        return
      }
    }
    const result = await deviceApi.scan(selectedWorkerId.value || undefined)
    devices.value = result.devices
    if (result.status === 'failed') {
      if (
        typeof result.error === 'string'
        && result.error.includes('no_online_android_worker')
        && devices.value.some((d) => d.status !== 'offline' && Boolean(d.client_id))
      ) {
        await loadDevices()
        const onlineCount = devices.value.filter((d) => d.status !== 'offline').length
        message.success(t('device.msg.scan_success', { count: onlineCount }))
        markSynced()
        return
      }
      throw new Error(result.error || t('device.msg.scan_failed'))
    }
    if (result.status === 'queued' || result.status === 'running') {
      if (!result.scan_id) {
        throw new Error(t('device.msg.scan_pending'))
      }
      message.info(t('device.msg.scan_queued'))
      await waitForScan(result.scan_id)
    } else if (result.status === 'partial_failed') {
      await loadDevices()
      ;(message.warning ?? message.info)(`部分节点扫描失败（失败 ${result.failed_workers ?? 1}/${result.total_workers ?? 1}）`)
      markSynced()
    } else {
      if (selectedWorkerId.value || statusFilter.value) {
        await loadDevices()
      }
      const onlineCount = devices.value.filter((d) => d.status !== 'offline').length
      message.success(t('device.msg.scan_success', { count: onlineCount }))
      markSynced()
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('device.msg.scan_failed')))
  } finally {
    scanning.value = false
  }
}

async function waitForScan(scanId: string) {
  const startedAt = Date.now()
  while (!pageUnmounted && Date.now() - startedAt < 30000) {
    await new Promise((resolve) => setTimeout(resolve, 500))
    if (pageUnmounted) return
    const status = await deviceApi.scanStatus(scanId)
    if (pageUnmounted) return
    if (status.status === 'completed') {
      if (selectedWorkerId.value || statusFilter.value) {
        await loadDevices()
      } else {
        devices.value = status.devices
      }
      const onlineCount = devices.value.filter((d) => d.status !== 'offline').length
      message.success(t('device.msg.scan_success', { count: onlineCount }))
      markSynced()
      return
    }
    if (status.status === 'partial_failed') {
      if (selectedWorkerId.value || statusFilter.value) {
        await loadDevices()
      } else {
        devices.value = status.devices
      }
      const failedItems = (status.items || []).filter((item) => item.status !== 'completed')
      const detail = failedItems.map((item) => `${item.worker_id}: ${item.error || item.status}`).join('；')
      ;(message.warning ?? message.info)(
        detail ? `部分节点扫描异常（${detail}）` : '部分节点扫描失败，已更新成功节点设备',
      )
      markSynced()
      return
    }
    if (status.status === 'failed') {
      throw new Error(status.error || t('device.msg.scan_failed'))
    }
  }
  throw new Error(t('device.msg.scan_timeout'))
}

function markSynced() {
  const now = new Date()
  lastSyncTime.value = `${String(now.getMonth() + 1).padStart(2, '0')}/${String(now.getDate()).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
}

function openEdit(device: DeviceItem) {
  editingId.value = device.id
  editForm.value = {
    name: device.name || '',
    description: device.description || '',
  }
  editOpen.value = true
}

async function handleSave() {
  if (!editingId.value) return
  saving.value = true
  try {
    await deviceApi.update(editingId.value, editForm.value)
    editOpen.value = false
    message.success(t('common.saved'))
    await loadDevices()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('device.msg.update_failed')))
  } finally {
    saving.value = false
  }
}

async function handleDelete(id: number) {
  try {
    await deviceApi.delete(id)
    message.success(t('common.deleted'))
    await loadDevices()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('device.msg.delete_failed')))
  }
}

async function handleDisconnectionRecovery(device: DeviceItem) {
  if (!canOperateDevices.value) return
  recoveringDeviceId.value = device.id
  try {
    await deviceApi.disconnectionRecovery(device.id)
    message.success(t('device.msg.recovery_success'))
    await loadDevices()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('device.msg.recovery_failed')))
  } finally {
    recoveringDeviceId.value = null
  }
}

function openForceTakeoverModal(device: DeviceItem) {
  if (!isAdmin.value) return
  takeoverTarget.value = device
  takeoverForm.value = { ttl_seconds: 900, reason: '' }
  takeoverOpen.value = true
}

async function handleForceTakeover() {
  if (!isAdmin.value || !takeoverTarget.value) return
  takingOver.value = true
  try {
    await deviceApi.forceTakeoverLease(takeoverTarget.value.id, {
      ttl_seconds: takeoverForm.value.ttl_seconds,
      reason: takeoverForm.value.reason.trim(),
    })
    takeoverOpen.value = false
    message.success(t('device.msg.takeover_success'))
    await loadDevices()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('device.msg.takeover_failed')))
  } finally {
    takingOver.value = false
  }
}

function openMirror(device: DeviceItem) {
  mirrorDevice.value = device
  mirrorOpen.value = true
}

function closeMirror(closeStandalone = false) {
  mirrorOpen.value = false
  mirrorDevice.value = null
  if (closeStandalone && isStandaloneMirrorWindow && typeof window !== 'undefined' && typeof window.close === 'function') {
    window.close()
  }
}

let unsubscribeMirrorSync: (() => void) | null = null

onMounted(() => {
  loadDevices()
  devicePolling.start()
  loadWorkers()
  loadGroups()
  if (!isStandaloneMirrorWindow) {
    unsubscribeMirrorSync = subscribeMirrorSyncEvent(() => {
      void refreshDevicesSilently()
    })
  }
})

onUnmounted(() => {
  pageUnmounted = true
  unsubscribeMirrorSync?.()
  unsubscribeMirrorSync = null
  devicePolling.stop()
  closeMirror()
})
</script>

<style scoped>
.device-page {
  display: flex;
  flex-direction: column;
  background: var(--c-bg-body);
  min-height: 100%;
  padding-bottom: 36px;
}

/* 顶部上下文与二级导航 */
.prototype-context-bar {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: -8px -8px 16px -8px;
  padding: 12px 18px 0;
  background: var(--c-bg-elevated);
  border-bottom: 1px solid var(--c-border-subtle);
}

.context-breadcrumb {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--c-text-secondary);
}

.crumb-link {
  color: var(--c-text-secondary);
  cursor: pointer;
  transition: color 0.15s;
}

.crumb-link:hover {
  color: var(--c-primary);
}

.crumb-sep {
  color: var(--c-text-tertiary);
}

.crumb-current {
  color: var(--c-text);
  font-weight: 600;
}

.project-selector-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: 12px;
  padding: 3px 10px;
  border-radius: 20px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  color: var(--c-text);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
}

.project-selector-pill:hover {
  background: var(--c-bg-muted);
}

.selector-arrow {
  font-size: 10px;
  color: var(--c-text-tertiary);
}

.subnav-tabs {
  display: flex;
  align-items: center;
  gap: 8px;
  overflow-x: auto;
  padding-top: 4px;
}

.subnav-tab {
  padding: 8px 14px;
  font-size: 13px;
  color: var(--c-text-secondary);
  font-weight: 500;
  cursor: pointer;
  border-bottom: 2px solid transparent;
  white-space: nowrap;
  transition: all 0.15s;
}

.subnav-tab:hover {
  color: var(--c-primary);
}

.subnav-tab.active {
  color: var(--c-primary);
  font-weight: 600;
  border-bottom-color: var(--c-primary);
}

/* 页面标头与操作区 */
.page-header-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
  gap: 16px;
  padding: 12px 18px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}

.main-title {
  font-size: 18px;
  font-weight: 600;
  color: var(--c-text);
  margin: 0;
  letter-spacing: -0.02em;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.action-icon-btn {
  border-radius: 6px;
  color: var(--c-text-secondary);
}

.action-btn {
  border-radius: 6px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.add-btn {
  background: var(--c-primary);
}

.view-mode-toggle {
  display: inline-flex;
  align-items: center;
  background: var(--c-bg-muted);
  padding: 2px;
  border-radius: 6px;
  margin-left: 4px;
}

.view-toggle-btn {
  background: transparent;
  border: none;
  padding: 4px 8px;
  border-radius: 4px;
  color: var(--c-text-secondary);
  cursor: pointer;
  font-size: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.15s;
}

.view-toggle-btn.active {
  background: var(--c-bg-elevated);
  color: var(--c-text);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
}

/* Worker 状态与分组简报 */
.worker-status-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 8px 12px;
  background: var(--c-bg-elevated);
  border-radius: 8px;
  border: 1px solid var(--c-border-subtle);
  margin-bottom: 12px;
  font-size: 12px;
}

.worker-label, .group-label {
  color: var(--c-text-secondary);
  font-weight: 600;
  margin-right: 6px;
}

.worker-online {
  color: #16a34a;
  font-weight: 500;
}

.worker-offline {
  color: var(--c-text-tertiary);
}

.group-tag {
  cursor: pointer;
  border-radius: 4px;
}

.new-group-btn {
  font-size: 11px;
}

/* 状态胶囊筛选条 */
.status-pill-row {
  margin-bottom: 12px;
}

.status-pills {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 14px;
  border-radius: 20px;
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.16s ease;
}

.status-pill:hover {
  border-color: var(--c-border-strong);
  background: var(--c-bg-body);
}

.status-pill.active {
  background: var(--c-primary);
  color: #ffffff;
  border-color: var(--c-primary);
}

.pill-count {
  font-weight: 600;
  font-size: 11px;
  opacity: 0.85;
}

/* 多维过滤条 */
.filter-controls-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.filter-controls-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.search-input-box {
  width: 250px;
}

.filter-select {
  width: 110px;
}

.sync-time-badge {
  font-size: 12px;
  color: var(--c-text-tertiary);
}

/* 表格容器 */
.table-card-wrap {
  background: var(--c-bg-elevated);
  border-radius: 12px;
  border: 1px solid var(--c-border);
  padding: 16px;
}

/* 远程设备接入弹窗 */
.remote-connect-pane {
  padding: 8px 0;
}
.port-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  font-size: 12px;
  color: var(--c-text-tertiary);
}
.clickable-tag {
  cursor: pointer;
  transition: all 0.2s;
}
.clickable-tag:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
}
.guide-intro {
  color: var(--c-text-secondary);
  margin-bottom: 16px;
  line-height: 1.6;
}
.guide-steps {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.guide-step-item {
  display: flex;
  gap: 12px;
}
.step-num {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--c-primary);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: bold;
  font-size: 12px;
  flex-shrink: 0;
}
.step-body {
  flex: 1;
}
.step-body strong {
  display: block;
  margin-bottom: 4px;
  color: var(--c-text-primary);
}
.step-body p {
  color: var(--c-text-secondary);
  font-size: 13px;
  margin: 0;
  line-height: 1.5;
}
.code-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: rgba(0, 0, 0, 0.04);
  padding: 6px 12px;
  border-radius: 6px;
  margin-top: 6px;
  border: 1px solid var(--c-border);
}
.code-box code {
  font-family: monospace;
  font-size: 13px;
  color: var(--c-primary);
}

/* 远程工位接入点条目 */
.agent-strip {
  margin-bottom: 16px;
  padding: 10px 14px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: 8px;
}
.agent-strip-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  cursor: pointer;
  user-select: none;
}
.agent-strip-title {
  font-size: 13px;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 6px;
}
.agent-strip-toggle {
  font-size: 12px;
  color: var(--c-text-tertiary);
}
.agent-chips-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--c-border);
}
.agent-card-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  background: rgba(0, 0, 0, 0.02);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  font-size: 12px;
}
.agent-card-chip.offline {
  opacity: 0.65;
}
.agent-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #ff4d4f;
}
.agent-dot.online {
  background: #52c41a;
}
.agent-name {
  font-weight: 600;
}
.agent-badge {
  color: var(--c-text-secondary);
}
.agent-rtt {
  color: var(--c-primary);
  font-size: 11px;
}
.agent-btn {
  padding: 0 4px;
  font-size: 12px;
}
.device-content-split {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.device-content-split.has-inline-stage {
  display: grid;
  grid-template-columns: minmax(320px, 0.72fr) minmax(560px, 1.28fr);
  align-items: start;
  gap: 16px;
}
.device-main-list-col {
  min-width: 0;
}
.inline-mirror-dock {
  min-width: 0;
  padding: 12px;
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  box-shadow: var(--shadow-sm);
}
.standalone-mirror-host {
  min-height: 100vh;
  padding: 8px;
  background: var(--c-bg);
  display: flex;
  flex-direction: column;
}
.standalone-mirror-loading {
  flex: 1;
  min-height: 60vh;
  display: flex;
  align-items: center;
  justify-content: center;
}
@media (max-width: 1180px) {
  .device-content-split.has-inline-stage {
    grid-template-columns: 1fr;
  }
}
</style>

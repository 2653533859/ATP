<template>
  <div ref="stageShellRef" class="mirror-stage-shell" :class="{ 'is-modal-hosted': modalHosted }">
    <!-- 顶部 AutoDroid 风格工具栏 -->
    <header ref="stageToolbarRef" class="stage-toolbar">
      <div class="toolbar-left">
        <MobileOutlined class="device-icon" />
        <span class="device-title-text">{{ title }}</span>
        <a-tag :color="deviceStatusMeta.color" class="header-status-tag">
          {{ deviceStatusMeta.label }}
        </a-tag>
        <a-tag v-if="isLocalUsbDevice" color="green" class="header-status-tag">
          {{ t('device.mirror_modal.local_usb_stream') }}
        </a-tag>
        <span class="header-stream-chip">
          <span
            class="status-dot"
            :class="isScrcpyLive ? 'dot-live' : mirrorSrc ? 'dot-fallback' : mirrorError ? 'dot-error' : 'dot-connecting'"
          >●</span>
          <template v-if="isScrcpyLive">{{ currentFps }} FPS</template>
          <template v-else-if="previewMode === 'static' && mirrorSrc">{{ t('device.mirror_modal.preview_static') }}</template>
          <template v-else-if="mirrorSrc">JPEG</template>
          <template v-else-if="mirrorError">{{ t('device.mirror_modal.stream_failed') }}</template>
          <template v-else>{{ t('device.mirror_modal.stream_connecting') }}</template>
        </span>
      </div>

      <div class="toolbar-center">
        <div class="mode-group">
          <span class="mode-group-label">{{ t('device.mirror_modal.preview_mode') }}</span>
          <a-radio-group v-model:value="previewMode" size="small" button-style="solid" data-testid="mirror-preview-mode">
            <a-radio-button value="live">{{ t('device.mirror_modal.preview_live') }}</a-radio-button>
            <a-radio-button value="static">{{ t('device.mirror_modal.preview_static') }}</a-radio-button>
          </a-radio-group>
        </div>
        <div v-if="canModify && recordable" class="mode-group">
          <span class="mode-group-label">{{ t('device.mirror_modal.interaction_mode') }}</span>
          <a-radio-group v-model:value="interactionMode" size="small" button-style="solid" data-testid="mirror-interaction-mode">
            <a-radio-button value="explore">{{ t('device.mirror_modal.mode_explore') }}</a-radio-button>
            <a-radio-button value="record">{{ t('device.mirror_modal.mode_record') }}</a-radio-button>
          </a-radio-group>
        </div>
      </div>

      <div class="toolbar-right">
        <a-button
          v-if="isElectronDesktop && !isStandaloneMirrorWindow && props.device"
          size="small"
          @click="handlePopOutWindow"
        >
          {{ t('device.mirror_modal.pop_out_window') }}
        </a-button>
        <a-button
          v-if="isElectronDesktop && isStandaloneMirrorWindow"
          size="small"
          :type="alwaysOnTop ? 'primary' : 'default'"
          :ghost="alwaysOnTop"
          @click="toggleAlwaysOnTop"
        >
          {{ t('device.mirror_modal.pin_on_top') }}
        </a-button>
        <a-tooltip :title="leaseTooltip">
          <a-tag :color="hasControlLease ? 'success' : 'warning'" class="header-lease-tag">
            <CheckCircleOutlined v-if="hasControlLease" />
            <LockOutlined v-else />
            {{ hasControlLease ? t('device.mirror_modal.lease_active', { remaining: leaseRemainingText }) : t('device.mirror_modal.lease_readonly') }}
          </a-tag>
        </a-tooltip>
        <a-button
          v-if="props.device && !hasControlLease && !isRemoteClientOnly"
          size="small"
          type="primary"
          ghost
          :loading="leaseAcquiring"
          @click="acquireInteractiveLease(false)"
        >
          {{ t('device.mirror_modal.acquire_control') }}
        </a-button>
        <a-button
          size="small"
          class="panel-toggle-btn"
          @click="rightPanelOpen = !rightPanelOpen"
        >
          <MenuFoldOutlined v-if="rightPanelOpen" />
          <MenuUnfoldOutlined v-else />
          {{ rightPanelOpen ? t('device.mirror_modal.panel_collapse') : t('device.mirror_modal.panel_expand') }}
        </a-button>
        <a-button v-if="showClose" size="small" @click="handleClose">
          {{ t('device.mirror_modal.exit_mirror') }}
        </a-button>
      </div>
    </header>

    <div v-if="!props.device" class="stage-empty-state">
      <a-empty :description="t('device.mirror_modal.select_device_hint')" />
    </div>

    <div v-else class="mirror-workspace">
      <a-alert
        v-if="isRemoteClientOnly"
        class="mirror-lease-alert"
        type="warning"
        show-icon
        :message="remoteClientOnlyMessage"
      />
      <a-alert
        v-else-if="!hasControlLease && leaseError"
        class="mirror-lease-alert"
        type="warning"
        show-icon
        :message="t('device.mirror_modal.lease_alert_message', { reason: leaseError })"
        :description="t('device.mirror_modal.lease_alert_description')"
      >
        <template #action>
          <a-space direction="vertical" size="small">
            <a-button size="small" :loading="leaseAcquiring" @click="acquireInteractiveLease(false)">
              {{ t('device.mirror_modal.retry_acquire') }}
            </a-button>
            <a-button size="small" type="link" :loading="leaseAcquiring" @click="acquireInteractiveLease(false, true)">
              {{ t('device.mirror_modal.takeover_own') }}
            </a-button>
          </a-space>
        </template>
      </a-alert>

      <div class="mirror-console-body" :class="{ 'with-copilot': rightPanelOpen }">
        <!-- 左侧：真机舞台 + 贴边侧键栏 + 底部快速输入 -->
        <section class="mirror-stage-pane">
          <div class="mirror-stage-canvas-area">
            <div class="mirror-stage-row">
              <div class="mirror-phone-col">
                <div
                  class="mirror-phone-frame"
                  :class="{
                    'phone-frame-ready': isScrcpyLive || Boolean(mirrorSrc),
                    'phone-frame-landscape': isLandscapeMirror,
                  }"
                >
                  <div v-if="!isLandscapeMirror" class="phone-earpiece-notch"></div>
                  <div
                    ref="screenWrapperRef"
                    class="mirror-screen-wrapper"
                    :class="{
                      'wrapper-landscape': isLandscapeMirror,
                      'wrapper-empty': !isScrcpyLive && !mirrorSrc,
                    }"
                    @mousemove="onMirrorMouseMove"
                    @mouseleave="hoveredNode = null"
                  >
                    <canvas
                      ref="scrcpyCanvasRef"
                      v-show="isScrcpyLive"
                      class="mirror-canvas"
                      :style="mirrorScreenStyle"
                      draggable="false"
                      @mousedown="onCanvasMouseDown"
                    ></canvas>
                    <img
                      v-if="!isScrcpyLive && mirrorSrc"
                      ref="screenImgRef"
                      :src="mirrorSrc"
                      :alt="t('device.screen_alt')"
                      class="mirror-img"
                      :style="mirrorScreenStyle"
                      draggable="false"
                      @load="onImgLoaded"
                      @mousedown="onScreenMouseDown"
                      @mouseup="onScreenMouseUp"
                      @error="onMirrorError"
                    />
                    <div v-if="hoverOverlayStyle" class="mirror-hover-box" :style="hoverOverlayStyle"></div>
                    <div v-if="lockedOverlayStyle" class="mirror-locked-box" :style="lockedOverlayStyle"></div>
                    <span
                      v-if="ripple.visible"
                      class="touch-ripple"
                      :style="{ left: `${ripple.x}px`, top: `${ripple.y}px` }"
                    ></span>
                  </div>
                  <div v-if="!isScrcpyLive && !mirrorSrc" class="mirror-placeholder">
                    <span v-if="mirrorError" role="alert">{{ mirrorError }}</span>
                    <a-spin v-else :tip="t('device.connecting')" />
                  </div>
                </div>
              </div>

              <!-- 侧边虚拟导航 + 物理键 & 高频真机工具竖条 -->
              <div class="mirror-side-rail">
                <a-tooltip placement="right" :title="hasControlLease ? t('device.mirror_modal.key_back') : t('device.mirror_modal.need_control')">
                  <button type="button" class="nav-key-btn" :disabled="!hasControlLease" @click="sendKeyEvent(4)">
                    <LeftOutlined />
                  </button>
                </a-tooltip>
                <a-tooltip placement="right" :title="hasControlLease ? t('device.mirror_modal.key_home') : t('device.mirror_modal.need_control')">
                  <button type="button" class="nav-key-btn" :disabled="!hasControlLease" @click="sendKeyEvent(3)">
                    <HomeOutlined />
                  </button>
                </a-tooltip>
                <a-tooltip placement="right" :title="hasControlLease ? t('device.mirror_modal.key_recents') : t('device.mirror_modal.need_control')">
                  <button type="button" class="nav-key-btn" :disabled="!hasControlLease" @click="sendKeyEvent(187)">
                    <AppstoreOutlined />
                  </button>
                </a-tooltip>
                <div class="rail-divider"></div>
                <a-tooltip placement="right" :title="hasControlLease ? t('device.mirror_modal.key_power') : t('device.mirror_modal.need_control')">
                  <button type="button" class="nav-key-btn nav-power-btn" :disabled="!hasControlLease" @click="sendKeyEvent(26)">
                    <PoweroffOutlined />
                  </button>
                </a-tooltip>
                <a-tooltip placement="right" :title="hasControlLease ? t('device.mirror_modal.key_volume_down') : t('device.mirror_modal.need_control')">
                  <button type="button" class="nav-key-btn" :disabled="!hasControlLease" @click="sendKeyEvent(25)">
                    <MinusOutlined />
                  </button>
                </a-tooltip>
                <a-tooltip placement="right" :title="hasControlLease ? t('device.mirror_modal.key_volume_up') : t('device.mirror_modal.need_control')">
                  <button type="button" class="nav-key-btn" :disabled="!hasControlLease" @click="sendKeyEvent(24)">
                    <PlusOutlined />
                  </button>
                </a-tooltip>
                <div class="rail-divider"></div>
                <a-tooltip placement="right" :title="t('device.mirror_modal.download_screenshot')">
                  <button
                    type="button"
                    class="side-tool-btn"
                    :disabled="!props.device || (!isScrcpyLive && !mirrorSrc)"
                    @click="downloadCurrentScreenshot"
                  >
                    <CameraOutlined />
                  </button>
                </a-tooltip>
                <a-tooltip placement="right" :title="isLandscapeMirror ? t('device.mirror_modal.rotate_portrait') : t('device.mirror_modal.rotate_landscape')">
                  <button
                    type="button"
                    class="side-tool-btn"
                    :disabled="!hasControlLease || !props.device"
                    @click="rotateDeviceScreen"
                  >
                    <SyncOutlined />
                  </button>
                </a-tooltip>
                <a-tooltip placement="right" :title="t('device.mirror_modal.reconnect_stream')">
                  <button
                    type="button"
                    class="side-tool-btn"
                    :disabled="!props.device"
                    @click="handleReconnectStream"
                  >
                    <ReloadOutlined />
                  </button>
                </a-tooltip>
              </div>
            </div>

            <div v-if="activeInspectorNode && hoverInspectEnabled" class="mirror-hover-tooltip">
              <span v-if="activeInspectorNode.text"><b>Text:</b> {{ activeInspectorNode.text }}</span>
              <span v-if="activeInspectorNode.resourceId"><b>ID:</b> {{ activeInspectorNode.resourceId }}</span>
              <span v-if="activeInspectorNode.contentDesc"><b>Desc:</b> {{ activeInspectorNode.contentDesc }}</span>
              <span v-if="activeInspectorNode.className"><b>Class:</b> {{ activeInspectorNode.className }}</span>
            </div>
          </div>

          <!-- 快捷文本输入条 -->
          <div class="mirror-text-bar">
            <a-input
              v-model:value="quickInputText"
              :type="quickInputSensitive ? 'password' : 'text'"
              :placeholder="quickInputPlaceholder"
              :disabled="!hasControlLease"
              size="small"
              allow-clear
              @pressEnter="sendQuickText"
            >
              <template #prefix>
                <EditOutlined style="color: var(--c-text-tertiary)" />
              </template>
              <template #suffix>
                <a-button
                  type="link"
                  size="small"
                  :disabled="!hasControlLease || !quickInputText.trim()"
                  style="padding: 0"
                  @click="sendQuickText"
                >
                  <SendOutlined />
                </a-button>
              </template>
            </a-input>
            <a-checkbox
              v-model:checked="quickInputSensitive"
              class="mirror-sensitive-toggle"
              :disabled="!hasControlLease"
            >
              {{ t('device.mirror_modal.sensitive_input') }}
            </a-checkbox>
            <a-tooltip :title="t('device.mirror_modal.key_backspace')">
              <a-button size="small" :disabled="!hasControlLease" @click="sendKeyEvent(67)">⌫</a-button>
            </a-tooltip>
            <a-tooltip :title="t('device.mirror_modal.key_enter')">
              <a-button size="small" :disabled="!hasControlLease" @click="sendKeyEvent(66)">↵</a-button>
            </a-tooltip>
          </div>

          <!-- 舞台底部状态与画面控制条 -->
          <div ref="stageFooterRef" class="mirror-footer">
            <div class="mirror-footer-left">
              <a-space size="small" wrap>
                <a-button
                  size="small"
                  :type="isScrcpyLive ? 'default' : 'primary'"
                  :ghost="!isScrcpyLive"
                  :disabled="!props.device"
                  @click="handleReconnectStream"
                >
                  <ReloadOutlined /> {{ t('device.mirror_modal.reconnect_stream') }}
                </a-button>
                <a-button
                  v-if="!isScrcpyLive"
                  size="small"
                  :disabled="!props.device"
                  @click="retryScreenshot"
                >
                  {{ t('device.refresh_screenshot') }}
                </a-button>
                <a-radio-group v-model:value="mirrorScaleMode" size="small" button-style="solid">
                  <a-radio-button value="auto">{{ t('device.mirror_modal.scale_auto') }}</a-radio-button>
                  <a-radio-button value="large">{{ t('device.mirror_modal.scale_large') }}</a-radio-button>
                  <a-radio-button value="max">{{ t('device.mirror_modal.scale_max') }}</a-radio-button>
                </a-radio-group>
                <a-button
                  size="small"
                  class="transport-metrics-btn"
                  :disabled="!props.device"
                  @click="openDiagnosticsPanel"
                >
                  {{ t('device.mirror_modal.transport_metrics_btn') }}
                </a-button>
              </a-space>
            </div>
            <div class="mirror-footer-right">
              <a-space size="small">
                <span class="res-info" v-if="realResolution.w">
                  {{ realResolution.w }}×{{ realResolution.h }}
                </span>
                <span class="stream-status-pill">
                  <template v-if="isScrcpyLive">
                    <span class="status-dot dot-live">●</span> {{ t('device.mirror_modal.stream_live', { fps: currentFps }) }}
                  </template>
                  <template v-else-if="mirrorSrc">
                    <span class="status-dot dot-fallback">●</span> {{ t('device.mirror_modal.stream_fallback') }}
                    <span v-if="streamFallbackReason" class="fallback-reason">· {{ streamFallbackReason }}</span>
                  </template>
                  <template v-else-if="mirrorError">
                    <span class="status-dot dot-error">●</span> {{ t('device.mirror_modal.stream_failed') }}
                  </template>
                  <template v-else>
                    <span class="status-dot dot-connecting">●</span> {{ t('device.mirror_modal.stream_connecting') }}
                  </template>
                </span>
              </a-space>
            </div>
          </div>
        </section>

        <!-- 右侧：可折叠 4-Tab 专业控制台 -->
        <aside v-if="rightPanelOpen" class="mirror-copilot-pane">
          <div class="copilot-tabs" role="tablist">
            <button
              v-if="canModify && recordable"
              type="button"
              role="tab"
              :aria-selected="rightTab === 'record'"
              class="copilot-tab-btn"
              :class="{ active: rightTab === 'record' }"
              data-testid="mirror-tab-record"
              @click="switchRightTab('record')"
            >
              {{ t('device.mirror_modal.tab_record') }}
              <span v-if="recordedSteps.length" class="copilot-tab-badge">{{ recordedSteps.length }}</span>
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="rightTab === 'inspector'"
              class="copilot-tab-btn"
              :class="{ active: rightTab === 'inspector' }"
              data-testid="mirror-tab-inspector"
              @click="switchRightTab('inspector')"
            >
              {{ t('device.mirror_modal.tab_inspector') }}
              <span v-if="hierarchyNodes.length" class="copilot-tab-badge">{{ hierarchyNodes.length }}</span>
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="rightTab === 'apps'"
              class="copilot-tab-btn"
              :class="{ active: rightTab === 'apps' }"
              data-testid="mirror-tab-apps"
              @click="switchRightTab('apps')"
            >
              {{ t('device.mirror_modal.tab_apps') }}
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="rightTab === 'diagnostics'"
              class="copilot-tab-btn"
              :class="{ active: rightTab === 'diagnostics' }"
              data-testid="mirror-tab-diagnostics"
              @click="switchRightTab('diagnostics')"
            >
              {{ t('device.mirror_modal.tab_diagnostics') }}
            </button>
          </div>

          <div class="copilot-panel-body">
            <!-- Tab 1: 实时录制步骤流 -->
            <div v-if="rightTab === 'record' && canModify && recordable" class="copilot-section">
              <div class="mirror-record-bar">
                <a-button v-if="!recording" type="primary" size="small" @click="startRecording">
                  {{ t('device.mirror_modal.start_recording') }}
                </a-button>
                <template v-else>
                  <span class="record-count-pill">
                    <span class="record-live-dot">●</span>
                    {{ t('device.mirror_modal.recorded_count', { count: recordedSteps.length }) }}
                  </span>
                  <a-button
                    size="small"
                    type="primary"
                    :loading="finishingRecording"
                    :disabled="!recordedSteps.length"
                    @click="finishRecording"
                  >
                    {{ t('device.mirror_modal.edit_recorded_case') }}
                  </a-button>
                  <a-button size="small" danger :disabled="finishingRecording" @click="discardRecording">
                    {{ t('device.mirror_modal.discard_recording') }}
                  </a-button>
                </template>
              </div>

              <div v-if="recording" class="record-tools-row">
                <a-button
                  size="small"
                  class="pick-assert-btn"
                  :type="pickAssertMode ? 'primary' : 'default'"
                  :ghost="pickAssertMode"
                  :disabled="isInteracting || finishingRecording"
                  @click="pickAssertMode = !pickAssertMode"
                >
                  {{ pickAssertMode ? t('device.mirror_modal.exit_pick_assert') : t('device.mirror_modal.pick_assert') }}
                </a-button>
                <a-button
                  size="small"
                  class="crop-image-btn"
                  :disabled="!props.projectId || isInteracting || finishingRecording || !hasControlLease"
                  @click="openCropModal()"
                >
                  {{ t('device.mirror_modal.crop_image_capture') }}
                </a-button>
                <a-button size="small" :disabled="finishingRecording" @click="insertWaitStep">
                  {{ t('device.mirror_modal.insert_wait') }}
                </a-button>
              </div>

              <div class="record-toggles-row">
                <label class="mirror-auto-assert-toggle">
                  <a-switch v-model:checked="hoverInspectEnabled" size="small" :loading="hierarchyLoading" @change="handleHoverToggle" />
                  <span>{{ t('device.mirror_modal.hover_inspect') }}</span>
                </label>
                <a-tooltip :title="t('device.mirror_modal.auto_assert_tooltip')">
                  <label class="mirror-auto-assert-toggle">
                    <a-switch v-model:checked="autoAssert" size="small" :disabled="finishingRecording" />
                    <span>{{ t('device.mirror_modal.auto_assert') }}</span>
                  </label>
                </a-tooltip>
              </div>

              <a-alert
                v-if="recording && pendingQuickImagePrompt"
                type="info"
                show-icon
                closable
                class="mirror-quick-image-alert"
                :message="t('device.mirror_modal.quick_image_banner')"
                @close="pendingQuickImagePrompt = null"
              >
                <template #action>
                  <a-button size="small" type="primary" @click="openCropModal(pendingQuickImagePrompt)">
                    {{ t('device.mirror_modal.quick_image_confirm') }}
                  </a-button>
                </template>
              </a-alert>

              <div v-if="recordedSteps.length" class="recorded-steps-list">
                <div
                  v-for="(step, idx) in recordedSteps"
                  :key="`${idx}-${step.action}-${step.name}`"
                  class="recorded-step-card"
                >
                  <div class="step-card-main">
                    <span class="step-index-badge">{{ idx + 1 }}</span>
                    <span class="step-action-badge">{{ step.action }}</span>
                    <div class="step-card-text">
                      <strong class="step-title">{{ step.name }}</strong>
                      <small class="step-meta">{{ formatStepSummary(step) }}</small>
                    </div>
                  </div>
                  <div class="step-card-actions">
                    <a-tooltip :title="t('device.mirror_modal.move_up')">
                      <button
                        type="button"
                        class="step-op-btn"
                        :disabled="idx === 0 || finishingRecording"
                        @click="moveRecordedStep(idx, -1)"
                      >
                        ↑
                      </button>
                    </a-tooltip>
                    <a-tooltip :title="t('device.mirror_modal.move_down')">
                      <button
                        type="button"
                        class="step-op-btn"
                        :disabled="idx === recordedSteps.length - 1 || finishingRecording"
                        @click="moveRecordedStep(idx, 1)"
                      >
                        ↓
                      </button>
                    </a-tooltip>
                    <a-tooltip :title="t('device.mirror_modal.remove_step')">
                      <button
                        type="button"
                        class="step-op-btn danger"
                        :disabled="finishingRecording"
                        data-testid="remove-recorded-step"
                        @click="removeRecordedStep(idx)"
                      >
                        <DeleteOutlined />
                      </button>
                    </a-tooltip>
                  </div>
                </div>
              </div>
              <div v-else class="copilot-empty-box">
                <p>{{ t('device.mirror_modal.recording_empty_hint') }}</p>
              </div>
            </div>

            <!-- Tab 2: UI 元素检查器 -->
            <div v-else-if="rightTab === 'inspector'" class="copilot-section">
              <div class="inspector-toolbar">
                <label class="mirror-auto-assert-toggle">
                  <a-switch v-model:checked="hoverInspectEnabled" size="small" :loading="hierarchyLoading" @change="handleHoverToggle" />
                  <span>{{ t('device.mirror_modal.hover_inspect') }}</span>
                </label>
                <a-space size="small">
                  <span v-if="hierarchyNodes.length" class="inspector-count-pill">
                    {{ t('device.mirror_modal.inspector_nodes_count', { count: hierarchyNodes.length }) }}
                  </span>
                  <a-button size="small" :loading="hierarchyLoading" :disabled="!props.device" @click="refreshHierarchyNodes">
                    <ReloadOutlined />
                  </a-button>
                </a-space>
              </div>

              <a-input
                v-model:value="inspectorQuery"
                size="small"
                allow-clear
                :placeholder="t('device.mirror_modal.inspector_search_placeholder')"
              />

              <div v-if="activeInspectorNode" class="inspector-detail-card">
                <div class="inspector-detail-head">
                  <strong>{{ lockedNode ? t('device.mirror_modal.inspector_locked') : t('device.mirror_modal.hover_inspect') }}</strong>
                  <a-button v-if="lockedNode" size="small" type="link" @click="lockedNode = null">
                    {{ t('device.mirror_modal.inspector_unlock') }}
                  </a-button>
                </div>
                <div class="inspector-attr-grid">
                  <div v-if="activeInspectorNode.text" class="attr-row">
                    <span class="attr-key">text</span>
                    <span class="attr-val">{{ activeInspectorNode.text }}</span>
                    <button type="button" class="attr-copy-btn" @click="copyAttrText('text', activeInspectorNode.text)">
                      <CopyOutlined />
                    </button>
                  </div>
                  <div v-if="activeInspectorNode.resourceId" class="attr-row">
                    <span class="attr-key">resource-id</span>
                    <span class="attr-val">{{ activeInspectorNode.resourceId }}</span>
                    <button type="button" class="attr-copy-btn" @click="copyAttrText('resource-id', activeInspectorNode.resourceId)">
                      <CopyOutlined />
                    </button>
                  </div>
                  <div v-if="activeInspectorNode.contentDesc" class="attr-row">
                    <span class="attr-key">content-desc</span>
                    <span class="attr-val">{{ activeInspectorNode.contentDesc }}</span>
                    <button type="button" class="attr-copy-btn" @click="copyAttrText('content-desc', activeInspectorNode.contentDesc)">
                      <CopyOutlined />
                    </button>
                  </div>
                  <div v-if="activeInspectorNode.className" class="attr-row">
                    <span class="attr-key">class</span>
                    <span class="attr-val">{{ activeInspectorNode.className }}</span>
                    <button type="button" class="attr-copy-btn" @click="copyAttrText('class', activeInspectorNode.className)">
                      <CopyOutlined />
                    </button>
                  </div>
                  <div v-if="activeInspectorNode.bounds" class="attr-row">
                    <span class="attr-key">bounds</span>
                    <span class="attr-val">{{ formatBounds(activeInspectorNode.bounds) }}</span>
                  </div>
                </div>
                <div class="inspector-action-row">
                  <a-button size="small" type="primary" :disabled="!hasControlLease" @click="tapInspectorNode(activeInspectorNode)">
                    {{ t('device.mirror_modal.inspector_tap_element') }}
                  </a-button>
                  <a-button
                    v-if="recording && activeInspectorNode.text"
                    size="small"
                    @click="addInspectorAssertion(activeInspectorNode, 'text')"
                  >
                    {{ t('device.mirror_modal.inspector_assert_text') }}
                  </a-button>
                  <a-button
                    v-if="recording && (activeInspectorNode.resourceId || activeInspectorNode.contentDesc)"
                    size="small"
                    @click="addInspectorAssertion(activeInspectorNode, 'element')"
                  >
                    {{ t('device.mirror_modal.inspector_assert_element') }}
                  </a-button>
                  <a-button
                    v-if="props.projectId && activeInspectorNode.bounds"
                    size="small"
                    :disabled="!hasControlLease"
                    @click="cropInspectorNode(activeInspectorNode)"
                  >
                    {{ t('device.mirror_modal.crop_image_capture') }}
                  </a-button>
                </div>
              </div>

              <div v-if="filteredHierarchyNodes.length" class="inspector-node-list">
                <button
                  v-for="(node, idx) in filteredHierarchyNodes"
                  :key="`${idx}-${node.resourceId || ''}-${node.text || ''}`"
                  type="button"
                  class="inspector-node-row"
                  :class="{ active: lockedNode === node }"
                  data-testid="inspector-node-item"
                  @click="selectInspectorNode(node)"
                >
                  <span class="node-title">{{ node.text || node.contentDesc || node.resourceId || node.className || 'View' }}</span>
                  <span class="node-sub">{{ node.resourceId || node.className || '' }}</span>
                </button>
              </div>
              <div v-else class="copilot-empty-box">
                <p>{{ t('device.mirror_modal.inspector_empty') }}</p>
              </div>
            </div>

            <!-- Tab 3: 应用管理与包名速查 -->
            <div v-else-if="rightTab === 'apps'" class="copilot-section">
              <div v-if="devicePackages?.current_package" class="apps-foreground-card">
                <span class="fg-label">{{ t('device.mirror_modal.apps_current') }}</span>
                <div class="fg-value">{{ devicePackages.current_package }}</div>
                <div v-if="devicePackages.current_activity" class="fg-sub">{{ devicePackages.current_activity }}</div>
              </div>

              <div class="apps-toolbar">
                <a-input
                  v-model:value="packageQuery"
                  size="small"
                  allow-clear
                  :placeholder="t('device.mirror_modal.apps_search_placeholder')"
                />
                <a-button size="small" :loading="packagesRefreshing || packagesLoading" :disabled="!props.device" @click="refreshDevicePackages">
                  <ReloadOutlined /> {{ t('device.mirror_modal.apps_refresh') }}
                </a-button>
              </div>

              <a-spin :spinning="packagesLoading">
                <div v-if="filteredPackages.length" class="apps-package-list">
                  <div v-for="pkg in filteredPackages" :key="pkg" class="apps-package-row">
                    <span class="pkg-name" :title="pkg">{{ pkg }}</span>
                    <div class="pkg-actions">
                      <a-button
                        size="small"
                        type="link"
                        :disabled="!hasControlLease || !props.device"
                        data-testid="pkg-launch-btn"
                        @click="runPackageAction('start_app', pkg)"
                      >
                        {{ t('device.mirror_modal.apps_launch') }}
                      </a-button>
                      <a-button
                        size="small"
                        type="link"
                        danger
                        :disabled="!hasControlLease || !props.device"
                        @click="runPackageAction('stop_app', pkg)"
                      >
                        {{ t('device.mirror_modal.apps_stop') }}
                      </a-button>
                      <button type="button" class="attr-copy-btn" @click="copyAttrText(pkg, pkg)">
                        <CopyOutlined />
                      </button>
                    </div>
                  </div>
                </div>
                <div v-else class="copilot-empty-box">
                  <p>{{ t('device.mirror_modal.apps_empty') }}</p>
                </div>
              </a-spin>
            </div>

            <!-- Tab 4: 内嵌链路传输诊断 -->
            <div v-else-if="rightTab === 'diagnostics'" class="copilot-section">
              <div class="diagnostics-toolbar">
                <span class="diagnostics-serial">{{ props.device?.serial || diagnosticsMetrics?.serial || '-' }}</span>
                <a-space size="small">
                  <a-button size="small" :loading="diagnosticsLoading" :disabled="!props.device" @click="loadTransportMetrics">
                    {{ t('device.mirror_modal.transport_metrics_refresh') }}
                  </a-button>
                  <a-button
                    size="small"
                    danger
                    :loading="diagnosticsResetting"
                    :disabled="!props.device || props.canModify === false"
                    @click="resetDiagnostics"
                  >
                    {{ t('device.mirror_modal.transport_metrics_reset') }}
                  </a-button>
                </a-space>
              </div>
              <a-spin :spinning="diagnosticsLoading">
                <a-table
                  v-if="diagnosticsRows.length"
                  :columns="diagnosticsColumns"
                  :data-source="diagnosticsRows"
                  row-key="operation"
                  size="small"
                  :pagination="false"
                >
                  <template #bodyCell="{ column, record }">
                    <template v-if="column.key === 'bytes'">
                      {{ formatBytes(record.bytes) }}
                    </template>
                    <template v-else-if="column.key === 'p50_ms'">
                      {{ record.p50_ms != null ? `${record.p50_ms} ms` : '-' }}
                    </template>
                    <template v-else-if="column.key === 'p95_ms'">
                      {{ record.p95_ms != null ? `${record.p95_ms} ms` : '-' }}
                    </template>
                  </template>
                </a-table>
                <a-empty v-else :description="t('device.mirror_modal.transport_metrics_empty')" />
              </a-spin>
            </div>
          </div>
        </aside>
      </div>
    </div>

    <AndroidImageCropModal
      v-model:open="cropModalOpen"
      :device-id="props.device?.id ?? null"
      :project-id="props.projectId ?? null"
      :initial-point="cropModalContext?.point ?? null"
      :initial-bounds="cropModalContext?.bounds ?? null"
      :initial-image-data-url="cropModalContext?.snapshotDataUrl ?? null"
      @cropped="handleCroppedImageStep"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import {
  AppstoreOutlined,
  CameraOutlined,
  CheckCircleOutlined,
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  HomeOutlined,
  LeftOutlined,
  LockOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  MinusOutlined,
  MobileOutlined,
  PlusOutlined,
  PoweroffOutlined,
  ReloadOutlined,
  SendOutlined,
  SyncOutlined,
} from '@ant-design/icons-vue'
import {
  deviceApi,
  type AndroidUiHierarchyNode,
  type DeviceItem,
  type DevicePackagesResult,
  type DeviceTransportMetricsOut,
} from '@/api'
import { useClientApp } from '@/composables/useClientApp'
import { publishMirrorSyncEvent } from '@/utils/mirrorSync'
import { isWebCodecsSupported, useWebCodecsDecoder } from '@/composables/useWebCodecsDecoder'
import { getRuntimeMode } from '@/runtimeMode'
import {
  buildAndroidAutoAssertionSteps,
  buildAndroidBestAssertionStepFromTarget,
  buildAndroidRecordedClickParams,
  buildAndroidRecordedSwipeParams,
  type AndroidRecordedStepDraft,
} from '@/utils/androidRecording'
import {
  findHoveredHierarchyNode,
  type UiNodeBounds,
} from '@/utils/androidCanvasHelpers'
import AndroidImageCropModal from '@/components/common/AndroidImageCropModal.vue'
import { extractApiError } from '@/utils/apiError'

const props = withDefaults(
  defineProps<{
    open: boolean
    device: DeviceItem | null
    projectId?: number | null
    canModify?: boolean
    recordable?: boolean
    leaseToken?: string | null
    showClose?: boolean
    modalHosted?: boolean
  }>(),
  {
    canModify: true,
    recordable: false,
    showClose: false,
    modalHosted: false,
  },
)

const emit = defineEmits<{
  (e: 'update:open', val: boolean): void
  (e: 'close'): void
  (e: 'recorded', steps: AndroidRecordedStepDraft[]): void
  (e: 'draft-captured', steps: AndroidRecordedStepDraft[], device: DeviceItem | null): void
  (e: 'layout-change', payload: { rightPanelOpen: boolean; isLandscape: boolean; scaleMode: 'auto' | 'large' | 'max' }): void
  (e: 'popout', device: DeviceItem): void
}>()

const { t } = useI18n()
const {
  isClientMode,
  isElectronDesktop,
  isLocalDevice,
  openFloatingMirror,
  setWindowAlwaysOnTop,
} = useClientApp()
const alwaysOnTop = ref(false)
const isStandaloneMirrorWindow = computed(
  () => typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('standaloneMirror') === '1',
)
const isLocalUsbDevice = computed(() => isLocalDevice(props.device))
const isRemoteClientOnly = computed(() =>
  Boolean(
    props.device &&
      !isLocalDevice(props.device) &&
      (props.device.connection_mode === 'client_owned' || String(props.device.worker_id || '').startsWith('client:')),
  ),
)
const remoteClientOnlyMessage = computed(() => {
  const owner = props.device?.client_id || props.device?.worker_id || 'ATP Desktop'
  return t('device.mirror_modal.client_owned_remote_hint', { owner })
})

async function handlePopOutWindow() {
  if (!props.device) return
  const popped = await openFloatingMirror(props.device)
  if (popped && !isStandaloneMirrorWindow.value) {
    emit('popout', props.device)
    publishMirrorSyncEvent({ type: 'popout-opened', deviceId: props.device.id, serial: props.device.serial })
  }
}

async function toggleAlwaysOnTop() {
  alwaysOnTop.value = await setWindowAlwaysOnTop(!alwaysOnTop.value)
}

const title = computed(() => {
  const d = props.device
  if (!d) return t('device.mirror_modal.title_fallback')
  const model = (d.model || d.name || '').trim()
  const brand = (d.brand || '').trim()
  const brandModel = model.toLowerCase().startsWith(brand.toLowerCase()) ? model : `${brand} ${model}`.trim()
  return t('device.mirror_title', { name: brandModel || d.serial })
})

const deviceStatusMeta = computed(() => {
  const status = props.device?.status === 'offline' && isLocalUsbDevice.value ? 'online' : props.device?.status
  if (status === 'online') return { label: t('device.statuses.online'), color: 'success' }
  if (status === 'busy') return { label: t('device.statuses.busy'), color: 'processing' }
  if (status === 'offline') return { label: t('device.statuses.offline'), color: 'default' }
  return { label: status ?? t('device.statuses.offline'), color: 'default' }
})

const internalLeaseToken = ref<string | null>(null)
const leaseAcquiring = ref(false)
const leaseError = ref('')
const leaseExpiresAt = ref<number | null>(null)
const leaseRemainingSeconds = ref(0)
let leaseCountdownTimer: ReturnType<typeof setInterval> | null = null
let leaseHeartbeatTimer: ReturnType<typeof setInterval> | null = null
let leaseHeartbeatSeq = 0
let leaseRequestInFlight = false
let leaseDeviceId: number | null = null
let disposed = false
const LEASE_TTL_SECONDS = 90

const effectiveLeaseToken = computed(() => props.leaseToken || internalLeaseToken.value || null)
const hasControlLease = computed(() => Boolean(effectiveLeaseToken.value))

const leaseRemainingText = computed(() => {
  if (leaseRemainingSeconds.value <= 0) return t('device.mirror_modal.lease_valid')
  const mins = Math.floor(leaseRemainingSeconds.value / 60)
  const secs = leaseRemainingSeconds.value % 60
  return `${mins}:${secs < 10 ? '0' : ''}${secs}`
})

const leaseTooltip = computed(() =>
  hasControlLease.value ? t('device.mirror_modal.lease_tooltip_active') : t('device.mirror_modal.lease_tooltip_readonly'),
)

function leaseErrorText(err: unknown): string {
  if (typeof err === 'string' && err.trim()) return err.trim()
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail.trim()
  const msg = (err as { message?: unknown })?.message
  if (typeof msg === 'string' && msg.trim()) return msg.trim()
  return t('device.mirror_modal.lease_default_reason')
}

function isLeaseTargetCurrent(deviceId: number) {
  return !disposed && props.open && props.device?.id === deviceId
}

async function acquireInteractiveLease(silent = false, takeoverOwn = false) {
  if (!props.device || hasControlLease.value || leaseRequestInFlight || isRemoteClientOnly.value) return
  const deviceId = props.device.id
  let stale = false
  leaseRequestInFlight = true
  leaseAcquiring.value = true
  leaseError.value = ''
  try {
    const res = await deviceApi.acquireLease(deviceId, {
      ttl_seconds: LEASE_TTL_SECONDS,
      owner_label: '投屏控制',
      ...(takeoverOwn ? { takeover_own: true } : {}),
    })
    const token = res.lease_token || null
    if (!isLeaseTargetCurrent(deviceId)) {
      stale = true
      if (token) void deviceApi.releaseLease(deviceId, token).catch(() => {})
      return
    }
    internalLeaseToken.value = token
    leaseDeviceId = token ? deviceId : null
    if (token) {
      startLeaseHeartbeat(LEASE_TTL_SECONDS)
      publishMirrorSyncEvent({ type: 'lease-acquired', deviceId, serial: props.device?.serial })
    }
    if (!silent) message.success(t('device.mirror_modal.acquire_success'))
  } catch (err: unknown) {
    if (!isLeaseTargetCurrent(deviceId)) {
      stale = true
      return
    }
    leaseError.value = leaseErrorText(err)
    if (!silent) message.warning(t('device.mirror_modal.acquire_failed', { reason: leaseError.value }))
  } finally {
    leaseRequestInFlight = false
    leaseAcquiring.value = false
    if (stale && !disposed && props.open && props.device && !props.leaseToken) {
      void acquireInteractiveLease(true)
    }
  }
}

function startLeaseHeartbeat(ttl = LEASE_TTL_SECONDS) {
  stopLeaseHeartbeat()
  leaseExpiresAt.value = Date.now() + ttl * 1000
  leaseRemainingSeconds.value = ttl

  leaseCountdownTimer = setInterval(() => {
    if (!leaseExpiresAt.value) return
    const diff = Math.max(0, Math.round((leaseExpiresAt.value - Date.now()) / 1000))
    leaseRemainingSeconds.value = diff
    if (diff <= 0) {
      stopLeaseHeartbeat()
      internalLeaseToken.value = null
      leaseDeviceId = null
    }
  }, 1000)

  leaseHeartbeatTimer = setInterval(async () => {
    const token = internalLeaseToken.value
    const deviceId = leaseDeviceId
    if (deviceId === null || !token) return
    const attempt = ++leaseHeartbeatSeq
    try {
      await deviceApi.heartbeatLease(deviceId, token, LEASE_TTL_SECONDS)
      if (attempt !== leaseHeartbeatSeq || internalLeaseToken.value !== token) return
      leaseExpiresAt.value = Date.now() + LEASE_TTL_SECONDS * 1000
      leaseRemainingSeconds.value = LEASE_TTL_SECONDS
    } catch {
      if (attempt !== leaseHeartbeatSeq || internalLeaseToken.value !== token) return
      if ((leaseExpiresAt.value ?? 0) > Date.now()) return
      stopLeaseHeartbeat()
      internalLeaseToken.value = null
      leaseDeviceId = null
      leaseError.value = t('device.mirror_modal.lease_renew_failed')
    }
  }, 25000)
}

function stopLeaseHeartbeat() {
  leaseHeartbeatSeq += 1
  if (leaseCountdownTimer) {
    clearInterval(leaseCountdownTimer)
    leaseCountdownTimer = null
  }
  if (leaseHeartbeatTimer) {
    clearInterval(leaseHeartbeatTimer)
    leaseHeartbeatTimer = null
  }
  leaseExpiresAt.value = null
  leaseRemainingSeconds.value = 0
}

async function releaseInteractiveLease() {
  const token = internalLeaseToken.value
  const deviceId = leaseDeviceId
  const serial = props.device?.serial
  internalLeaseToken.value = null
  leaseDeviceId = null
  stopLeaseHeartbeat()
  if (deviceId === null || !token) return
  try {
    await deviceApi.releaseLease(deviceId, token)
  } catch {}
  publishMirrorSyncEvent({ type: 'lease-released', deviceId, serial })
}

function releaseLeaseOnPageHide() {
  const token = internalLeaseToken.value
  const deviceId = leaseDeviceId
  const serial = props.device?.serial
  if (deviceId === null || !token) return
  internalLeaseToken.value = null
  leaseDeviceId = null
  stopLeaseHeartbeat()
  if (typeof fetch === 'function') {
    void fetch(`/api/v1/devices/${deviceId}/lease`, {
      method: 'DELETE',
      headers: {
        'Content-Type': 'application/json',
        'X-Requested-With': 'XMLHttpRequest',
      },
      body: JSON.stringify({ lease_token: token }),
      credentials: 'include',
      keepalive: true,
    }).catch(() => {})
  }
  publishMirrorSyncEvent({ type: 'lease-released', deviceId, serial })
}

const screenWrapperRef = ref<HTMLElement | null>(null)
const screenImgRef = ref<HTMLImageElement | null>(null)
const scrcpyCanvasRef = ref<HTMLCanvasElement | null>(null)
const mirrorSrc = ref<string | null>(null)
const mirrorError = ref('')
const streamFallbackReason = ref('')
const transportMetricsOpen = ref(false)
type MirrorRightTab = 'record' | 'inspector' | 'apps' | 'diagnostics'
const rightPanelOpen = ref(!isStandaloneMirrorWindow.value)
const rightTab = ref<MirrorRightTab>(props.canModify && props.recordable ? 'record' : 'inspector')
const previewMode = ref<'live' | 'static'>('live')
const hoverInspectEnabled = ref(false)
const hierarchyLoading = ref(false)
const hierarchyNodes = ref<AndroidUiHierarchyNode[]>([])
const hoveredNode = ref<AndroidUiHierarchyNode | null>(null)
const lockedNode = ref<AndroidUiHierarchyNode | null>(null)
const inspectorQuery = ref('')
const devicePackages = ref<DevicePackagesResult | null>(null)
const packagesLoading = ref(false)
const packagesRefreshing = ref(false)
const packageQuery = ref('')
const diagnosticsLoading = ref(false)
const diagnosticsResetting = ref(false)
const diagnosticsMetrics = ref<DeviceTransportMetricsOut | null>(null)
let packagesReqSeq = 0
let diagnosticsReqSeq = 0
const cropModalOpen = ref(false)
const cropModalContext = ref<{
  point?: { x: number; y: number } | null
  bounds?: UiNodeBounds | null
  targetStepIndex?: number | null
  snapshotDataUrl?: string | null
} | null>(null)
const pendingQuickImagePrompt = ref<{
  point: { x: number; y: number }
  bounds?: UiNodeBounds | null
  targetStepIndex?: number | null
  snapshotDataUrl?: string | null
} | null>(null)
const hoverLayoutTick = ref(0)
const hierarchyRefreshTimers = new Set<ReturnType<typeof setTimeout>>()
let wrapperResizeObserver: ResizeObserver | null = null

function describeStreamFallback(): string {
  if (typeof window === 'undefined') return ''
  if (!window.isSecureContext) return t('device.mirror_modal.fallback_insecure')
  return t('device.mirror_modal.fallback_no_webcodecs')
}
let mirrorObjectUrl: string | null = null
let mirrorTimer: ReturnType<typeof setInterval> | null = null
let mirrorSession = 0
let mirrorRefreshingSession: number | null = null

const stageShellRef = ref<HTMLElement | null>(null)
const stageToolbarRef = ref<HTMLElement | null>(null)
const stageFooterRef = ref<HTMLElement | null>(null)
const physicalResolution = ref({ w: 0, h: 0 })
const streamResolution = ref({ w: 0, h: 0 })
const realResolution = ref({ w: 0, h: 0 })
const mirrorScaleMode = ref<'auto' | 'large' | 'max'>('auto')
const autoFitMaxHeightPx = ref(0)

function updateAutoFitHeight() {
  if (typeof window === 'undefined' || !stageShellRef.value) return
  const rect = stageShellRef.value.getBoundingClientRect()
  if (rect.height <= 0 && rect.top <= 0) return
  const viewportH = window.innerHeight || document.documentElement?.clientHeight || 0
  if (viewportH <= 0) return
  const toolbarH = stageToolbarRef.value?.offsetHeight || 44
  const footerH = stageFooterRef.value?.offsetHeight || 34
  // 工具栏 + 快捷输入框 + 底栏 + 画布紧凑内外边距（导航三键已移至侧边栏）
  const chromePx = toolbarH + footerH + 74
  const available = props.modalHosted || isStandaloneMirrorWindow.value
    ? viewportH - 36 - chromePx
    : viewportH - Math.max(0, rect.top) - 12 - chromePx
  const minHeight = isStandaloneMirrorWindow.value ? 360 : 440
  const maxHeight = props.modalHosted || isStandaloneMirrorWindow.value ? 660 : 620
  autoFitMaxHeightPx.value = Math.max(minHeight, Math.min(maxHeight, Math.floor(available)))
}

function syncEffectiveResolution(w: number, h: number) {
  if (w <= 0 || h <= 0) return
  streamResolution.value = { w, h }
  if (physicalResolution.value.w > 0 && physicalResolution.value.h > 0) {
    const streamLandscape = w > h
    const physLandscape = physicalResolution.value.w > physicalResolution.value.h
    if (streamLandscape !== physLandscape) {
      physicalResolution.value = { w: physicalResolution.value.h, h: physicalResolution.value.w }
    }
    realResolution.value = { ...physicalResolution.value }
    return
  }
  realResolution.value = { w, h }
}

const isLandscapeMirror = computed(() => realResolution.value.w > realResolution.value.h && realResolution.value.h > 0)

const mirrorScreenStyle = computed(() => {
  const w = realResolution.value.w || (isLandscapeMirror.value ? 1280 : 720)
  const h = realResolution.value.h || (isLandscapeMirror.value ? 800 : 1280)
  const ratio = (w / h).toFixed(4)
  let maxHeightCss: string
  if (mirrorScaleMode.value === 'max') {
    maxHeightCss = '78vh'
  } else if (mirrorScaleMode.value === 'large') {
    maxHeightCss = props.modalHosted ? '70vh' : '64vh'
  } else if (autoFitMaxHeightPx.value > 0) {
    maxHeightCss = `${autoFitMaxHeightPx.value}px`
  } else {
    maxHeightCss = props.modalHosted ? 'min(64vh, 600px)' : 'min(58vh, 520px)'
  }
  return {
    width: `min(100%, calc(${maxHeightCss} * ${ratio}))`,
    height: 'auto',
    maxHeight: maxHeightCss,
  }
})

watch(
  [rightPanelOpen, isLandscapeMirror, mirrorScaleMode],
  () => {
    emit('layout-change', {
      rightPanelOpen: rightPanelOpen.value,
      isLandscape: isLandscapeMirror.value,
      scaleMode: mirrorScaleMode.value,
    })
  },
  { immediate: true },
)

const activeInspectorNode = computed(() => lockedNode.value || hoveredNode.value)

const filteredHierarchyNodes = computed(() => {
  const q = inspectorQuery.value.trim().toLowerCase()
  const list = q
    ? hierarchyNodes.value.filter((node) =>
        [node.text, node.resourceId, node.contentDesc, node.className]
          .filter(Boolean)
          .some((field) => String(field).toLowerCase().includes(q)),
      )
    : hierarchyNodes.value
  return list.slice(0, 80)
})

const filteredPackages = computed(() => {
  const pkgs = devicePackages.value?.packages || []
  const q = packageQuery.value.trim().toLowerCase()
  const filtered = q ? pkgs.filter((pkg) => pkg.toLowerCase().includes(q)) : pkgs
  return filtered.slice(0, 150)
})

const diagnosticsColumns = computed(() => [
  { title: t('device.mirror_modal.transport_col_operation'), dataIndex: 'operation', key: 'operation' },
  { title: t('device.mirror_modal.transport_col_count'), dataIndex: 'count', key: 'count', width: 64 },
  { title: t('device.mirror_modal.transport_col_failures'), dataIndex: 'failures', key: 'failures', width: 64 },
  { title: 'P50', dataIndex: 'p50_ms', key: 'p50_ms', width: 72 },
  { title: 'P95', dataIndex: 'p95_ms', key: 'p95_ms', width: 72 },
  { title: t('device.mirror_modal.transport_col_bytes'), dataIndex: 'bytes', key: 'bytes', width: 82 },
])

const diagnosticsRows = computed(() => {
  const ops = diagnosticsMetrics.value?.operations || {}
  return Object.entries(ops).map(([operation, stat]) => ({ operation, ...stat }))
})

function defaultRightTab(): MirrorRightTab {
  return props.canModify && props.recordable ? 'record' : 'inspector'
}

function switchRightTab(tab: MirrorRightTab) {
  rightTab.value = tab
  transportMetricsOpen.value = tab === 'diagnostics'
  if (tab === 'apps' && !devicePackages.value) {
    void loadDevicePackages()
  } else if (tab === 'diagnostics') {
    void loadTransportMetrics()
  }
}

function openDiagnosticsPanel() {
  rightPanelOpen.value = true
  switchRightTab('diagnostics')
}

function formatBytes(value: number) {
  if (!value) return '0 B'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / (1024 * 1024)).toFixed(2)} MB`
}

function formatBounds(bounds: UiNodeBounds) {
  return `[${bounds.left}, ${bounds.top}][${bounds.right}, ${bounds.bottom}]`
}

function boundsCenter(bounds: UiNodeBounds) {
  return {
    x: Math.round((bounds.left + bounds.right) / 2),
    y: Math.round((bounds.top + bounds.bottom) / 2),
  }
}

function formatStepSummary(step: AndroidRecordedStepDraft) {
  const p = step.params || {}
  if (p.package) return String(p.package)
  if (p.resourceId) return String(p.resourceId)
  if (p.text) return String(p.text)
  if (p.key) return `KEY ${String(p.key)}`
  if (p.seconds != null) return `${p.seconds}s`
  if (p.x != null && p.y != null) return `(${p.x}, ${p.y})`
  return ''
}

const quickInputText = ref('')
const quickInputPlaceholder = computed(() => {
  if (!hasControlLease.value) return t('device.mirror_modal.input_placeholder_readonly')
  return quickInputSensitive.value
    ? t('device.mirror_modal.input_placeholder_sensitive')
    : t('device.mirror_modal.input_placeholder')
})
const quickInputSensitive = ref(false)
const recording = ref(false)
const autoAssert = ref(true)
const pickAssertMode = ref(false)
const finishingRecording = ref(false)
const recordedSteps = ref<AndroidRecordedStepDraft[]>([])

const interactionMode = computed<'explore' | 'record'>({
  get: () => (recording.value ? 'record' : 'explore'),
  set: (mode) => {
    if (mode === 'record') {
      if (!recording.value) startRecording()
      rightPanelOpen.value = true
      if (props.canModify && props.recordable) rightTab.value = 'record'
    } else {
      recording.value = false
      pickAssertMode.value = false
    }
  },
})

function startRecording() {
  if (!props.canModify || !props.recordable || !props.device) return
  recordedSteps.value = []
  pickAssertMode.value = false
  pendingQuickImagePrompt.value = null
  recording.value = true
}

function discardRecording() {
  recording.value = false
  pickAssertMode.value = false
  pendingQuickImagePrompt.value = null
  recordedSteps.value = []
  quickInputSensitive.value = false
}

function clearHierarchyTimers() {
  for (const timer of hierarchyRefreshTimers) clearTimeout(timer)
  hierarchyRefreshTimers.clear()
}

function scheduleHierarchyRefresh(delayMs: number) {
  const timer = setTimeout(() => {
    hierarchyRefreshTimers.delete(timer)
    void refreshHierarchyNodes()
  }, delayMs)
  hierarchyRefreshTimers.add(timer)
}

function captureCurrentMirrorDataUrl(): string | null {
  try {
    if (
      isScrcpyLive.value &&
      scrcpyCanvasRef.value &&
      scrcpyCanvasRef.value.width > 0 &&
      scrcpyCanvasRef.value.height > 0 &&
      (physicalResolution.value.w <= 0 || Math.abs(scrcpyCanvasRef.value.width - physicalResolution.value.w) <= 2)
    ) {
      return scrcpyCanvasRef.value.toDataURL('image/png')
    }
  } catch {}
  return null
}

async function refreshHierarchyNodes() {
  if (!props.device || isRemoteClientOnly.value || typeof deviceApi.uiHierarchy !== 'function') return
  const targetDeviceId = props.device.id
  const targetSession = mirrorSession
  hierarchyLoading.value = true
  try {
    const res = await deviceApi.uiHierarchy(targetDeviceId)
    if (disposed || !props.open || targetSession !== mirrorSession || props.device?.id !== targetDeviceId) return
    hierarchyNodes.value = Array.isArray(res?.nodes) ? res.nodes : []
  } catch {
    if (disposed || !props.open || targetSession !== mirrorSession || props.device?.id !== targetDeviceId) return
    hierarchyNodes.value = []
    message.warning(t('device.mirror_modal.hover_inspect_failed'))
  } finally {
    if (!disposed && props.device?.id === targetDeviceId) hierarchyLoading.value = false
  }
}

function handleHoverToggle(checked: unknown) {
  hoveredNode.value = null
  if (Boolean(checked)) {
    void refreshHierarchyNodes()
  } else {
    hierarchyNodes.value = []
    lockedNode.value = null
  }
}

function activeMirrorSurface() {
  return isScrcpyLive.value ? scrcpyCanvasRef.value : screenImgRef.value
}

function getMirrorDeviceCoords(clientX: number, clientY: number) {
  const surface = activeMirrorSurface()
  if (!surface) return null
  const rect = surface.getBoundingClientRect()
  if (rect.width <= 0 || rect.height <= 0) return null
  const devW =
    realResolution.value.w ||
    (surface instanceof HTMLCanvasElement ? surface.width : surface.naturalWidth) ||
    1080
  const devH =
    realResolution.value.h ||
    (surface instanceof HTMLCanvasElement ? surface.height : surface.naturalHeight) ||
    1920
  const localX = Math.min(Math.max(0, clientX - rect.left), rect.width)
  const localY = Math.min(Math.max(0, clientY - rect.top), rect.height)
  return {
    x: Math.round((localX / rect.width) * devW),
    y: Math.round((localY / rect.height) * devH),
    devW,
    devH,
  }
}

function onMirrorMouseMove(e: MouseEvent) {
  if (!hoverInspectEnabled.value || !hierarchyNodes.value.length) {
    hoveredNode.value = null
    return
  }
  const pt = getMirrorDeviceCoords(e.clientX, e.clientY)
  hoveredNode.value = pt ? findHoveredHierarchyNode(hierarchyNodes.value, pt.x, pt.y) : null
}

function _computeNodeOverlayStyle(node: AndroidUiHierarchyNode | null) {
  void hoverLayoutTick.value
  if (!node?.bounds) return null
  const surface = activeMirrorSurface()
  const wrapper = screenWrapperRef.value
  if (!surface || !wrapper) return null
  const sRect = surface.getBoundingClientRect()
  const wRect = wrapper.getBoundingClientRect()
  if (sRect.width <= 0 || sRect.height <= 0) return null
  const devW =
    realResolution.value.w ||
    (surface instanceof HTMLCanvasElement ? surface.width : surface.naturalWidth) ||
    1080
  const devH =
    realResolution.value.h ||
    (surface instanceof HTMLCanvasElement ? surface.height : surface.naturalHeight) ||
    1920
  const sx = sRect.width / devW
  const sy = sRect.height / devH
  const b = node.bounds
  return {
    left: `${sRect.left - wRect.left + b.left * sx}px`,
    top: `${sRect.top - wRect.top + b.top * sy}px`,
    width: `${Math.max(2, (b.right - b.left) * sx)}px`,
    height: `${Math.max(2, (b.bottom - b.top) * sy)}px`,
  }
}

const hoverOverlayStyle = computed(() => {
  if (!hoverInspectEnabled.value || hoveredNode.value === lockedNode.value) return null
  return _computeNodeOverlayStyle(hoveredNode.value)
})

const lockedOverlayStyle = computed(() => {
  if (!hoverInspectEnabled.value) return null
  return _computeNodeOverlayStyle(lockedNode.value)
})

function selectInspectorNode(node: AndroidUiHierarchyNode) {
  lockedNode.value = lockedNode.value === node ? null : node
  if (!hoverInspectEnabled.value) hoverInspectEnabled.value = true
}

async function copyAttrText(label: string, value: string) {
  try {
    await navigator.clipboard?.writeText(value)
    message.success(t('device.mirror_modal.copied_attr', { label }))
  } catch {
    message.warning(t('common.failed'))
  }
}

async function tapInspectorNode(node: AndroidUiHierarchyNode) {
  if (!props.device || !node.bounds) return
  if (!hasControlLease.value) {
    message.warning(t('device.mirror_modal.readonly_warning'))
    return
  }
  const center = boundsCenter(node.bounds)
  try {
    await deviceApi.tap(props.device.id, center, effectiveLeaseToken.value)
    appendRecordedStep('click', '镜像点击', buildAndroidRecordedClickParams(center, {
      text: node.text,
      resourceId: node.resourceId,
      contentDesc: node.contentDesc,
      className: node.className,
    }))
    if (!isScrcpyLive.value) scheduleActionRefresh(200)
    if (hoverInspectEnabled.value) scheduleHierarchyRefresh(350)
  } catch (err: unknown) {
    message.warning(t('device.mirror_modal.action_failed', { reason: extractApiError(err, t('device.mirror_modal.check_device')) }))
  }
}

function addInspectorAssertion(node: AndroidUiHierarchyNode, kind: 'text' | 'element') {
  if (!recording.value) return
  const step = buildAndroidBestAssertionStepFromTarget(
    kind === 'text' ? { text: node.text } : { resourceId: node.resourceId, contentDesc: node.contentDesc },
  )
  if (!step) {
    message.warning(t('device.mirror_modal.assert_target_missing'))
    return
  }
  appendRecordedStep(step.action, step.name, step.params)
  message.success(t('device.mirror_modal.assert_added', { name: step.name }))
}

function cropInspectorNode(node: AndroidUiHierarchyNode) {
  if (!node.bounds) return
  openCropModal({
    point: boundsCenter(node.bounds),
    bounds: node.bounds,
    targetStepIndex: null,
    snapshotDataUrl: captureCurrentMirrorDataUrl(),
  })
}

function moveRecordedStep(index: number, delta: -1 | 1) {
  const next = index + delta
  if (index < 0 || index >= recordedSteps.value.length || next < 0 || next >= recordedSteps.value.length) return
  const items = [...recordedSteps.value]
  const [moved] = items.splice(index, 1)
  items.splice(next, 0, moved)
  recordedSteps.value = items
}

function removeRecordedStep(index: number) {
  if (index < 0 || index >= recordedSteps.value.length) return
  recordedSteps.value = recordedSteps.value.filter((_, idx) => idx !== index)
}

function insertWaitStep() {
  if (!recording.value) return
  appendRecordedStep('wait', t('device.mirror_modal.step_wait_name'), { seconds: 2 })
}

async function loadDevicePackages() {
  if (!props.device || typeof deviceApi.packages !== 'function') return
  const devId = props.device.id
  const seq = ++packagesReqSeq
  packagesLoading.value = true
  try {
    const res = await deviceApi.packages(devId)
    if (seq === packagesReqSeq && props.open && props.device?.id === devId) devicePackages.value = res
  } catch (err: unknown) {
    if (seq === packagesReqSeq) message.warning(extractApiError(err, t('device.mirror_modal.check_device')))
  } finally {
    if (seq === packagesReqSeq) packagesLoading.value = false
  }
}

async function refreshDevicePackages() {
  if (!props.device || packagesRefreshing.value) return
  const devId = props.device.id
  packagesRefreshing.value = true
  try {
    if (typeof deviceApi.refreshPackages === 'function') await deviceApi.refreshPackages(devId)
    await loadDevicePackages()
  } catch (err: unknown) {
    message.warning(extractApiError(err, t('device.mirror_modal.check_device')))
  } finally {
    packagesRefreshing.value = false
  }
}

async function runPackageAction(action: 'start_app' | 'stop_app', pkg: string) {
  if (!props.device || !pkg) return
  if (!hasControlLease.value) {
    message.warning(t('device.mirror_modal.readonly_warning'))
    return
  }
  try {
    await deviceApi.executeStep(
      props.device.id,
      { action, params: { package: pkg }, project_id: props.projectId ?? undefined },
      effectiveLeaseToken.value,
    )
    if (recording.value) {
      appendRecordedStep(action, action === 'start_app' ? `启动 ${pkg}` : `停止 ${pkg}`, { package: pkg })
    }
    message.success(action === 'start_app' ? t('device.mirror_modal.apps_launched', { pkg }) : t('device.mirror_modal.apps_stopped', { pkg }))
    if (!isScrcpyLive.value) scheduleActionRefresh(300)
  } catch (err: unknown) {
    message.warning(extractApiError(err, t('device.mirror_modal.action_failed', { reason: '' })))
  }
}

async function loadTransportMetrics() {
  if (!props.device || typeof deviceApi.transportMetrics !== 'function') return
  const devId = props.device.id
  const seq = ++diagnosticsReqSeq
  diagnosticsLoading.value = true
  try {
    const res = await deviceApi.transportMetrics(devId)
    if (seq === diagnosticsReqSeq && props.open && props.device?.id === devId) diagnosticsMetrics.value = res
  } catch (err: unknown) {
    if (seq === diagnosticsReqSeq) {
      diagnosticsMetrics.value = null
      message.warning(extractApiError(err, t('device.mirror_modal.transport_metrics_load_failed')))
    }
  } finally {
    if (seq === diagnosticsReqSeq) diagnosticsLoading.value = false
  }
}

async function resetDiagnostics() {
  if (!props.device || diagnosticsResetting.value || props.canModify === false || typeof deviceApi.resetTransportMetrics !== 'function') {
    return
  }
  diagnosticsResetting.value = true
  try {
    await deviceApi.resetTransportMetrics(props.device.id)
    await loadTransportMetrics()
  } catch (err: unknown) {
    message.warning(extractApiError(err, t('device.mirror_modal.transport_metrics_reset_failed')))
  } finally {
    diagnosticsResetting.value = false
  }
}

function downloadCurrentScreenshot() {
  if (!props.device) return
  const triggerDownload = (href: string) => {
    const a = document.createElement('a')
    a.href = href
    a.download = `${props.device?.serial || 'device'}-${Date.now()}.png`
    document.body.appendChild(a)
    a.click()
    a.remove()
    message.success(t('device.mirror_modal.screenshot_saved'))
  }
  try {
    if (isScrcpyLive.value && scrcpyCanvasRef.value && scrcpyCanvasRef.value.width > 0) {
      triggerDownload(scrcpyCanvasRef.value.toDataURL('image/png'))
      return
    }
  } catch {}
  if (mirrorSrc.value) triggerDownload(mirrorSrc.value)
}

async function rotateDeviceScreen() {
  if (!props.device) return
  if (!hasControlLease.value) {
    message.warning(t('device.mirror_modal.readonly_warning'))
    return
  }
  const orientation = isLandscapeMirror.value ? 'portrait' : 'landscape'
  try {
    await deviceApi.executeStep(
      props.device.id,
      { action: 'rotate', params: { orientation }, project_id: props.projectId ?? undefined },
      effectiveLeaseToken.value,
    )
    if (recording.value) {
      appendRecordedStep(
        'rotate',
        orientation === 'landscape' ? t('device.mirror_modal.rotate_landscape') : t('device.mirror_modal.rotate_portrait'),
        { orientation },
      )
    }
    if (!isScrcpyLive.value) scheduleActionRefresh(300)
  } catch (err: unknown) {
    message.warning(extractApiError(err, t('device.mirror_modal.action_failed', { reason: '' })))
  }
}

function openCropModal(
  prompt?: {
    point: { x: number; y: number }
    bounds?: UiNodeBounds | null
    targetStepIndex?: number | null
    snapshotDataUrl?: string | null
  } | null,
) {
  if (!props.device || !props.projectId) {
    message.warning(t('device.mirror_modal.check_device'))
    return
  }
  cropModalContext.value = prompt
    ? {
        point: prompt.point,
        bounds: prompt.bounds ?? null,
        targetStepIndex: prompt.targetStepIndex ?? null,
        snapshotDataUrl: prompt.snapshotDataUrl ?? null,
      }
    : {
        point: null,
        bounds: null,
        targetStepIndex: null,
        snapshotDataUrl: captureCurrentMirrorDataUrl(),
      }
  cropModalOpen.value = true
}

function handleCroppedImageStep(step: AndroidRecordedStepDraft) {
  if (!recording.value) return
  const targetIdx = cropModalContext.value?.targetStepIndex
  if (typeof targetIdx === 'number' && targetIdx >= 0 && targetIdx < recordedSteps.value.length) {
    recordedSteps.value[targetIdx] = step
  } else {
    recordedSteps.value.push(step)
  }
  pendingQuickImagePrompt.value = null
  cropModalContext.value = null
}

async function finishRecording() {
  if (!recordedSteps.value.length || finishingRecording.value) return
  const nextSteps = recordedSteps.value.map((step) => ({ ...step, params: { ...step.params } }))
  if (autoAssert.value && props.device) {
    finishingRecording.value = true
    try {
      const result = await deviceApi.uiAnchors(props.device.id)
      const assertions = buildAndroidAutoAssertionSteps(result.anchors, nextSteps)
      nextSteps.push(...assertions)
    } catch {} finally {
      finishingRecording.value = false
    }
  }
  emit('recorded', nextSteps)
  discardRecording()
  if (props.showClose) handleClose()
}

async function pickAssertionAtPoint(point: { x: number; y: number }) {
  if (!props.device || !recording.value) return
  isInteracting.value = true
  try {
    const response = await deviceApi.uiTarget(props.device.id, point)
    const step = buildAndroidBestAssertionStepFromTarget(response.target)
    if (!step) {
      message.warning(t('device.mirror_modal.assert_target_missing'))
      return
    }
    appendRecordedStep(step.action, step.name, step.params)
    message.success(t('device.mirror_modal.assert_added', { name: step.name }))
  } catch {
    message.warning(t('device.mirror_modal.assert_fetch_failed'))
  } finally {
    isInteracting.value = false
  }
}

function appendRecordedStep(action: string, name: string, params: Record<string, unknown>) {
  if (recording.value) recordedSteps.value.push({ action, name, params })
}
const isInteracting = ref(false)
const ripple = ref({ visible: false, x: 0, y: 0 })
let dragStartPos = { x: 0, y: 0, time: 0 }

const isScrcpyLive = ref(false)
const currentFps = ref(0)
let scrcpyDecoder: ReturnType<typeof useWebCodecsDecoder> | null = null
let scrcpyWs: WebSocket | null = null
let isMouseDown = false
let canvasDragStart: { x: number; y: number; w: number; h: number; time: number; sent: boolean } | null = null
let lastMoveSentAt = 0
let fpsCount = 0
let fpsTimer: ReturnType<typeof setInterval> | null = null
let scrcpyFallbackTimer: ReturnType<typeof setTimeout> | null = null
let scrcpyInitTimer: ReturnType<typeof setTimeout> | null = null
let rippleTimer: ReturnType<typeof setTimeout> | null = null
let actionRefreshTimer: ReturnType<typeof setTimeout> | null = null

function scheduleActionRefresh(delay = 150) {
  if (actionRefreshTimer) {
    clearTimeout(actionRefreshTimer)
    actionRefreshTimer = null
  }
  const session = mirrorSession
  actionRefreshTimer = setTimeout(() => {
    actionRefreshTimer = null
    if (!props.open || session !== mirrorSession || !props.device) return
    void refreshMirror(session)
  }, delay)
}

function triggerScreenshotFallback(session: number) {
  if (!props.open || session !== mirrorSession || isScrcpyLive.value) return
  void refreshMirror(session)
  if (previewMode.value === 'live') startMirrorPolling()
}

function initScrcpyStream(serial: string, forceReconnect = false) {
  closeScrcpyStream()
  if (isRemoteClientOnly.value) {
    mirrorError.value = remoteClientOnlyMessage.value
    return
  }
  const activeSession = mirrorSession
  if (previewMode.value === 'static') {
    void refreshMirror(activeSession)
    return
  }
  const runtime = getRuntimeMode()
  const deviceWorkerId = props.device?.worker_id?.trim()
  const useDeviceScopedScrcpy = Boolean(
    props.device?.id &&
      (isClientMode.value ||
        runtime?.android_multi_node_enabled ||
        runtime?.adb_scan_mode === 'worker' ||
        (deviceWorkerId && deviceWorkerId !== 'local')),
  )
  if (!isWebCodecsSupported() || !scrcpyCanvasRef.value) {
    streamFallbackReason.value = describeStreamFallback()
    triggerScreenshotFallback(activeSession)
    return
  }
  streamFallbackReason.value = ''

  scrcpyDecoder = useWebCodecsDecoder({
    canvas: scrcpyCanvasRef.value,
    fpsHint: 60,
    onFrameDecoded: () => {
      fpsCount++
      if (!isScrcpyLive.value) {
        isScrcpyLive.value = true
        stopMirrorPolling()
        if (scrcpyFallbackTimer) {
          clearTimeout(scrcpyFallbackTimer)
          scrcpyFallbackTimer = null
        }
      }
      if (scrcpyCanvasRef.value?.width && scrcpyCanvasRef.value?.height) {
        const w = scrcpyCanvasRef.value.width
        const h = scrcpyCanvasRef.value.height
        if (w > 300 || h > 150) syncEffectiveResolution(w, h)
      }
    },
    onFallback: () => {
      if (activeSession !== mirrorSession) return
      closeScrcpyStream()
      triggerScreenshotFallback(activeSession)
    },
  })

  fpsTimer = setInterval(() => {
    currentFps.value = fpsCount
    fpsCount = 0
  }, 1000)

  const fallbackWaitMs = useDeviceScopedScrcpy ? 10000 : 5000
  scrcpyFallbackTimer = setTimeout(() => {
    if (activeSession === mirrorSession && !isScrcpyLive.value) {
      triggerScreenshotFallback(activeSession)
    }
  }, fallbackWaitMs)

  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  let wsUrl: string
  if (useDeviceScopedScrcpy && props.device?.id) {
    const params = new URLSearchParams()
    if (effectiveLeaseToken.value) params.set('lease_token', effectiveLeaseToken.value)
    if (forceReconnect) params.set('reconnect', '1')
    const query = params.toString()
    wsUrl = `${proto}//${window.location.host}/ws/scrcpy/devices/${props.device.id}${query ? `?${query}` : ''}`
  } else {
    wsUrl = `${proto}//${window.location.host}/ws/scrcpy/${encodeURIComponent(serial)}`
  }
  scrcpyWs = new WebSocket(wsUrl)
  scrcpyWs.binaryType = 'arraybuffer'

  scrcpyWs.onmessage = (event) => {
    if (event.data instanceof ArrayBuffer) {
      scrcpyDecoder?.push(new Uint8Array(event.data))
      return
    }
    if (typeof event.data === 'string') {
      try {
        const msg = JSON.parse(event.data) as {
          type?: string
          width?: number
          height?: number
          code?: string
          message?: string
        }
        if (msg.type === 'metadata' && msg.width && msg.height) {
          syncEffectiveResolution(Number(msg.width), Number(msg.height))
        } else if (msg.type === 'error') {
          if (msg.code === 'control_denied') {
            if (msg.message) message.warning(msg.message)
          } else if (msg.message) {
            streamFallbackReason.value = msg.message
          }
        }
      } catch {}
    }
  }

  scrcpyWs.onclose = () => {
    if (activeSession !== mirrorSession) return
    closeScrcpyStream()
    triggerScreenshotFallback(activeSession)
  }

  scrcpyWs.onerror = () => {
    if (activeSession !== mirrorSession) return
    closeScrcpyStream()
    triggerScreenshotFallback(activeSession)
  }
}

function closeScrcpyStream() {
  if (scrcpyInitTimer) {
    clearTimeout(scrcpyInitTimer)
    scrcpyInitTimer = null
  }
  if (scrcpyFallbackTimer) {
    clearTimeout(scrcpyFallbackTimer)
    scrcpyFallbackTimer = null
  }
  if (fpsTimer) {
    clearInterval(fpsTimer)
    fpsTimer = null
  }
  if (scrcpyWs) {
    try {
      scrcpyWs.onclose = null
      scrcpyWs.onerror = null
      scrcpyWs.close()
    } catch {}
    scrcpyWs = null
  }
  if (scrcpyDecoder) {
    scrcpyDecoder.destroy()
    scrcpyDecoder = null
  }
  removeWindowMouseListeners()
  isScrcpyLive.value = false
  currentFps.value = 0
}

async function handleReconnectStream() {
  if (!props.device) return
  if (isRemoteClientOnly.value) {
    mirrorError.value = remoteClientOnlyMessage.value
    return
  }
  const activeDevice = props.device
  const activeSession = mirrorSession
  mirrorError.value = ''
  streamFallbackReason.value = ''
  stopMirrorPolling()
  closeScrcpyStream()
  if (previewMode.value === 'static') {
    await refreshMirror(activeSession)
    return
  }
  if (!isWebCodecsSupported() || !scrcpyCanvasRef.value) {
    initScrcpyStream(activeDevice.serial, false)
    return
  }
  if (props.canModify !== false && typeof deviceApi.reconnectStream === 'function') {
    try {
      await deviceApi.reconnectStream(activeDevice.id, true)
    } catch {}
  }
  if (!props.open || activeSession !== mirrorSession || props.device?.id !== activeDevice.id) return
  initScrcpyStream(activeDevice.serial, false)
}

watch(previewMode, (mode) => {
  if (!props.open || !props.device) return
  if (isRemoteClientOnly.value) {
    mirrorError.value = remoteClientOnlyMessage.value
    return
  }
  stopMirrorPolling()
  closeScrcpyStream()
  if (mode === 'static') {
    void refreshMirror(mirrorSession)
  } else {
    initScrcpyStream(props.device.serial, false)
  }
})

function getCanvasCoords(e: MouseEvent) {
  const canvas = scrcpyCanvasRef.value
  if (!canvas) return { x: 0, y: 0, w: 600, h: 960 }
  const rect = canvas.getBoundingClientRect()
  const w = canvas.width || realResolution.value.w || 600
  const h = canvas.height || realResolution.value.h || 960
  const clientX = Math.min(Math.max(0, e.clientX - rect.left), rect.width)
  const clientY = Math.min(Math.max(0, e.clientY - rect.top), rect.height)
  const scaleX = w / Math.max(1, rect.width)
  const scaleY = h / Math.max(1, rect.height)
  return {
    x: Math.round(clientX * scaleX),
    y: Math.round(clientY * scaleY),
    w,
    h,
  }
}

function toPhysicalDeviceCoords(coords: { x: number; y: number; w: number; h: number }) {
  const physW = realResolution.value.w
  const physH = realResolution.value.h
  if (physW > 0 && physH > 0 && coords.w > 0 && coords.h > 0 && (physW !== coords.w || physH !== coords.h)) {
    return {
      x: Math.round((coords.x / coords.w) * physW),
      y: Math.round((coords.y / coords.h) * physH),
      w: physW,
      h: physH,
    }
  }
  return coords
}

function sendWsTouch(action: 0 | 1 | 2, coords: { x: number; y: number; w: number; h: number }) {
  if (!hasControlLease.value) return false
  if (scrcpyWs && scrcpyWs.readyState === WebSocket.OPEN) {
    scrcpyWs.send(
      JSON.stringify({
        type: 'touch',
        action,
        x: coords.x,
        y: coords.y,
        w: coords.w,
        h: coords.h,
        ...(effectiveLeaseToken.value ? { lease_token: effectiveLeaseToken.value } : {}),
      }),
    )
    return true
  }
  return false
}

function onCanvasMouseDown(e: MouseEvent) {
  if (e.button !== 0 || !props.device) return
  if (!recording.value && hoverInspectEnabled.value && !hasControlLease.value) {
    const physical = toPhysicalDeviceCoords(getCanvasCoords(e))
    lockedNode.value = findHoveredHierarchyNode(hierarchyNodes.value, physical.x, physical.y)
    return
  }
  if (!(recording.value && pickAssertMode.value) && !hasControlLease.value) {
    message.warning(t('device.mirror_modal.readonly_warning'))
    return
  }
  isMouseDown = true
  const coords = getCanvasCoords(e)
  showRipple(e.clientX, e.clientY)
  const sent = recording.value && pickAssertMode.value ? false : sendWsTouch(0, coords)
  canvasDragStart = { ...coords, time: Date.now(), sent }
  window.addEventListener('mousemove', onWindowMouseMove)
  window.addEventListener('mouseup', onWindowMouseUp)
}

function onWindowMouseMove(e: MouseEvent) {
  if (!props.device || !isMouseDown) return
  if (recording.value && pickAssertMode.value) return
  const now = performance.now()
  if (now - lastMoveSentAt < 14) return
  lastMoveSentAt = now
  sendWsTouch(2, getCanvasCoords(e))
}

async function onWindowMouseUp(e: MouseEvent) {
  if (!isMouseDown) return
  isMouseDown = false
  window.removeEventListener('mousemove', onWindowMouseMove)
  window.removeEventListener('mouseup', onWindowMouseUp)
  if (!props.device) return
  const coords = getCanvasCoords(e)
  const start = canvasDragStart
  canvasDragStart = null
  if (recording.value && pickAssertMode.value && start) {
    const physicalStart = toPhysicalDeviceCoords(start)
    void pickAssertionAtPoint({ x: physicalStart.x, y: physicalStart.y })
    return
  }
  const physicalStart = start ? toPhysicalDeviceCoords(start) : null
  const physicalEnd = toPhysicalDeviceCoords(coords)
  const isTapGesture = Boolean(recording.value && start && start.sent && Math.hypot(coords.x - start.x, coords.y - start.y) < 12)
  const preTapSnapshot = isTapGesture ? captureCurrentMirrorDataUrl() : null
  const deviceId = props.device.id
  const preTapRes =
    isTapGesture && physicalStart
      ? await deviceApi
          .uiTarget(deviceId, {
            x: physicalStart.x,
            y: physicalStart.y,
            ...(props.projectId ? { include_fallback_bounds: true } : {}),
          })
          .catch(() => null)
      : null
  const sent = sendWsTouch(1, coords)
  if (!recording.value && hoverInspectEnabled.value && physicalStart && start && Math.hypot(coords.x - start.x, coords.y - start.y) < 12) {
    lockedNode.value = findHoveredHierarchyNode(hierarchyNodes.value, physicalStart.x, physicalStart.y)
  }
  if (!recording.value || !start || !physicalStart || !start.sent || !sent) return
  if (Math.hypot(coords.x - start.x, coords.y - start.y) < 12) {
    const res = preTapRes
    const target = res?.target ?? null
    appendRecordedStep('click', '镜像点击', buildAndroidRecordedClickParams(physicalStart, target))
    if (props.projectId && !target?.text && !target?.resourceId && !target?.contentDesc) {
      pendingQuickImagePrompt.value = {
        point: { x: physicalStart.x, y: physicalStart.y },
        bounds: res?.fallback_bounds ?? null,
        targetStepIndex: recordedSteps.value.length - 1,
        snapshotDataUrl: preTapSnapshot,
      }
    } else {
      pendingQuickImagePrompt.value = null
    }
    if (hoverInspectEnabled.value) scheduleHierarchyRefresh(300)
  } else {
    pendingQuickImagePrompt.value = null
    appendRecordedStep(
      'swipe',
      '镜像滑动',
      buildAndroidRecordedSwipeParams(
        physicalStart,
        physicalEnd,
        { width: physicalStart.w, height: physicalStart.h },
        Math.max(100, Math.min(Date.now() - start.time, 1500)),
      ),
    )
    if (hoverInspectEnabled.value) scheduleHierarchyRefresh(300)
  }
}

function removeWindowMouseListeners() {
  if (isMouseDown) isMouseDown = false
  canvasDragStart = null
  window.removeEventListener('mousemove', onWindowMouseMove)
  window.removeEventListener('mouseup', onWindowMouseUp)
}

function onImgLoaded() {
  hoverLayoutTick.value += 1
  if (screenImgRef.value) {
    const naturalW = screenImgRef.value.naturalWidth
    const naturalH = screenImgRef.value.naturalHeight
    if (naturalW && naturalH) syncEffectiveResolution(naturalW, naturalH)
  }
}

function showRipple(clientX: number, clientY: number) {
  const surface = isScrcpyLive.value ? scrcpyCanvasRef.value : screenImgRef.value
  if (!surface) return
  const rect = (surface.parentElement ?? surface).getBoundingClientRect()
  if (rippleTimer) clearTimeout(rippleTimer)
  ripple.value = { visible: true, x: clientX - rect.left, y: clientY - rect.top }
  rippleTimer = setTimeout(() => {
    ripple.value.visible = false
    rippleTimer = null
  }, 350)
}

function onScreenMouseDown(e: MouseEvent) {
  if (!screenImgRef.value || !props.device) return
  const rect = screenImgRef.value.getBoundingClientRect()
  dragStartPos = { x: e.clientX - rect.left, y: e.clientY - rect.top, time: Date.now() }
}

async function onScreenMouseUp(e: MouseEvent) {
  if (!screenImgRef.value || !props.device) return
  const rect = screenImgRef.value.getBoundingClientRect()
  const endX = e.clientX - rect.left
  const endY = e.clientY - rect.top
  const duration = Math.max(100, Math.min(Date.now() - dragStartPos.time, 1500))
  const devW = realResolution.value.w || screenImgRef.value.naturalWidth || 1080
  const devH = realResolution.value.h || screenImgRef.value.naturalHeight || 1920
  const scaleX = devW / rect.width
  const scaleY = devH / rect.height
  const dx = endX - dragStartPos.x
  const dy = endY - dragStartPos.y
  const distance = Math.hypot(dx, dy)
  const realStartX = Math.round(dragStartPos.x * scaleX)
  const realStartY = Math.round(dragStartPos.y * scaleY)
  const realEndX = Math.round(endX * scaleX)
  const realEndY = Math.round(endY * scaleY)

  showRipple(e.clientX, e.clientY)

  if (recording.value && pickAssertMode.value) {
    if (distance < 10) {
      await pickAssertionAtPoint({ x: realStartX, y: realStartY })
    } else {
      message.warning(t('device.mirror_modal.pick_assert_no_swipe'))
    }
    return
  }

  if (!recording.value && hoverInspectEnabled.value && distance < 10) {
    lockedNode.value = findHoveredHierarchyNode(hierarchyNodes.value, realStartX, realStartY)
    if (!hasControlLease.value) {
      showRipple(e.clientX, e.clientY)
      return
    }
  }

  isInteracting.value = true
  try {
    if (!hasControlLease.value) {
      message.warning(t('device.mirror_modal.readonly_warning'))
      return
    }
    if (distance < 10) {
      const preTapSnapshot = recording.value && props.projectId ? captureCurrentMirrorDataUrl() : null
      const uiRes = recording.value
        ? await deviceApi
            .uiTarget(props.device.id, {
              x: realStartX,
              y: realStartY,
              ...(props.projectId ? { include_fallback_bounds: true } : {}),
            })
            .catch(() => null)
        : null
      const target = uiRes?.target ?? null
      await deviceApi.tap(props.device.id, { x: realStartX, y: realStartY }, effectiveLeaseToken.value)
      appendRecordedStep('click', '镜像点击', buildAndroidRecordedClickParams({ x: realStartX, y: realStartY }, target))
      if (recording.value && props.projectId && !target?.text && !target?.resourceId && !target?.contentDesc) {
        pendingQuickImagePrompt.value = {
          point: { x: realStartX, y: realStartY },
          bounds: uiRes?.fallback_bounds ?? null,
          targetStepIndex: recordedSteps.value.length - 1,
          snapshotDataUrl: preTapSnapshot,
        }
      } else {
        pendingQuickImagePrompt.value = null
      }
      if (hoverInspectEnabled.value) scheduleHierarchyRefresh(350)
    } else {
      pendingQuickImagePrompt.value = null
      await deviceApi.swipe(
        props.device.id,
        { x1: realStartX, y1: realStartY, x2: realEndX, y2: realEndY, duration_ms: duration },
        effectiveLeaseToken.value,
      )
      appendRecordedStep(
        'swipe',
        '镜像滑动',
        buildAndroidRecordedSwipeParams({ x: realStartX, y: realStartY }, { x: realEndX, y: realEndY }, { width: devW, height: devH }, duration),
      )
      if (hoverInspectEnabled.value) scheduleHierarchyRefresh(350)
    }
    scheduleActionRefresh(150)
  } catch (err: unknown) {
    const messageText = err && typeof err === 'object' && 'message' in err ? String(err.message) : t('device.mirror_modal.check_device')
    message.warning(t('device.mirror_modal.action_failed', { reason: messageText }))
  } finally {
    isInteracting.value = false
  }
}

async function sendKeyEvent(keycode: number | string) {
  if (!props.device) return
  if (!hasControlLease.value) {
    message.warning(t('device.mirror_modal.readonly_warning'))
    return
  }
  if (isScrcpyLive.value && scrcpyWs && scrcpyWs.readyState === WebSocket.OPEN) {
    scrcpyWs.send(
      JSON.stringify({
        type: 'key',
        keycode: Number(keycode),
        ...(effectiveLeaseToken.value ? { lease_token: effectiveLeaseToken.value } : {}),
      }),
    )
    recordKeyEvent(Number(keycode))
    return
  }
  try {
    await deviceApi.keyevent(props.device.id, keycode, effectiveLeaseToken.value)
    recordKeyEvent(Number(keycode))
    if (!isScrcpyLive.value) scheduleActionRefresh(150)
  } catch (err: unknown) {
    message.warning(t('device.mirror_modal.key_failed', { reason: extractApiError(err, '按键发送失败') }))
  }
}

function recordKeyEvent(keycode: number) {
  const names: Record<number, string> = {
    3: 'HOME', 4: 'BACK', 187: 'RECENT', 26: 'POWER', 24: 'VOLUME_UP', 25: 'VOLUME_DOWN',
  }
  const key = names[keycode]
  if (key) appendRecordedStep('press_key', `按键 ${key}`, { key })
}

async function sendQuickText() {
  const text = quickInputText.value.trim()
  if (!text || !props.device) return
  if (!hasControlLease.value) {
    message.warning(t('device.mirror_modal.readonly_warning'))
    return
  }
  const recordQuickStep = () => {
    if (quickInputSensitive.value) {
      appendRecordedStep('input', '输入敏感值（请手动填写）', { text: '', sensitive: true })
    } else {
      appendRecordedStep('input', '镜像输入文字', { text })
    }
  }
  if (isScrcpyLive.value && scrcpyWs && scrcpyWs.readyState === WebSocket.OPEN) {
    scrcpyWs.send(
      JSON.stringify({
        type: 'text',
        text,
        ...(effectiveLeaseToken.value ? { lease_token: effectiveLeaseToken.value } : {}),
      }),
    )
    recordQuickStep()
    quickInputText.value = ''
    return
  }
  try {
    await deviceApi.inputText(props.device.id, text, effectiveLeaseToken.value)
    recordQuickStep()
    quickInputText.value = ''
    if (!isScrcpyLive.value) scheduleActionRefresh(200)
  } catch (err: unknown) {
    message.warning(t('device.mirror_modal.text_failed', { reason: extractApiError(err, '文本输入失败') }))
  }
}

function startMirror() {
  if (!props.device) return
  cleanupMirror()
  mirrorSession += 1
  if (props.device.resolution) {
    const match = props.device.resolution.match(/(\d+)x(\d+)/)
    if (match) {
      const parsed = { w: parseInt(match[1], 10), h: parseInt(match[2], 10) }
      physicalResolution.value = { ...parsed }
      realResolution.value = { ...parsed }
    } else {
      physicalResolution.value = { w: 0, h: 0 }
      realResolution.value = { w: 0, h: 0 }
    }
  } else {
    physicalResolution.value = { w: 0, h: 0 }
    realResolution.value = { w: 0, h: 0 }
  }
  if (isRemoteClientOnly.value) {
    mirrorError.value = remoteClientOnlyMessage.value
    return
  }
  const activeSession = mirrorSession
  scrcpyInitTimer = setTimeout(() => {
    scrcpyInitTimer = null
    if (!props.open || activeSession !== mirrorSession || !props.device) return
    initScrcpyStream(props.device.serial)
  }, 60)
}

function resetInspectAndCropState() {
  clearHierarchyTimers()
  hoverInspectEnabled.value = false
  hierarchyLoading.value = false
  hierarchyNodes.value = []
  hoveredNode.value = null
  lockedNode.value = null
  inspectorQuery.value = ''
  devicePackages.value = null
  packageQuery.value = ''
  packagesLoading.value = false
  packagesRefreshing.value = false
  diagnosticsMetrics.value = null
  diagnosticsLoading.value = false
  diagnosticsResetting.value = false
  transportMetricsOpen.value = false
  rightTab.value = defaultRightTab()
  cropModalOpen.value = false
  cropModalContext.value = null
  pendingQuickImagePrompt.value = null
}

function cleanupMirror() {
  mirrorSession += 1
  mirrorError.value = ''
  physicalResolution.value = { w: 0, h: 0 }
  streamResolution.value = { w: 0, h: 0 }
  realResolution.value = { w: 0, h: 0 }
  resetInspectAndCropState()
  if (actionRefreshTimer) {
    clearTimeout(actionRefreshTimer)
    actionRefreshTimer = null
  }
  if (rippleTimer) {
    clearTimeout(rippleTimer)
    rippleTimer = null
  }
  closeScrcpyStream()
  stopMirrorPolling()
  revokeMirrorUrl()
}

function revokeMirrorUrl() {
  if (mirrorObjectUrl) {
    URL.revokeObjectURL(mirrorObjectUrl)
    mirrorObjectUrl = null
  }
  mirrorSrc.value = null
}

async function refreshMirror(session = mirrorSession) {
  if (!props.device || mirrorRefreshingSession === session || session !== mirrorSession) return false
  if (isRemoteClientOnly.value) {
    mirrorError.value = remoteClientOnlyMessage.value
    stopMirrorPolling()
    return false
  }
  mirrorRefreshingSession = session
  try {
    const blob = await deviceApi.screenshot(props.device.id, { maxWidth: 540, format: 'jpeg' })
    if (session !== mirrorSession) return false
    const nextUrl = URL.createObjectURL(blob)
    const prevUrl = mirrorObjectUrl
    mirrorObjectUrl = nextUrl
    mirrorSrc.value = nextUrl
    mirrorError.value = ''
    if (prevUrl) URL.revokeObjectURL(prevUrl)
    return true
  } catch (err: unknown) {
    if (session === mirrorSession && !isScrcpyLive.value) {
      const apiDetail = (err as { detail?: unknown; response?: { data?: { detail?: unknown } } })?.response?.data?.detail
        ?? (err as { detail?: unknown })?.detail
      const baseMsg = t('device.mirror_modal.screenshot_failed')
      mirrorError.value = typeof apiDetail === 'string' && apiDetail.trim() ? `${baseMsg}（${apiDetail.trim()}）` : baseMsg
      stopMirrorPolling()
    }
    return false
  } finally {
    if (mirrorRefreshingSession === session) mirrorRefreshingSession = null
  }
}

async function retryScreenshot() {
  const session = mirrorSession
  mirrorError.value = ''
  if ((await refreshMirror(session)) && session === mirrorSession && !isScrcpyLive.value && previewMode.value === 'live') {
    startMirrorPolling()
  }
}

function onMirrorError() {
  revokeMirrorUrl()
  mirrorError.value = t('device.mirror_modal.display_failed')
  stopMirrorPolling()
}

function startMirrorPolling() {
  stopMirrorPolling()
  if (previewMode.value === 'static' || isRemoteClientOnly.value) return
  const activeSession = mirrorSession
  mirrorTimer = setInterval(() => {
    void refreshMirror(activeSession)
  }, 350)
}

function stopMirrorPolling() {
  if (mirrorTimer !== null) {
    clearInterval(mirrorTimer)
    mirrorTimer = null
  }
}

function handleClose() {
  if (recording.value && recordedSteps.value.length > 0) {
    emit(
      'draft-captured',
      recordedSteps.value.map((step) => ({ ...step, params: { ...step.params } })),
      props.device ?? null,
    )
  }
  discardRecording()
  cleanupMirror()
  void releaseInteractiveLease()
  emit('update:open', false)
  emit('close')
}

watch(
  () => props.open,
  (val) => {
    if (val) {
      void nextTick(() => updateAutoFitHeight())
    }
    if (val && props.device) {
      startMirror()
      if (!props.leaseToken && !isRemoteClientOnly.value) {
        void acquireInteractiveLease(true, isStandaloneMirrorWindow.value)
      }
    } else {
      if (recording.value && recordedSteps.value.length > 0) {
        emit(
          'draft-captured',
          recordedSteps.value.map((step) => ({ ...step, params: { ...step.params } })),
          props.device ?? null,
        )
        discardRecording()
      }
      cleanupMirror()
      void releaseInteractiveLease()
    }
  },
  { immediate: true },
)

watch(
  () => props.device?.id,
  (newId, oldId) => {
    if (newId === oldId) return
    resetInspectAndCropState()
    void releaseInteractiveLease()
    leaseError.value = ''
    if (props.open && newId && props.device) {
      startMirror()
      if (!props.leaseToken && !isRemoteClientOnly.value) {
        void acquireInteractiveLease(true, isStandaloneMirrorWindow.value)
      }
    }
  },
)

watch(
  screenWrapperRef,
  (el, _prev, onCleanup) => {
    if (typeof ResizeObserver === 'undefined' || !el) return
    const obs = new ResizeObserver(() => {
      hoverLayoutTick.value += 1
    })
    wrapperResizeObserver = obs
    obs.observe(el)
    onCleanup(() => {
      obs.disconnect()
      if (wrapperResizeObserver === obs) wrapperResizeObserver = null
    })
  },
  { flush: 'post', immediate: true },
)

watch([realResolution, mirrorScaleMode], () => {
  void nextTick(() => updateAutoFitHeight())
})

onMounted(() => {
  window.addEventListener('pagehide', releaseLeaseOnPageHide)
  window.addEventListener('resize', updateAutoFitHeight)
  void nextTick(() => updateAutoFitHeight())
})

onBeforeUnmount(() => {
  disposed = true
  window.removeEventListener('pagehide', releaseLeaseOnPageHide)
  window.removeEventListener('resize', updateAutoFitHeight)
  wrapperResizeObserver?.disconnect()
  wrapperResizeObserver = null
  cleanupMirror()
  void releaseInteractiveLease()
})

defineExpose({
  refreshMirror,
  retryScreenshot,
  startRecording,
  finishRecording,
  discardRecording,
  getCanvasCoords,
  captureCurrentMirrorDataUrl,
  openCropModal,
  handleReconnectStream,
  sendKeyEvent,
  handleHoverToggle,
  insertWaitStep,
  moveRecordedStep,
  removeRecordedStep,
  onCanvasMouseDown,
  onWindowMouseUp,
  handleClose,
  closeScrcpyStream,
  startMirrorPolling,
  hasControlLease,
  realResolution,
  isScrcpyLive,
  hierarchyNodes,
  transportMetricsOpen,
  rightPanelOpen,
  rightTab,
  lockedNode,
  recordedSteps,
  autoAssert,
  cropModalContext,
  previewMode,
  interactionMode,
  isRemoteClientOnly,
})
</script>

<style scoped>
.mirror-stage-shell {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.stage-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  flex-wrap: wrap;
}
.is-modal-hosted .stage-toolbar {
  padding-right: 36px;
}
.toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}
.toolbar-center {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.mode-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.mode-group-label {
  font-size: 12px;
  color: var(--c-text-secondary);
}
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.device-icon {
  font-size: 16px;
  color: var(--c-primary);
}
.device-title-text {
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text);
}
.header-status-tag {
  margin: 0;
  font-size: 11px;
  border-radius: 999px;
  padding: 0 8px;
  line-height: 18px;
}
.header-stream-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  font-size: 11px;
  color: var(--c-text-secondary);
}
.header-lease-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  border-radius: var(--radius-xs);
  padding: 1px 8px;
  margin: 0;
}
.stage-empty-state {
  padding: 48px 16px;
  border-radius: var(--radius-lg);
  background: var(--c-bg-subtle);
  border: 1px dashed var(--c-border);
}
.mirror-workspace {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.mirror-console-body {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
  align-items: stretch;
}
.mirror-console-body.with-copilot {
  grid-template-columns: minmax(340px, 0.92fr) minmax(360px, 1.08fr);
}
.mirror-stage-pane {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.mirror-stage-canvas-area {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 10px;
  border-radius: var(--radius-lg);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
}
.mirror-stage-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  max-width: 100%;
}
.mirror-phone-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.mirror-phone-frame {
  position: relative;
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  background: #111318;
  border-radius: 18px;
  padding: 5px 5px 4px;
  box-shadow: var(--shadow-lg), 0 0 0 1px rgba(255, 255, 255, 0.08);
  user-select: none;
  max-width: 100%;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
}
.phone-earpiece-notch {
  width: 44px;
  height: 4px;
  border-radius: 2px;
  background: rgba(255, 255, 255, 0.18);
  margin: 2px auto 6px;
  flex-shrink: 0;
}
.mirror-screen-wrapper {
  position: relative;
  display: inline-flex;
  justify-content: center;
  align-items: center;
  cursor: crosshair;
  line-height: 0;
  border-radius: 14px;
  overflow: hidden;
  background: #000;
}
.mirror-screen-wrapper.wrapper-empty {
  width: min(250px, 55vw);
  aspect-ratio: 9 / 16;
  max-height: min(46vh, 420px);
}
.mirror-screen-wrapper.wrapper-empty.wrapper-landscape {
  width: min(420px, 72vw);
  aspect-ratio: 16 / 9;
  max-height: 40vh;
}
.mirror-lease-alert {
  width: 100%;
  text-align: left;
}
.mirror-img,
.mirror-canvas {
  max-width: 100%;
  object-fit: contain;
  display: block;
}
.mirror-canvas {
  cursor: crosshair;
}
.touch-ripple {
  position: absolute;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: rgba(37, 99, 235, 0.4);
  border: 2px solid #fff;
  transform: translate(-50%, -50%) scale(1);
  pointer-events: none;
  animation: ripple-anim 0.35s ease-out forwards;
}
@keyframes ripple-anim {
  0% { transform: translate(-50%, -50%) scale(0.6); opacity: 0.9; }
  100% { transform: translate(-50%, -50%) scale(1.6); opacity: 0; }
}
.mirror-side-rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 6px 4px;
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  box-shadow: var(--shadow-xs);
  flex-shrink: 0;
}
.rail-divider {
  width: 18px;
  height: 1px;
  background: var(--c-border);
  margin: 2px 0;
}
.nav-key-btn,
.side-tool-btn {
  background: transparent;
  border: none;
  cursor: pointer;
  font-size: 13px;
  color: var(--c-text-secondary);
  width: 30px;
  height: 27px;
  border-radius: var(--radius-sm);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: all 0.15s ease;
}
.nav-key-btn:not(:disabled):hover,
.side-tool-btn:not(:disabled):hover {
  background: var(--c-primary-soft);
  color: var(--c-primary);
}
.nav-key-btn:not(:disabled):active,
.side-tool-btn:not(:disabled):active {
  transform: scale(0.92);
}
.nav-key-btn:disabled,
.side-tool-btn:disabled {
  opacity: 0.38;
  cursor: not-allowed;
}
.nav-power-btn:not(:disabled):hover {
  color: var(--c-error);
  background: var(--c-error-soft);
}
.mirror-text-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
}
.mirror-sensitive-toggle {
  white-space: nowrap;
  flex-shrink: 0;
  font-size: 12px;
}
.mirror-placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  color: var(--c-text-tertiary);
  padding: 24px;
  text-align: center;
  font-size: 12px;
  line-height: 1.5;
}
.mirror-footer {
  width: 100%;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid var(--c-border);
}
.mirror-footer-left,
.mirror-footer-right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.res-info {
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  padding: 1px 6px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  color: var(--c-text-secondary);
}
.stream-status-pill {
  font-size: 12px;
  color: var(--c-text-secondary);
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.dot-live { color: var(--c-success); font-size: 9px; }
.dot-fallback { color: var(--c-warning); font-size: 9px; }
.fallback-reason { color: var(--c-text-tertiary); font-size: 11px; }
.dot-error { color: var(--c-error); font-size: 9px; }
.dot-connecting { color: var(--c-primary); font-size: 9px; }
.mirror-hover-box {
  position: absolute;
  border: 2px solid var(--c-primary);
  background: rgba(37, 99, 235, 0.14);
  pointer-events: none;
  z-index: 6;
}
.mirror-locked-box {
  position: absolute;
  border: 2px solid var(--c-success);
  background: rgba(5, 150, 105, 0.14);
  pointer-events: none;
  z-index: 7;
}
.mirror-hover-tooltip {
  width: 100%;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  font-size: 12px;
  color: var(--c-text);
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.mirror-copilot-pane {
  display: flex;
  flex-direction: column;
  min-width: 0;
  max-height: calc(100vh - 230px);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  overflow: hidden;
}
.copilot-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 10px;
  background: var(--c-bg-subtle);
  border-bottom: 1px solid var(--c-border);
  flex-wrap: wrap;
}
.copilot-tab-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}
.copilot-tab-btn:hover {
  color: var(--c-text);
  background: var(--c-bg-elevated);
}
.copilot-tab-btn.active {
  color: var(--c-primary);
  background: var(--c-bg-elevated);
  border-color: var(--c-border);
  box-shadow: var(--shadow-xs);
}
.copilot-tab-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 16px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--c-primary-soft);
  color: var(--c-primary);
  font-size: 11px;
  font-weight: 600;
}
.copilot-panel-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
}
.copilot-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.mirror-record-bar,
.record-tools-row,
.record-toggles-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.record-count-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--c-error-soft);
  color: var(--c-error);
  font-size: 12px;
  font-weight: 600;
}
.record-live-dot { font-size: 9px; }
.mirror-auto-assert-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--c-text-secondary);
  cursor: pointer;
}
.mirror-quick-image-alert { width: 100%; }
.recorded-steps-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.recorded-step-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
}
.step-card-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}
.step-index-badge {
  width: 20px;
  height: 20px;
  border-radius: 999px;
  background: var(--c-primary-soft);
  color: var(--c-primary);
  font-size: 11px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.step-action-badge {
  padding: 1px 6px;
  border-radius: var(--radius-xs);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  color: var(--c-text-secondary);
  flex-shrink: 0;
}
.step-card-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.step-title {
  font-size: 12px;
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.step-meta {
  font-size: 11px;
  color: var(--c-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.step-card-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}
.step-op-btn {
  width: 24px;
  height: 24px;
  border: none;
  border-radius: var(--radius-xs);
  background: transparent;
  color: var(--c-text-secondary);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
}
.step-op-btn:not(:disabled):hover {
  background: var(--c-bg-elevated);
  color: var(--c-primary);
}
.step-op-btn.danger:not(:disabled):hover {
  color: var(--c-error);
  background: var(--c-error-soft);
}
.step-op-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.copilot-empty-box {
  padding: 24px 16px;
  border-radius: var(--radius-md);
  border: 1px dashed var(--c-border-strong);
  color: var(--c-text-tertiary);
  font-size: 12px;
  text-align: center;
}
.copilot-empty-box p { margin: 0; line-height: 1.6; }
.inspector-toolbar,
.apps-toolbar,
.diagnostics-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.inspector-count-pill { font-size: 11px; color: var(--c-text-tertiary); }
.inspector-detail-card {
  padding: 10px;
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.inspector-detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--c-text);
}
.inspector-attr-grid {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.attr-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}
.attr-key {
  width: 84px;
  flex-shrink: 0;
  color: var(--c-text-tertiary);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11px;
}
.attr-val {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--c-text);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11px;
}
.attr-copy-btn {
  border: none;
  background: transparent;
  color: var(--c-text-tertiary);
  cursor: pointer;
  padding: 2px 4px;
  border-radius: var(--radius-xs);
  display: inline-flex;
  align-items: center;
}
.attr-copy-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-soft);
}
.inspector-action-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.inspector-node-list,
.apps-package-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.inspector-node-row {
  width: 100%;
  text-align: left;
  padding: 6px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.inspector-node-row:hover { border-color: var(--c-primary); }
.inspector-node-row.active {
  border-color: var(--c-success);
  background: var(--c-success-soft);
}
.node-title {
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.node-sub {
  font-size: 11px;
  color: var(--c-text-tertiary);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.apps-foreground-card {
  padding: 8px 10px;
  border-radius: var(--radius-md);
  background: var(--c-primary-soft);
  border: 1px solid var(--c-border);
}
.fg-label { font-size: 11px; color: var(--c-primary); font-weight: 600; }
.fg-value {
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  color: var(--c-text);
  word-break: break-all;
}
.fg-sub {
  font-size: 11px;
  color: var(--c-text-secondary);
  word-break: break-all;
}
.apps-package-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 5px 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
}
.pkg-name {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pkg-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}
.diagnostics-serial {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--c-text-secondary);
}
@media (max-width: 960px) {
  .mirror-console-body.with-copilot {
    grid-template-columns: 1fr;
  }
  .mirror-copilot-pane {
    max-height: 44vh;
  }
}
</style>

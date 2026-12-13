<template>
  <div class="step-editor" :class="{ 'studio-editor': studio }" @keydown="workspace?.shortcut($event)">
    <div v-if="steps.length || !split || deviceId" class="step-toolbar">
      <slot name="actions" />
      <a-button @click="addStep">
        <PlusOutlined /> {{ t('case.step_editor.add_step') }}
      </a-button>
      <a-button v-if="steps.length || !split" type="text" class="add-assert-text-btn" @click="appendAssertion('assert_text')">
        <CheckCircleOutlined /> {{ t('case.android_editor.add_assert_text') }}
      </a-button>
      <a-button v-if="steps.length || !split" type="text" class="add-assert-element-btn" @click="appendAssertion('assert_element')">
        <CheckCircleOutlined /> {{ t('case.android_editor.add_assert_element') }}
      </a-button>
      <a-button v-if="!studio && props.projectId" size="small" type="primary" ghost data-test="open-ai-steps-btn" @click="emit('open-ai-steps')">
        AI 生成步骤
      </a-button>
      <a-button v-if="!split && steps.length" size="small" data-test="toggle-collapse-all" @click="toggleCollapseAll">
        {{ allCollapsed ? '全部展开' : '全部折叠' }}
      </a-button>
      <a-button v-if="studio && steps.length" type="text" class="layout-switch" @click="stacked = !stacked">
        {{ t(split ? 'case.studio.stacked' : 'case.studio.split') }}
      </a-button>
      <span v-else-if="!studio" class="drag-hint">{{ t('case.lowcode_editor.drag_hint') }}</span>
    </div>

    <!-- 常用动作快捷条（参考 AutoDroid GeneralStepsPanel） -->
    <div v-if="!split || steps.length" class="quick-actions-strip" data-test="quick-actions-strip">
      <span class="quick-strip-label">快捷插入:</span>
      <a-button v-for="qa in QUICK_ACTION_PRESETS" :key="qa.id" size="small" class="quick-strip-btn" @click="insertQuickAction(qa)">
        + {{ qa.label }}
      </a-button>
    </div>

    <StepWorkspace
      ref="workspace"
      :studio="studio"
      :busy="trialBusy || recordingAction || cropSubmitting"
      :results="outlineResults"
      :allocate-key="allocateStepKey"
      :model-value="steps"
      :actions="actionOptions"
      :split="split"
      :has-recorder="!studio || Boolean(deviceId)"
      @reorder="reorder"
      @add="addStep"
      @duplicate="duplicateStep"
    >
      <template #start><slot v-if="!deviceId" name="actions" /></template>
      <template #recorder>
        <a-card size="small" class="visual-recorder" :title="t('case.android_editor.visual_title')">
          <template #extra>
            <a-space size="small" wrap>
              <a-radio-group v-model:value="visualMode" size="small" :disabled="!props.deviceId || recordingAction">
                <a-radio-button value="record">{{ t('case.android_editor.visual_mode_record') }}</a-radio-button>
                <a-radio-button value="assert_text">{{ t('case.android_editor.visual_mode_assert_text') }}</a-radio-button>
                <a-radio-button value="assert_element">{{ t('case.android_editor.visual_mode_assert_element') }}</a-radio-button>
              </a-radio-group>
              <label v-if="props.deviceId" class="hover-toggle-label">
                <a-switch v-model:checked="hoverInspectEnabled" size="small" :loading="hierarchyLoading" @change="handleHoverInspectToggle" />
                <span>{{ t('case.android_editor.hover_inspect') }}</span>
              </label>
              <a-button
                size="small"
                class="capture-screen-assert-btn"
                :loading="capturingAnchors"
                :disabled="!props.deviceId || recordingAction"
                @click="captureScreenAssertions"
              >
                {{ t('case.android_editor.capture_screen_assert') }}
              </a-button>
              <a-button size="small" :loading="screenshotLoading" :disabled="!props.deviceId" @click="refreshScreenshot">
                {{ t('case.android_editor.refresh_screen') }}
              </a-button>
              <a-button v-if="props.deviceId" size="small" data-test="open-transport-metrics-btn" @click="transportMetricsOpen = true">
                链路诊断
              </a-button>
            </a-space>
          </template>
          <a-alert
            v-if="!props.deviceId"
            type="info"
            show-icon
            :message="t('case.android_editor.visual_no_device')"
          />
          <template v-else>
            <div class="visual-hint">{{ activeVisualHint }}</div>
            <div v-if="cropMode !== 'none'" class="crop-mode-banner">
              <span>{{ cropMode === 'ocr' ? t('case.android_editor.crop_ocr_hint') : t('case.android_editor.crop_image_hint') }}</span>
              <a-space size="small">
                <a-button
                  v-if="cropMode === 'image' && cropBox"
                  size="small"
                  type="primary"
                  :loading="cropSubmitting"
                  @click="confirmInlineImageCrop"
                >
                  {{ t('case.android_editor.crop_confirm') }}
                </a-button>
                <a-button size="small" @click="cancelInlineCrop">
                  {{ t('case.android_editor.crop_cancel') }}
                </a-button>
              </a-space>
            </div>
            <div
              ref="screenCanvasRef"
              class="screen-canvas"
              :class="{ 'is-busy': recordingAction || cropSubmitting }"
              @pointerdown="onScreenPointerDown"
              @pointermove="onScreenPointerMove"
              @pointerup="onScreenPointerUp"
              @pointercancel="onScreenPointerCancel"
              @pointerleave="hoveredNode = null"
            >
              <img
                v-if="screenshotUrl"
                ref="screenImageRef"
                :src="screenshotUrl"
                :alt="t('case.android_editor.visual_title')"
                draggable="false"
                @load="canvasLayoutTick += 1"
              />
              <a-empty v-else :description="t('case.android_editor.visual_empty')" />
              <div v-if="hoverOverlayStyle" class="hover-node-overlay" :style="hoverOverlayStyle"></div>
              <div v-if="cropOverlayStyle" class="crop-box-overlay" :style="cropOverlayStyle"></div>
              <div v-if="matchPreviewOverlayStyle" class="match-preview-overlay" :style="matchPreviewOverlayStyle"></div>
              <div v-if="matchPreviewDotStyle" class="match-preview-dot" :style="matchPreviewDotStyle"></div>
              <div
                v-if="quickImagePrompt"
                class="quick-image-prompt"
                :style="{ left: `${quickImagePrompt.left}px`, top: `${quickImagePrompt.top}px` }"
                @pointerdown.stop
                @pointerup.stop
              >
                <div class="quick-image-prompt-title">{{ t('case.android_editor.quick_image_title') }}</div>
                <a-space size="small">
                  <a-button size="small" type="primary" @click.stop="beginQuickImageCropFromPrompt">
                    {{ t('case.android_editor.quick_image_convert') }}
                  </a-button>
                  <a-button size="small" @click.stop="confirmQuickCoordClick">
                    {{ t('case.android_editor.quick_image_keep_coord') }}
                  </a-button>
                </a-space>
              </div>
              <div v-if="recordingAction || cropSubmitting" class="recording-mask">
                <a-spin :tip="t('case.android_editor.visual_operating')" />
              </div>
            </div>
            <div v-if="hoveredNode && hoverInspectEnabled" class="hover-inspector-bar">
              <span v-if="hoveredNode.text"><b>Text:</b> {{ hoveredNode.text }}</span>
              <span v-if="hoveredNode.resourceId"><b>ID:</b> {{ hoveredNode.resourceId }}</span>
              <span v-if="hoveredNode.contentDesc"><b>Desc:</b> {{ hoveredNode.contentDesc }}</span>
              <span v-if="hoveredNode.className"><b>Class:</b> {{ hoveredNode.className }}</span>
            </div>
          </template>
        </a-card>
      </template>
      <template #item="{ element: step, index }">
        <a-card
          size="small"
          class="step-card"
          :class="{ 'is-assertion': isAssertionStep(step.action), 'is-disabled': Boolean(step.disabled), 'is-collapsed': isStepCollapsed(step._key) }"
          :key="step._key"
        >
          <template #title>
            <div class="step-header">
              <HolderOutlined v-if="!split" class="drag-handle" />
              <span v-if="!split" class="step-index">#{{ index + 1 }}</span>
              <a-tag v-if="!split && isAssertionStep(step.action)" color="green" class="assertion-tag">
                {{ t('case.android_editor.assertion_tag') }}
              </a-tag>
              <a-tag v-if="step.disabled" color="default" class="disabled-tag">已禁用</a-tag>
              <a-input
                v-model:value="step.name"
                size="small"
                :placeholder="t('case.lowcode_editor.step_name')"
                style="width: 170px"
                @input="emitUpdate"
              />
              <a-select
                v-model:value="step.action"
                size="small"
                style="width: 148px"
                :options="actionOptions"
                @change="() => onActionChange(step)"
              />
              <a-dropdown :trigger="['click']">
                <a-button type="link" size="small" class="insert-assert-btn">
                  <CheckCircleOutlined /> {{ t('case.android_editor.insert_assert') }}
                </a-button>
                <template #overlay>
                  <a-menu @click="({ key }) => insertAssertionAfter(index, String(key) as AndroidRecordedAssertionMode)">
                    <a-menu-item key="assert_text">{{ t('case.android_editor.actions.assert_text') }}</a-menu-item>
                    <a-menu-item key="assert_element">{{ t('case.android_editor.actions.assert_element') }}</a-menu-item>
                  </a-menu>
                </template>
              </a-dropdown>
              <a-button
                v-if="props.deviceId"
                type="link"
                size="small"
                class="run-single-step-btn"
                :disabled="trialBusy || step.disabled || (studio && !leaseToken)"
                :loading="executingStepKey === step._key"
                @click="runSingleStep(step)"
              >
                {{ t('case.android_editor.run_step_btn') }}
              </a-button>
              <a-button
                v-if="props.deviceId && !resumeRunning"
                type="link"
                size="small"
                class="run-from-step-btn"
                :disabled="trialBusy || (studio && !leaseToken)"
                data-test="run-from-step-btn"
                @click="runFromStep(index)"
              >
                续跑
              </a-button>
              <a-button
                v-else-if="props.deviceId && resumeRunning"
                type="link"
                danger
                size="small"
                @click="resumeRunAborted = true"
              >
                终止续跑
              </a-button>
              <a-tag
                v-if="stepTrialResults[step._key]"
                :color="stepTrialResults[step._key].success ? 'success' : 'error'"
              >
                {{ stepTrialResults[step._key].label }}
              </a-tag>
              <a-button
                type="text"
                size="small"
                v-if="!split"
                data-test="duplicate-step-btn"
                title="复制步骤"
                @click="duplicateStep(index)"
              >
                <CopyOutlined />
              </a-button>
              <a-button
                type="text"
                size="small"
                data-test="toggle-disable-step-btn"
                :title="step.disabled ? '启用步骤' : '禁用步骤'"
                @click="toggleStepDisabled(step)"
              >
                {{ step.disabled ? '启用' : '禁用' }}
              </a-button>
              <a-button
                type="text"
                size="small"
                v-if="!split"
                data-test="toggle-collapse-step-btn"
                @click="toggleStepCollapse(step._key)"
              >
                {{ isStepCollapsed(step._key) ? '展开' : '收起' }}
              </a-button>
              <a-button
                type="text"
                danger
                size="small"
                @click="removeStep(index)"
              >
                <DeleteOutlined />
              </a-button>
            </div>
          </template>

          <div v-if="split || !isStepCollapsed(step._key)" class="step-body-content">
          <div v-if="['click', 'assert_element', 'wait_until'].includes(step.action)" class="composite-toggle-bar">
            <a-button
              size="small"
              type="link"
              data-test="toggle-composite-locator"
              @click="toggleCompositeLocator(step)"
            >
              {{ isCompositeLocatorEnabled(step._key) ? '切换标准定位视图' : '组合条件视图 (+ 变量插入)' }}
            </a-button>
          </div>

          <div v-if="['click', 'assert_element', 'wait_until'].includes(step.action) && isCompositeLocatorEnabled(step._key)" class="composite-rows-box">
            <div v-for="cond in getCompositeConditions(step)" :key="cond.field" class="composite-cond-row">
              <a-select
                :value="cond.field"
                size="small"
                style="width: 130px"
                @change="(nextField: unknown) => changeCompositeField(step, cond.field, String(nextField || 'text'))"
              >
                <a-select-option
                  v-for="opt in COMPOSITE_FIELD_OPTIONS"
                  :key="opt.value"
                  :value="opt.value"
                  :disabled="opt.value !== cond.field && getCompositeConditions(step).some((c) => c.field === opt.value)"
                >
                  {{ opt.label }}
                </a-select-option>
              </a-select>
              <a-input
                :value="cond.value"
                size="small"
                placeholder="输入属性匹配值（可插 {{VAR}}）"
                style="flex: 1"
                @input="(e: Event) => updateCompositeValue(step, cond.field, (e.target as HTMLInputElement).value)"
              />
              <a-button size="small" @click="appendCompositeVar(step, cond.field)">{ }</a-button>
              <a-button
                size="small"
                type="text"
                danger
                :disabled="getCompositeConditions(step).length <= 1"
                @click="removeCompositeField(step, cond.field)"
              >
                <DeleteOutlined />
              </a-button>
            </div>
            <a-button
              v-if="getCompositeConditions(step).length < COMPOSITE_FIELD_OPTIONS.length"
              size="small"
              type="dashed"
              @click="addCompositeField(step)"
            >
              + 添加组合条件
            </a-button>
          </div>

          <!-- click -->
          <template v-if="step.action === 'click' && !isCompositeLocatorEnabled(step._key)">
            <a-row :gutter="12">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.text')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.text" :placeholder="t('case.android_editor.button_text_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.resource_id')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.resourceId" placeholder="com.app:id/btn" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.content_desc')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.contentDesc" placeholder="content-desc" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.class_name')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.className" placeholder="android.widget.TextView" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item label="X" :label-col="{ span: 8 }">
                  <a-input-number v-model:value="step.params.x" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item label="Y" :label-col="{ span: 8 }">
                  <a-input-number v-model:value="step.params.y" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
            <div v-if="strictReplay" class="strict-hint">{{ t('case.android_editor.strict_locator_hint') }}</div>
          </template>

          <!-- long_click -->
          <template v-else-if="step.action === 'long_click'">
            <a-row :gutter="12">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.text')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.text" :placeholder="t('case.android_editor.button_text_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.resource_id')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.resourceId" placeholder="com.app:id/btn" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.content_desc')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.contentDesc" placeholder="content-desc" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="6">
                <a-form-item label="X" :label-col="{ span: 6 }">
                  <a-input-number v-model:value="step.params.x" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="6">
                <a-form-item label="Y" :label-col="{ span: 6 }">
                  <a-input-number v-model:value="step.params.y" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="6">
                <a-form-item :label="t('case.android_editor.duration_ms')" :label-col="{ span: 10 }">
                  <a-input-number v-model:value="step.params.duration" :min="300" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- swipe -->
          <template v-else-if="step.action === 'swipe'">
            <a-row :gutter="12">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.direction')" :label-col="{ span: 8 }">
                  <a-select v-model:value="step.params.direction" allow-clear :placeholder="t('case.android_editor.or_coordinates')" @change="emitUpdate">
                    <a-select-option value="up">{{ t('case.android_editor.directions.up') }}</a-select-option>
                    <a-select-option value="down">{{ t('case.android_editor.directions.down') }}</a-select-option>
                    <a-select-option value="left">{{ t('case.android_editor.directions.left') }}</a-select-option>
                    <a-select-option value="right">{{ t('case.android_editor.directions.right') }}</a-select-option>
                  </a-select>
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.start_x')" :label-col="{ span: 10 }">
                  <a-input-number v-model:value="step.params.x1" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.start_y')" :label-col="{ span: 10 }">
                  <a-input-number v-model:value="step.params.y1" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.end_x')" :label-col="{ span: 10 }">
                  <a-input-number v-model:value="step.params.x2" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.end_y')" :label-col="{ span: 10 }">
                  <a-input-number v-model:value="step.params.y2" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- input -->
          <template v-else-if="step.action === 'input'">
            <a-row :gutter="12">
              <a-col :span="12">
                <a-form-item :label="t('case.android_editor.input_content')" :label-col="{ span: 6 }">
                  <a-input v-model:value="step.params.text" :placeholder="t('case.android_editor.input_text_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="12">
                <a-form-item :label="t('case.android_editor.target_text')" :label-col="{ span: 6 }">
                  <a-input v-model:value="step.params.targetText" :placeholder="t('case.android_editor.target_text_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
            <a-row :gutter="12">
              <a-col :span="10">
                <a-form-item :label="t('case.android_editor.resource_id')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.resourceId" :placeholder="t('case.android_editor.target_input_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="10">
                <a-form-item :label="t('case.android_editor.content_desc')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.contentDesc" placeholder="content-desc" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.clear')" :label-col="{ span: 10 }">
                  <a-switch v-model:checked="step.params.clear" size="small" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- press_key -->
          <template v-else-if="step.action === 'press_key'">
            <a-form-item :label="t('case.lowcode_editor.key')" :label-col="{ span: 3 }">
              <a-select v-model:value="step.params.key" style="width: 200px" @change="emitUpdate">
                <a-select-option value="HOME">HOME</a-select-option>
                <a-select-option value="BACK">BACK</a-select-option>
                <a-select-option value="ENTER">ENTER</a-select-option>
                <a-select-option value="MENU">MENU</a-select-option>
                <a-select-option value="RECENT">RECENT</a-select-option>
                <a-select-option value="DELETE">DELETE</a-select-option>
                <a-select-option value="POWER">POWER</a-select-option>
                <a-select-option value="VOLUME_UP">{{ t('case.android_editor.volume_up') }}</a-select-option>
                <a-select-option value="VOLUME_DOWN">{{ t('case.android_editor.volume_down') }}</a-select-option>
              </a-select>
            </a-form-item>
          </template>

          <!-- start_app -->
          <template v-else-if="step.action === 'start_app'">
            <a-row :gutter="12">
              <a-col :span="12">
                <a-form-item :label="t('case.mobile.package_name')" :label-col="{ span: 6 }">
                  <a-auto-complete v-model:value="step.params.package" :options="packageOptions" placeholder="com.example.app" @input="emitUpdate" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="12">
                <a-form-item label="Activity" :label-col="{ span: 6 }">
                  <a-input v-model:value="step.params.activity" :placeholder="t('case.android_editor.activity_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- stop_app -->
          <template v-else-if="step.action === 'stop_app'">
            <a-form-item :label="t('case.mobile.package_name')" :label-col="{ span: 3 }">
              <a-auto-complete v-model:value="step.params.package" :options="packageOptions" placeholder="com.example.app" @input="emitUpdate" @change="emitUpdate" />
            </a-form-item>
          </template>

          <!-- assert_text -->
          <template v-else-if="step.action === 'assert_text'">
            <a-form-item :label="t('case.android_editor.expected_text')" :label-col="{ span: 3 }">
              <a-input v-model:value="step.params.text" :placeholder="t('case.android_editor.expected_text_placeholder')" @input="emitUpdate" />
            </a-form-item>
          </template>

          <!-- assert_element -->
          <template v-else-if="step.action === 'assert_element' && !isCompositeLocatorEnabled(step._key)">
            <a-row :gutter="12">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.resource_id')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.resourceId" placeholder="com.app:id/element" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.text')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.text" :placeholder="t('case.android_editor.expected_text_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.class_name')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.className" placeholder="android.widget.TextView" @input="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
            <a-row :gutter="12">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.expect')" :label-col="{ span: 8 }">
                  <a-select v-model:value="step.params.expect" @change="emitUpdate">
                    <a-select-option value="present">{{ t('case.android_editor.expect_present') }}</a-select-option>
                    <a-select-option value="absent">{{ t('case.android_editor.expect_absent') }}</a-select-option>
                  </a-select>
                </a-form-item>
              </a-col>
              <a-col v-if="step.params.expect !== 'absent'" :span="8">
                <a-form-item :label="t('case.android_editor.exact_count')" :label-col="{ span: 8 }">
                  <a-input-number v-model:value="step.params.count" :min="0" :precision="0" :placeholder="t('case.android_editor.exact_count_placeholder')" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
            <div v-if="strictReplay" class="strict-hint">{{ t('case.android_editor.strict_locator_hint') }}</div>
          </template>

          <!-- wait_until -->
          <template v-else-if="step.action === 'wait_until' && !isCompositeLocatorEnabled(step._key)">
            <a-row :gutter="12">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.resource_id')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.resourceId" placeholder="com.app:id/element" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.text')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.text" :placeholder="t('case.android_editor.expected_text_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.class_name')" :label-col="{ span: 8 }">
                  <a-input v-model:value="step.params.className" placeholder="android.widget.TextView" @input="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
            <a-row :gutter="12">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.condition')" :label-col="{ span: 8 }">
                  <a-select v-model:value="step.params.condition" @change="emitUpdate">
                    <a-select-option value="visible">{{ t('case.android_editor.condition_visible') }}</a-select-option>
                    <a-select-option value="absent">{{ t('case.android_editor.condition_absent') }}</a-select-option>
                  </a-select>
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.timeout_ms')" :label-col="{ span: 8 }">
                  <a-input-number v-model:value="step.params.timeout_ms" :min="100" :max="60000" :step="1000" :precision="0" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.interval_ms')" :label-col="{ span: 8 }">
                  <a-input-number v-model:value="step.params.interval_ms" :min="200" :max="5000" :step="100" :precision="0" style="width:100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
            <div class="strict-hint">{{ t('case.android_editor.wait_until_hint') }}</div>
          </template>

          <!-- click_image / assert_image (strict-v1) -->
          <template v-else-if="step.action === 'click_image' || step.action === 'assert_image'">
            <a-row :gutter="12" align="bottom">
              <a-col :span="10">
                <a-form-item label="模板对象路径">
                  <a-input
                    v-model:value="step.params.image_object_name"
                    placeholder="visual-templates/projects/.../tpl.png"
                    @input="emitUpdate"
                  />
                </a-form-item>
              </a-col>
              <a-col v-if="step.action === 'assert_image'" :span="4">
                <a-form-item label="匹配模式">
                  <a-select v-model:value="step.params.match_mode" @change="emitUpdate">
                    <a-select-option value="exists">存在 (exists)</a-select-option>
                    <a-select-option value="not_exists">不存在 (not_exists)</a-select-option>
                  </a-select>
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item label="超时(秒)">
                  <a-input-number v-model:value="step.params.timeout" :min="1" :max="60" style="width: 100%" @change="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="step.action === 'assert_image' ? 6 : 10" style="padding-bottom: 12px">
                <a-space size="small" wrap>
                  <a-button size="small" :disabled="!props.deviceId" @click="startImageCropForStep(step)">
                    {{ t('case.android_editor.crop_image_btn') }}
                  </a-button>
                  <a-button
                    size="small"
                    :disabled="!props.deviceId || !step.params.image_object_name"
                    :loading="previewingStepKey === step._key"
                    @click="previewImageMatchForStep(step)"
                  >
                    {{ t('case.android_editor.preview_match') }}
                  </a-button>
                </a-space>
              </a-col>
            </a-row>
          </template>

          <!-- extract_by_ocr -->
          <template v-else-if="step.action === 'extract_by_ocr'">
            <a-row :gutter="12" align="bottom">
              <a-col :span="8">
                <a-form-item :label="t('case.android_editor.ocr_region')">
                  <a-input
                    v-model:value="step.params.region"
                    placeholder="[0.1, 0.2, 0.8, 0.4]"
                    @input="emitUpdate"
                  />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.ocr_rule')">
                  <a-select v-model:value="step.params.extract_rule" @change="emitUpdate">
                    <a-select-option value="preset">{{ t('case.android_editor.ocr_rule_preset') }}</a-select-option>
                    <a-select-option value="digits">{{ t('case.android_editor.ocr_rule_digits') }}</a-select-option>
                  </a-select>
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.ocr_pattern')">
                  <a-input v-model:value="step.params.pattern" placeholder="(\d+)" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4">
                <a-form-item :label="t('case.android_editor.ocr_save_as')">
                  <a-input v-model:value="step.params.save_as" placeholder="OCR_TEXT" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="4" style="padding-bottom: 12px">
                <a-button size="small" :disabled="!props.deviceId" @click="startOcrCropForStep(step)">
                  {{ t('case.android_editor.crop_ocr_btn') }}
                </a-button>
              </a-col>
            </a-row>
          </template>

          <!-- wait -->
          <template v-else-if="step.action === 'wait'">
            <a-form-item :label="t('case.android_editor.wait_ms')" :label-col="{ span: 4 }">
              <a-input-number v-model:value="step.params.ms" :min="100" :step="500" style="width: 200px" @change="emitUpdate" />
            </a-form-item>
          </template>

          <template v-else-if="step.action === 'rotate'">
            <a-form-item :label="t('case.android_editor.orientation')" :label-col="{ span: 4 }">
              <a-select v-model:value="step.params.orientation" style="width: 220px" @change="emitUpdate">
                <a-select-option value="portrait">{{ t('case.android_editor.orientations.portrait') }}</a-select-option>
                <a-select-option value="landscape">{{ t('case.android_editor.orientations.landscape') }}</a-select-option>
                <a-select-option value="reverse_portrait">{{ t('case.android_editor.orientations.reverse_portrait') }}</a-select-option>
                <a-select-option value="reverse_landscape">{{ t('case.android_editor.orientations.reverse_landscape') }}</a-select-option>
              </a-select>
            </a-form-item>
          </template>

          <template v-else-if="['grant_permission', 'revoke_permission'].includes(step.action)">
            <a-row :gutter="12">
              <a-col :span="10"><a-form-item :label="t('case.mobile.package_name')"><a-auto-complete v-model:value="step.params.package" :options="packageOptions" placeholder="com.example.app" @input="emitUpdate" @change="emitUpdate" /></a-form-item></a-col>
              <a-col :span="14"><a-form-item :label="t('case.android_editor.permission')"><a-input v-model:value="step.params.permission" placeholder="android.permission.CAMERA" @input="emitUpdate" /></a-form-item></a-col>
            </a-row>
          </template>

          <template v-else-if="step.action === 'network_profile'">
            <a-form-item :label="t('case.android_editor.network_profile')" :label-col="{ span: 4 }">
              <a-select v-model:value="step.params.profile" style="width: 220px" @change="emitUpdate">
                <a-select-option value="normal">{{ t('case.android_editor.networks.normal') }}</a-select-option>
                <a-select-option value="wifi_off">{{ t('case.android_editor.networks.wifi_off') }}</a-select-option>
                <a-select-option value="data_off">{{ t('case.android_editor.networks.data_off') }}</a-select-option>
                <a-select-option value="offline">{{ t('case.android_editor.networks.offline') }}</a-select-option>
              </a-select>
            </a-form-item>
          </template>

          <template v-else-if="step.action === 'foreground'">
            <a-form-item :label="t('case.mobile.package_name')" :label-col="{ span: 4 }">
              <a-auto-complete v-model:value="step.params.package" :options="packageOptions" placeholder="com.example.app" @input="emitUpdate" @change="emitUpdate" />
            </a-form-item>
          </template>
            <details class="step-policy">
              <summary>
                {{ t(`case.android_editor.error_strategy_${step.error_strategy || 'abort'}`) }} ·
                {{ step.retry_count ? t('case.android_editor.retry_count_n', { count: step.retry_count }) : t('case.android_editor.retry_count_none') }}
              </summary>
              <a-select
                :value="step.error_strategy || 'abort'"
                size="small"
                style="width: 135px"
                :title="t('case.android_editor.error_strategy_title')"
                @change="(val: unknown) => { step.error_strategy = String(val || 'abort') as 'abort' | 'continue' | 'ignore'; emitUpdate() }"
              >
                <a-select-option value="abort">{{ t('case.android_editor.error_strategy_abort') }}</a-select-option>
                <a-select-option value="continue">{{ t('case.android_editor.error_strategy_continue') }}</a-select-option>
                <a-select-option value="ignore">{{ t('case.android_editor.error_strategy_ignore') }}</a-select-option>
              </a-select>
              <a-select
                :value="step.retry_count ?? 0"
                size="small"
                style="width: 125px"
                :title="t('case.android_editor.retry_count_title')"
                @change="(val: unknown) => { step.retry_count = Number(val ?? 0); emitUpdate() }"
              >
                <a-select-option :value="0">{{ t('case.android_editor.retry_count_none') }}</a-select-option>
                <a-select-option :value="1">{{ t('case.android_editor.retry_count_n', { count: 1 }) }}</a-select-option>
                <a-select-option :value="2">{{ t('case.android_editor.retry_count_n', { count: 2 }) }}</a-select-option>
                <a-select-option :value="3">{{ t('case.android_editor.retry_count_n', { count: 3 }) }}</a-select-option>
              </a-select>
            </details>
          </div>

        </a-card>
      </template>
    </StepWorkspace>
    <DeviceTransportMetricsModal
      v-if="props.deviceId"
      v-model:open="transportMetricsOpen"
      :device-id="props.deviceId"
      :device-name="deviceForeground || ''"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { PlusOutlined, DeleteOutlined, HolderOutlined, CheckCircleOutlined, CopyOutlined } from '@ant-design/icons-vue'
import StepWorkspace from './StepWorkspace.vue'
import { useI18n } from 'vue-i18n'
import { deviceApi, type AndroidUiHierarchyNode, type AndroidUiTarget, type AndroidUiTargetDiagnostic } from '@/api'
import DeviceTransportMetricsModal from './DeviceTransportMetricsModal.vue'
import { extractApiError } from '@/utils/apiError'
import { loadDevicePackagesAsync } from '@/utils/devicePackages'
import {
  buildAndroidAssertionStepFromTarget,
  buildAndroidAutoAssertionSteps,
  buildAndroidRecordedClickParams,
  buildAndroidRecordedSwipeParams,
  type AndroidRecordedAssertionMode,
} from '@/utils/androidRecording'
import {
  blobToBase64,
  buildImageOptionsFromCrop,
  buildQuickImageClickStep,
  expandBoundsForImageCrop,
  findHoveredHierarchyNode,
  normalizeOcrRegionString,
  type CropSelectionBox,
  type UiNodeBounds,
} from '@/utils/androidCanvasHelpers'
import { androidLocatorWarning } from '@/utils/androidLocatorDiagnostics'

type StepParams = Record<string, unknown>
type ExternalStep = {
  action: string
  name: string
  params: StepParams
  disabled?: boolean
  error_strategy?: 'abort' | 'continue' | 'ignore'
  retry_count?: number
  execute_on?: string[]
  platform_overrides?: Record<string, unknown>
}

interface StepDef {
  action: string
  name: string
  params: StepParams
  disabled?: boolean
  error_strategy?: 'abort' | 'continue' | 'ignore'
  retry_count?: number
  execute_on?: string[]
  platform_overrides?: Record<string, unknown>
  _key: number
}

const props = defineProps<{
  studio?: boolean
  modelValue: ExternalStep[]
  deviceId?: number | null
  projectId?: number | null
  leaseToken?: string | null
  /** 用例开启严格回放时展示精确定位与条件断言字段 */
  strictReplay?: boolean
  apkOptions?: Array<{
    filename: string
    package_name?: string | null
    version_name?: string | null
  }>
}>()
const emit = defineEmits<{
  'update:modelValue': [value: ExternalStep[]]
  'visual-recorded': []
  'debug-change': [busy: boolean]
  'open-ai-steps': []
}>()
const { t } = useI18n()
const strictReplay = computed(() => props.strictReplay === true)

let keyCounter = 0
function allocateStepKey() { return keyCounter++ }

const actionOptions = computed(() => [
  { label: t('case.android_editor.actions.click'), value: 'click' },
  { label: t('case.android_editor.actions.long_click'), value: 'long_click' },
  { label: t('case.android_editor.actions.swipe'), value: 'swipe' },
  { label: t('case.android_editor.actions.input'), value: 'input' },
  { label: t('case.android_editor.actions.press_key'), value: 'press_key' },
  { label: t('case.android_editor.actions.start_app'), value: 'start_app' },
  { label: t('case.android_editor.actions.stop_app'), value: 'stop_app' },
  { label: t('case.android_editor.actions.assert_text'), value: 'assert_text' },
  { label: t('case.android_editor.actions.assert_element'), value: 'assert_element' },
  { label: t('case.android_editor.actions.click_image'), value: 'click_image' },
  { label: t('case.android_editor.actions.assert_image'), value: 'assert_image' },
  { label: t('case.android_editor.actions.extract_by_ocr'), value: 'extract_by_ocr' },
  { label: t('case.android_editor.actions.wait'), value: 'wait' },
  { label: t('case.android_editor.actions.wait_until'), value: 'wait_until' },
  { label: t('case.android_editor.actions.screenshot'), value: 'screenshot' },
  { label: t('case.android_editor.actions.rotate'), value: 'rotate' },
  { label: t('case.android_editor.actions.grant_permission'), value: 'grant_permission' },
  { label: t('case.android_editor.actions.revoke_permission'), value: 'revoke_permission' },
  { label: t('case.android_editor.actions.network_profile'), value: 'network_profile' },
  { label: t('case.android_editor.actions.background'), value: 'background' },
  { label: t('case.android_editor.actions.foreground'), value: 'foreground' },
])

const devicePackages = ref<string[]>([])
const deviceForeground = ref<string | null>(null)

async function loadDevicePackages(deviceId?: number | null) {
  if (!deviceId) {
    devicePackages.value = []
    deviceForeground.value = null
    return
  }
  try {
    const result = await loadDevicePackagesAsync(deviceId)
    if (props.deviceId !== deviceId) return
    devicePackages.value = result.packages
    deviceForeground.value = result.current_package
  } catch {
    // 包名建议是可选辅助，读取失败不阻断手动填写。
    devicePackages.value = []
    deviceForeground.value = null
  }
}

watch(
  () => props.deviceId,
  (deviceId) => {
    void loadDevicePackages(deviceId)
  },
  { immediate: true },
)

const packageOptions = computed(() => {
  const options: Array<{ value: string; label: string }> = []
  const seen = new Set<string>()
  for (const apk of props.apkOptions || []) {
    const packageName = apk.package_name
    if (!packageName || seen.has(packageName)) continue
    seen.add(packageName)
    options.push({
      value: packageName,
      label: apk.version_name ? `${packageName} · ${apk.filename} · v${apk.version_name}` : `${packageName} · ${apk.filename}`,
    })
  }
  for (const packageName of devicePackages.value) {
    if (seen.has(packageName)) continue
    seen.add(packageName)
    options.push({
      value: packageName,
      label: packageName === deviceForeground.value
        ? `${packageName} · ${t('case.android_editor.device_foreground_tag')}`
        : `${packageName} · ${t('case.android_editor.device_installed_tag')}`,
    })
  }
  return options
})

const defaultParams: Record<string, () => StepParams> = {
  click: () => ({ text: '', resourceId: '', contentDesc: '', x: undefined, y: undefined }),
  long_click: () => ({ text: '', resourceId: '', contentDesc: '', x: undefined, y: undefined, duration: 1000 }),
  swipe: () => ({ direction: 'up', x1: undefined, y1: undefined, x2: undefined, y2: undefined }),
  input: () => ({ text: '', targetText: '', resourceId: '', contentDesc: '', clear: false }),
  press_key: () => ({ key: 'BACK' }),
  start_app: () => ({ package: '', activity: '' }),
  stop_app: () => ({ package: '' }),
  assert_text: () => ({ text: '' }),
  assert_element: () => ({ resourceId: '' }),
  click_image: () => ({ image_object_name: '', timeout: 10 }),
  assert_image: () => ({ image_object_name: '', match_mode: 'exists', timeout: 10 }),
  extract_by_ocr: () => ({ region: '', extract_rule: 'preset', pattern: '', save_as: '' }),
  wait: () => ({ ms: 1000 }),
  wait_until: () => ({ resourceId: '', text: '', className: '', condition: 'visible', timeout_ms: 10000, interval_ms: 500 }),
  screenshot: () => ({}),
  rotate: () => ({ orientation: 'portrait' }),
  grant_permission: () => ({ package: '', permission: '' }),
  revoke_permission: () => ({ package: '', permission: '' }),
  network_profile: () => ({ profile: 'normal' }),
  background: () => ({}),
  foreground: () => ({ package: '' }),
}

function toInternal(items: ExternalStep[]): StepDef[] {
  const keyPool = new Map<string, number[]>()

  for (const step of steps.value) {
    const signature = JSON.stringify(toExternal([step])[0])
    const keys = keyPool.get(signature) ?? []
    keys.push(step._key)
    keyPool.set(signature, keys)
  }

  return items.map((item) => {
    const params = { ...item.params }
    const signature = JSON.stringify({ action: item.action, name: item.name, params })
    const reusableKey = keyPool.get(signature)?.shift()

    return {
      ...item,
      params,
      _key: reusableKey ?? keyCounter++,
    }
  })
}

function toExternal(items: StepDef[]): ExternalStep[] {
  return items.map(({ action, name, params, disabled, error_strategy, retry_count, execute_on, platform_overrides }) => ({
    action,
    name,
    params,
    ...(disabled ? { disabled: true } : {}),
    ...(error_strategy && error_strategy !== 'abort' ? { error_strategy } : {}),
    ...(retry_count && retry_count > 0 ? { retry_count } : {}),
    ...(execute_on !== undefined ? { execute_on } : {}),
    ...(platform_overrides !== undefined ? { platform_overrides } : {}),
  }))
}

const steps = ref<StepDef[]>([])
const workspace = ref<{ shortcut: (event: KeyboardEvent) => void; selectStep: (index: number, reveal: boolean) => void; showRecorder: () => void }>()
const stacked = ref(false)
const split = computed(() => Boolean(props.studio && !stacked.value))

function reorder(items: StepDef[]) {
  steps.value = items
  emitUpdate()
}

function selectStep(index: number) {
  if (steps.value[index]) collapsedStepKeys.value.delete(steps.value[index]._key)
  workspace.value?.selectStep(index, true)
}

const transportMetricsOpen = ref(false)
const collapsedStepKeys = ref<Set<number>>(new Set())
const compositeModeKeys = ref<Set<number>>(new Set())
const resumeRunning = ref(false)
const resumeRunAborted = ref(false)

const QUICK_ACTION_PRESETS = [
  { id: 'start_app', label: '启动应用', action: 'start_app', name: '启动应用', params: { package: '', activity: '' } },
  { id: 'back', label: '返回', action: 'press_key', name: '系统返回', params: { key: 'BACK' } },
  { id: 'home', label: '主页', action: 'press_key', name: '回到主页', params: { key: 'HOME' } },
  { id: 'swipe_up', label: '上滑', action: 'swipe', name: '向上滑动', params: { direction: 'up' } },
  { id: 'swipe_down', label: '下滑', action: 'swipe', name: '向下滑动', params: { direction: 'down' } },
  { id: 'wait_2s', label: '等待 2s', action: 'wait', name: '等待 2 秒', params: { ms: 2000 } },
  { id: 'screenshot', label: '截图', action: 'screenshot', name: '保存截图', params: {} },
  { id: 'assert_text', label: '文本断言', action: 'assert_text', name: '文本断言', params: { text: '' } },
] as const

const COMPOSITE_FIELD_OPTIONS = [
  { value: 'text', label: 'Text' },
  { value: 'resourceId', label: 'Resource ID' },
  { value: 'contentDesc', label: 'Content Desc' },
  { value: 'className', label: 'Class Name' },
] as const

const allCollapsed = computed(
  () => steps.value.length > 0 && steps.value.every((step) => collapsedStepKeys.value.has(step._key)),
)

function isStepCollapsed(key: number): boolean {
  return collapsedStepKeys.value.has(key)
}

function toggleStepCollapse(key: number) {
  const next = new Set(collapsedStepKeys.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsedStepKeys.value = next
}

function toggleCollapseAll() {
  if (allCollapsed.value) {
    collapsedStepKeys.value = new Set()
  } else {
    collapsedStepKeys.value = new Set(steps.value.map((step) => step._key))
  }
}

function toggleStepDisabled(step: StepDef) {
  step.disabled = !step.disabled
  emitUpdate()
}

function duplicateStep(index: number) {
  const src = steps.value[index]
  if (!src) return
  const cloned: StepDef = {
    action: src.action,
    name: `${src.name} 副本`,
    params: JSON.parse(JSON.stringify(src.params || {})) as StepParams,
    ...(src.disabled ? { disabled: true } : {}),
    ...(src.error_strategy ? { error_strategy: src.error_strategy } : {}),
    ...(src.retry_count ? { retry_count: src.retry_count } : {}),
    ...(src.execute_on ? { execute_on: [...src.execute_on] } : {}),
    ...(src.platform_overrides ? { platform_overrides: JSON.parse(JSON.stringify(src.platform_overrides)) as Record<string, unknown> } : {}),
    _key: keyCounter++,
  }
  const next = [...steps.value]
  next.splice(index + 1, 0, cloned)
  steps.value = next
  emitUpdate()
}

function insertQuickAction(preset: (typeof QUICK_ACTION_PRESETS)[number]) {
  steps.value = [
    ...steps.value,
    {
      action: preset.action,
      name: preset.name,
      params: { ...preset.params },
      _key: keyCounter++,
    },
  ]
  emitUpdate()
}

function isCompositeLocatorEnabled(key: number): boolean {
  return compositeModeKeys.value.has(key)
}

function toggleCompositeLocator(step: StepDef) {
  const next = new Set(compositeModeKeys.value)
  if (next.has(step._key)) next.delete(step._key)
  else next.add(step._key)
  compositeModeKeys.value = next
}

function getCompositeConditions(step: StepDef): Array<{ field: string; value: string }> {
  const rows: Array<{ field: string; value: string }> = []
  for (const opt of COMPOSITE_FIELD_OPTIONS) {
    const val = step.params?.[opt.value]
    if (typeof val === 'string' && val.length > 0) {
      rows.push({ field: opt.value, value: val })
    }
  }
  if (!rows.length) {
    rows.push({ field: 'text', value: String(step.params?.text ?? '') })
  }
  return rows
}

function changeCompositeField(step: StepDef, oldField: string, newField: string) {
  if (oldField === newField) return
  const prevVal = String(step.params?.[oldField] ?? '')
  delete step.params[oldField]
  step.params[newField] = prevVal
  emitUpdate()
}

function updateCompositeValue(step: StepDef, field: string, value: string) {
  step.params[field] = value
  emitUpdate()
}

function appendCompositeVar(step: StepDef, field: string) {
  const cur = String(step.params?.[field] ?? '')
  step.params[field] = `${cur}{{VAR}}`
  emitUpdate()
}

function addCompositeField(step: StepDef) {
  const existing = new Set(getCompositeConditions(step).map((c) => c.field))
  const nextOpt = COMPOSITE_FIELD_OPTIONS.find((opt) => !existing.has(opt.value))
  if (!nextOpt) return
  step.params[nextOpt.value] = ' '
  step.params[nextOpt.value] = ''
  emitUpdate()
}

function removeCompositeField(step: StepDef, field: string) {
  delete step.params[field]
  emitUpdate()
}
const screenshotUrl = ref<string | null>(null)
const screenshotLoading = ref(false)
const recordingAction = ref(false)
const capturingAnchors = ref(false)
const visualMode = ref<'record' | AndroidRecordedAssertionMode>('record')
const screenCanvasRef = ref<HTMLElement | null>(null)
const screenImageRef = ref<HTMLImageElement | null>(null)
const dragStart = ref<{ x: number; y: number } | null>(null)
let screenshotObjectUrl: string | null = null

const hoverInspectEnabled = ref(false)
const hierarchyLoading = ref(false)
const hierarchyNodes = ref<AndroidUiHierarchyNode[]>([])
const hoveredNode = ref<AndroidUiHierarchyNode | null>(null)

const cropMode = ref<'none' | 'image' | 'ocr'>('none')
const cropTargetStep = ref<StepDef | null>(null)
const cropBox = ref<CropSelectionBox | null>(null)
const cropSubmitting = ref(false)
const cropDragging = ref(false)
const quickImagePrompt = ref<{
  x: number
  y: number
  left: number
  top: number
  bounds?: UiNodeBounds | null
} | null>(null)
const pendingQuickTapPoint = ref<{ x: number; y: number } | null>(null)

const previewingStepKey = ref<number | null>(null)
const matchPreviewResult = ref<{
  bbox: [number, number, number, number]
  point?: [number, number] | null
  score?: number
} | null>(null)

const executingStepKey = ref<number | null>(null)
const stepTrialResults = ref<Record<number, { success: boolean; label: string; skipped?: boolean }>>({})
const trialBusy = computed(() => resumeRunning.value || executingStepKey.value !== null)
const outlineResults = computed(() => {
  const result: Record<number, { state: 'passed' | 'failed' | 'running' | 'skipped'; label: string }> = {}
  for (const [key, item] of Object.entries(stepTrialResults.value)) {
    result[Number(key)] = { state: item.skipped ? 'skipped' : item.success ? 'passed' : 'failed', label: item.label }
  }
  if (executingStepKey.value != null) result[executingStepKey.value] = { state: 'running', label: t('case.editing.running') }
  return result
})
watch(trialBusy, busy => emit('debug-change', busy))
let trialEpoch = 0
watch([steps, () => props.deviceId, () => props.leaseToken], () => {
  trialEpoch++
  stepTrialResults.value = {}
  if (resumeRunning.value) resumeRunAborted.value = true
}, { deep: true })


const visualHint = computed(() => {
  if (visualMode.value === 'assert_text') return t('case.android_editor.visual_hint_assert_text')
  if (visualMode.value === 'assert_element') return t('case.android_editor.visual_hint_assert_element')
  return t('case.android_editor.visual_hint')
})
const activeVisualHint = computed(() => {
  if (cropMode.value === 'ocr') return t('case.android_editor.crop_ocr_hint')
  if (cropMode.value === 'image') return t('case.android_editor.crop_image_hint')
  return visualHint.value
})

function isAssertionStep(action: string) {
  return action.startsWith('assert_') || action === 'wait_until'
}

type UiTargetResolution = {
  target: AndroidUiTarget | null
  diagnostic?: AndroidUiTargetDiagnostic
}

function isSameSteps(items: ExternalStep[]) {
  return JSON.stringify(items) === JSON.stringify(toExternal(steps.value))
}

watch(
  () => props.modelValue,
  (val) => {
    const nextSteps = val || []
    if (isSameSteps(nextSteps)) {
      return
    }
    steps.value = toInternal(nextSteps)
  },
  { immediate: true },
)

function emitUpdate() {
  emit('update:modelValue', toExternal(steps.value))
}

function addStep() {
  const action = 'click'
  appendStep(action, defaultParams[action]())
}

function createAssertionStep(action: AndroidRecordedAssertionMode): StepDef {
  return {
    action,
    name: t(`case.android_editor.actions.${action}`),
    params: defaultParams[action](),
    _key: keyCounter++,
  }
}

function appendAssertion(action: AndroidRecordedAssertionMode) {
  steps.value = [...steps.value, createAssertionStep(action)]
  emitUpdate()
}

function insertAssertionAfter(index: number, action: AndroidRecordedAssertionMode) {
  const next = [...steps.value]
  next.splice(index + 1, 0, createAssertionStep(action))
  steps.value = next
  emitUpdate()
}

function clearStepEphemeralState(stepKey: number) {
  if (stepKey in stepTrialResults.value) {
    const nextResults = { ...stepTrialResults.value }
    delete nextResults[stepKey]
    stepTrialResults.value = nextResults
  }
  matchPreviewResult.value = null
  if (cropTargetStep.value?._key === stepKey) {
    cancelInlineCrop()
  }
}

function removeStep(index: number) {
  const removed = steps.value[index]
  steps.value = steps.value.filter((_, i) => i !== index)
  if (removed) clearStepEphemeralState(removed._key)
  emitUpdate()
}

function onActionChange(step: StepDef) {
  step.params = defaultParams[step.action]?.() ?? {}
  clearStepEphemeralState(step._key)
  emitUpdate()
}

function appendStep(action: string, params: StepParams): number {
  const newKey = keyCounter++
  steps.value = [
    ...steps.value,
    {
      action,
      name: t('case.step_editor.step_title', { index: steps.value.length + 1 }),
      params,
      _key: newKey,
    },
  ]
  emitUpdate()
  return newKey
}

function rollbackStepByKey(stepKey: number) {
  const next = steps.value.filter((item) => item._key !== stepKey)
  if (next.length !== steps.value.length) {
    steps.value = next
    clearStepEphemeralState(stepKey)
    emitUpdate()
  }
}

function revokeScreenshotUrl() {
  if (screenshotObjectUrl) {
    URL.revokeObjectURL(screenshotObjectUrl)
    screenshotObjectUrl = null
  }
}

let screenshotRequestSeq = 0
let editorUnmounted = false
let currentScreenshotBase64 = ''
const canvasLayoutTick = ref(0)
let canvasResizeObserver: ResizeObserver | null = null

async function refreshHierarchyNodes() {
  if (!props.deviceId || typeof deviceApi.uiHierarchy !== 'function') return
  const targetDevId = props.deviceId
  hierarchyLoading.value = true
  try {
    const res = await deviceApi.uiHierarchy(targetDevId)
    if (!editorUnmounted && props.deviceId === targetDevId) {
      hierarchyNodes.value = Array.isArray(res?.nodes) ? res.nodes : []
    }
  } catch {
    if (!editorUnmounted && props.deviceId === targetDevId) {
      hierarchyNodes.value = []
    }
  } finally {
    if (!editorUnmounted && props.deviceId === targetDevId) {
      hierarchyLoading.value = false
    }
  }
}

function handleHoverInspectToggle(checked: unknown) {
  hoveredNode.value = null
  if (Boolean(checked)) {
    void refreshHierarchyNodes()
  } else {
    hierarchyNodes.value = []
  }
}

function naturalBoxToCanvasStyle(box: CropSelectionBox | UiNodeBounds | { x1: number; y1: number; x2: number; y2: number }) {
  void canvasLayoutTick.value
  const img = screenImageRef.value
  const canvas = screenCanvasRef.value
  if (!img || !canvas || !img.naturalWidth || !img.naturalHeight) return null
  const imgRect = img.getBoundingClientRect()
  const canvasRect = canvas.getBoundingClientRect()
  if (imgRect.width <= 0 || imgRect.height <= 0) return null
  const sx = imgRect.width / img.naturalWidth
  const sy = imgRect.height / img.naturalHeight
  const left = 'left' in box ? box.left : box.x1
  const top = 'top' in box ? box.top : box.y1
  const right = 'right' in box ? box.right : box.x2
  const bottom = 'bottom' in box ? box.bottom : box.y2
  return {
    left: `${imgRect.left - canvasRect.left + left * sx}px`,
    top: `${imgRect.top - canvasRect.top + top * sy}px`,
    width: `${Math.max(2, (right - left) * sx)}px`,
    height: `${Math.max(2, (bottom - top) * sy)}px`,
  }
}

const hoverOverlayStyle = computed(() => {
  if (!hoverInspectEnabled.value || cropMode.value !== 'none' || !hoveredNode.value?.bounds) return null
  return naturalBoxToCanvasStyle(hoveredNode.value.bounds)
})

const cropOverlayStyle = computed(() => {
  if (cropMode.value === 'none' || !cropBox.value) return null
  return naturalBoxToCanvasStyle(cropBox.value)
})

const matchPreviewOverlayStyle = computed(() => {
  if (!matchPreviewResult.value?.bbox) return null
  const [x1, y1, x2, y2] = matchPreviewResult.value.bbox
  return naturalBoxToCanvasStyle({ x1, y1, x2, y2 })
})

const matchPreviewDotStyle = computed(() => {
  void canvasLayoutTick.value
  const pt = matchPreviewResult.value?.point
  const img = screenImageRef.value
  const canvas = screenCanvasRef.value
  if (!pt || !img || !canvas || !img.naturalWidth || !img.naturalHeight) return null
  const imgRect = img.getBoundingClientRect()
  const canvasRect = canvas.getBoundingClientRect()
  if (imgRect.width <= 0 || imgRect.height <= 0) return null
  const sx = imgRect.width / img.naturalWidth
  const sy = imgRect.height / img.naturalHeight
  return {
    left: `${imgRect.left - canvasRect.left + pt[0] * sx}px`,
    top: `${imgRect.top - canvasRect.top + pt[1] * sy}px`,
  }
})

async function refreshScreenshot() {
  if (!props.deviceId) return
  const seq = ++screenshotRequestSeq
  screenshotLoading.value = true
  try {
    const blob = await deviceApi.screenshot(props.deviceId)
    const b64 = await blobToBase64(blob)
    if (editorUnmounted || seq !== screenshotRequestSeq) return
    currentScreenshotBase64 = b64
    const nextUrl = URL.createObjectURL(blob)
    revokeScreenshotUrl()
    screenshotObjectUrl = nextUrl
    screenshotUrl.value = nextUrl
    if (hoverInspectEnabled.value) {
      void refreshHierarchyNodes()
    }
  } catch {
    if (!editorUnmounted && seq === screenshotRequestSeq) {
      message.error(t('case.android_editor.visual_refresh_failed'))
    }
  } finally {
    if (seq === screenshotRequestSeq) {
      screenshotLoading.value = false
    }
  }
}

function eventToDevicePoint(event: PointerEvent) {
  const image = screenImageRef.value
  if (!image) return null
  const rect = image.getBoundingClientRect()
  if (rect.width <= 0 || rect.height <= 0) return null
  const x = Math.round((event.clientX - rect.left) * (image.naturalWidth / rect.width))
  const y = Math.round((event.clientY - rect.top) * (image.naturalHeight / rect.height))
  return {
    x: Math.max(0, Math.min(image.naturalWidth, x)),
    y: Math.max(0, Math.min(image.naturalHeight, y)),
  }
}

async function resolveUiTarget(point: { x: number; y: number }): Promise<UiTargetResolution & { fallback_bounds?: UiNodeBounds | null }> {
  if (!props.deviceId) return { target: null }
  try {
    return await deviceApi.uiTarget(props.deviceId, {
      ...point,
      ...(props.projectId ? { include_fallback_bounds: true } : {}),
    })
  } catch {
    // UI 层级不是所有 Android 页面都能提供，录制仍可退回坐标。
    return { target: null, diagnostic: { status: 'unavailable', code: 'request_failed' } }
  }
}

function locatorParams(point: { x: number; y: number }, target: AndroidUiTarget | null): StepParams {
  return buildAndroidRecordedClickParams(point, target)
}

function locatorLabel(target: AndroidUiTarget | null) {
  return target?.resourceId?.trim() || target?.text?.trim() || target?.contentDesc?.trim() || ''
}

function cancelInlineCrop() {
  cropMode.value = 'none'
  cropTargetStep.value = null
  cropBox.value = null
  cropDragging.value = false
  pendingQuickTapPoint.value = null
}

function startImageCropForStep(step: StepDef) {
  if (!props.deviceId) return
  if (!props.projectId) {
    message.warning(t('case.android_editor.crop_project_required'))
    return
  }
  quickImagePrompt.value = null
  matchPreviewResult.value = null
  cropTargetStep.value = step
  workspace.value?.showRecorder()
  cropBox.value = null
  cropMode.value = 'image'
  if (!screenshotUrl.value) {
    void refreshScreenshot()
  }
}

function startOcrCropForStep(step: StepDef) {
  if (!props.deviceId) return
  quickImagePrompt.value = null
  matchPreviewResult.value = null
  cropTargetStep.value = step
  workspace.value?.showRecorder()
  cropBox.value = null
  cropMode.value = 'ocr'
  if (!screenshotUrl.value) {
    void refreshScreenshot()
  }
}

function beginQuickImageCropFromPrompt() {
  const prompt = quickImagePrompt.value
  if (!prompt || !props.deviceId) return
  const img = screenImageRef.value
  const natW = img?.naturalWidth || 1080
  const natH = img?.naturalHeight || 1920
  cropTargetStep.value = null
  pendingQuickTapPoint.value = { x: prompt.x, y: prompt.y }
  cropBox.value = expandBoundsForImageCrop(prompt.bounds, natW, natH, { x: prompt.x, y: prompt.y })
  quickImagePrompt.value = null
  cropMode.value = 'image'
}

async function confirmQuickCoordClick() {
  const prompt = quickImagePrompt.value
  if (!prompt || !props.deviceId) return
  quickImagePrompt.value = null
  const pt = { x: prompt.x, y: prompt.y }
  const stepKey = appendStep('click', locatorParams(pt, null))
  const ok = await performLiveAction(
    () => deviceApi.tap(props.deviceId!, pt, props.leaseToken),
    t('case.android_editor.visual_click_added', pt),
  )
  if (ok) {
    emit('visual-recorded')
  } else {
    rollbackStepByKey(stepKey)
  }
}

async function confirmInlineImageCrop() {
  if (!props.deviceId || !cropBox.value || typeof deviceApi.cropVisualTemplate !== 'function') return
  if (!props.projectId) {
    message.warning(t('case.android_editor.crop_project_required'))
    return
  }
  const box = cropBox.value
  if (box.x2 - box.x1 < 12 || box.y2 - box.y1 < 12) {
    message.warning(t('case.android_editor.crop_too_small'))
    return
  }
  cropSubmitting.value = true
  try {
    let screenshotBase64 = currentScreenshotBase64
    if (!screenshotBase64) {
      const blob = await deviceApi.screenshot(props.deviceId, { format: 'png' })
      screenshotBase64 = await blobToBase64(blob)
    }
    const clickPt = pendingQuickTapPoint.value
    const meta = await deviceApi.cropVisualTemplate({
      project_id: props.projectId,
      screenshot_base64: screenshotBase64,
      x1: box.x1,
      y1: box.y1,
      x2: box.x2,
      y2: box.y2,
      ...(clickPt ? { click_x: clickPt.x, click_y: clickPt.y } : {}),
    })
    if (meta?.quality_ok === false) {
      message.warning(t('case.android_editor.crop_quality_warn'))
      return
    }
    if (cropTargetStep.value) {
      cropTargetStep.value.params.image_object_name = meta.object_name
      cropTargetStep.value.params.image_options = buildImageOptionsFromCrop(meta)
      emitUpdate()
      message.success(t('case.android_editor.crop_success'))
    } else {
      const stepDraft = buildQuickImageClickStep(meta, t('case.android_editor.quick_image_step_name'))
      appendStep(stepDraft.action, stepDraft.params)
      emit('visual-recorded')
      message.success(t('case.android_editor.crop_success'))
      if (clickPt) {
        await performLiveAction(
          () => deviceApi.tap(props.deviceId!, clickPt, props.leaseToken),
          t('case.android_editor.crop_success'),
        )
      }
    }
    cancelInlineCrop()
  } catch (err: unknown) {
    message.error(extractApiError(err, t('case.android_editor.crop_failed')))
  } finally {
    cropSubmitting.value = false
  }
}

async function previewImageMatchForStep(step: StepDef) {
  if (!props.deviceId || typeof deviceApi.matchImagePreview !== 'function') return
  const objName = String(step.params.image_object_name || '').trim()
  if (!objName) return
  previewingStepKey.value = step._key
  matchPreviewResult.value = null
  try {
    const res = await deviceApi.matchImagePreview(props.deviceId, {
      project_id: props.projectId ?? undefined,
      image_object_name: objName,
      image_options: (step.params.image_options as Record<string, unknown> | undefined) ?? undefined,
      platform: 'android',
    })
    const status = String(res?.status || '')
    const firstCand = Array.isArray(res?.candidates) ? res.candidates[0] : undefined
    const rawBbox = (Array.isArray(res?.bbox) ? res.bbox : firstCand?.box) as
      | [number, number, number, number]
      | undefined
    const score = Number(res?.score ?? firstCand?.ncc ?? 0)
    if (status === 'matched' && Array.isArray(rawBbox) && rawBbox.length === 4) {
      const pt = Array.isArray(res?.point) ? (res.point as [number, number]) : null
      matchPreviewResult.value = { bbox: rawBbox, point: pt, score }
      const scoreText = score.toFixed(3)
      message.success(
        t('case.android_editor.preview_match_ok', {
          score: scoreText,
          x: pt?.[0] ?? 0,
          y: pt?.[1] ?? 0,
        }),
      )
    } else {
      message.warning(
        t('case.android_editor.preview_match_fail', { reason: String(res?.reason || status || 'unknown') }),
      )
    }
  } catch (err: unknown) {
    message.warning(
      t('case.android_editor.preview_match_fail', { reason: extractApiError(err, 'request_failed') }),
    )
  } finally {
    previewingStepKey.value = null
  }
}

async function runSingleStep(step: StepDef) {
  if (!step.disabled) await runTrial(steps.value.indexOf(step), false)
}

async function runFromStep(startIndex: number) {
  await runTrial(startIndex, true)
}

async function runTrial(startIndex: number, fromHere: boolean) {
  const deviceId = props.deviceId
  const token = props.leaseToken
  if (!deviceId || (props.studio && !token) || typeof deviceApi.executeStep !== 'function'
    || trialBusy.value || recordingAction.value || cropSubmitting.value || startIndex < 0) return
  const epoch = ++trialEpoch
  const valid = () => !editorUnmounted && epoch === trialEpoch && props.deviceId === deviceId && props.leaseToken === token
  const list = steps.value.slice(startIndex, fromHere ? undefined : startIndex + 1)
  const prior = { ...stepTrialResults.value }
  for (const step of list) delete prior[step._key]
  stepTrialResults.value = prior
  resumeRunning.value = fromHere
  resumeRunAborted.value = false
  let completed = 0
  let firstFailure = -1
  try {
    for (const [offset, step] of list.entries()) {
      if (!valid() || resumeRunAborted.value) break
      if (step.disabled) {
        stepTrialResults.value[step._key] = { success: true, skipped: true, label: t('case.editing.skipped') }
        continue
      }
      executingStepKey.value = step._key
      let failure = ''
      try {
        const result = await deviceApi.executeStep(deviceId, {
          action: step.action,
          params: step.params,
          project_id: props.projectId ?? undefined,
        }, token)
        if (!valid()) return
        if (result.success) {
          const extracted = result.data?.extracted_text
          const label = t('case.android_editor.run_step_ok', { ms: result.duration_ms })
          stepTrialResults.value[step._key] = { success: true, label: extracted === undefined ? label : label + ' · ' + String(extracted) }
          completed++
        } else {
          failure = result.error || 'failed'
        }
      } catch (err) {
        if (!valid()) return
        failure = extractApiError(err, 'request_failed') || 'request_failed'
      }
      if (failure) {
        stepTrialResults.value[step._key] = {
          success: false,
          label: t('case.android_editor.run_step_fail', { reason: failure }),
        }
        if (firstFailure < 0) firstFailure = startIndex + offset
        if (!step.error_strategy || step.error_strategy === 'abort') break
      }
    }
    if (!valid()) return
    if (firstFailure >= 0) {
      selectStep(firstFailure)
      message.error(t('case.editing.fail', { n: firstFailure + 1 }))
    } else if (!resumeRunAborted.value && completed) {
      message.success(t('case.editing.completed', { n: completed }))
    }
    await refreshScreenshot()
  } finally {
    executingStepKey.value = null
    resumeRunning.value = false
    resumeRunAborted.value = false
  }
}

let previousInlineCropBox: CropSelectionBox | null = null

function onScreenPointerDown(event: PointerEvent) {
  if (trialBusy.value || recordingAction.value || cropSubmitting.value) return
  quickImagePrompt.value = null
  ;(event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId)
  const pt = eventToDevicePoint(event)
  dragStart.value = pt
  if (cropMode.value !== 'none' && pt) {
    previousInlineCropBox = cropBox.value
    cropDragging.value = true
    const natW = screenImageRef.value?.naturalWidth || 1080
    const natH = screenImageRef.value?.naturalHeight || 1920
    cropBox.value = {
      x1: Math.min(pt.x, Math.max(0, natW - 1)),
      y1: Math.min(pt.y, Math.max(0, natH - 1)),
      x2: Math.min(natW, pt.x + 1),
      y2: Math.min(natH, pt.y + 1),
    }
  }
}

function onScreenPointerMove(event: PointerEvent) {
  const pt = eventToDevicePoint(event)
  if (!pt) {
    hoveredNode.value = null
    return
  }
  if (cropMode.value !== 'none' && cropDragging.value && dragStart.value) {
    cropBox.value = {
      x1: Math.min(dragStart.value.x, pt.x),
      y1: Math.min(dragStart.value.y, pt.y),
      x2: Math.max(dragStart.value.x, pt.x),
      y2: Math.max(dragStart.value.y, pt.y),
    }
    hoveredNode.value = null
    return
  }
  if (hoverInspectEnabled.value && hierarchyNodes.value.length) {
    hoveredNode.value = findHoveredHierarchyNode(hierarchyNodes.value, pt.x, pt.y)
  }
}

async function captureScreenAssertions() {
  if (!props.deviceId || capturingAnchors.value) return
  capturingAnchors.value = true
  try {
    const result = await deviceApi.uiAnchors(props.deviceId)
    const generated = buildAndroidAutoAssertionSteps(result.anchors, toExternal(steps.value))
    if (!generated.length) {
      message.warning(t('case.android_editor.capture_screen_assert_empty'))
      return
    }
    steps.value = [
      ...steps.value,
      ...generated.map((item) => ({
        action: item.action,
        name: item.name,
        params: { ...item.params },
        _key: keyCounter++,
      })),
    ]
    emitUpdate()
    emit('visual-recorded')
    message.success(t('case.android_editor.capture_screen_assert_added', { count: generated.length }))
  } catch {
    message.warning(t('case.android_editor.capture_screen_assert_empty'))
  } finally {
    capturingAnchors.value = false
  }
}

async function onScreenPointerUp(event: PointerEvent) {
  ;(event.currentTarget as HTMLElement).releasePointerCapture?.(event.pointerId)
  const start = dragStart.value
  const end = eventToDevicePoint(event)
  dragStart.value = null
  if (!start || !end || !props.deviceId || trialBusy.value || recordingAction.value) return

  if (cropMode.value !== 'none') {
    cropDragging.value = false
    const box = {
      x1: Math.min(start.x, end.x),
      y1: Math.min(start.y, end.y),
      x2: Math.max(start.x, end.x),
      y2: Math.max(start.y, end.y),
    }
    const minSide = cropMode.value === 'image' ? 12 : 6
    if (box.x2 - box.x1 < minSide || box.y2 - box.y1 < minSide) {
      cropBox.value = previousInlineCropBox
      previousInlineCropBox = null
      return
    }
    previousInlineCropBox = null
    if (cropMode.value === 'ocr' && cropTargetStep.value) {
      const natW = screenImageRef.value?.naturalWidth || 1080
      const natH = screenImageRef.value?.naturalHeight || 1920
      cropTargetStep.value.params.region = normalizeOcrRegionString(box, natW, natH)
      emitUpdate()
      message.success(t('case.android_editor.ocr_region_updated'))
      cancelInlineCrop()
      return
    }
    cropBox.value = box
    return
  }

  const distance = Math.hypot(end.x - start.x, end.y - start.y)
  if (visualMode.value !== 'record') {
    if (distance >= 12) {
      message.warning(t('case.android_editor.visual_assert_drag_hint'))
      return
    }
    recordingAction.value = true
    try {
      const resolution = await resolveUiTarget(start)
      const built = buildAndroidAssertionStepFromTarget(visualMode.value, resolution.target)
      if (!built) {
        message.warning(
          t(
            visualMode.value === 'assert_element'
              ? 'case.android_editor.visual_assert_resource_missing'
              : 'case.android_editor.visual_assert_text_missing',
          ),
        )
        return
      }
      steps.value = [
        ...steps.value,
        {
          action: built.action,
          name: built.name,
          params: { ...built.params },
          _key: keyCounter++,
        },
      ]
      emitUpdate()
      emit('visual-recorded')
      message.success(
        built.action === 'assert_element'
          ? t('case.android_editor.visual_assert_element_added', { resourceId: String(built.params.resourceId || '') })
          : t('case.android_editor.visual_assert_text_added', { text: String(built.params.text || '') }),
      )
    } finally {
      recordingAction.value = false
    }
    return
  }

  if (distance < 12) {
    let resolution: UiTargetResolution & { fallback_bounds?: UiNodeBounds | null } = { target: null }
    recordingAction.value = true
    try {
      resolution = await resolveUiTarget(start)
    } finally {
      recordingAction.value = false
    }
    const target = resolution.target
    const hasSemantic = Boolean(target?.text?.trim() || target?.resourceId?.trim() || target?.contentDesc?.trim())
    if (!hasSemantic && props.projectId && screenCanvasRef.value) {
      const img = screenImageRef.value
      const canvasRect = screenCanvasRef.value.getBoundingClientRect()
      const imgRect = img?.getBoundingClientRect()
      const leftPx = img && imgRect && img.naturalWidth
        ? Math.max(8, Math.min(canvasRect.width - 240, imgRect.left - canvasRect.left + (start.x / img.naturalWidth) * imgRect.width))
        : 16
      const topPx = img && imgRect && img.naturalHeight
        ? Math.max(8, Math.min(canvasRect.height - 96, imgRect.top - canvasRect.top + (start.y / img.naturalHeight) * imgRect.height))
        : 16
      quickImagePrompt.value = {
        x: start.x,
        y: start.y,
        left: Math.round(leftPx),
        top: Math.round(topPx),
        bounds: resolution.fallback_bounds ?? null,
      }
      return
    }
    const locatorWarning = androidLocatorWarning(resolution.diagnostic)
    if (locatorWarning) {
      message.warning(t(`case.android_editor.visual_locator_${locatorWarning}`))
    }
    const params = locatorParams(start, target)
    const stepKey = appendStep('click', params)
    const label = locatorLabel(target)
    const ok = await performLiveAction(
      () => deviceApi.tap(props.deviceId!, { x: start.x, y: start.y }, props.leaseToken),
      label
        ? t('case.android_editor.visual_click_locator_added', { locator: label })
        : t('case.android_editor.visual_click_added', { x: start.x, y: start.y }),
    )
    if (ok) {
      emit('visual-recorded')
    } else {
      rollbackStepByKey(stepKey)
    }
    return
  }

  const swipeParams = buildAndroidRecordedSwipeParams(
    start,
    end,
    { width: screenImageRef.value?.naturalWidth ?? 0, height: screenImageRef.value?.naturalHeight ?? 0 },
  )
  const swipeKey = appendStep('swipe', swipeParams)
  const swipeOk = await performLiveAction(
    () => deviceApi.swipe(props.deviceId!, {
      x1: start.x,
      y1: start.y,
      x2: end.x,
      y2: end.y,
      duration_ms: 300,
    }, props.leaseToken),
    t('case.android_editor.visual_swipe_added'),
  )
  if (swipeOk) {
    emit('visual-recorded')
  } else {
    rollbackStepByKey(swipeKey)
  }
}

async function performLiveAction(action: () => Promise<unknown>, successMessage: string): Promise<boolean> {
  recordingAction.value = true
  try {
    await action()
    message.success(successMessage)
    await new Promise((resolve) => setTimeout(resolve, 350))
    await refreshScreenshot()
    return true
  } catch {
    message.error(t('case.android_editor.visual_action_failed'))
    return false
  } finally {
    recordingAction.value = false
  }
}

watch(
  () => props.deviceId,
  (deviceId) => {
    visualMode.value = 'record'
    hoverInspectEnabled.value = false
    hierarchyNodes.value = []
    hoveredNode.value = null
    cancelInlineCrop()
    quickImagePrompt.value = null
    matchPreviewResult.value = null
    stepTrialResults.value = {}
    currentScreenshotBase64 = ''
    revokeScreenshotUrl()
    screenshotUrl.value = null
    if (deviceId) {
      void refreshScreenshot()
    }
  },
  { immediate: true },
)

function onScreenPointerCancel(event: PointerEvent) {
  ;(event.currentTarget as HTMLElement)?.releasePointerCapture?.(event.pointerId)
  dragStart.value = null
  if (cropDragging.value) {
    cropDragging.value = false
    cropBox.value = previousInlineCropBox
    previousInlineCropBox = null
  }
}

watch(
  screenCanvasRef,
  (el, _prev, onCleanup) => {
    if (typeof ResizeObserver === 'undefined' || !el) return
    const obs = new ResizeObserver(() => {
      canvasLayoutTick.value += 1
    })
    canvasResizeObserver = obs
    obs.observe(el)
    onCleanup(() => {
      obs.disconnect()
      if (canvasResizeObserver === obs) {
        canvasResizeObserver = null
      }
    })
  },
  { flush: 'post', immediate: true },
)

onBeforeUnmount(() => {
  editorUnmounted = true
  screenshotRequestSeq += 1
  canvasResizeObserver?.disconnect()
  canvasResizeObserver = null
  currentScreenshotBase64 = ''
  revokeScreenshotUrl()
})

defineExpose({
  selectStep,
  devicePackages,
  packageOptions,
  loadDevicePackages,
})
</script>

<style scoped>
.strict-hint {
  margin-top: -4px;
  color: var(--c-text-tertiary, rgba(0, 0, 0, 0.45));
  font-size: 12px;
}

.step-policy { margin: 12px 0; color: var(--c-text-secondary); font-size: 13px; }
.step-policy summary { cursor: pointer; padding-bottom: 8px; }
.step-policy .ant-select { margin-right: 8px; }
.step-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.step-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}
.step-card {
  margin-bottom: 8px;
}
.step-card.is-assertion {
  border-left: 3px solid var(--c-success, #52c41a);
}
.step-card.is-disabled {
  opacity: 0.62;
  background: var(--c-bg-subtle);
}
.quick-actions-strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 6px 10px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
}
.quick-strip-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text-secondary);
}
.quick-strip-btn {
  font-size: 12px;
}
.composite-toggle-bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 4px;
}
.composite-rows-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
  padding: 8px 10px;
  border: 1px dashed var(--c-border-strong);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
}
.composite-cond-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.assertion-tag {
  margin-inline-end: 0;
}
.insert-assert-btn {
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0 4px;
}
.visual-recorder {
  margin-bottom: 8px;
}
.visual-hint {
  color: #8c8c8c;
  font-size: 12px;
  margin-bottom: 8px;
}
.screen-canvas {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 220px;
  max-height: 520px;
  overflow: hidden;
  background: #111;
  border-radius: 8px;
  cursor: crosshair;
  user-select: none;
  touch-action: none;
}
.screen-canvas img {
  max-width: 100%;
  max-height: 520px;
  object-fit: contain;
  pointer-events: auto;
}
.screen-canvas.is-busy {
  cursor: wait;
}
.recording-mask {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.35);
}
.step-card :deep(.ant-card-head) {
  min-height: 40px;
  padding: 0 12px;
}
.step-card :deep(.ant-card-head-title) {
  padding: 6px 0;
}
.step-card :deep(.ant-card-body) {
  padding: 8px 12px;
}
.step-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.drag-handle {
  cursor: grab;
  color: var(--c-text-tertiary);
  font-size: 16px;
}
.drag-handle:active {
  cursor: grabbing;
}
.step-index {
  font-weight: 600;
  color: var(--c-text-secondary);
  min-width: 28px;
}
.hover-toggle-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--c-text-secondary, #595959);
  cursor: pointer;
}
.crop-mode-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 10px;
  margin-bottom: 8px;
  background: rgba(22, 119, 255, 0.08);
  border: 1px solid rgba(22, 119, 255, 0.3);
  border-radius: 6px;
  font-size: 12px;
}
.hover-node-overlay {
  position: absolute;
  border: 2px solid #1677ff;
  background: rgba(22, 119, 255, 0.14);
  pointer-events: none;
  z-index: 4;
}
.crop-box-overlay {
  position: absolute;
  border: 2px dashed #fa8c16;
  background: rgba(250, 140, 22, 0.18);
  pointer-events: none;
  z-index: 5;
}
.match-preview-overlay {
  position: absolute;
  border: 2px solid #52c41a;
  background: rgba(82, 196, 26, 0.16);
  pointer-events: none;
  z-index: 6;
}
.match-preview-dot {
  position: absolute;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #52c41a;
  border: 2px solid #fff;
  transform: translate(-50%, -50%);
  pointer-events: none;
  z-index: 7;
}
.quick-image-prompt {
  position: absolute;
  z-index: 10;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--c-bg-elevated, #ffffff);
  border: 1px solid var(--c-border, #d9d9d9);
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.18);
}
.quick-image-prompt-title {
  font-size: 12px;
  font-weight: 600;
  margin-bottom: 6px;
  color: var(--c-text, #1f2937);
}
.hover-inspector-bar {
  margin-top: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  background: var(--c-bg-subtle, #f5f5f5);
  font-size: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
</style>

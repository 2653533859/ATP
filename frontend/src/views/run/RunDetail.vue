<template>
  <div class="graphite-page run-detail">
    <header class="view-heading">
      <div class="view-actions">
        <a-button type="text" :aria-label="t('common.back')" @click="router.back()"><ArrowLeftOutlined /></a-button>
        <h1>{{ t('run.detail_title') }}</h1>
        <span v-if="run" class="record-state" :data-status="run.status">{{ t('run.statuses.' + run.status, run.status) }}</span>
        <a-spin v-if="isRunning" size="small" />
      </div>
      <div class="view-actions">
        <a-popconfirm
          v-if="canStopRun"
          :title="t('run.stop_confirm')"
          @confirm="handleStopRun"
        >
          <a-button danger :loading="stoppingRun" data-testid="run-stop">
            <StopOutlined /> {{ t('run.stop_run') }}
          </a-button>
        </a-popconfirm>
        <a-dropdown overlay-class-name="atp-compact-dropdown">
          <a-button :loading="isExporting" data-testid="run-export-dropdown">
            <DownloadOutlined /> {{ t('common.export') }} <DownOutlined />
          </a-button>
          <template #overlay>
            <a-menu>
              <a-menu-item key="html" :disabled="exportingHtml" data-testid="export-html-item" @click="handleExportHtml">
                <FileTextOutlined /> {{ exportingHtml ? t('run.generating') : t('run.export_html') }}
              </a-menu-item>
              <a-menu-item key="pdf" :disabled="exportingPdf" data-testid="export-pdf-item" @click="handleExportPdf">
                <FilePdfOutlined /> {{ exportingPdf ? t('run.generating_pdf') : t('run.export_pdf') }}
              </a-menu-item>
              <a-menu-item key="junit" :disabled="exportingJunit" data-testid="export-junit-item" @click="handleExportJunit">
                <FileTextOutlined /> {{ exportingJunit ? t('run.generating_junit') : t('run.export_junit') }}
              </a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
        <a-button
          v-if="canCreateBug && run && (run.status === 'failed' || run.status === 'error')"
          type="primary"
          danger
          @click="openBugModal"
        >
          <BugOutlined /> {{ t('run.create_bug') }}
        </a-button>
        <a-button
          v-if="canCreateBug && run && (run.status === 'failed' || run.status === 'error')"
          @click="openInternalDefect"
        >
          <BugOutlined /> {{ t('run.create_internal_defect') }}
        </a-button>
        <a-button
          v-if="run && canEditProject"
          @click="openTriageModal"
        >
          <AuditOutlined /> {{ t('run.triage') }}
        </a-button>
      </div>
    </header>

    <a-spin :spinning="loading">
      <template v-if="run">
        <!-- 基本信息 -->
        <a-descriptions class="run-overview" :column="{ xs: 1, sm: 2, md: 2, lg: 4 }" size="small">
          <a-descriptions-item :label="t('run.labels.run_id')">{{ run.id }}</a-descriptions-item>
          <a-descriptions-item :label="t('run.labels.case_id')">{{ run.case_id }}</a-descriptions-item>
          <a-descriptions-item :label="t('run.labels.trace_id')" :span="2">
            <code>{{ run.trace_id || '-' }}</code>
            <a-button
              v-if="run.trace_id"
              type="link"
              size="small"
              style="margin-left: 8px"
              @click="openTraceDrawer"
            >
              {{ t('run.view_trace') }}
            </a-button>
            <a
              v-if="jaegerSearchUrl"
              :href="jaegerSearchUrl"
              target="_blank"
              rel="noopener noreferrer"
              style="margin-left: 8px"
            >
              <LinkOutlined /> {{ t('run.open_in_jaeger') }}
            </a>
          </a-descriptions-item>
          <a-descriptions-item :label="t('run.labels.environment')">{{ run.environment ?? '-' }}</a-descriptions-item>
          <a-descriptions-item :label="t('run.labels.duration')">
            {{ run.duration_ms != null ? `${run.duration_ms} ms` : (isRunning ? t('common.running') : '-') }}
          </a-descriptions-item>
          <a-descriptions-item :label="t('run.labels.triggered_at')" :span="2">
            {{ formatTime(run.created_at) }}
          </a-descriptions-item>
          <a-descriptions-item v-if="executionTargetInfo" :label="t('run.labels.execution_target')" :span="2">
            <a-space size="small" wrap>
              <a-tag :color="executionTargetInfo.target === 'client' ? 'green' : 'blue'">
                {{ executionTargetInfo.target === 'client' ? t('run.labels.execution_target_client') : t('run.labels.execution_target_server') }}
              </a-tag>
              <span v-if="executionTargetInfo.fallbackReason" style="font-size: 12px; color: var(--c-text-secondary)">
                ({{ executionTargetInfo.fallbackReason }})
              </span>
            </a-space>
          </a-descriptions-item>
          <a-descriptions-item v-if="run.parent_run_id != null" :label="t('run.labels.parent_run')">
            <router-link :to="{ name: 'run-detail', params: { runId: run.parent_run_id } }">#{{ run.parent_run_id }}</router-link>
          </a-descriptions-item>
          <a-descriptions-item v-if="run.iteration_index != null" :label="t('run.labels.iteration')">
            <a-tag color="blue">#{{ run.iteration_index }}</a-tag>
          </a-descriptions-item>
          <a-descriptions-item v-if="run.iteration_data" :label="t('run.labels.iteration_data')" :span="2">
            <code style="font-size:12px">{{ formatInlineJson(run.iteration_data) }}</code>
          </a-descriptions-item>
          <a-descriptions-item v-if="isParameterizedParent" :label="t('run.labels.iteration_summary')" :span="2">
            <a-tag color="green">{{ t('run.iteration.passed') }}: {{ iterationStats.passed }}</a-tag>
            <a-tag color="red">{{ t('run.iteration.failed') }}: {{ iterationStats.failed }}</a-tag>
            <a-tag v-if="iterationStats.error > 0" color="orange">{{ t('run.iteration.error') }}: {{ iterationStats.error }}</a-tag>
            <a-tag v-if="iterationStats.skipped">{{ t('run.iteration.skipped') }}: {{ iterationStats.skipped }}</a-tag>
            <a-tag v-if="iterationStats.cancelled">{{ t('run.iteration.cancelled') }}: {{ iterationStats.cancelled }}</a-tag>
            <a-tag v-if="iterationStats.notStarted">{{ t('run.iteration.notStarted') }}: {{ iterationStats.notStarted }}</a-tag>
            <a-tag>{{ t('run.iteration.total') }}: {{ iterationStats.total }}</a-tag>
          </a-descriptions-item>
          <a-descriptions-item v-if="safeRunError" :label="t('run.labels.error_message')" :span="2">
            <span style="color: var(--c-error)">
              <template v-if="safeRunError.length > 500 && !expandedErrors.has('run')">
                {{ safeRunError.slice(0, 500) }}...
                <a-button type="link" size="small" @click="expandedErrors.add('run')">{{ t('run.expand_all') }}</a-button>
              </template>
              <template v-else>
                {{ safeRunError }}
                <a-button v-if="safeRunError.length > 500" type="link" size="small" @click="expandedErrors.delete('run')">{{ t('run.collapse') }}</a-button>
              </template>
            </span>
          </a-descriptions-item>
          <a-descriptions-item v-if="bugInfo" :label="t('run.labels.linked_bug')" :span="2">
            <a v-if="safeBugUrl" :href="safeBugUrl" target="_blank" rel="noopener noreferrer">
              <LinkOutlined /> {{ bugInfo.bug_id }}
            </a>
            <span v-else>
              <LinkOutlined /> {{ bugInfo.bug_id }}
            </span>
            <span style="margin-left: 8px; color: var(--c-text-secondary)">{{ bugInfo.title }}</span>
            <a-tag v-if="bugInfo.status" style="margin-left: 8px">{{ bugInfo.status }}</a-tag>
            <a-button size="small" type="link" :loading="bugStatusRefreshing" @click="refreshBugStatus">{{ t('run.msg.refresh_status') }}</a-button>
          </a-descriptions-item>
          <a-descriptions-item v-if="internalDefects.length" :label="t('run.labels.internal_defects')" :span="2">
            <a-space wrap>
              <a-tag v-for="defect in internalDefects" :key="defect.id" color="purple">
                <router-link
                  :to="{
                    name: 'bugs',
                    query: {
                      ...(defect.project_id || run.project_id || route.query?.project_id
                        ? { project_id: String(defect.project_id || run.project_id || route.query?.project_id) }
                        : {}),
                      defect_id: String(defect.id),
                    },
                  }"
                >
                  #{{ defect.id }} · {{ defect.title }}
                </router-link>
              </a-tag>
            </a-space>
          </a-descriptions-item>
          <a-descriptions-item v-if="triageInfo" :label="t('run.triage')" :span="2">
            <a-tag :color="triageColor(triageInfo.category)">
              {{ t(`run.triage_categories.${triageInfo.category}`) }}
            </a-tag>
            <span v-if="triageInfo.note" style="margin-left: 8px; color: var(--c-text-secondary)">{{ triageInfo.note }}</span>
            <span style="margin-left: 8px; font-size: 12px; color: var(--c-text-tertiary)">
              ({{ triageInfo.triaged_by_name }} · {{ formatTime(triageInfo.triaged_at) }})
            </span>
            <a-button v-if="canEditProject" size="small" type="link" @click="openTriageModal" style="margin-left: 4px">
              {{ t('common.edit', '编辑') }}
            </a-button>
          </a-descriptions-item>
        </a-descriptions>

        <section v-if="androidMatrixSummary" class="device-matrix-summary">
          <div class="device-matrix-summary-header">
            <div>
              <div class="section-title">{{ t('run.device_matrix.title') }}</div>
              <div class="section-subtitle">{{ t('run.device_matrix.subtitle') }}</div>
            </div>
            <a-space wrap>
              <a-tag>{{ t('run.device_matrix.total') }}: {{ androidMatrixSummary.total }}</a-tag>
              <a-tag color="green">{{ t('run.device_matrix.passed') }}: {{ androidMatrixSummary.passed }}</a-tag>
              <a-tag v-if="androidMatrixSummary.failed > 0" color="red">{{ t('run.device_matrix.failed') }}: {{ androidMatrixSummary.failed }}</a-tag>
              <a-tag v-if="androidMatrixSummary.error > 0" color="orange">{{ t('run.device_matrix.error') }}: {{ androidMatrixSummary.error }}</a-tag>
            </a-space>
          </div>
          <div class="device-matrix-table-wrap">
            <table class="device-matrix-table">
              <thead>
                <tr>
                  <th>{{ t('run.device_matrix.device') }}</th>
                  <th>{{ t('run.device_matrix.status') }}</th>
                  <th>{{ t('run.device_matrix.duration') }}</th>
                  <th>{{ t('run.device_matrix.error_message') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in androidMatrixSummary.results" :key="`${item.run_id ?? item.index}-${item.serial}`">
                  <td>
                    <router-link v-if="item.run_id" :to="{ name: 'run-detail', params: { runId: item.run_id } }">
                      {{ item.serial || t('run.device_matrix.unknown_device') }}
                    </router-link>
                    <span v-else>{{ item.serial || t('run.device_matrix.unknown_device') }}</span>
                  </td>
                  <td><span class="record-state" :data-status="item.status">{{ item.status }}</span></td>
                  <td>{{ item.duration_ms != null ? `${item.duration_ms} ms` : '-' }}</td>
                  <td class="device-matrix-error">{{ item.error || '-' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section
          v-if="isCleanPassedRun && !investigationExpanded"
          class="investigation-compact-bar"
          data-testid="investigation-compact-summary"
        >
          <div class="investigation-compact-main">
            <span class="section-title">{{ t('run.investigation.title') }}</span>
            <span class="record-state" data-status="passed">{{ t('run.statuses.passed') }}</span>
            <span class="investigation-compact-meta">
              {{ t('run.summary.total_steps', { count: steps.length }) }}
              <template v-if="screenshotCount > 0">
                ·
                <button type="button" class="compact-link-btn" @click="focusFirstScreenshotStep">
                  {{ t('run.investigation.screenshots') }}: {{ screenshotCount }}
                </button>
              </template>
              <template v-if="run.trace_id">
                ·
                <button type="button" class="compact-link-btn" @click="openTraceDrawer">
                  {{ t('run.view_trace') }}
                </button>
              </template>
              <template v-if="jaegerSearchUrl">
                ·
                <a :href="jaegerSearchUrl" target="_blank" rel="noopener noreferrer">
                  <LinkOutlined /> {{ t('run.open_in_jaeger') }}
                </a>
              </template>
            </span>
          </div>
          <a-button
            size="small"
            type="link"
            data-testid="toggle-investigation-btn"
            @click="investigationExpanded = true"
          >
            {{ t('run.expand_all') }}
          </a-button>
        </section>

        <section v-else class="investigation-panel" data-testid="investigation-panel">
          <div class="investigation-header">
            <div>
              <div class="section-title">{{ t('run.investigation.title') }}</div>
              <div class="section-subtitle">{{ t('run.investigation.subtitle') }}</div>
            </div>
            <a-space wrap>
              <a-button
                v-if="isCleanPassedRun"
                size="small"
                type="link"
                data-testid="toggle-investigation-btn"
                @click="investigationExpanded = false"
              >
                {{ t('run.collapse') }}
              </a-button>
              <a-button
                v-if="canGenerateFailureDiagnosis"
                size="small"
                :loading="failureDiagnosisLoading"
                @click="handleGenerateFailureDiagnosis"
              >
                <BulbOutlined /> {{ failureDiagnosis ? t('run.investigation.regenerate_failure_diagnosis') : t('run.investigation.generate_failure_diagnosis') }}
              </a-button>
              <a-button v-if="jaegerSearchUrl" size="small" :href="jaegerSearchUrl" target="_blank" rel="noopener noreferrer">
                <LinkOutlined /> {{ t('run.open_in_jaeger') }}
              </a-button>
              <a-button
                v-if="canCreateBug && run && (run.status === 'failed' || run.status === 'error')"
                size="small"
                danger
                @click="openBugModal"
              >
                <BugOutlined /> {{ t('run.create_bug') }}
              </a-button>
              <a-button
                v-if="canCreateBug && run && (run.status === 'failed' || run.status === 'error')"
                size="small"
                @click="openInternalDefect"
              >
                <BugOutlined /> {{ t('run.create_internal_defect') }}
              </a-button>
            </a-space>
          </div>

          <a-row :gutter="[12, 12]" class="investigation-metrics">
            <a-col :xs="12" :md="6">
              <button class="investigation-card" type="button" @click="focusFirstProblemStep">
                <span class="investigation-card-body">
                  <span class="investigation-value">{{ failedOrErrorSteps.length }}</span>
                  <span class="investigation-label">{{ t('run.investigation.problem_steps') }}</span>
                </span>
              </button>
            </a-col>
            <a-col :xs="12" :md="6">
              <button class="investigation-card" type="button" @click="focusFirstScreenshotStep">
                <span class="investigation-card-body">
                  <span class="investigation-value">{{ screenshotCount }}</span>
                  <span class="investigation-label">{{ t('run.investigation.screenshots') }}</span>
                </span>
              </button>
            </a-col>
            <a-col :xs="12" :md="6">
              <button class="investigation-card" type="button" :disabled="!run.trace_id" @click="openTraceDrawer">
                <span class="investigation-card-body">
                  <span class="investigation-value">{{ run.trace_id ? t('common.yes') : t('common.no') }}</span>
                  <span class="investigation-label">{{ t('run.investigation.trace') }}</span>
                </span>
              </button>
            </a-col>
            <a-col :xs="12" :md="6">
              <button class="investigation-card" type="button" @click="focusHealing">
                <span class="investigation-card-body">
                  <span class="investigation-value">{{ diagnosisStatusText }}</span>
                  <span class="investigation-label">{{ t('run.investigation.ai_diagnosis') }}</span>
                </span>
              </button>
            </a-col>
          </a-row>

          <a-row v-if="run.error_message || failedOrErrorSteps.length" :gutter="[12, 12]" class="investigation-details">
            <a-col :xs="24" :md="12">
              <div class="investigation-block">
                <div class="block-title">{{ t('run.investigation.error_summary') }}</div>
                <pre class="error-snippet">{{ primaryErrorSummary }}</pre>
              </div>
            </a-col>
            <a-col :xs="24" :md="12">
              <div class="investigation-block">
                <div class="block-title">{{ t('run.investigation.problem_step_list') }}</div>
                <a-empty
                  v-if="failedOrErrorSteps.length === 0"
                  :description="t('run.investigation.no_problem_steps')"
                  :image="Empty.PRESENTED_IMAGE_SIMPLE"
                />
                <div v-else class="problem-step-list">
                  <button
                    v-for="step in failedOrErrorSteps.slice(0, 5)"
                    :key="step.step_index"
                    class="problem-step-item"
                    type="button"
                    @click="focusStep(step.step_index)"
                  >
                    <span class="problem-step-title">#{{ step.step_index + 1 }} {{ step.name }}</span>
                    <a-tag v-if="stepOutcomeMeta(step)?.ignored_failure" color="warning">
                  失败已忽略
                </a-tag>
                <a-tag v-else-if="stepOutcomeMeta(step)?.synthetic_skip" color="default">
                  上游中止跳过
                </a-tag>
                <a-tag v-if="stepRetryMeta(step)?.retried" color="orange">
                  重试通过 (共 {{ stepRetryMeta(step)?.attempts }} 次)
                </a-tag>
                <a-tag v-if="stepImageMatchMeta(step)" :color="stepImageMatchMeta(step)?.status === 'matched' || stepImageMatchMeta(step)?.assertion_passed ? 'cyan' : 'volcano'">
                  strict-v1: {{ stepImageMatchMeta(step)?.status }}
                </a-tag>
                <a-tag v-if="stepVerificationStatus(step) === 'unchecked'" color="gold">
                  UNCHECKED
                </a-tag>
                <span class="record-state" :data-status="step.status">{{ step.status }}</span>
                  </button>
                </div>
              </div>
            </a-col>
          </a-row>

          <div v-if="failureDiagnosis || canGenerateFailureDiagnosis" class="failure-diagnosis-card">
            <div class="failure-diagnosis-header">
              <div>
                <div class="block-title">{{ t('run.investigation.failure_diagnosis') }}</div>
                <div class="failure-diagnosis-meta">
                  <a-tag v-if="failureDiagnosis" :color="failureDiagnosis.source === 'llm' ? 'green' : 'blue'">
                    {{ t(`run.investigation.failure_diagnosis_source_${failureDiagnosis.source}`) }}
                  </a-tag>
                  <span v-if="failureDiagnosis">
                    {{ t('run.investigation.failure_diagnosis_evidence', {
                      steps: failureDiagnosis.failed_step_count,
                      screenshots: failureDiagnosis.screenshot_count,
                    }) }}
                  </span>
                </div>
              </div>
              <a-button
                v-if="canGenerateFailureDiagnosis"
                size="small"
                :loading="failureDiagnosisLoading"
                @click="handleGenerateFailureDiagnosis"
              >
                {{ failureDiagnosis ? t('common.refresh') : t('run.investigation.generate_failure_diagnosis') }}
              </a-button>
            </div>
            <pre v-if="failureDiagnosis?.summary" class="failure-diagnosis-text">{{ failureDiagnosis.summary }}</pre>
            <a-empty
              v-else
              :description="t('run.investigation.no_failure_diagnosis')"
              :image="Empty.PRESENTED_IMAGE_SIMPLE"
            />
            <div v-if="failureDiagnosis?.facts?.length" class="diagnosis-facts-box">
              <div class="repair-suggestion-title">确定性事实证据 ({{ failureDiagnosis.facts.length }})</div>
              <div v-for="fact in failureDiagnosis.facts" :key="fact.id" class="diagnosis-fact-item">
                <a-tag color="blue">{{ fact.id }}</a-tag>
                <span>{{ fact.summary }}</span>
              </div>
            </div>
            <div v-if="failureDiagnosis?.possible_causes?.length" class="diagnosis-facts-box">
              <div class="repair-suggestion-title">证据绑定归因</div>
              <div v-for="(c, idx) in failureDiagnosis.possible_causes" :key="idx" class="diagnosis-fact-item">
                <a-tag v-for="fid in c.fact_ids" :key="fid" color="purple">{{ fid }}</a-tag>
                <span>{{ c.cause }}</span>
              </div>
            </div>
            <div v-if="failureDiagnosis?.repair_suggestions?.length" class="repair-suggestion-list">
              <div class="repair-suggestion-title">{{ t('run.investigation.repair_suggestions') }}</div>
              <div
                v-for="suggestion in failureDiagnosis.repair_suggestions"
                :key="`${suggestion.step_index}-${suggestion.suggestion_type}`"
                class="repair-suggestion-item"
              >
                <div class="repair-suggestion-head">
                  <span>#{{ suggestion.step_index + 1 }} {{ suggestion.step_name }}</span>
                  <a-tag color="geekblue">
                    {{ t(`run.investigation.repair_type_${suggestion.suggestion_type}`) }}
                  </a-tag>
                </div>
                <div class="repair-suggestion-body">{{ suggestion.suggested_change }}</div>
                <div class="repair-suggestion-meta">
                  {{ t('run.investigation.repair_target') }}: {{ suggestion.target }}
                  <span v-if="suggestion.evidence"> · {{ t('run.investigation.repair_evidence') }}: {{ suggestion.evidence }}</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 步骤统计 -->
        <div class="steps-header">
          <div class="steps-header-main">
            <strong>{{ t('run.labels.steps') }}</strong>
            <span class="steps-summary">
              {{ t('run.summary.total_steps', { count: steps.length }) }}
              <template v-if="stepStats.passed > 0">
                <span class="stat-passed">{{ t('run.summary.passed', { count: stepStats.passed }) }}</span>
              </template>
              <template v-if="stepStats.failed > 0">
                <span class="stat-failed">{{ t('run.summary.failed', { count: stepStats.failed }) }}</span>
              </template>
              <template v-if="stepStats.error > 0">
                <span class="stat-error">{{ t('run.summary.error', { count: stepStats.error }) }}</span>
              </template>
              <template v-if="stepStats.skipped > 0">
                <span class="stat-skipped">{{ t('run.summary.skipped', { count: stepStats.skipped }) }}</span>
              </template>
            </span>
          </div>
          <a-space v-if="steps.length > 1" size="small">
            <a-button size="small" type="link" @click="expandAllSteps">{{ t('run.expand_all') }}</a-button>
            <a-button size="small" type="link" @click="collapseAllSteps">{{ t('run.collapse') }}</a-button>
          </a-space>
        </div>

        <!-- 步骤进度条 -->
        <div v-if="steps.length" class="steps-progress">
          <div
            v-for="step in steps"
            :key="step.step_index"
            :class="['progress-segment', `segment-${step.status}`]"
            :style="{ flex: Math.max(step.duration_ms ?? 1, 1) }"
            :title="`#${step.step_index + 1} ${step.name} (${step.status}, ${step.duration_ms ?? 0}ms)`"
          />
        </div>

        <!-- 运行级 AI 诊断（iter3 多 step 综合分析）-->
        <div v-if="runHealing" class="run-healing-card">
          <a-divider orientation="left" style="margin: 16px 0 8px">
            <BulbOutlined />
            <span style="margin-left: 6px">{{ t('run.healing.run_title') }}</span>
            <a-tag :color="healingTagColor(runHealing.status)" style="margin-left: 8px">
              {{ healingStatusLabel(runHealing.status) }}
            </a-tag>
            <a-tag
              v-if="runHealing.cache_hit && runHealing.status === 'done'"
              color="purple"
              style="margin-left: 4px"
            >
              {{ t('run.healing.cache_hit') }}
            </a-tag>
          </a-divider>
          <div v-if="runHealing.status === 'pending'" class="healing-pending">
            <LoadingOutlined /> <span style="margin-left: 6px">{{ t('run.healing.run_diagnosing') }}</span>
          </div>
          <div
            v-else-if="runHealing.status === 'done' && runHealing.suggestion"
            class="healing-text markdown-body"
            v-html="renderMarkdown(runHealing.suggestion)"
          />
          <a-empty
            v-else-if="runHealing.status === 'failed'"
            :description="t('run.healing.run_failed_fallback')"
            :image="Empty.PRESENTED_IMAGE_SIMPLE"
          />
          <a-empty
            v-else-if="runHealing.status === 'skipped'"
            :description="runHealing.suggestion === 'daily-limit-reached'
              ? t('run.healing.daily_limit_reached')
              : t('run.healing.run_skipped_too_few_failures')"
            :image="Empty.PRESENTED_IMAGE_SIMPLE"
          />
        </div>

        <!-- 录像与动图回放 -->
        <div v-if="videoUrl || videoError || gifUrl || hasStepScreenshots" class="video-section">
          <a-divider orientation="left" style="margin: 16px 0 12px">
            <div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; width: 100%">
              <span>
                <PictureOutlined v-if="playbackTab === 'gif'" />
                <VideoCameraOutlined v-else />
                {{ t('run.labels.playback_section') }}
              </span>
              <a-space size="small">
                <a-radio-group v-if="(videoUrl || videoError) && gifUrl" v-model:value="playbackTab" size="small">
                  <a-radio-button value="gif">{{ t('run.labels.gif_tab') }}</a-radio-button>
                  <a-radio-button value="video">{{ t('run.labels.video_tab') }}</a-radio-button>
                </a-radio-group>
                <a-button
                  v-if="!gifUrl && hasStepScreenshots"
                  size="small"
                  type="dashed"
                  :loading="generatingGif"
                  @click="handleGenerateGif"
                >
                  <PictureOutlined /> {{ t('run.labels.generate_gif_btn') }}
                </a-button>
              </a-space>
            </div>
          </a-divider>

          <!-- GIF 动图播放区 -->
          <div v-if="playbackTab === 'gif' && gifUrl" class="gif-player-card">
            <div class="gif-actions-bar">
              <span class="gif-badge">{{ t('run.labels.gif_tab') }}</span>
              <a-space size="small">
                <a-button size="small" @click="copyGifUrl">
                  <CopyOutlined /> {{ t('run.labels.copy_gif_link') }}
                </a-button>
                <a :href="gifUrl" target="_blank" rel="noopener noreferrer" class="ant-btn ant-btn-sm" style="display: inline-flex; align-items: center">
                  <FullscreenOutlined style="margin-right: 4px" /> {{ t('run.labels.open_in_new_tab') }}
                </a>
              </a-space>
            </div>
            <div class="gif-image-container">
              <img :src="gifUrl" :alt="t('run.labels.gif_tab')" class="gif-player-img" />
            </div>
          </div>

          <!-- 视频播放区 -->
          <div v-else-if="videoUrl || videoError">
            <video
              v-if="videoUrl"
              :src="videoUrl"
              controls
              class="video-player"
            >
              {{ t('run.no_video_support') }}
            </video>
            <div v-else class="video-error" role="alert">{{ videoError }}</div>
          </div>

          <div v-else-if="!gifUrl && hasStepScreenshots" class="gif-placeholder">
            <span>{{ t('run.labels.gif_placeholder_tip') }}</span>
          </div>
        </div>

        <a-collapse
          v-if="steps.length"
          :activeKey="expandedKeys"
          @change="onCollapseChange"
        >
          <a-collapse-panel
            v-for="step in steps"
            :key="step.step_index"
            :class="{ 'step-failed': step.status === 'failed', 'step-error': step.status === 'error' }"
            :data-run-step="step.step_index"
          >
            <template #header>
              <div class="step-panel-header">
                <span class="step-number">#{{ step.step_index + 1 }}</span>
                <span class="step-name">{{ step.name }}</span>
              </div>
            </template>
            <template #extra>
              <a-space>
                <a-tooltip v-if="isResumableWebStep(step)" :title="t('case.drawer.web.recorder.resume_from_here_tip')">
                  <a-button
                    size="small"
                    type="primary"
                    ghost
                    class="repair-record-btn"
                    :loading="resumeLoading && resumeStepIndex === step.step_index"
                    @click.stop="openResumeCaseEditor(step.step_index)"
                  >
                    <PlayCircleOutlined /> {{ t('case.drawer.web.recorder.resume_from_here') }}
                  </a-button>
                </a-tooltip>
                <a-tag v-if="stepOutcomeMeta(step)?.ignored_failure" color="warning">
                  失败已忽略
                </a-tag>
                <a-tag v-else-if="stepOutcomeMeta(step)?.synthetic_skip" color="default">
                  上游中止跳过
                </a-tag>
                <a-tag v-if="stepRetryMeta(step)?.retried" color="orange">
                  重试通过 (共 {{ stepRetryMeta(step)?.attempts }} 次)
                </a-tag>
                <a-tag v-if="stepImageMatchMeta(step)" :color="stepImageMatchMeta(step)?.status === 'matched' || stepImageMatchMeta(step)?.assertion_passed ? 'cyan' : 'volcano'">
                  strict-v1: {{ stepImageMatchMeta(step)?.status }}
                </a-tag>
                <a-tag v-if="stepVerificationStatus(step) === 'unchecked'" color="gold">
                  UNCHECKED
                </a-tag>
                <span class="record-state" :data-status="step.status">{{ step.status }}</span>
                <span v-if="step.duration_ms != null" class="step-duration">
                  {{ step.duration_ms }} ms
                </span>
                <a-button
                  size="small"
                  type="text"
                  data-testid="copy-step-detail"
                  @click.stop="copyStepPayload(step, 'all')"
                >
                  <CopyOutlined /> {{ t('common.copy') }}
                </a-button>
              </a-space>
            </template>
            <!-- 错误信息优先展示 -->
            <a-alert
              v-if="safeStepError(step)"
              type="error"
              style="margin-bottom: 12px"
              show-icon
            >
              <template #message>
                <template v-if="safeStepError(step).length > 500 && !expandedErrors.has(`step-${step.step_index}`)">
                  {{ safeStepError(step).slice(0, 500) }}...
                <a-button type="link" size="small" @click="expandedErrors.add(`step-${step.step_index}`)">{{ t('run.expand_all') }}</a-button>
                </template>
                <template v-else>
                  {{ safeStepError(step) }}
                  <a-button v-if="safeStepError(step).length > 500" type="link" size="small" @click="expandedErrors.delete(`step-${step.step_index}`)">{{ t('run.collapse') }}</a-button>
                </template>
              </template>
            </a-alert>

            <!-- AI 诊断建议（P3.A）-->
            <a-collapse
              v-if="step.healing_status"
              class="healing-panel"
              data-run-healing="step"
              ghost
              :bordered="false"
              style="margin-bottom: 12px"
            >
              <a-collapse-panel :key="`healing-${step.step_index}`">
                <template #header>
                  <span class="healing-title">
                    <BulbOutlined />
                    <span style="margin-left: 6px">{{ t('run.healing.title') }}</span>
                    <a-tag :color="healingTagColor(step.healing_status)" style="margin-left: 8px">
                      {{ healingStatusLabel(step.healing_status) }}
                    </a-tag>
                    <a-tag
                      v-if="step.healing_cache_hit && step.healing_status === 'done'"
                      color="purple"
                      style="margin-left: 4px"
                    >
                      {{ t('run.healing.cache_hit') }}
                    </a-tag>
                  </span>
                </template>
                <div v-if="step.healing_status === 'pending'" class="healing-body healing-pending">
                  <LoadingOutlined /> <span style="margin-left: 6px">{{ t('run.healing.diagnosing') }}</span>
                </div>
                <div
                  v-else-if="step.healing_status === 'done' && safeStepHealingSuggestion(step)"
                  class="healing-text markdown-body"
                  v-html="renderMarkdown(safeStepHealingSuggestion(step))"
                />
                <!-- iter3 反馈按钮：仅 done 态显示 -->
                <div
                  v-if="step.healing_status === 'done' && step.healing_suggestion"
                  class="healing-feedback-row"
                >
                  <template v-if="step.healing_feedback">
                    <a-tag :color="step.healing_feedback === 'adopted' ? 'green' : 'red'">
                      {{ step.healing_feedback === 'adopted'
                        ? t('run.healing.feedback_adopted')
                        : t('run.healing.feedback_rejected') }}
                    </a-tag>
                    <span class="feedback-thanks">{{ t('run.healing.feedback_thanks') }}</span>
                  </template>
                  <template v-else-if="canEditProject">
                    <a-button
                      size="small"
                      type="primary"
                      ghost
                      @click="onHealingFeedback(step, 'adopted')"
                    >
                      ✓ {{ t('run.healing.adopt') }}
                    </a-button>
                    <a-button
                      size="small"
                      danger
                      @click="onHealingFeedback(step, 'rejected')"
                    >
                      ✗ {{ t('run.healing.reject') }}
                    </a-button>
                  </template>
                  <a-button
                    v-if="isAdmin && step.healing_feedback === 'adopted' && step.id"
                    size="small"
                    :loading="promotingExampleStepId === step.id"
                    @click="promoteStepToHealingExample(step)"
                  >
                    {{ t('run.healing.promote_example') }}
                  </a-button>
                  <a-button
                    v-if="canApplyHealingPatch"
                    size="small"
                    :loading="healingPatchLoading && healingPatchStep?.step_index === step.step_index"
                    @click="openHealingPatchPreview(step)"
                  >
                    <BulbOutlined /> {{ t('run.healing.preview_patch') }}
                  </a-button>
                </div>
                <a-empty
                  v-else-if="step.healing_status === 'failed'"
                  :description="t('run.healing.failed_fallback')"
                  :image="Empty.PRESENTED_IMAGE_SIMPLE"
                />
                <a-empty
                  v-else-if="step.healing_status === 'skipped'"
                  :description="step.healing_suggestion === 'daily-limit-reached'
                    ? t('run.healing.daily_limit_reached')
                    : t('run.healing.skipped_no_config')"
                  :image="Empty.PRESENTED_IMAGE_SIMPLE"
                />
              </a-collapse-panel>
            </a-collapse>

            <!-- 截图与视觉差异展示 -->
            <div v-if="step.screenshot_url" class="screenshot-section">
              <div class="panel-label">
                <CameraOutlined /> {{ t('run.labels.screenshot') }}
              </div>
              <a-image
                :src="resolveMediaUrl(step.screenshot_url)"
                :width="480"
                :preview="{ src: resolveMediaUrl(step.screenshot_url) }"
                class="step-screenshot"
                :fallback="fallbackImage"
              />
            </div>

            <div v-if="stepVisualDiffUrl(step)" class="screenshot-section">
              <div class="panel-label">
                <CameraOutlined /> {{ t('case.lowcode_editor.actions.visual_assert') }} Diff
              </div>
              <a-image
                :src="resolveMediaUrl(stepVisualDiffUrl(step) || '')"
                :width="480"
                :preview="{ src: resolveMediaUrl(stepVisualDiffUrl(step) || '') }"
                class="step-screenshot"
                :fallback="fallbackImage"
              />
            </div>

            <a-row :gutter="16" style="margin-top: 12px">
              <!-- 请求 -->
              <a-col :span="12">
                <div class="panel-label-row">
                  <div class="panel-label">{{ t('run.labels.request') }}</div>
                  <a-button
                    v-if="step.request_data != null"
                    size="small"
                    type="text"
                    data-testid="copy-step-request"
                    @click="copyStepPayload(step, 'request')"
                  >
                    <CopyOutlined /> {{ t('common.copy') }}
                  </a-button>
                </div>
                <pre class="code-block" data-testid="step-request-json">{{ formatJson(step.request_data) }}</pre>
              </a-col>
              <!-- 响应 -->
              <a-col :span="12">
                <div class="panel-label-row">
                  <div class="panel-label">{{ t('run.labels.response') }}</div>
                  <a-button
                    v-if="step.response_data != null"
                    size="small"
                    type="text"
                    data-testid="copy-step-response"
                    @click="copyStepPayload(step, 'response')"
                  >
                    <CopyOutlined /> {{ t('common.copy') }}
                  </a-button>
                </div>
                <pre class="code-block" data-testid="step-response-json">{{ formatJson(step.response_data) }}</pre>
              </a-col>
            </a-row>
          </a-collapse-panel>
        </a-collapse>

        <a-empty v-else :description="t('run.empty_steps')" :image="Empty.PRESENTED_IMAGE_SIMPLE" />
      </template>
      <a-empty
        v-else-if="!loading && loadError"
        data-test="run-load-error"
        :description="loadError"
        :image="Empty.PRESENTED_IMAGE_SIMPLE"
      />
    </a-spin>

    <!-- 创建缺陷 Modal -->
    <a-modal
      v-model:open="bugModalOpen"
      :title="bugModalTitle"
      :ok-text="bugModalOkText"
      :cancel-text="t('common.cancel')"
      :confirm-loading="bugCreating"
      @ok="confirmCreateBug"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('run.bug.mode')">
          <a-radio-group v-model:value="bugMode">
            <a-radio-button value="create">{{ t('run.bug.mode_create') }}</a-radio-button>
            <a-radio-button value="link">{{ t('run.bug.mode_link') }}</a-radio-button>
          </a-radio-group>
        </a-form-item>
        <a-form-item :label="t('run.bug.tracker')">
          <a-select
            v-model:value="bugTrackerId"
            :placeholder="t('common.search')"
            style="width: 100%"
            :options="bugTrackerOptions"
            :loading="bugTrackerLoading"
          />
        </a-form-item>
        <template v-if="bugMode === 'create'">
        <a-form-item :label="t('run.bug.related_step')">
          <a-select
            v-model:value="bugStepIndex"
            :placeholder="t('run.bug.no_step')"
            allow-clear
            style="width: 100%"
          >
            <a-select-option
              v-for="s in failedSteps"
              :key="s.step_index"
              :value="s.step_index"
            >
              #{{ s.step_index + 1 }} {{ s.name }} ({{ s.status }})
            </a-select-option>
          </a-select>
        </a-form-item>
        </template>
        <template v-else>
          <a-form-item :label="t('run.bug.existing_bug_id')" required>
            <a-input v-model:value="linkedBugId" placeholder="BUG-123" />
          </a-form-item>
          <a-form-item :label="t('run.bug.existing_bug_url')">
            <a-input v-model:value="linkedBugUrl" placeholder="https://..." />
          </a-form-item>
          <a-form-item :label="t('run.bug.existing_bug_title')">
            <a-input v-model:value="linkedBugTitle" :placeholder="caseDisplayName" />
          </a-form-item>
          <a-form-item :label="t('run.bug.existing_bug_status')">
            <a-input v-model:value="linkedBugStatus" placeholder="open" />
          </a-form-item>
        </template>
      </a-form>
      <a-divider v-if="bugMode === 'create' && bugPreviewTitle" style="margin: 12px 0 8px">{{ t('run.bug.preview') }}</a-divider>
      <div v-if="bugMode === 'create' && bugPreviewTitle" class="bug-preview">
        <div class="bug-preview-label">{{ t('run.bug.title') }}</div>
        <div class="bug-preview-value">{{ bugPreviewTitle }}</div>
        <div class="bug-preview-label" style="margin-top: 8px">{{ t('run.bug.desc') }}</div>
        <pre class="bug-preview-value bug-preview-desc">{{ bugPreviewDesc }}</pre>
      </div>
    </a-modal>

    <!-- AI 自愈 Patch 预览 -->
    <a-modal
      v-model:open="healingPatchModalOpen"
      :title="t('run.healing.patch_preview_title')"
      :ok-text="t('run.healing.apply_and_regress')"
      :cancel-text="t('common.cancel')"
      :ok-button-props="{ disabled: !healingPatchPreview?.accepted }"
      :confirm-loading="healingPatchApplying"
      width="720px"
      @ok="confirmApplyHealingPatch"
    >
      <a-alert
        v-if="healingPatchPreview"
        :type="healingPatchPreview.accepted ? 'success' : 'warning'"
        :message="healingPatchPreview.accepted
          ? t('run.healing.patch_accepted')
          : t('run.healing.patch_rejected')"
        show-icon
      />
      <div v-if="healingPatchPreview?.reasons.length" class="healing-patch-section">
        <div class="bug-preview-label">{{ t('run.healing.patch_reasons') }}</div>
        <ul class="healing-patch-reasons">
          <li v-for="reason in healingPatchPreview.reasons" :key="reason">{{ reason }}</li>
        </ul>
      </div>
      <div v-if="healingPatchPreview?.normalized_patch" class="healing-patch-section">
        <div class="bug-preview-label">{{ t('run.healing.normalized_patch') }}</div>
        <pre class="bug-preview-value bug-preview-desc">{{ formatJson(healingPatchPreview.normalized_patch) }}</pre>
      </div>
      <div v-if="healingPatchPreview?.preview_config" class="healing-patch-section">
        <div class="bug-preview-label">{{ t('run.healing.preview_config') }}</div>
        <pre class="bug-preview-value bug-preview-desc">{{ formatJson(healingPatchPreview.preview_config) }}</pre>
      </div>
    </a-modal>

    <WebCaseDrawer
      :open="resumeDrawerOpen"
      :module-id="resumeCaseItem?.module_id ?? null"
      :project-id="resumeProjectId"
      :edit-case="resumeCaseItem"
      :initial-resume-step-index="resumeStepIndex"
      @close="closeResumeDrawer"
      @saved="handleResumeCaseSaved"
    />

    <!-- 人工研判弹窗 -->
    <a-modal
      v-model:open="triageModalVisible"
      :title="t('run.triage_title')"
      :confirm-loading="triageSubmitting"
      destroy-on-close
      @ok="handleTriageSubmit"
      @cancel="closeTriageModal"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('run.triage_category')" required>
          <a-select v-model:value="triageForm.category">
            <a-select-option value="biz_bug">{{ t('run.triage_categories.biz_bug') }}</a-select-option>
            <a-select-option value="env_issue">{{ t('run.triage_categories.env_issue') }}</a-select-option>
            <a-select-option value="script_bug">{{ t('run.triage_categories.script_bug') }}</a-select-option>
            <a-select-option value="data_issue">{{ t('run.triage_categories.data_issue') }}</a-select-option>
            <a-select-option value="false_positive">{{ t('run.triage_categories.false_positive') }}</a-select-option>
            <a-select-option value="unconfirmed">{{ t('run.triage_categories.unconfirmed') }}</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item :label="t('run.triage_note')">
          <a-textarea
            v-model:value="triageForm.note"
            :rows="4"
            :maxlength="2000"
            :placeholder="t('run.triage_note_placeholder')"
            show-count
          />
        </a-form-item>
      </a-form>
    </a-modal>

    <!-- 转为内部缺陷弹窗 -->
    <a-modal
      v-model:open="defectModalVisible"
      :title="t('run.create_defect_modal_title')"
      :confirm-loading="defectSubmitting"
      :width="620"
      destroy-on-close
      @ok="handleDefectSubmit"
      @cancel="closeDefectModal"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('run.defect_title')" required>
          <a-input v-model:value="defectForm.title" :maxlength="128" />
        </a-form-item>
        <a-row :gutter="16">
          <a-col :span="12">
            <a-form-item :label="t('run.defect_severity')">
              <a-select v-model:value="defectForm.severity">
                <a-select-option value="blocker">Blocker</a-select-option>
                <a-select-option value="critical">Critical</a-select-option>
                <a-select-option value="major">Major</a-select-option>
                <a-select-option value="minor">Minor</a-select-option>
                <a-select-option value="trivial">Trivial</a-select-option>
              </a-select>
            </a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item :label="t('run.defect_priority')">
              <a-select v-model:value="defectForm.priority">
                <a-select-option value="P0">P0</a-select-option>
                <a-select-option value="P1">P1</a-select-option>
                <a-select-option value="P2">P2</a-select-option>
                <a-select-option value="P3">P3</a-select-option>
              </a-select>
            </a-form-item>
          </a-col>
        </a-row>
        <a-form-item :label="t('run.defect_description')">
          <a-textarea
            v-model:value="defectForm.description"
            :rows="6"
            :maxlength="20000"
            show-count
          />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-drawer
      v-model:open="traceDrawerOpen"
      :title="t('run.trace_drawer.title')"
      :width="740"
    >
      <a-spin :spinning="traceLoading">
        <template v-if="traceDetail">
          <a-descriptions :column="2" size="small" bordered style="margin-bottom: 16px">
            <a-descriptions-item label="Trace ID" :span="2">
              <code>{{ traceDetail.trace_id }}</code>
              <a
                v-if="jaegerSearchUrl"
                :href="jaegerSearchUrl"
                target="_blank"
                rel="noopener noreferrer"
                style="margin-left: 10px"
              >
                <LinkOutlined /> {{ t('run.open_in_jaeger') }}
              </a>
            </a-descriptions-item>
            <a-descriptions-item :label="t('run.trace_drawer.total_runs')">
              {{ traceDetail.total_runs }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('run.trace_drawer.span_count')">
              {{ traceDetail.distributed_trace?.span_count ?? 0 }}
            </a-descriptions-item>
          </a-descriptions>

          <div class="trace-section">
            <h4>{{ t('run.trace_drawer.linked_runs') }}</h4>
            <div v-if="traceDetail.plan_runs.length" class="trace-group">
              <div class="trace-group-title">{{ t('defect.evidence.run_type.plan') }}</div>
              <a-space wrap>
                <a-tag v-for="pr in traceDetail.plan_runs" :key="`p-${pr.id}`" color="purple">
                  #{{ pr.id }} · {{ pr.status }}
                </a-tag>
              </a-space>
            </div>
            <div v-if="traceDetail.suite_runs.length" class="trace-group">
              <div class="trace-group-title">{{ t('defect.evidence.run_type.suite') }}</div>
              <a-space wrap>
                <a-tag v-for="sr in traceDetail.suite_runs" :key="`s-${sr.id}`" color="geekblue">
                  #{{ sr.id }} · {{ sr.status }}
                </a-tag>
              </a-space>
            </div>
            <div v-if="traceDetail.case_runs.length" class="trace-group">
              <div class="trace-group-title">{{ t('defect.evidence.run_type.case') }}</div>
              <a-space wrap>
                <a-tag v-for="cr in traceDetail.case_runs" :key="`c-${cr.id}`" :color="cr.status === 'passed' ? 'green' : cr.status === 'failed' ? 'red' : 'blue'">
                  <router-link
                    :to="{
                      name: 'run-detail',
                      params: { runId: String(cr.id) },
                      ...(run?.project_id || route.query?.project_id
                        ? { query: { project_id: String(run?.project_id || route.query?.project_id) } }
                        : {}),
                    }"
                  >
                    #{{ cr.id }} (Case #{{ cr.case_id }}) · {{ cr.status }}
                  </router-link>
                </a-tag>
              </a-space>
            </div>
          </div>

          <div class="trace-section">
            <h4>{{ t('run.trace_drawer.waterfall') }}</h4>
            <a-alert
              v-if="!traceDetail.distributed_trace"
              type="info"
              show-icon
              :message="t('run.trace_drawer.no_apm')"
            />
            <template v-else>
              <div v-if="traceDetail.distributed_trace.anomaly_cluster" class="trace-anomaly-box">
                <a-alert
                  type="error"
                  show-icon
                  :message="`${traceDetail.distributed_trace.anomaly_cluster.root_cause_service} · ${traceDetail.distributed_trace.anomaly_cluster.root_cause_category}`"
                  :description="traceDetail.distributed_trace.anomaly_cluster.root_cause_summary"
                  style="margin-bottom: 12px"
                />
              </div>
              <div class="trace-waterfall-list">
                <div
                  v-for="item in flattenedTraceSpans"
                  :key="item.span.span_id"
                  class="trace-span-row"
                  :style="{ marginLeft: `${Math.min(item.depth, 6) * 16}px` }"
                >
                  <div class="trace-span-meta">
                    <a-tag :color="item.span.has_error ? 'red' : 'blue'">{{ item.span.service_name }}</a-tag>
                    <span class="trace-span-op">{{ item.span.operation_name }}</span>
                    <span class="trace-span-dur">{{ item.span.duration_ms.toFixed(1) }} ms</span>
                  </div>
                  <div class="trace-span-track">
                    <div
                      class="trace-span-bar"
                      :class="{ 'is-error': item.span.has_error }"
                      :style="spanBarStyle(item.span, traceDetail.distributed_trace.total_duration_ms)"
                    />
                  </div>
                </div>
              </div>
            </template>
          </div>
        </template>
      </a-spin>
    </a-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { Empty, message } from 'ant-design-vue'
import { ArrowLeftOutlined, AuditOutlined, VideoCameraOutlined, CameraOutlined, FileTextOutlined, FilePdfOutlined, BugOutlined, LinkOutlined, BulbOutlined, LoadingOutlined, PlayCircleOutlined, StopOutlined, PictureOutlined, CopyOutlined, FullscreenOutlined, DownloadOutlined, DownOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { runApi, caseApi, projectApi, bugTrackerApi, defectApi, tracingApi, aiHealingExampleApi, aiHealingPatchApi, type BugLinkInfo, type BugTrackerItem, type CaseSummaryItem, type DefectItem, type DistributedSpanItem, type FailureDiagnosisResult, type HealingPatchPreviewResult, type RunDetailItem, type RunStepItem, type RunTriageCategory, type RunTriageInfo, type TraceDetailItem } from '@/api'
import WebCaseDrawer from '@/views/case/WebCaseDrawer.vue'
import { useAuthStore } from '@/stores/auth'
import { useClientApp } from '@/composables/useClientApp'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { canEditProjectByRole, type ProjectRole } from '@/utils/permissions'
import { extractApiError } from '@/utils/apiError'
import { formatLocalDateTime } from '@/utils/dateTime'
import { createRunWebSocket, type WsMessage } from '@/utils/websocket'
import { downloadBlob } from '@/utils/download'
import { renderMarkdown } from '@/utils/markdown'
import {
  buildRedactedStepClipboardText,
  computeExpandedKeys as computeExpandedStepKeys,
  countScreenshotSteps,
  failedOrErrorSteps as pickFailedOrErrorSteps,
  formatRedactedJson,
  healingTagColor as computeHealingTagColor,
  isParameterizedParent as computeIsParameterizedParent,
  normalizeFailureDiagnosis,
  normalizeRunHealing,
  primaryErrorText,
  readIterationStats,
  redactSensitiveText,
  safeExternalHttpUrl,
  summarizeStepStatuses,
  truncateText,
  type RunHealingPayload,
} from '@/utils/runDetail'

const router = useRouter()
const route = useRoute()
const { t } = useI18n()
const auth = useAuthStore()
const runId = computed(() => Number(route.params.runId))

const run = ref<RunDetailItem | null>(null)
const steps = ref<RunStepItem[]>([])
const internalDefects = ref<DefectItem[]>([])

type AndroidMatrixResult = {
  run_id?: number
  index: number
  serial: string
  status: string
  duration_ms: number | null
  error: string | null
}
const loading = ref(false)
const loadError = ref<string | null>(null)
const expandedKeys = ref<number[]>([])
const exportingHtml = ref(false)
const jaegerUiUrl = ref('')
const failureDiagnosisLoading = ref(false)

const jaegerSearchUrl = computed(() => {
  const tid = run.value?.trace_id
  const base = jaegerUiUrl.value
  if (!tid || !base) return ''
  const tags = encodeURIComponent(JSON.stringify({ 'app.trace_id': tid }))
  return safeExternalHttpUrl(`${base.replace(/\/$/, '')}/search?tags=${tags}`)
})
const exportingPdf = ref(false)
const exportingJunit = ref(false)
const isExporting = computed(() => exportingHtml.value || exportingPdf.value || exportingJunit.value)
const investigationExpanded = ref(false)
const bugModalOpen = ref(false)
const bugMode = ref<'create' | 'link'>('create')
const bugTrackerId = ref<number | undefined>(undefined)
const bugStepIndex = ref<number | undefined>(undefined)
const linkedBugId = ref('')
const linkedBugUrl = ref('')
const linkedBugTitle = ref('')
const linkedBugStatus = ref('open')
const bugTrackerOptions = ref<Array<{ label: string; value: number }>>([])
const bugTrackerLoading = ref(false)
const bugCreating = ref(false)
const bugStatusRefreshing = ref(false)
const healingPatchModalOpen = ref(false)
const healingPatchLoading = ref(false)
const healingPatchApplying = ref(false)
const healingPatchStep = ref<RunStepItem | null>(null)
const healingPatchPreview = ref<HealingPatchPreviewResult | null>(null)
const expandedErrors = reactive(new Set<string>())
let wsHandle: ReturnType<typeof createRunWebSocket> | null = null

const fallbackImage = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjEyMCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj48cmVjdCB3aWR0aD0iMjAwIiBoZWlnaHQ9IjEyMCIgZmlsbD0iI2Y1ZjVmNSIvPjx0ZXh0IHg9IjUwJSIgeT0iNTAlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBmaWxsPSIjOTk5IiBmb250LXNpemU9IjE0Ij7miKrlm77liqDovb3lpLHotKU8L3RleHQ+PC9zdmc+'

const projectRole = ref<ProjectRole | undefined>(undefined)
const projectArchived = ref(false)
const canEditProject = computed(() => !projectArchived.value && canEditProjectByRole(auth.user?.role, projectRole.value))
const isAdmin = computed(() => auth.user?.role === 'admin')
const promotingExampleStepId = ref<number | null>(null)
const isRunning = computed(() => run.value?.status === 'running' || run.value?.status === 'pending')
const { isClientMode } = useClientApp()
const runPolling = useVisiblePolling(async () => {
  if (isRunning.value) await refreshRunDetail()
  if (!isRunning.value) runPolling.stop()
}, 2500)
const canCreateBug = computed(() => canEditProject.value)
// 仅 Web 与 Android 低代码执行器会轮询停止信号；项目权限与 Android 脚本用例由后端校验并返回原因。
const canStopRun = computed(() => canEditProject.value && isRunning.value && ['web', 'android'].includes(run.value?.case_type ?? ''))
const stoppingRun = ref(false)
const canApplyHealingPatch = computed(() => canEditProject.value)

async function loadProjectRole(runData: RunDetailItem, seq = loadRunSeq) {
  try {
    if (typeof projectApi?.list !== 'function') return
    let targetProjectId = (runData as { project_id?: number | null }).project_id ?? null
    if (!targetProjectId && typeof caseApi?.get === 'function') {
      const caseDetail = await caseApi.get(runData.case_id).catch(() => null)
      if (runDetailUnmounted || seq !== loadRunSeq) return
      targetProjectId = (caseDetail as { project_id?: number | null } | null)?.project_id ?? null
    }
    const projects = await projectApi.list()
    if (runDetailUnmounted || seq !== loadRunSeq) return
    const matched = targetProjectId
      ? projects.find((item) => item.id === targetProjectId)
      : projects.length === 1
        ? projects[0]
        : undefined
    const role = matched?.current_user_role
    projectArchived.value = matched?.status === 'archived'
    projectRole.value = role === 'owner' || role === 'editor' || role === 'viewer' ? role : undefined
  } catch {
    if (!runDetailUnmounted && seq === loadRunSeq) {
      projectRole.value = undefined
    }
  }
}

function isResumableWebStep(step: RunStepItem) {
  if (!canEditProject.value) {
    return false
  }
  if ((step.status !== 'failed' && step.status !== 'error') || !run.value?.case_id || run.value?.case_type !== 'web') {
    return false
  }
  const req = step.request_data as Record<string, unknown> | null | undefined
  return Boolean(req && typeof req.action === 'string' && req.action.trim())
}

function stepVisualDiffUrl(step: RunStepItem): string | null {
  const resp = step.response_data as Record<string, unknown> | null | undefined
  return resp && typeof resp.diff_url === 'string' && resp.diff_url.trim() ? resp.diff_url.trim() : null
}

const isParameterizedParent = computed(() =>
  computeIsParameterizedParent(run.value?.result_summary as Record<string, unknown> | undefined),
)
const executionTargetInfo = computed(() => {
  const summary = run.value?.result_summary as Record<string, unknown> | undefined
  if (!summary) return null
  const target = typeof summary.execution_target === 'string' ? summary.execution_target : ''
  const fallbackReason = typeof summary.fallback_reason === 'string' ? summary.fallback_reason : ''
  if (!target && !fallbackReason) return null
  return { target: target || 'server', fallbackReason }
})
const iterationStats = computed(() =>
  readIterationStats(run.value?.result_summary as Record<string, unknown> | undefined),
)

const androidMatrixSummary = computed(() => {
  const summary = run.value?.result_summary as Record<string, unknown> | undefined
  if (!summary || (!Array.isArray(summary.device_matrix_results) && !Array.isArray(summary.device_matrix_variants))) {
    return null
  }

  let rawItems: unknown[] = []
  if (Array.isArray(summary.device_matrix_results)) {
    rawItems = summary.device_matrix_results
  } else if (Array.isArray(summary.device_matrix_variants)) {
    rawItems = summary.device_matrix_variants
  }
  const results: AndroidMatrixResult[] = rawItems.map((raw, index) => {
    const item = raw && typeof raw === 'object' ? raw as Record<string, unknown> : {}
    return {
      run_id: typeof item.run_id === 'number' ? item.run_id : undefined,
      index: typeof item.index === 'number' ? item.index : index,
      serial: typeof item.serial === 'string' ? item.serial : '',
      status: typeof item.status === 'string' ? item.status : 'pending',
      duration_ms: typeof item.duration_ms === 'number' ? item.duration_ms : null,
      error: typeof item.error === 'string' ? redactSensitiveText(item.error) : null,
    }
  })
  const count = (key: 'passed' | 'failed' | 'error', fallback: number) =>
    typeof summary[`device_matrix_${key}`] === 'number'
      ? Number(summary[`device_matrix_${key}`])
      : fallback

  return {
    total: typeof summary.device_matrix_total === 'number' ? summary.device_matrix_total : results.length,
    passed: count('passed', results.filter(item => item.status === 'passed').length),
    failed: count('failed', results.filter(item => item.status === 'failed').length),
    error: count('error', results.filter(item => item.status === 'error').length),
    results,
  }
})

const stepStats = computed(() => summarizeStepStatuses(steps.value))

const failedOrErrorSteps = computed(() => pickFailedOrErrorSteps(steps.value))

const screenshotCount = computed(() => countScreenshotSteps(steps.value))

const canGenerateFailureDiagnosis = computed(() =>
  Boolean(canEditProject.value && run.value && (run.value.status === 'failed' || run.value.status === 'error' || failedOrErrorSteps.value.length > 0)),
)

const failureDiagnosis = computed<FailureDiagnosisResult | null>(() =>
  normalizeFailureDiagnosis(run.value?.result_summary?.failure_diagnosis),
)

const primaryErrorSummary = computed(
  () => primaryErrorText(steps.value, run.value?.error_message) ?? t('run.investigation.no_error_summary'),
)

function healingTagColor(status?: string | null) {
  return computeHealingTagColor(status)
}

function healingStatusLabel(status?: string | null) {
  if (!status) return ''
  const key = `run.healing.status_${status}`
  return t(key)
}
const resumeDrawerOpen = ref(false)
const resumeCaseItem = ref<CaseSummaryItem | null>(null)
const resumeProjectId = ref<number | null>(null)
const resumeStepIndex = ref<number | null>(null)
const resumeLoading = ref(false)

async function openResumeCaseEditor(stepIndex: number) {
  if (!run.value?.case_id) return
  resumeLoading.value = true
  resumeStepIndex.value = stepIndex
  try {
    const caseData = await caseApi.get(run.value.case_id)
    if (caseData.case_type === 'web') {
      const cfg = (caseData as { config?: Record<string, unknown> }).config
      if (!Array.isArray(cfg?.steps)) {
        message.warning(t('run.empty_steps'))
        return
      }
      let effectiveProjectId: number | null = (caseData as { project_id?: number | null }).project_id ?? run.value?.project_id ?? null
      if (!effectiveProjectId && route.query.project_id) {
        effectiveProjectId = Number(route.query.project_id)
      }
      if (!effectiveProjectId) {
        try {
          const projects = await projectApi.list()
          if (projects.length === 1) {
            effectiveProjectId = projects[0].id
          } else if (projects.length > 1) {
            for (const p of projects) {
              const modules = await projectApi.getModules(p.id)
              const hasMod = (items: Array<{ id: number; children?: Array<{ id: number }> }>): boolean =>
                items.some(m => m.id === caseData.module_id || hasMod(m.children || []))
              if (hasMod(modules)) {
                effectiveProjectId = p.id
                break
              }
            }
            if (!effectiveProjectId) effectiveProjectId = projects[0].id
          }
        } catch { /* fallback */ }
      }
      resumeProjectId.value = effectiveProjectId
      resumeCaseItem.value = caseData
      resumeDrawerOpen.value = true
    } else {
      void router.push({
        name: 'case-detail',
        params: { caseId: String(run.value.case_id) },
        query: { resume_step: String(stepIndex) },
      })
    }
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.drawer.msg.load_failed')))
  } finally {
    resumeLoading.value = false
  }
}

function closeResumeDrawer() {
  resumeDrawerOpen.value = false
  resumeCaseItem.value = null
  resumeProjectId.value = null
  resumeStepIndex.value = null
}

function handleResumeCaseSaved() {
  closeResumeDrawer()
  message.success(t('case.drawer.msg.save_success'))
}


async function onHealingFeedback(step: RunStepItem, action: 'adopted' | 'rejected') {
  if (!run.value || step.id == null) return
  try {
    await runApi.submitHealingFeedback(run.value.id, step.id, action)
    const idx = steps.value.findIndex(s => s.step_index === step.step_index)
    if (idx >= 0) {
      steps.value[idx] = {
        ...steps.value[idx],
        healing_feedback: action,
        healing_feedback_at: new Date().toISOString(),
      }
    }
    message.success(t('run.healing.feedback_thanks'))
  } catch {
    // axios 拦截器已弹出错误
  }
}

async function promoteStepToHealingExample(step: RunStepItem) {
  if (!isAdmin.value || !step.id) return
  promotingExampleStepId.value = step.id
  try {
    await aiHealingExampleApi.createFromStep(step.id)
    message.success(t('run.healing.promote_example_success'))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('run.healing.promote_example_failed')))
  } finally {
    promotingExampleStepId.value = null
  }
}

async function handleGenerateFailureDiagnosis() {
  if (!run.value) return
  failureDiagnosisLoading.value = true
  try {
    const diagnosis = await runApi.generateFailureDiagnosis(run.value.id)
    run.value.result_summary = {
      ...(run.value.result_summary || {}),
      failure_diagnosis: diagnosis,
    }
    message.success(t('run.investigation.failure_diagnosis_generated'))
  } catch {
    message.error(t('run.investigation.failure_diagnosis_failed'))
  } finally {
    failureDiagnosisLoading.value = false
  }
}

async function openHealingPatchPreview(step: RunStepItem) {
  if (!run.value || !step.healing_suggestion || !canApplyHealingPatch.value) return
  healingPatchStep.value = step
  healingPatchPreview.value = null
  healingPatchLoading.value = true
  try {
    healingPatchPreview.value = await aiHealingPatchApi.preview({
      case_id: run.value.case_id,
      raw_suggestion: step.healing_suggestion,
    })
    healingPatchModalOpen.value = true
  } catch (error: unknown) {
    message.warning(errorMessage(error, '生成修复预览失败，请根据上方诊断建议手动调整用例'))
  } finally {
    healingPatchLoading.value = false
  }
}

async function confirmApplyHealingPatch() {
  if (!run.value || !healingPatchStep.value?.healing_suggestion || !healingPatchPreview.value?.accepted) return
  healingPatchApplying.value = true
  try {
    const result = await aiHealingPatchApi.apply({
      case_id: run.value.case_id,
      raw_suggestion: healingPatchStep.value.healing_suggestion,
      trigger_regression: true,
      source_run_id: run.value.id,
      source_step_id: healingPatchStep.value.id ?? null,
    })
    healingPatchModalOpen.value = false
    message.success(
      result.regression_run_id
        ? t('run.healing.patch_applied_with_regression', { id: result.regression_run_id })
        : t('run.healing.patch_applied'),
    )
    if (result.regression_run_id) {
      const targetProjectId = run.value?.project_id || route.query?.project_id
      router.push({
        name: 'run-detail',
        params: { runId: result.regression_run_id },
        ...(targetProjectId ? { query: { project_id: String(targetProjectId) } } : {}),
      })
    }
  } catch {
    // axios 拦截器已弹出错误
  } finally {
    healingPatchApplying.value = false
  }
}

const safeRunError = computed(() => redactSensitiveText(run.value?.error_message))

function safeStepError(step: RunStepItem | null | undefined): string {
  return redactSensitiveText(step?.error_message)
}

function safeStepHealingSuggestion(step: RunStepItem | null | undefined): string {
  return redactSensitiveText(step?.healing_suggestion)
}

function formatJson(data: unknown) {
  return formatRedactedJson(data, true)
}

function formatInlineJson(data: unknown) {
  return formatRedactedJson(data, false)
}

function fallbackCopyToClipboard(text: string): boolean {
  if (typeof document === 'undefined' || !document.body) return false
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.top = '-9999px'
  textarea.style.left = '-9999px'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  try {
    textarea.focus()
    textarea.select()
    return typeof document.execCommand === 'function' && document.execCommand('copy')
  } catch {
    return false
  } finally {
    document.body.removeChild(textarea)
  }
}

async function copyTextToClipboard(text: string, successMessage: string) {
  const safeText = redactSensitiveText(text)
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(safeText)
      message.success(successMessage)
      return
    } catch {
      // Fall back to execCommand on non-HTTPS or restricted clipboard contexts
    }
  }
  if (fallbackCopyToClipboard(safeText)) {
    message.success(successMessage)
    return
  }
  message.error(t('common.action_failed'))
}

async function copyStepPayload(step: RunStepItem, section: 'request' | 'response' | 'all') {
  const payload = buildRedactedStepClipboardText(step, section)
  await copyTextToClipboard(payload, t('common.copied'))
}

function computeExpandedKeys(stepList: RunStepItem[]) {
  return computeExpandedStepKeys(stepList)
}

function errorMessage(error: unknown, fallback = '') {
  if (typeof error === 'string') return error
  if (error instanceof Error) return error.message
  return fallback
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value)
}

function openInternalDefect() {
  if (!run.value) return
  const currentRunId = runId.value
  defectForm.title = `[用例失败] ${caseDisplayName.value || '用例'} (Run #${currentRunId})`
  defectForm.severity = 'major'
  defectForm.priority = 'P1'
  const stepErrs = failedOrErrorSteps.value
    .map((s) => `• 步骤 ${Number(s.step_index) + 1} (${s.name}): ${safeStepError(s) || '执行异常'}`)
    .join('\n')
  defectForm.description = [
    `【关联用例】: ${caseDisplayName.value || '-'} (ID: ${run.value.case_id})`,
    `【执行记录】: Case Run #${currentRunId}`,
    `【触发环境】: ${run.value.environment || '默认'}`,
    `【错误信息】: ${safeRunError.value || safeStepError(failedOrErrorSteps.value[0]) || '未捕获显式错误'}`,
    `【失败步骤明细】:\n${stepErrs || '-'}`,
  ].join('\n')
  defectModalVisible.value = true
}

const triageModalVisible = ref(false)
const triageSubmitting = ref(false)
const triageForm = reactive<{ category: RunTriageCategory; note: string }>({
  category: 'unconfirmed',
  note: '',
})

const triageInfo = computed<RunTriageInfo | null>(() => {
  const triage = run.value?.result_summary?.triage
  if (triage && typeof triage === 'object' && 'category' in triage) {
    return triage as RunTriageInfo
  }
  return null
})

function triageColor(cat?: string) {
  switch (cat) {
    case 'biz_bug': return 'red'
    case 'env_issue': return 'orange'
    case 'script_bug': return 'purple'
    case 'data_issue': return 'gold'
    case 'false_positive': return 'default'
    case 'unconfirmed': return 'blue'
    default: return 'blue'
  }
}

function openTriageModal() {
  if (triageInfo.value) {
    triageForm.category = triageInfo.value.category
    triageForm.note = triageInfo.value.note || ''
  } else {
    triageForm.category = (run.value?.status === 'failed' || run.value?.status === 'error') ? 'biz_bug' : 'unconfirmed'
    triageForm.note = ''
  }
  triageModalVisible.value = true
}

function closeTriageModal() {
  triageModalVisible.value = false
}

async function handleTriageSubmit() {
  triageSubmitting.value = true
  try {
    const updated = await runApi.updateTriage(runId.value, {
      category: triageForm.category,
      note: triageForm.note.trim() || undefined,
    })
    run.value = updated
    message.success(t('run.triage_success'))
    closeTriageModal()
  } catch (err: any) {
    message.error(extractApiError(err, t('common.action_failed', '操作失败')))
  } finally {
    triageSubmitting.value = false
  }
}

const defectModalVisible = ref(false)
const defectSubmitting = ref(false)
const defectForm = reactive({
  title: '',
  severity: 'major',
  priority: 'P1',
  description: '',
})

function closeDefectModal() {
  defectModalVisible.value = false
}

async function handleDefectSubmit() {
  if (!defectForm.title.trim()) {
    message.warning(t('defect.title_required', '缺陷标题不能为空'))
    return
  }
  defectSubmitting.value = true
  try {
    const res = await defectApi.createFromRun('case', runId.value, {
      title: defectForm.title.trim(),
      severity: defectForm.severity as any,
      priority: defectForm.priority as any,
      description: defectForm.description.trim() || undefined,
    })
    message.success(t('run.defect_created_success', { id: res.defect.id, title: res.defect.title }))
    closeDefectModal()
    await loadInternalDefects()
  } catch (err: any) {
    message.error(extractApiError(err, t('common.action_failed', '操作失败')))
  } finally {
    defectSubmitting.value = false
  }
}

async function loadInternalDefects() {
  const targetId = runId.value
  try {
    const result = await defectApi.list({ run_type: 'case', run_id: targetId, page: 1, page_size: 20 })
    if (runId.value === targetId) internalDefects.value = result.items
  } catch {
    if (runId.value === targetId) internalDefects.value = []
  }
}

// a-collapse 的 Key 是 string | number；本面板 key 恒为步骤序号 number
function onCollapseChange(keys: string | number | (string | number)[]) {
  expandedKeys.value = (Array.isArray(keys) ? keys : [keys]).map(Number)
}

function expandAllSteps() {
  expandedKeys.value = steps.value.map((step) => step.step_index)
}

function collapseAllSteps() {
  expandedKeys.value = []
}

function focusStep(stepIndex: number) {
  if (!expandedKeys.value.includes(stepIndex)) {
    expandedKeys.value = [...expandedKeys.value, stepIndex]
  }
  requestAnimationFrame(() => {
    document.querySelector(`[data-run-step="${stepIndex}"]`)?.scrollIntoView({
      behavior: 'smooth',
      block: 'start',
    })
  })
}

function focusFirstProblemStep() {
  const step = failedOrErrorSteps.value[0]
  if (step) focusStep(step.step_index)
}

function focusFirstScreenshotStep() {
  const step = steps.value.find(item => item.screenshot_url)
  if (step) focusStep(step.step_index)
}

function focusHealing() {
  const healingEl = document.querySelector('.failure-diagnosis-card') ?? document.querySelector('.run-healing-card') ?? document.querySelector('[data-run-healing="step"]')
  if (healingEl) {
    healingEl.scrollIntoView({ behavior: 'smooth', block: 'start' })
    return
  }
  focusFirstProblemStep()
}

async function handleStopRun() {
  const seq = loadRunSeq
  stoppingRun.value = true
  try {
    const data = await runApi.stop(runId.value)
    if (runDetailUnmounted || seq !== loadRunSeq) return
    if (run.value && data?.status) run.value.status = data.status
    message.success(t('run.msg.stop_requested'))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('run.msg.stop_failed')))
  } finally {
    stoppingRun.value = false
  }
}

async function handleExportHtml() {
  const targetId = runId.value
  exportingHtml.value = true
  try {
    const blob = await runApi.exportHtml(targetId)
    downloadBlob(blob, `run-${targetId}-report.html`)
  } catch (e: unknown) {
    const messageText = e instanceof Error ? e.message : ''
    message.error(messageText || t('run.msg.export_html_failed'))
  } finally {
    exportingHtml.value = false
  }
}

async function handleExportPdf() {
  const targetId = runId.value
  exportingPdf.value = true
  try {
    const blob = await runApi.exportPdf(targetId)
    downloadBlob(blob, `run-${targetId}-report.pdf`)
  } catch (e: unknown) {
    message.error(errorMessage(e, t('run.msg.export_pdf_failed')))
  } finally {
    exportingPdf.value = false
  }
}

async function handleExportJunit() {
  const targetId = runId.value
  exportingJunit.value = true
  try {
    const blob = await runApi.exportJunit(targetId)
    downloadBlob(blob, `run-${targetId}-junit.xml`)
  } catch (e: unknown) {
    message.error(errorMessage(e, t('run.msg.export_junit_failed')))
  } finally {
    exportingJunit.value = false
  }
}

// ── 创建缺陷 ───────────────────────────────────────────
const failedSteps = computed(() =>
  steps.value.filter(s => s.status === 'failed' || s.status === 'error'),
)

const caseDisplayName = computed(() => {
  if (!run.value) return ''
  return run.value.case_name || run.value.case?.name || `Case-${run.value.case_id}`
})

const bugInfo = computed<BugLinkInfo | null>(() => {
  const info = run.value?.result_summary?.bug
  return info && typeof info === 'object' ? info as BugLinkInfo : null
})

const safeBugUrl = computed(() => safeExternalHttpUrl(bugInfo.value?.bug_url))

function resolveMediaUrl(rawUrl: string | null | undefined): string {
  if (!rawUrl) return ''
  const trimmed = rawUrl.trim()
  if (!trimmed) return ''
  const match = trimmed.match(/^https?:\/\/(?:127\.0\.0\.1|localhost):29000\/atp\/([^?]+)/)
  if (match) {
    return `/api/v1/storage/media/${match[1]}`
  }
  if (trimmed.startsWith('/') && !trimmed.startsWith('//') && !trimmed.startsWith('/\\')) {
    return trimmed
  }
  return safeExternalHttpUrl(trimmed)
}

const videoUrl = computed(() => {
  const summary = run.value?.result_summary
  if (!summary) return ''
  const direct = summary.video_url
  if (typeof direct === 'string' && direct) return resolveMediaUrl(direct)
  const artifacts = summary.android_artifacts
  if (artifacts && typeof artifacts === 'object' && !Array.isArray(artifacts)) {
    const recording = (artifacts as Record<string, unknown>).screen_recording
    if (typeof recording === 'string' && recording) return resolveMediaUrl(recording)
  }
  return ''
})

const videoError = computed(() => {
  const artifacts = run.value?.result_summary?.android_artifacts
  if (!artifacts || typeof artifacts !== 'object' || Array.isArray(artifacts)) return ''
  const error = (artifacts as Record<string, unknown>).screen_recording_error
  return typeof error === 'string' ? redactSensitiveText(error) : ''
})

const gifUrl = computed(() => {
  const summary = run.value?.result_summary
  return typeof summary?.gif_url === 'string' && summary.gif_url ? resolveMediaUrl(summary.gif_url) : ''
})

const hasStepScreenshots = computed(() => {
  return steps.value.some((s) => typeof s.screenshot_url === 'string' && s.screenshot_url)
})

const playbackTab = ref<'gif' | 'video'>('gif')

watch([videoUrl, gifUrl], ([hasVideo, hasGif]) => {
  if (hasGif) {
    playbackTab.value = 'gif'
  } else if (hasVideo) {
    playbackTab.value = 'video'
  }
}, { immediate: true })

const generatingGif = ref(false)
async function handleGenerateGif() {
  if (!run.value?.id) return
  generatingGif.value = true
  try {
    const updated = await runApi.generateGif(run.value.id)
    run.value = updated
    message.success(t('run.labels.gif_generate_success'))
  } catch (err: any) {
    message.error(err?.response?.data?.detail || err?.message || t('run.labels.gif_generate_failed'))
  } finally {
    generatingGif.value = false
  }
}

function copyGifUrl() {
  if (!gifUrl.value) return
  void copyTextToClipboard(gifUrl.value, t('run.labels.gif_copied'))
}

const runHealing = computed<RunHealingPayload | null>(() =>
  normalizeRunHealing(run.value?.result_summary?.healing),
)

const isCleanPassedRun = computed(() =>
  Boolean(
    run.value
    && run.value.status === 'passed'
    && failedOrErrorSteps.value.length === 0
    && !safeRunError.value
    && !failureDiagnosis.value
    && !runHealing.value,
  ),
)

const diagnosisStatusText = computed(() => {
  if (runHealing.value?.status) return healingStatusLabel(runHealing.value.status)
  const stepDiagnosis = steps.value.find(step => step.healing_status)?.healing_status
  return stepDiagnosis ? healingStatusLabel(stepDiagnosis) : t('run.investigation.no_ai_diagnosis')
})

const bugPreviewTitle = computed(() => {
  if (!run.value) return ''
  let title = `[ATP] ${caseDisplayName.value}`
  if (bugStepIndex.value !== undefined) {
    const step = steps.value.find((s) => s.step_index === bugStepIndex.value)
    if (step?.name) title += ` - ${step.name}`
  }
  title += ` ${t('run.bug.title_suffix')}`
  return title
})

const bugModalTitle = computed(() => bugMode.value === 'create' ? t('run.create_bug') : t('run.bug.link_existing'))
const bugModalOkText = computed(() => bugMode.value === 'create' ? t('common.create') : t('run.bug.link_existing'))

const bugPreviewDesc = computed(() => {
  if (!run.value) return ''
  const lines: string[] = [
    t('run.bug.desc_from', { id: run.value.id }),
    t('run.bug.desc_case', { name: caseDisplayName.value }),
    t('run.bug.desc_env', { environment: run.value.environment || '-' }),
  ]
  if (bugStepIndex.value !== undefined) {
    const step = steps.value.find((s) => s.step_index === bugStepIndex.value)
    if (step) {
      lines.push(t('run.bug.desc_failed_step', { index: step.step_index + 1, name: step.name }))
      const safeErr = safeStepError(step)
      if (safeErr) {
        lines.push(`\n${t('run.bug.desc_error')}\n${truncateText(safeErr, 500)}`)
      }
    }
  } else if (safeRunError.value) {
    lines.push(`\n${t('run.bug.desc_error')}\n${truncateText(safeRunError.value, 500)}`)
  }
  return lines.join('\n')
})

async function openBugModal() {
  if (!canCreateBug.value) {
    return
  }

  bugTrackerId.value = undefined
  bugMode.value = 'create'
  bugStepIndex.value = failedSteps.value.length > 0 ? failedSteps.value[0].step_index : undefined
  linkedBugId.value = ''
  linkedBugUrl.value = ''
  linkedBugTitle.value = ''
  linkedBugStatus.value = 'open'
  bugModalOpen.value = true

  bugTrackerLoading.value = true
  try {
    const trackers = await bugTrackerApi.list({ project_id: run.value?.project_id })
    bugTrackerOptions.value = trackers
      .filter((t: BugTrackerItem) => t.is_enabled)
      .map((t: BugTrackerItem) => ({
        label: `${t.name} (${trackerTypeLabel(t.tracker_type)})`,
        value: t.id,
      }))
  } catch {
    bugTrackerOptions.value = []
  } finally {
    bugTrackerLoading.value = false
  }
}

async function confirmCreateBug() {
  if (!bugTrackerId.value) { message.warning(t('run.msg.select_tracker')); return }
  if (bugMode.value === 'link') {
    await confirmLinkBug()
    return
  }
  bugCreating.value = true
  try {
    const payload: { tracker_id: number; step_index?: number } = { tracker_id: bugTrackerId.value }
    if (bugStepIndex.value !== undefined) {
      payload.step_index = bugStepIndex.value
    }
    const result = await bugTrackerApi.createBug(runId.value, payload)
    // 更新本地数据以展示缺陷链接
    if (run.value) {
      run.value.result_summary = {
        ...(run.value.result_summary || {}),
        bug: {
          ...(bugInfo.value || {}),
          bug_id: result.bug_id,
          bug_url: result.bug_url,
          title: result.title || bugPreviewTitle.value,
          duplicate_of: result.duplicate_of ?? null,
          attachment_uploaded: result.attachment_uploaded ?? false,
        },
      }
    }
    if (result.duplicate_of) {
      message.warning(t('run.msg.duplicate_bug', { id: result.duplicate_of }))
    } else if (result.attachment_uploaded) {
      message.success(t('run.msg.bug_created_with_attachment', { id: result.bug_id }))
    } else {
      message.success(t('run.msg.bug_created', { id: result.bug_id }))
    }
    bugModalOpen.value = false
    const safeBugTarget = safeExternalHttpUrl(result.bug_url)
    if (safeBugTarget) {
      window.open(safeBugTarget, '_blank', 'noopener,noreferrer')
    }
  } catch (e: unknown) {
    const msg = errorMessage(e)
    // 双语 fallback：兼容后端返回中文/英文错误消息；待后端切到 error_code 后可清理
    if (msg.includes('401') || msg.includes('认证') || msg.includes('Unauthorized')) {
      message.error(t('run.msg.bug_auth_failed'))
    } else if (msg.includes('timeout') || msg.includes('ETIMEDOUT') || msg.includes('超时')) {
      message.error(t('run.msg.bug_timeout'))
    } else if (msg.includes('404') || msg.includes('不存在')) {
      message.error(t('run.msg.bug_project_missing'))
    } else {
      message.error(msg || t('run.msg.create_bug_failed'))
    }
  } finally {
    bugCreating.value = false
  }
}

function trackerTypeLabel(type: string) {
  return { jira: 'Jira', github: 'GitHub Issues', gitlab: 'GitLab Issues', zentao: 'Zentao' }[type] ?? type
}

async function confirmLinkBug() {
  const bugId = linkedBugId.value.trim()
  if (!bugId) {
    message.warning(t('run.msg.enter_bug_id'))
    return
  }
  bugCreating.value = true
  try {
    const result = await bugTrackerApi.linkBug(runId.value, {
      tracker_id: bugTrackerId.value as number,
      bug_id: bugId,
      bug_url: linkedBugUrl.value.trim() || undefined,
      title: linkedBugTitle.value.trim() || undefined,
      status: linkedBugStatus.value.trim() || undefined,
    })
    if (run.value) {
      run.value.result_summary = {
        ...(run.value.result_summary || {}),
        bug: {
          ...(bugInfo.value || {}),
          bug_id: result.bug_id,
          bug_url: result.bug_url || linkedBugUrl.value.trim(),
          title: linkedBugTitle.value.trim() || result.bug_id,
          status: result.status,
          linked_manually: true,
        },
      }
    }
    message.success(t('run.msg.bug_linked', { id: result.bug_id }))
    bugModalOpen.value = false
  } catch (e: unknown) {
    message.error(errorMessage(e) || t('run.msg.link_bug_failed'))
  } finally {
    bugCreating.value = false
  }
}

async function refreshBugStatus() {
  if (!run.value?.result_summary?.bug) return
  const targetId = runId.value
  bugStatusRefreshing.value = true
  try {
    const result = await bugTrackerApi.getBugStatus(targetId)
    if (runId.value !== targetId || !run.value) return
    run.value.result_summary = {
      ...(run.value.result_summary || {}),
      bug: {
        ...(bugInfo.value || {}),
        status: result.status,
        bug_url: result.bug_url || bugInfo.value?.bug_url,
      },
    }
    message.success(t('run.msg.bug_status_refreshed', { status: result.status }))
  } catch (e: unknown) {
    const messageText = e instanceof Error ? e.message : typeof e === 'string' ? e : ''
    message.error(messageText || t('run.msg.refresh_bug_status_failed'))
  } finally {
    bugStatusRefreshing.value = false
  }
}

function compareRunSteps(a: RunStepItem, b: RunStepItem) {
  return a.step_index - b.step_index || (a.id ?? 0) - (b.id ?? 0)
}

function orderedRunDetail(data: RunDetailItem) {
  return { ...data, steps: [...(data.steps ?? [])].sort(compareRunSteps) }
}

async function refreshRunDetail() {
  const targetId = runId.value
  const seq = loadRunSeq
  if (runDetailUnmounted) return
  try {
    const data = await runApi.get(targetId) as RunDetailItem
    if (runDetailUnmounted || seq !== loadRunSeq || targetId !== runId.value) return
    // 停止请求或完成事件可能先于旧的运行中响应返回，不能覆盖终态。
    if (!isRunning.value && (data.status === 'pending' || data.status === 'running')) return
    const firstSteps = !steps.value.length
    run.value = orderedRunDetail(data)
    steps.value = run.value.steps
    if (firstSteps || !isRunning.value) expandedKeys.value = computeExpandedKeys(steps.value)
  } catch {
    // 保留 WebSocket 已推送的状态，详情刷新失败不影响当前结果展示。
  }
}

function applyWsMessage(msg: WsMessage) {
  if (runDetailUnmounted) return
  if (msg.type === 'run_status') {
    if (run.value && msg.status) run.value.status = msg.status
    return
  }

  if (msg.type === 'step_result' && msg.step) {
    const idx = steps.value.findIndex(s => s.step_index === msg.step!.step_index)
    if (idx >= 0) {
      steps.value[idx] = { ...steps.value[idx], ...msg.step }
    } else {
      steps.value.push(msg.step)
      steps.value.sort(compareRunSteps)
    }
    expandedKeys.value = computeExpandedKeys(steps.value)
    return
  }

  if (msg.type === 'healing_suggestion' && msg.step_index != null) {
    const idx = steps.value.findIndex(s => s.step_index === msg.step_index)
    if (idx >= 0) {
      steps.value[idx] = {
        ...steps.value[idx],
        healing_status: msg.status,
        healing_suggestion: msg.suggestion ?? null,
        healing_cache_hit: msg.cache_hit ?? false,
      }
    }
    return
  }

  if (msg.type === 'run_healing_suggestion' && run.value) {
    run.value.result_summary = {
      ...(run.value.result_summary || {}),
      healing: {
        status: msg.status,
        suggestion: msg.suggestion ?? null,
        at: new Date().toISOString(),
        cache_hit: msg.cache_hit ?? false,
      },
    }
    return
  }

  if (msg.type === 'completed') {
    if (run.value) {
      if (msg.status) run.value.status = msg.status
      if (msg.duration_ms != null) run.value.duration_ms = msg.duration_ms
      if (msg.video_url) {
        run.value.result_summary = {
          ...(run.value.result_summary || {}),
          video_url: msg.video_url,
        }
      }
    }
    wsHandle?.close()
    void refreshRunDetail()
  }
}

let runDetailUnmounted = false
let loadRunSeq = 0

async function loadCurrentRun() {
  const seq = ++loadRunSeq
  const targetId = runId.value
  runPolling.stop()
  wsHandle?.close()
  wsHandle = null
  run.value = null
  steps.value = []
  internalDefects.value = []
  projectRole.value = undefined
  projectArchived.value = false
  expandedKeys.value = []
  investigationExpanded.value = false

  if (!Number.isFinite(targetId) || targetId <= 0) {
    loadError.value = t('run.load_failed')
    loading.value = false
    return
  }

  loading.value = true
  loadError.value = null
  try {
    const data = await runApi.get(targetId) as RunDetailItem
    if (runDetailUnmounted || seq !== loadRunSeq) return
    run.value = orderedRunDetail(data)
    steps.value = run.value.steps
    expandedKeys.value = computeExpandedKeys(steps.value)
    await loadProjectRole(data, seq)
    if (runDetailUnmounted || seq !== loadRunSeq) return
    await loadInternalDefects()
  } catch (err: unknown) {
    if (runDetailUnmounted || seq !== loadRunSeq) return
    run.value = null
    loadError.value = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      || (err instanceof Error && err.message ? err.message : '')
      || t('run.load_failed')
  } finally {
    if (seq === loadRunSeq) {
      loading.value = false
    }
  }

  if (runDetailUnmounted || seq !== loadRunSeq) return

  if (isRunning.value) {
    if (isClientMode.value) {
      // 桌面网关提供带本地令牌的 HTTP 代理，没有 /ws/runs 转发。
      runPolling.start()
    } else {
      wsHandle = createRunWebSocket(targetId, applyWsMessage, async () => {
        if (runDetailUnmounted || seq !== loadRunSeq || !isRunning.value) return
        await refreshRunDetail()
        if (!runDetailUnmounted && seq === loadRunSeq && isRunning.value) runPolling.start()
      })
    }
  }

  if (run.value?.result_summary?.bug) {
    void refreshBugStatus()
  }
}

onMounted(async () => {
  runDetailUnmounted = false
  // Jaeger 跳转链接是 best-effort，配置缺失或接口失败都不影响详情页主流程
  try {
    const cfg = await tracingApi.getConfig()
    if (runDetailUnmounted) return
    jaegerUiUrl.value = cfg.jaeger_ui_url || ''
  } catch {
    if (runDetailUnmounted) return
    jaegerUiUrl.value = ''
  }
  await loadCurrentRun()
})

watch(
  () => route.params.runId,
  (nextVal, prevVal) => {
    if (nextVal !== prevVal && !runDetailUnmounted) {
      void loadCurrentRun()
    }
  },
)

onUnmounted(() => {
  runDetailUnmounted = true
  loadRunSeq += 1
  wsHandle?.close()
  wsHandle = null
})

const traceDrawerOpen = ref(false)
const traceLoading = ref(false)
const traceDetail = ref<TraceDetailItem | null>(null)

async function openTraceDrawer() {
  const tid = run.value?.trace_id
  if (!tid) return
  traceDrawerOpen.value = true
  traceLoading.value = true
  traceDetail.value = null
  try {
    traceDetail.value = await tracingApi.getTrace(tid)
  } catch (error: unknown) {
    message.error(errorMessage(error, t('run.trace_drawer.load_failed')))
  } finally {
    traceLoading.value = false
  }
}

interface FlattenedSpanRow {
  span: DistributedSpanItem
  depth: number
}

function flattenDistributedSpans(spans: DistributedSpanItem[] | undefined, depth = 0): FlattenedSpanRow[] {
  if (!Array.isArray(spans) || !spans.length) return []
  const rows: FlattenedSpanRow[] = []
  for (const span of spans) {
    rows.push({ span, depth })
    if (Array.isArray(span.children) && span.children.length) {
      rows.push(...flattenDistributedSpans(span.children, depth + 1))
    }
  }
  return rows
}

const flattenedTraceSpans = computed(() => flattenDistributedSpans(traceDetail.value?.distributed_trace?.spans))

function stepOutcomeMeta(step: RunStepItem): {
  strategy?: string
  ignored_failure?: boolean
  synthetic_skip?: boolean
  skip_reason?: string
  error_code?: string
  suggestion?: string
} | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  const outcome = rd?.outcome
  if (outcome && typeof outcome === 'object') {
    return outcome as {
      strategy?: string
      ignored_failure?: boolean
      synthetic_skip?: boolean
      skip_reason?: string
      error_code?: string
      suggestion?: string
    }
  }
  return null
}

function stepRetryMeta(step: RunStepItem): { attempts: number; retried: boolean; history?: Array<Record<string, unknown>> } | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  const retry = rd?.retry
  if (retry && typeof retry === 'object') {
    return retry as { attempts: number; retried: boolean; history?: Array<Record<string, unknown>> }
  }
  return null
}

function stepImageMatchMeta(step: RunStepItem): { status?: string; assertion_passed?: boolean; error_code?: string } | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  const im = rd?.image_match
  if (im && typeof im === 'object') {
    return im as { status?: string; assertion_passed?: boolean; error_code?: string }
  }
  return null
}

function stepVerificationStatus(step: RunStepItem): string | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  return typeof rd?.verification_status === 'string' ? rd.verification_status : null
}

function spanBarStyle(span: DistributedSpanItem, totalDurationMs: number) {
  const total = totalDurationMs > 0 ? totalDurationMs : 1
  const left = Math.max(0, Math.min(98, (span.start_time_offset_ms / total) * 100))
  const width = Math.max(2, Math.min(100 - left, (span.duration_ms / total) * 100))
  return { left: `${left}%`, width: `${width}%` }
}
</script>

<style scoped>
.run-overview {
  padding: 18px 0 10px;
  border-block: 1px solid var(--c-border);
  margin-bottom: 20px;
}
.run-overview :deep(.ant-descriptions-item-label) { color: var(--c-text-secondary); }
.run-overview :deep(.ant-descriptions-item-content) { overflow-wrap: anywhere; flex-wrap: wrap; }
.run-overview code { font: 12px var(--font-mono); }
.trace-section {
  margin-bottom: 18px;
}
.trace-section h4 {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 600;
}
.trace-group {
  margin-bottom: 10px;
}
.trace-group-title {
  margin-bottom: 4px;
  font-size: 12px;
  color: var(--c-text-secondary);
}
.trace-waterfall-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.trace-span-row {
  padding: 8px 10px;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  background: var(--c-bg-subtle);
}
.trace-span-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 12px;
}
.trace-span-op {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.trace-span-dur {
  color: var(--c-text-secondary);
  font-family: var(--font-mono);
}
.trace-span-track {
  position: relative;
  height: 8px;
  border-radius: 4px;
  background: var(--c-border-subtle);
  overflow: hidden;
}
.trace-span-bar {
  position: absolute;
  top: 0;
  bottom: 0;
  border-radius: 4px;
  background: var(--c-primary);
}
.trace-span-bar.is-error {
  background: var(--c-error);
}
.investigation-compact-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: var(--space-4);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}
.investigation-compact-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}
.investigation-compact-meta {
  color: var(--c-text-secondary);
  font-size: 12px;
}
.compact-link-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--c-primary);
  font-size: 12px;
  cursor: pointer;
}
.compact-link-btn:hover {
  text-decoration: underline;
}
.investigation-panel { margin-bottom: 24px; }
.investigation-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.section-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--c-text);
}
.section-subtitle {
  margin-top: 2px;
  color: var(--c-text-secondary);
  font-size: 12px;
}
.investigation-metrics { margin-bottom: 16px; }
.investigation-card {
  width: 100%;
  padding: 10px 0;
  text-align: left;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--c-border);
  cursor: pointer;
}
.investigation-card:hover { border-color: var(--c-primary); }
.investigation-card.is-disabled { cursor: default; opacity: 0.65; pointer-events: none; }
.investigation-card-body { display: flex; flex-direction: column-reverse; gap: 4px; }
.investigation-value {
  color: var(--c-text);
  font-size: 20px;
  font-weight: 600;
  line-height: 1.35;
  overflow-wrap: anywhere;
}
.investigation-card:hover .investigation-value { color: var(--c-primary); }
.investigation-label { color: var(--c-text-secondary); font-size: 12px; }
.investigation-block {
  height: 100%;
  min-height: 140px;
  padding: 12px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  background: var(--c-bg-subtle);
}
.block-title {
  margin-bottom: 8px;
  color: var(--c-text);
  font-weight: 600;
}
.error-snippet {
  max-height: 160px;
  margin: 0;
  overflow: auto;
  color: var(--c-text-secondary);
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.failure-diagnosis-card {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  background: var(--c-bg-subtle);
}
.failure-diagnosis-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.failure-diagnosis-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  color: var(--c-text-secondary);
  font-size: 12px;
}
.failure-diagnosis-text {
  margin: 10px 0 0;
  color: var(--c-text);
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}
.repair-suggestion-list {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.repair-suggestion-title {
  color: var(--c-text);
  font-weight: 600;
}
.repair-suggestion-item {
  padding: 10px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  background: var(--c-bg-elevated);
}
.repair-suggestion-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--c-text);
  font-weight: 600;
}
.repair-suggestion-body {
  margin-top: 6px;
  color: var(--c-text);
  line-height: 1.6;
}
.repair-suggestion-meta {
  margin-top: 6px;
  color: var(--c-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.problem-step-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.problem-step-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  background: var(--c-bg-elevated);
  cursor: pointer;
  text-align: left;
}
.problem-step-item:hover {
  border-color: var(--c-primary);
}
.problem-step-title {
  min-width: 0;
  overflow: hidden;
  color: var(--c-text);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.device-matrix-summary {
  margin-bottom: 24px;
  padding: 16px;
  border: 1px solid var(--c-border);
  border-radius: 10px;
  background: var(--c-bg-elevated);
}
.device-matrix-summary-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}
.device-matrix-table-wrap {
  overflow-x: auto;
}
.device-matrix-table {
  width: 100%;
  border-collapse: collapse;
  color: var(--c-text);
  font-size: 13px;
}
.device-matrix-table th,
.device-matrix-table td {
  padding: 9px 10px;
  border-top: 1px solid var(--c-border);
  text-align: left;
  vertical-align: top;
}
.device-matrix-table th {
  color: var(--c-text-secondary);
  font-weight: 600;
}
.device-matrix-error {
  max-width: 420px;
  color: var(--c-text-secondary);
  word-break: break-word;
}
.steps-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: 12px;
}
.steps-header-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.steps-summary {
  color: var(--c-text-tertiary);
  font-size: 13px;
  margin-left: var(--space-3);
  display: flex;
  gap: var(--space-3);
}
.stat-passed { color: var(--c-success); font-weight: 500; }
.stat-failed { color: var(--c-error); font-weight: 500; }
.stat-error { color: var(--c-warning); font-weight: 500; }
.stat-skipped { color: var(--c-text-tertiary); font-weight: 500; }

/* 步骤进度条 */
.steps-progress {
  display: flex;
  height: 8px;
  border-radius: var(--radius-xs);
  overflow: hidden;
  margin-bottom: var(--space-4);
  gap: 2px;
}
.progress-segment {
  min-width: 4px;
  border-radius: 2px;
  transition: opacity 0.15s var(--ease-spring);
}
.progress-segment:hover {
  opacity: 0.75;
}
.segment-passed { background: var(--c-success); }
.segment-failed { background: var(--c-error); }
.segment-error { background: var(--c-warning); }
.segment-running { background: var(--c-primary); }
.segment-pending { background: var(--c-bg-muted); }
.segment-skipped { background: var(--c-border-strong); }

/* 失败/异常步骤高亮 */
.step-failed :deep(.ant-collapse-header) {
  background: var(--c-error-soft);
  border-left: 3px solid var(--c-error);
}
.step-error :deep(.ant-collapse-header) {
  background: var(--c-warning-soft);
  border-left: 3px solid var(--c-warning);
}

.step-panel-header {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}
.step-number {
  font-weight: 600;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  color: var(--c-text-tertiary);
  min-width: 28px;
}
.step-name {
  font-weight: 500;
}
.step-duration {
  color: var(--c-text-tertiary);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
}

/* 截图区域 */
.screenshot-section {
  margin-bottom: var(--space-3);
}
.step-screenshot {
  border-radius: var(--radius-sm);
  border: 1px solid var(--c-border);
  cursor: pointer;
}

/* 录像播放 */
.video-section {
  margin-bottom: var(--space-4);
}
.video-player {
  width: 100%;
  max-width: 800px;
  border-radius: var(--radius-md);
  background: var(--c-bezel);
}
.video-error {
  max-width: 800px;
  padding: 10px 12px;
  color: var(--c-warning);
  background: var(--c-warning-soft);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
}

.panel-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  margin-bottom: 6px;
}
.panel-label {
  font-weight: 600;
  color: var(--c-text-secondary);
}
.code-block {
  background: var(--c-bg-subtle);
  padding: 10px 12px;
  border-radius: 6px;
  overflow-x: auto;
  font-size: 12px;
  font-family: var(--font-mono);
  max-height: 320px;
  overflow-y: auto;
  white-space: pre-wrap;
  word-break: break-all;
  margin: 0;
}

/* 缺陷预览 */
.bug-preview-label {
  font-weight: 600;
  color: var(--c-text-secondary);
  font-size: 13px;
  margin-bottom: 4px;
}
.bug-preview-value {
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  padding: 8px 12px;
  font-size: 13px;
  color: var(--c-text);
}
.bug-preview-desc {
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 200px;
  overflow-y: auto;
  margin: 0;
}

.healing-panel :deep(.ant-collapse-header) {
  padding: 6px 0 !important;
  font-size: 13px;
}

.healing-title {
  display: inline-flex;
  align-items: center;
  color: var(--c-primary);
  font-weight: 500;
}

.healing-pending {
  color: var(--c-primary);
  font-size: 13px;
}

.healing-text {
  margin: 0;
  padding: 10px 14px;
  background: var(--c-bg-subtle);
  border-left: 3px solid var(--c-primary);
  border-radius: 0 6px 6px 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--c-text);
  word-break: break-word;
}
.healing-text :deep(p) {
  margin: 0 0 8px 0;
}
.healing-text :deep(p:last-child) {
  margin-bottom: 0;
}
.healing-text :deep(code) {
  background: var(--c-bg-muted);
  padding: 2px 5px;
  border-radius: 4px;
  font-family: var(--font-mono);
  font-size: 12px;
}
.healing-text :deep(strong) {
  font-weight: 600;
  color: var(--c-text);
}

.healing-feedback-row {
  margin-top: 8px;
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}

.feedback-thanks {
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.run-healing-card {
  margin: 12px 0;
}

.healing-patch-section {
  margin-top: 12px;
}

.healing-patch-reasons {
  margin: 0;
  padding: 8px 12px 8px 28px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  font-size: 13px;
  color: var(--c-text);
}
@media (max-width: 768px) {
  .investigation-header {
    align-items: flex-start;
    flex-direction: column;
  }
}

.gif-player-card {
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md, 8px);
  background: var(--c-bg-elevated);
  padding: 12px;
  overflow: hidden;
}
.gif-actions-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}
.gif-badge {
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-secondary);
}
.gif-image-container {
  display: flex;
  justify-content: center;
  background: var(--c-bezel);
  border-radius: var(--radius-sm, 4px);
  overflow: hidden;
  max-height: 520px;
}
.gif-player-img {
  max-width: 100%;
  max-height: 520px;
  object-fit: contain;
}
.gif-placeholder {
  padding: 12px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border-subtle);
  border-radius: var(--radius-md, 8px);
  font-size: 12px;
  color: var(--c-text-secondary);
  text-align: center;
}
</style>

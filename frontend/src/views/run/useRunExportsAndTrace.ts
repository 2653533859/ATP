import { computed, ref, type ComputedRef, type Ref } from 'vue'
import { message } from 'ant-design-vue'
import { runApi, tracingApi, type RunDetailItem, type TraceDetailItem } from '@/api'
import { downloadBlob } from '@/utils/download'
import { errorMessage, flattenDistributedSpans } from './runDetailHelpers'

interface UseRunExportsAndTraceOptions {
  runId: ComputedRef<number>
  run: Ref<RunDetailItem | null>
  gifUrl: ComputedRef<string>
  t: (key: string) => string
  copyTextToClipboard: (text: string, successMessage: string) => Promise<void>
}

export function useRunExportsAndTrace({
  runId,
  run,
  gifUrl,
  t,
  copyTextToClipboard,
}: UseRunExportsAndTraceOptions) {
  const exportingHtml = ref(false)
  const exportingPdf = ref(false)
  const exportingJunit = ref(false)
  const isExporting = computed(() => exportingHtml.value || exportingPdf.value || exportingJunit.value)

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

  const flattenedTraceSpans = computed(() => flattenDistributedSpans(traceDetail.value?.distributed_trace?.spans))

  return {
    exportingHtml,
    exportingPdf,
    exportingJunit,
    isExporting,
    handleExportHtml,
    handleExportPdf,
    handleExportJunit,
    generatingGif,
    handleGenerateGif,
    copyGifUrl,
    traceDrawerOpen,
    traceLoading,
    traceDetail,
    openTraceDrawer,
    flattenedTraceSpans,
  }
}

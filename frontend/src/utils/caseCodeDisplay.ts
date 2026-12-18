import { formatLocalDateTime } from './dateTime'

const NAIVE_ISO_DATETIME_RE = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?$/
const STANDARD_CASE_CODE_RE =
  /-(API|WEB|APP|ANDROID|IOS|GQL|GRAPHQL|WS|WEBSOCKET|GRPC|PERF|SPECIAL|CASE)-(\d+)$/i

export interface DateTimeLines {
  date: string
  time: string
  full: string
}

/**
 * 提取标准用例编号中的类型与保留前导零的序号（如 `PROJ-MOD-API-0005` -> `API-0005`）；
 * 非标准长编号仅做中间省略并保留首部与尾部区分字符。
 */
export function formatShortCaseCode(rawCode?: string | null): string {
  const code = typeof rawCode === 'string' ? rawCode.trim() : ''
  if (!code) return ''
  const matched = STANDARD_CASE_CODE_RE.exec(code)
  if (matched) {
    return `${matched[1].toUpperCase()}-${matched[2]}`
  }
  if (code.length <= 14) return code
  return `${code.slice(0, 4)}…${code.slice(-6)}`
}

/**
 * 将 ISO 或常见时间字符串解析为 UTC 毫秒时间戳；缺失或格式无效返回 null。
 */
export function parseTimestampMs(value?: string | null): number | null {
  if (!value || !value.trim()) return null
  const trimmed = value.trim()
  const normalized = NAIVE_ISO_DATETIME_RE.test(trimmed) ? `${trimmed.replace(' ', 'T')}Z` : trimmed
  const ms = Date.parse(normalized)
  return Number.isNaN(ms) ? null : ms
}

/**
 * 将有效时间戳拆分为本地 `YYYY-MM-DD` 与 `HH:mm:ss` 两行展示；格式无效返回 null。
 */
export function splitDateTimeLines(value?: string | null): DateTimeLines | null {
  const ms = parseTimestampMs(value)
  if (ms === null) return null
  const full = formatLocalDateTime(value, '')
  if (!full || full.length < 19) return null
  return {
    date: full.slice(0, 10),
    time: full.slice(11, 19),
    full,
  }
}

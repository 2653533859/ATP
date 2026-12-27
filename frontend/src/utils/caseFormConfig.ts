// CaseFormDrawer 的可测纯逻辑：编辑态回填时的配置解析，以及保存时的
// body / GraphQL 变量 / WebSocket 消息归一化。表单响应式状态留在组件层。

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function asStringMap(value: unknown): Record<string, string> {
  return isRecord(value) ? { ...(value as Record<string, string>) } : {}
}

/** 用例 config 可能是 { steps: [...] } 或直接就是单步对象；取第一步。 */
export function getFirstStep(config: Record<string, unknown> | undefined): Record<string, unknown> {
  if (!config) return {}
  const steps = config.steps
  if (Array.isArray(steps) && isRecord(steps[0])) {
    return steps[0] as Record<string, unknown>
  }
  return config
}

/** 编辑态回填 form body：对象直接取，字符串尝试 JSON 解析，失败或其它类型给空。 */
export function parseFormBody(rawBody: unknown): Record<string, string> {
  if (isRecord(rawBody)) return asStringMap(rawBody)
  if (typeof rawBody === 'string' && rawBody.trim()) {
    try {
      return asStringMap(JSON.parse(rawBody))
    } catch {
      return {}
    }
  }
  return {}
}

/** 保存时解析请求体：json 且为字符串则尝试解析为对象，none 归一化为 null，其它原样。 */
export function resolveRequestBody(
  bodyType: 'none' | 'json' | 'form' | 'multipart' | 'xml' | 'raw',
  body: unknown,
  formBody: Record<string, string>,
): unknown {
  if (bodyType === 'none') return null
  if (bodyType === 'form') return { ...formBody }
  if (bodyType === 'json' && typeof body === 'string') {
    try {
      return JSON.parse(body)
    } catch {
      return body
    }
  }
  return body
}

/** GraphQL 变量文本 → 对象；空或非法 JSON 归一化为 {}。 */
export function parseGraphqlVariables(variablesText: string): unknown {
  if (!variablesText.trim()) return {}
  try {
    return JSON.parse(variablesText)
  } catch {
    return {}
  }
}

export type ProtocolConfigError =
  | 'graphql_endpoint_required'
  | 'graphql_query_required'
  | 'ws_url_required'
  | 'ws_messages_required'
  | 'grpc_target_required'
  | 'grpc_proto_required'
  | 'grpc_service_required'
  | 'grpc_method_required'

export interface ProtocolConfigInput {
  endpoint?: unknown
  query?: unknown
  url?: unknown
  messages?: unknown
  target?: unknown
  proto_content?: unknown
  service?: unknown
  method?: unknown
}

function hasText(value: unknown): boolean {
  return typeof value === 'string' && value.trim().length > 0
}

/** 协议用例保存前的必填项校验；后端仍会执行同等校验。 */
export function getProtocolConfigError(
  caseType: string,
  config: ProtocolConfigInput,
): ProtocolConfigError | null {
  if (caseType === 'graphql') {
    if (!hasText(config.endpoint)) return 'graphql_endpoint_required'
    if (!hasText(config.query)) return 'graphql_query_required'
  }
  if (caseType === 'websocket') {
    if (!hasText(config.url)) return 'ws_url_required'
    if (!Array.isArray(config.messages) || config.messages.length === 0) return 'ws_messages_required'
  }
  if (caseType === 'grpc') {
    if (!hasText(config.target)) return 'grpc_target_required'
    if (!hasText(config.proto_content)) return 'grpc_proto_required'
    if (!hasText(config.service)) return 'grpc_service_required'
    if (!hasText(config.method)) return 'grpc_method_required'
  }
  return null
}

export interface WsMessageInput {
  action: string
  data?: string
  data_type?: string
  timeout?: number
  assertions?: unknown[]
  extractions?: unknown[]
}

/** WebSocket 消息按 action 归一化为落库形态：send 只留 data/data_type，receive 留 timeout+断言。 */
export function normalizeWsMessage(message: WsMessageInput): Record<string, unknown> {
  if (message.action === 'send') {
    return { action: 'send', data: message.data, data_type: message.data_type }
  }
  if (message.action === 'receive') {
    return {
      action: 'receive',
      timeout: message.timeout,
      assertions: message.assertions,
      extractions: message.extractions,
    }
  }
  return { action: message.action }
}

type Config = Record<string, unknown>

export function cloneCaseConfig<T>(value: T): T {
  // 持久层是 JSON，直接复制响应式表单会保留嵌套对象引用。
  return JSON.parse(JSON.stringify(value))
}

function applyEditedFields(original: Config, initial: Config, current: Config): Config {
  const result = { ...original }
  for (const [key, value] of Object.entries(current)) {
    if (JSON.stringify(value) === JSON.stringify(initial[key])) continue
    // 清空、取消复选框和未触碰过的默认值有不同的保存语义。
    if (value === undefined) delete result[key]
    else result[key] = value
  }
  return result
}

/** 表单只负责其展示且被修改的字段，流水线编辑器则拥有整个步骤列表。 */
export function mergeCaseConfigEdit(
  original: Config,
  initial: Config,
  current: Config,
  mode: 'first' | 'pipeline' | 'ios',
): Config {
  const { steps: before, ...initialFields } = initial
  const { steps: after, ...currentFields } = current
  const result = applyEditedFields(original, initialFields, currentFields)
  // 即使这次只改了描述，也要让旧客户端读到与场景选项一致的复用开关。
  if ('reuse_api_session' in original && typeof currentFields.session_lifecycle === 'string') {
    result.reuse_api_session = currentFields.session_lifecycle === 'reuse'
  }
  if (mode === 'ios' && result.udid !== original.udid) {
    // 路由优先使用数据库 ID，显式改换 UDID 时不能继续指向旧设备。
    delete result.ios_device_id
    delete result.device_id
  }
  if (JSON.stringify(before) === JSON.stringify(after)) return cloneCaseConfig(result)
  if (mode !== 'first' || !Array.isArray(after) || !isRecord(after[0])) {
    return cloneCaseConfig({ ...result, steps: after })
  }
  const initialStep = Array.isArray(before) && isRecord(before[0]) ? before[0] : {}
  if (!Array.isArray(original.steps)) {
    return cloneCaseConfig(applyEditedFields(result, initialStep, after[0]))
  }
  const first = applyEditedFields(getFirstStep(original), initialStep, after[0])
  return cloneCaseConfig({ ...result, steps: [first, ...original.steps.slice(1)] })
}

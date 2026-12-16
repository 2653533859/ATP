export type AuthConfig = {
  type: 'none' | 'bearer' | 'basic' | 'apikey' | 'digest' | 'oauth2_client_credentials'
  token: string
  username: string
  password: string
  header: string
  value: string
  token_url: string
  client_id: string
  client_secret: string
  scope: string
  audience: string
  token_endpoint_auth_method: 'client_secret_basic' | 'client_secret_post'
}

export type AssertionItem = {
  target: string
  operator: string
  expected?: string
  expression?: string
  expression_type?: 'jsonpath' | 'xpath'
  schema_asset_id?: number
  schema_asset_name?: string
}

export type ExtractionItem = {
  variable: string
  expression: string
  type?: 'jsonpath' | 'xpath' | 'regex' | 'header'
}

export type WsMessage = {
  action: string
  data?: string
  data_type?: string
  timeout?: number
  assertions: AssertionItem[]
  extractions: ExtractionItem[]
}

export function createAuthConfig(auth?: Partial<AuthConfig>): AuthConfig {
  return {
    type: 'none',
    token: '',
    username: '',
    password: '',
    header: '',
    value: '',
    token_url: '',
    client_id: '',
    client_secret: '',
    scope: '',
    audience: '',
    token_endpoint_auth_method: 'client_secret_basic',
    ...auth,
  }
}

export function createGraphqlForm() {
  return {
    endpoint: '',
    operation_type: 'query' as 'query' | 'mutation' | 'subscription',
    subscription_url: '',
    connection_payload_text: '',
    max_messages: 1,
    reconnect_attempts: 0,
    reconnect_delay_ms: 500,
    query: '',
    variables_text: '',
    operation_name: '',
    headers: {} as Record<string, string>,
    auth: createAuthConfig(),
    timeout: 30,
    assertions: [] as AssertionItem[],
    extractions: [] as ExtractionItem[],
  }
}

export type GraphqlForm = ReturnType<typeof createGraphqlForm>

export function createWebsocketForm() {
  return {
    url: '',
    headers: {} as Record<string, string>,
    auth: createAuthConfig(),
    timeout: 30,
    reconnect_attempts: 0,
    reconnect_delay_ms: 500,
    messages: [] as WsMessage[],
  }
}

export type WebsocketForm = ReturnType<typeof createWebsocketForm>

export function createGrpcForm() {
  return {
    target: '',
    use_tls: false,
    tls_server_name: '',
    tls_root_certificates: '',
    proto_content: '',
    protoMainFileName: '',
    proto_files: {} as Record<string, string>,
    service: '',
    method: '',
    request_json: '',
    metadata: {} as Record<string, string>,
    timeout: 30,
    assertions: [] as AssertionItem[],
    extractions: [] as ExtractionItem[],
  }
}

export type GrpcForm = ReturnType<typeof createGrpcForm>

export function createIosForm() {
  return {
    appium_server_url: '',
    udid: '',
    device_name: '',
    platform_version: '',
    bundle_id: '',
    steps_text: '[]',
    record_video: false,
    capture_screenshot: true,
  }
}

export type IosForm = ReturnType<typeof createIosForm>

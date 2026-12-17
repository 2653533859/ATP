const REPEATED_HTTP_SCHEME_RE = /^((?:https?:?\/\/)+)(.+)$/i
const SCHEME_TOKEN_RE = /(https?):?\/\//gi

/**
 * 规范化重复或漏写冒号的 HTTP/HTTPS 协议前缀（例如 `https://https//host` -> `https://host`）。
 */
export function normalizeHttpUrlInput(raw: string): string {
  const trimmed = raw.trim()
  if (!trimmed) return ''
  const match = REPEATED_HTTP_SCHEME_RE.exec(trimmed)
  if (!match) return trimmed
  const [, prefix, rest] = match
  const tokens = [...prefix.matchAll(SCHEME_TOKEN_RE)]
  const lastScheme = tokens[tokens.length - 1]?.[1]?.toLowerCase()
  if (!lastScheme) return trimmed
  return `${lastScheme}://${rest}`
}

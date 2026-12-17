import { describe, expect, it } from 'vitest'

import { normalizeHttpUrlInput } from './urlNormalize'

describe('normalizeHttpUrlInput', () => {
  it('collapses repeated or colon-less HTTP/HTTPS schemes while keeping the latest scheme', () => {
    expect(normalizeHttpUrlInput('https://https//192.168.1.151:8195/')).toBe('https://192.168.1.151:8195/')
    expect(normalizeHttpUrlInput('https//192.168.1.151:8195/login')).toBe('https://192.168.1.151:8195/login')
    expect(normalizeHttpUrlInput('  http://https://example.com/a?next=https://b.com  ')).toBe(
      'https://example.com/a?next=https://b.com',
    )
    expect(normalizeHttpUrlInput('HTTP://10.0.0.2:9000/api')).toBe('http://10.0.0.2:9000/api')
  })

  it('preserves relative paths, template variables, and non-HTTP schemes', () => {
    expect(normalizeHttpUrlInput('')).toBe('')
    expect(normalizeHttpUrlInput('/api/v1/users')).toBe('/api/v1/users')
    expect(normalizeHttpUrlInput('{{base_url}}/users')).toBe('{{base_url}}/users')
    expect(normalizeHttpUrlInput('ftp://192.168.1.1/file')).toBe('ftp://192.168.1.1/file')
  })
})

import { describe, expect, it } from 'vitest'

import { formatShortCaseCode, parseTimestampMs, splitDateTimeLines } from './caseCodeDisplay'

describe('caseCodeDisplay', () => {
  it('extracts standard type+sequence suffix while preserving leading zeros', () => {
    expect(formatShortCaseCode('PROJECT-CF89B78E6401-MODULE-API-0005')).toBe('API-0005')
    expect(formatShortCaseCode('PROJECT-CF89B78E6401-MODULE-API-0004')).toBe('API-0004')
    expect(formatShortCaseCode('ATP-LOGIN-WEB-0012')).toBe('WEB-0012')
    expect(formatShortCaseCode('PROJ-MOD-ANDROID-0003')).toBe('ANDROID-0003')
  })

  it('keeps short custom codes verbatim and middle-truncates long custom codes', () => {
    expect(formatShortCaseCode('CUSTOM-401')).toBe('CUSTOM-401')
    expect(formatShortCaseCode('CUSTOM_AUTH_V2')).toBe('CUSTOM_AUTH_V2')
    expect(formatShortCaseCode('')).toBe('')
    expect(formatShortCaseCode(null)).toBe('')
    expect(formatShortCaseCode('CUSTOM_AUTH_V2_999')).toBe('CUST…V2_999')
    expect(formatShortCaseCode('LEGACY-AUTH-CHECK-ENDPOINT-403')).toBe('LEGA…NT-403')
  })

  it('parses naive ISO datetimes as UTC so they match Z and +08:00 equivalents', () => {
    const utcMs = parseTimestampMs('2026-12-02T08:00:00Z')
    const plus8Ms = parseTimestampMs('2026-12-02T16:00:00+08:00')
    expect(utcMs).not.toBeNull()
    expect(parseTimestampMs('2026-12-02 08:00:00')).toBe(utcMs)
    expect(parseTimestampMs('2026-12-02T08:00:00')).toBe(utcMs)
    expect(parseTimestampMs('2026-12-02 08:00:00')).toBe(plus8Ms)
    expect(parseTimestampMs('2026-12-02T08:00:00')).toBe(plus8Ms)
  })

  it('compares equivalent timestamps across timezones without false anomalies and rejects invalid dates', () => {
    const utcMs = parseTimestampMs('2026-12-02T08:00:00Z')
    const plus8Ms = parseTimestampMs('2026-12-02T16:00:00+08:00')
    expect(utcMs).not.toBeNull()
    expect(utcMs).toBe(plus8Ms)
    expect(parseTimestampMs('not-a-date')).toBeNull()
    expect(parseTimestampMs('')).toBeNull()

    expect(splitDateTimeLines('not-a-date')).toBeNull()
    const lines = splitDateTimeLines('2026-12-02T08:15:30Z')
    expect(lines).not.toBeNull()
    expect(lines!.date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    expect(lines!.time).toMatch(/^\d{2}:\d{2}:\d{2}$/)
  })
})

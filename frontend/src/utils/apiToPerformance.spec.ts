import { describe, expect, it } from 'vitest'

import {
  buildPerformanceScenarioFromApiConfig,
  buildPerformanceScenarioFromApiSteps,
} from '@/utils/apiToPerformance'
import { generatePerformanceK6Script } from '@/utils/performanceScriptGenerator'

describe('apiToPerformance', () => {
  it('converts a single API case config with relative URL, JSON body, auth, and status assertion to k6 scenario', () => {
    const scenario = buildPerformanceScenarioFromApiConfig(
      {
        method: 'post',
        url: '/api/v1/orders',
        headers: { 'X-Tenant': 'demo' },
        params: { region: 'cn' },
        body_type: 'json',
        body: { sku: 'A-1', qty: 2 },
        auth: { type: 'bearer', token: 'secret-token' },
        assertions: [{ target: 'status_code', expected: 201 }],
      },
      {
        baseUrl: 'https://staging.example.test/',
        loadTemplate: 'load',
        vus: 30,
        duration: '3m',
        p95ThresholdMs: 400,
        errorRateThresholdPercent: 0.5,
      },
    )

    expect(scenario.method).toBe('POST')
    expect(scenario.url).toBe('https://staging.example.test/api/v1/orders')
    expect(scenario.headers).toEqual({ 'X-Tenant': 'demo' })
    expect(scenario.params).toEqual({ region: 'cn' })
    expect(scenario.bodyType).toBe('json')
    expect(scenario.body).toContain('"sku": "A-1"')
    expect(scenario.authType).toBe('bearer')
    expect(scenario.expectedStatus).toBe(201)
    expect(scenario.vus).toBe(30)
    expect(scenario.duration).toBe('3m')
    expect(scenario.p95ThresholdMs).toBe(400)
    expect(scenario.errorRateThresholdPercent).toBe(0.5)

    const k6Script = generatePerformanceK6Script(scenario)
    expect(k6Script).toContain("import http from 'k6/http'")
    expect(k6Script).toContain('https://staging.example.test/api/v1/orders')
    expect(k6Script).toContain('API_TOKEN')
    expect(k6Script).not.toContain('secret-token')
  })

  it('converts multi-step API scenario into multi-step k6 scenario', () => {
    const scenario = buildPerformanceScenarioFromApiSteps(
      [
        { name: '登录', method: 'POST', url: '{{base_url}}/auth/login', body_type: 'json', body: { user: 'a' } },
        { name: '查列表', method: 'GET', url: '/items', assertions: [{ target: 'status_code', expected: 200 }] },
      ],
      { baseUrl: 'http://172.16.102.195:8080', loadTemplate: 'stress' },
    )

    expect(scenario.steps).toHaveLength(2)
    expect(scenario.steps?.[0].url).toBe('http://172.16.102.195:8080/auth/login')
    expect(scenario.steps?.[1].url).toBe('http://172.16.102.195:8080/items')
    expect(scenario.stages.length).toBeGreaterThan(0)
  })
})

/**
 * R20: AI 洞察 reason → 文案映射单测
 * 断言：仅 no_api_key 出现“去设置填 Key / 配置 Key”类引导；其余失败/等待分支不得出现未配置文案。
 */
import {
  INSIGHT_REASON_COPY,
  normalizeInsightReason,
  classifyInsightError,
  type InsightReason,
} from './HeroInfo'

const ALL_REASONS = Object.keys(INSIGHT_REASON_COPY) as InsightReason[]

describe('INSIGHT_REASON_COPY reason → 文案映射', () => {
  test('每个 reason 都有非空主文案', () => {
    for (const reason of ALL_REASONS) {
      expect(INSIGHT_REASON_COPY[reason].title.trim().length).toBeGreaterThan(0)
    }
  })

  test('needsKey 仅在 no_api_key 为 true，其余分支一律不引导配置 Key', () => {
    for (const reason of ALL_REASONS) {
      expect(INSIGHT_REASON_COPY[reason].needsKey).toBe(reason === 'no_api_key')
    }
  })

  test('可重试按钮仅出现在 upstream_error / db_error / timeout', () => {
    const retryableReasons = ALL_REASONS.filter(r => INSIGHT_REASON_COPY[r].retryable)
    expect(retryableReasons.sort()).toEqual(['db_error', 'timeout', 'upstream_error'].sort())
  })

  test('除 no_api_key 外，任何失败/等待分支文案都不得出现“未配置 / 填 Key / 配置 AI”字样', () => {
    const forbidden = /未配置|填\s*Key|配置\s*AI|配置\s*Key/
    for (const reason of ALL_REASONS) {
      const copy = INSIGHT_REASON_COPY[reason]
      if (reason === 'no_api_key') continue
      expect(forbidden.test(copy.title)).toBe(false)
    }
  })

  test('no_api_key 文案明确引导去设置填 Key', () => {
    expect(INSIGHT_REASON_COPY.no_api_key.title).toMatch(/Key/)
    expect(INSIGHT_REASON_COPY.no_api_key.needsKey).toBe(true)
  })

  test('等待类 reason（busy/circuit_open/rate_limited）不展示重试按钮', () => {
    for (const reason of ['busy', 'circuit_open', 'rate_limited'] as const) {
      expect(INSIGHT_REASON_COPY[reason].retryable).toBe(false)
    }
  })

  test('no_activity 文案指向“暂无活动数据”，不误导为配置问题', () => {
    expect(INSIGHT_REASON_COPY.no_activity.title).toMatch(/暂无活动数据/)
    expect(INSIGHT_REASON_COPY.no_activity.needsKey).toBe(false)
  })
})

describe('normalizeInsightReason', () => {
  test('合法 reason 原样返回', () => {
    expect(normalizeInsightReason('no_api_key')).toBe('no_api_key')
    expect(normalizeInsightReason('db_error')).toBe('db_error')
  })

  test('空值 / 未知字符串 / 非字符串一律归 unknown，不误判为未配置', () => {
    expect(normalizeInsightReason(undefined)).toBe('unknown')
    expect(normalizeInsightReason(null)).toBe('unknown')
    expect(normalizeInsightReason('not_a_reason')).toBe('unknown')
    expect(normalizeInsightReason(42)).toBe('unknown')
  })

  test('unknown 分支不可重试、不引导配置', () => {
    expect(INSIGHT_REASON_COPY.unknown.retryable).toBe(false)
    expect(INSIGHT_REASON_COPY.unknown.needsKey).toBe(false)
  })
})

describe('classifyInsightError 超时分档可达性', () => {
  test('DOMException AbortError 归 timeout（而非 upstream_error）', () => {
    const err = new DOMException('请求超时，后端可能未响应', 'AbortError')
    expect(classifyInsightError(err)).toBe('timeout')
  })

  test('带 AbortError 名称的普通对象也归 timeout', () => {
    expect(classifyInsightError({ name: 'AbortError' })).toBe('timeout')
  })

  test('普通 Error / 网络错误归 upstream_error', () => {
    expect(classifyInsightError(new Error('Failed to fetch'))).toBe('upstream_error')
    expect(classifyInsightError(null)).toBe('upstream_error')
  })
})

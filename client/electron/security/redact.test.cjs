const { redactSecrets } = require('./redact.cjs')

describe('redactSecrets 日志脱敏', () => {
  // 已覆盖格式：无引号 / JSON 双引号 / repr 单引号 / Bearer / Cookie
  test.each([
    ['无引号 .env 赋值', 'token=abcdefghijklmnop123456', 'token=***REDACTED***'],
    ['JSON 双引号 api_key', '{"api_key": "abcdefghijklmnop123456"}', '{api_key=***REDACTED***}'],
    ['Python repr 单引号 token', "{'token': 'abcdefghijklmnop123456'}", '{token=***REDACTED***}'],
    ['Authorization Bearer (JSON)', '{"Authorization":"Bearer abcdefghijklmnop123456"}', '{Authorization: Bearer ***REDACTED***}'],
    ['Cookie 头', 'cookie: SESSIONID=abcdefghijklmnop123456', 'cookie=***REDACTED***'],
    ['手机号掩码', 'login phone 13812345678 ok', 'login phone 138****5678 ok'],
  ])('掩码 %s', (_label, input, expected) => {
    expect(redactSecrets(input)).toBe(expected)
  })

  test('非 11 位手机号形态的数字串不误伤', () => {
    expect(redactSecrets('order 123456789012')).toBe('order 123456789012')
  })

  test('普通运行日志不误伤（端口/状态文本）', () => {
    expect(redactSecrets('API started on port 59300')).toBe('API started on port 59300')
  })

  test('空串与空值安全返回，不抛异常', () => {
    expect(redactSecrets('')).toBe('')
    expect(redactSecrets(null)).toBe(null)
    expect(redactSecrets(undefined)).toBe(undefined)
  })

  test('不含敏感键名的长随机串不被当作密钥掩码（已知边界：不做熵值猜测）', () => {
    const s = 'response body 7f3a91c2e8b44d60a5b2c3d4e5f60718'
    expect(redactSecrets(s)).toBe(s)
  })
})

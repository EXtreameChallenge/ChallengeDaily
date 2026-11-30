const { isMubuUrl, isLoggedInUrl } = require('./mubu_url.cjs')

describe('幕布双域 URL 判定', () => {
  test.each([
    ['imubu 列表页', 'https://imubu.com/list', true],
    ['www.mubu 首页', 'https://www.mubu.com/', true],
    ['api2.imubu 子域', 'https://api2.imubu.com/v3/api/user/profile', true],
    ['第三方域', 'https://evil.com/page', false],
    ['相似域后缀绕过 imubu.com.evil.com', 'https://imubu.com.evil.com/page', false],
    ['相似域后缀绕过 mubu.com.attacker.io', 'https://mubu.com.attacker.io/', false],
    ['前缀近似域 notimubu.com', 'https://notimubu.com/', false],
    ['非法 URL', 'not-a-url', false],
  ])('isMubuUrl %s', (_label, url, expected) => {
    expect(isMubuUrl(url)).toBe(expected)
  })

  test.each([
    ['imubu 登录页不算已登录', 'https://imubu.com/login', false],
    ['imubu 登录带 next 参数不算已登录', 'https://imubu.com/login?next=/list', false],
    ['mubu 登录页不算已登录', 'https://mubu.com/login', false],
    ['imubu 列表页算已登录', 'https://imubu.com/list', true],
    ['mubu 首页算已登录', 'https://mubu.com/', true],
    ['第三方页不算已登录', 'https://evil.com/', false],
  ])('isLoggedInUrl %s', (_label, url, expected) => {
    expect(isLoggedInUrl(url)).toBe(expected)
  })

  test('回归：imubu.com 含子串 mubu.com 不得被旧 includes 逻辑误判为 mubu 已登录', () => {
    expect(isLoggedInUrl('https://imubu.com/login')).toBe(false)
  })
})

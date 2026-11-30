const { validateCredentialPayload, maskPhone } = require('./mubu_cred.cjs')

describe('mubu_cred 纯函数校验与掩码', () => {
  test('合法手机号 + 足够长度密码通过校验', () => {
    const r = validateCredentialPayload({ phone: '13812345678', password: 'secret123' })
    expect(r.ok).toBe(true)
    expect(r.phone).toBe('13812345678')
    expect(r.password).toBe('secret123')
  })

  test.each([
    ['非手机号形态', { phone: '12345', password: 'secret123' }],
    ['号段非法', { phone: '12812345678', password: 'secret123' }],
    ['密码过短', { phone: '13812345678', password: '12345' }],
    ['空载荷', null],
    ['数组载荷', ['13812345678', 'secret123']],
  ])('拒绝非法载荷：%s', (_label, payload) => {
    expect(validateCredentialPayload(payload).ok).toBe(false)
  })

  test('手机号掩码保留前 3 后 4', () => {
    expect(maskPhone('13812345678')).toBe('138****5678')
  })

  test('非手机号掩码为 ***', () => {
    expect(maskPhone('12345')).toBe('***')
  })
})

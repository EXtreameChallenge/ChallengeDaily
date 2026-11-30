'use strict'

// ─── 幕布双域 URL 判定（纯函数模块，不依赖 Electron，便于 jest 单测）─────────
// 旧域 mubu.com + 迁移后域 imubu.com 双兼容；判定一律走 hostname + pathname，
// 不用字符串 includes('mubu.com')，避免 imubu.com 误命中旧分支。

const MUBU_HOSTS = ['mubu.com', 'www.mubu.com', 'imubu.com', 'www.imubu.com']

const MUBU_ALLOWED_ORIGINS = [
  'https://mubu.com', 'https://www.mubu.com',
  'https://imubu.com', 'https://www.imubu.com',
]

function _hostname(url) {
  try { return new URL(url).hostname } catch (_) { return '' }
}

function isMubuUrl(url) {
  const h = _hostname(url)
  if (!h) return false
  return MUBU_HOSTS.includes(h) || h.endsWith('.mubu.com') || h.endsWith('.imubu.com')
}

// 登录成功判定：第一方域且路径不是登录页。
function isLoggedInUrl(url) {
  if (!isMubuUrl(url)) return false
  try {
    const u = new URL(url)
    return !/\/login/i.test(u.pathname)
  } catch (_) {
    return false
  }
}

module.exports = {
  MUBU_HOSTS,
  MUBU_ALLOWED_ORIGINS,
  _hostname,
  isMubuUrl,
  isLoggedInUrl,
}

'use strict'

// ─── 日志凭据脱敏（纯函数模块，不依赖 Electron/Node 内置模块，便于 jest 单测） ───
//
// 已覆盖格式：
//   1. 无引号 .env 风格赋值：        token=test-placeholder-00000000
//   2. JSON 双引号键值：            {"api_key": "test-placeholder-00000000"}
//   3. Python repr 单引号键值：      {'token': 'test-placeholder-00000000'}
//   4. Authorization: Bearer <token>（含 JSON/repr 包裹）
//   5. Cookie 头：                  cookie: SESSIONID=test-placeholder-00000000
//
// 明确不覆盖（已知边界，不宣称全量）：
//   - 凭据被拆到多个日志字段/多行；
//   - base64 / JWT 分段编码后未命中敏感键名；
//   - 未使用下列敏感键名承载的值（如自定义缩写字段）。

const BEARER_RE = /["']?authorization["']?\s*[:=]\s*["']?Bearer\s+[A-Za-z0-9._~/-]+["']?/gi

const SECRET_KV_RE =
  /["']?(api[_-]?key|apikey|secret|token|password|passwd|auth_token|cookie)["']?\s*[:=]\s*["']?[^\s&;"',}]+["']?/gi

function redactSecrets(text) {
  if (text === null || text === undefined) return text
  let out = String(text)
  out = out.replace(BEARER_RE, 'Authorization: Bearer ***REDACTED***')
  out = out.replace(SECRET_KV_RE, '$1=***REDACTED***')
  return out
}

module.exports = { redactSecrets, BEARER_RE, SECRET_KV_RE }

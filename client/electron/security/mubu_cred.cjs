'use strict'

// ─── 幕布凭证加密存储（DPAPI / safeStorage）──────────────────────────────
//
// 安全口径（红线）：
//   - 手机号 + 密码只允许以 safeStorage.encryptString 加密二进制落盘到 userData，
//     仓库内、git 跟踪文件、日志、evidence、测试固件中一律不出现明文；
//   - 解密结果仅存在于主进程内存，不写明文临时文件；
//   - safeStorage 不可用（DPAPI 不可用）时拒绝落盘，不降级写明文；
//   - 纯函数（校验/掩码）与 Electron/文件系统解耦，可在 jest 中直接单测。

const fs = require('fs')
const path = require('path')

const CRED_FILE = 'mubu-cred.bin'

// 中国大陆手机号格式（仅做形态校验，不代表真实账号）
const PHONE_RE = /^1[3-9]\d{9}$/

// ── 纯函数：校验注入载荷 ──────────────────────────────────────────────────
// 返回 { ok:true, phone, password } 或 { ok:false, reason }。
function validateCredentialPayload(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return { ok: false, reason: 'payload must be an object' }
  }
  const phone = String(payload.phone || '').trim()
  const password = String(payload.password || '')
  if (!PHONE_RE.test(phone)) return { ok: false, reason: 'invalid phone format' }
  if (password.length < 6) return { ok: false, reason: 'password too short' }
  return { ok: true, phone, password }
}

// ── 纯函数：手机号掩码（日志/回显用，不暴露完整号码）──────────────────────
function maskPhone(phone) {
  const s = String(phone || '')
  if (!PHONE_RE.test(s)) return '***'
  return s.slice(0, 3) + '****' + s.slice(7)
}

function _credPath(userDataPath) {
  return path.join(userDataPath, CRED_FILE)
}

function hasCredentials(userDataPath) {
  try {
    return fs.existsSync(_credPath(userDataPath))
  } catch (_) {
    return false
  }
}

// 加密落盘；safeStorage 不可用或载荷非法时抛错，调用方不得写明文兜底。
function saveCredentials(userDataPath, payload) {
  const v = validateCredentialPayload(payload)
  if (!v.ok) throw new Error('save rejected: ' + v.reason)

  const { safeStorage } = require('electron')
  if (!safeStorage || typeof safeStorage.isEncryptionAvailable !== 'function' || !safeStorage.isEncryptionAvailable()) {
    throw new Error('safeStorage unavailable (DPAPI unavailable); refuse to write plaintext credential')
  }

  const plain = JSON.stringify({ phone: v.phone, password: v.password })
  const enc = safeStorage.encryptString(plain) // Buffer，平台加密态
  fs.mkdirSync(userDataPath, { recursive: true })
  fs.writeFileSync(_credPath(userDataPath), enc)
}

// 内存中解密读取；文件缺失/损坏/解密失败返回 null（不抛到日志里带明文）。
function loadCredentials(userDataPath) {
  const file = _credPath(userDataPath)
  if (!fs.existsSync(file)) return null
  try {
    const { safeStorage } = require('electron')
    if (!safeStorage || typeof safeStorage.isEncryptionAvailable !== 'function' || !safeStorage.isEncryptionAvailable()) {
      return null
    }
    const buf = fs.readFileSync(file)
    const plain = safeStorage.decryptString(buf)
    const obj = JSON.parse(plain)
    const v = validateCredentialPayload(obj)
    if (!v.ok) return null
    return { phone: v.phone, password: v.password }
  } catch (_) {
    return null
  }
}

// 一键撤销：删除已保存凭证。返回是否删除了文件。
function clearCredentials(userDataPath) {
  const file = _credPath(userDataPath)
  try {
    if (fs.existsSync(file)) {
      fs.unlinkSync(file)
      return true
    }
  } catch (_) {}
  return false
}

module.exports = {
  CRED_FILE,
  PHONE_RE,
  validateCredentialPayload,
  maskPhone,
  hasCredentials,
  saveCredentials,
  loadCredentials,
  clearCredentials,
}

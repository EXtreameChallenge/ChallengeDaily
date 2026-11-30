#!/usr/bin/env electron
/**
 * 幕布凭证一次性注入 helper（PM 专用，不进产品运行时链路）
 * ====================================================================
 * 用法（在 client/ 目录下，由 Electron 运行时执行）：
 *   echo '{"phone":"13xxxxxxxxxx","password":"********"}' | electron ../scripts/mubu_cred_ingest.cjs
 *
 * 安全红线：
 *   - 凭证只从 stdin 读取；不读命令行参数（argv），不写环境变量，不回显明文；
 *   - 落盘仅 safeStorage(DPAPI) 加密二进制到 userData/mubu-cred.bin，仓库内不留明文；
 *   - 不创建明文临时文件；stdout 只输出掩码后的手机号与密码长度；
 *   - safeStorage 不可用时直接失败退出，不降级写明文。
 *
 * 退出码：0 = 加密写入成功；1 = 输入非法 / 加密不可用 / 写入失败。
 */
const { app } = require('electron')
const cred = require('../client/electron/security/mubu_cred.cjs')
const appPaths = require('../client/electron/security/app_paths.cjs')

// B1 修复：独立 electron 进程默认 userData 是 %APPDATA%/Electron，与产品读取目录
// (%APPDATA%/challenge-daily) 不一致会导致自动登录恒判 no_saved_credentials。
// 必须在 app.whenReady() 之前 setPath 到与产品 main.cjs 同口径的目录。
const _userDataPath = appPaths.defaultUserDataPath()
app.setPath('userData', _userDataPath)

function _readStdin() {
  return new Promise((resolve, reject) => {
    let data = ''
    process.stdin.setEncoding('utf-8')
    process.stdin.on('data', (chunk) => { data += chunk })
    process.stdin.on('end', () => resolve(data))
    process.stdin.on('error', reject)
  })
}

app.whenReady().then(async () => {
  try {
    const raw = await _readStdin()
    let payload
    try {
      payload = JSON.parse(raw)
    } catch (_) {
      console.error('[mubu-cred-ingest] stdin 不是合法 JSON')
      app.exit(1)
      return
    }
    const check = cred.validateCredentialPayload(payload)
    if (!check.ok) {
      console.error('[mubu-cred-ingest] 凭证校验失败: ' + check.reason)
      app.exit(1)
      return
    }
    const userData = _userDataPath
    cred.saveCredentials(userData, payload)
    // 回显只含掩码手机号与密码长度，不含任何明文
    console.log('[mubu-cred-ingest] stored: phone=' + cred.maskPhone(check.phone) +
      ', password_length=' + check.password.length)
    app.exit(0)
  } catch (e) {
    console.error('[mubu-cred-ingest] 写入失败: ' + (e && e.message ? e.message : String(e)))
    app.exit(1)
  }
})

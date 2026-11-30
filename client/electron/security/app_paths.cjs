'use strict'

// ─── 应用数据目录口径（主进程与独立 helper 共享，避免写入/读取目录不一致） ───
//
// 产品 main.cjs 与凭证注入 helper 必须解析到同一个 userData 目录：
//   Windows: %APPDATA%/challenge-daily
//   其他平台: $HOME/.challenge-daily
// 纯函数模块，不依赖 Electron，便于 jest 单测路径一致性。

const path = require('path')

const APP_DIR_NAME = 'challenge-daily'

// 以给定的系统 appData 目录为基准解析 userData 目录。
function resolveUserDataPath(appDataDir) {
  return path.join(appDataDir, APP_DIR_NAME)
}

// 从环境变量推断默认 appData 目录（独立 Electron 进程未 setPath 时的兜底口径）。
// 注意：只返回基准目录，目录名由 resolveUserDataPath 统一拼接，避免重复追加。
function defaultAppDataDir() {
  if (process.env.APPDATA) return process.env.APPDATA
  if (process.env.HOME) return process.env.HOME
  return ''
}

// 独立 helper 启动时使用的 userData 路径，与产品 main.cjs 同口径。
function defaultUserDataPath() {
  return resolveUserDataPath(defaultAppDataDir())
}

module.exports = {
  APP_DIR_NAME,
  resolveUserDataPath,
  defaultAppDataDir,
  defaultUserDataPath,
}

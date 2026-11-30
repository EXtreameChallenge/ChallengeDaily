const { resolveUserDataPath, defaultUserDataPath, APP_DIR_NAME } = require('./app_paths.cjs')

describe('app_paths 数据目录口径一致性', () => {
  test('resolveUserDataPath 在系统 appData 下拼 challenge-daily', () => {
    const appData = 'C:\\Users\\tester\\AppData\\Roaming'
    expect(resolveUserDataPath(appData)).toBe(
      'C:\\Users\\tester\\AppData\\Roaming\\' + APP_DIR_NAME
    )
  })

  test('defaultUserDataPath 与产品 main.cjs 读取口径一致（Windows APPDATA）', () => {
    const saved = process.env.APPDATA
    process.env.APPDATA = 'C:\\Users\\tester\\AppData\\Roaming'
    try {
      // 产品侧：app.getPath('appData') 即 APPDATA；helper 侧：defaultUserDataPath()
      const productPath = resolveUserDataPath(process.env.APPDATA)
      const helperPath = defaultUserDataPath()
      expect(helperPath).toBe(productPath)
      expect(helperPath.endsWith('\\' + APP_DIR_NAME)).toBe(true)
    } finally {
      process.env.APPDATA = saved
    }
  })

  test('凭证文件落在同一目录下的 mubu-cred.bin（与 mubu_cred.CRED_FILE 对齐）', () => {
    const cred = require('./mubu_cred.cjs')
    const dir = resolveUserDataPath('C:\\Users\\tester\\AppData\\Roaming')
    expect(require('path').join(dir, cred.CRED_FILE)).toBe(
      'C:\\Users\\tester\\AppData\\Roaming\\' + APP_DIR_NAME + '\\' + cred.CRED_FILE
    )
  })
})

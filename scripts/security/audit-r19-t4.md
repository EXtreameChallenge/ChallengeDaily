# R19-T4 安全与发布可复现 — 核查记录

- 基线提交：`f0cc7e5`（main，v3.11.1，Electron 应用）
- 隔离 worktree：`/home/user/work/r19/sec`（`git worktree add`，独立于 base 与 r19/fe、r19/stab）
- 执行角色：任务执行者（worker）；本记录为自查证据，最终通过与否由独立验收者判定。
- 纪律：未 bump 版本、未推送远程；未改动 `client/src`(T1)、`core/services`(T3)、`.github`(T2)、`README/AGENTS`(T5)。

## 0. 调研来源与许可证

| 来源 | 用途 | 许可证 | 本仓库使用方式 |
|---|---|---|---|
| Electron 官方 Security Checklist（https://www.electronjs.org/docs/latest/tutorial/security ） | 20 项渲染进程隔离/CSP/IPC 校验清单 | Electron 文档（CC-BY-3.0，Chromium/Electron 官方） | 逐条对照核查，未复制代码 |
| Gitleaks（https://github.com/gitleaks/gitleaks ） | 正则规则驱动、pre-commit 低延迟扫描的思路 | MIT | 仅借鉴规则分类；正则全部自写，未内嵌其二进制/代码 |
| TruffleHog（https://github.com/trufflesecurity/trufflehog ） | 在线凭据验证、800+ 检测器对照 | AGPL-3.0 | **不集成**：AGPL 对闭源分发有传染风险，本仓库不内嵌 |

## 1. 门禁① pre-commit 密钥扫描钩子

### 交付物
- `scripts/security/secret_scan.sh`：可复用扫描器（`--staged` 扫暂存区；默认审计模式扫已跟踪文件）。
- `scripts/hooks/pre-commit`：薄封装，调用扫描器扫暂存内容。
- `scripts/hooks/install-hooks.sh`：安装钩子到 `.git/hooks/`；**不覆盖已有钩子**，存在旧钩子先备份为 `pre-commit.r19sec.bak.<时间戳>`。

### 检测规则（正则自写）
私钥块、GitHub token（ghp/gho/ghu/ghs/ghr/github_pat）、Slack token、AWS AKIA、Google API key、Stripe live key、OpenAI `sk-`、Bearer token、带凭据 URL、敏感键值对（api_key/secret/token/password/cookie 等引号字面量）。占位符/假值（xxxx/your_/changeme/example/dummy/placeholder 等）二次过滤，二进制/锁文件/字体/素材跳过。

### 测试证据（见 evidence/）
- 脏样本（假密钥 5 类）：**拦截 exit=1**，命中 5 条 BLOCK（github-token / openai-key / bearer-token / private-key / secret-assignment）。
- 干净样本：**放行 exit=0**，hits=0。
- 基线全树扫描：hits=0（改动前 16 条误报已通过收紧“仅引号字面量”规则消除）。

### 残留限制
客户端钩子可被 `git commit --no-verify` 绕过；属前置防线，不能替代 CI 服务端扫描。

## 2. 门禁② `.env` 跟踪与忽略核查

- `git ls-files` 核查：版本库内仅跟踪 `.env.example`；`.env` / `.env.local` / `.env.*.local` / `.env.*` 均未被跟踪。
- `.gitignore` 补强：原覆盖 `.env`、`.env.local`、`.env.*.local`；本次追加 `.env.*` 并显式 `!.env.example` 保留模板入库。
- 验证：`git check-ignore .env.production` 命中忽略；`git check-ignore .env.example` 无输出（未被忽略）。

## 3. 门禁③ 日志脱敏审计

### Electron 侧（本次加固，属本任务范围）
- 主进程新增 `_redactSecrets()`：落盘前掩码 Authorization/Bearer、敏感 `key=value`/`key:value`、Cookie。
- 后端 stdout/stderr 入 `electron-backend.log` 前经过 `_redactSecrets`（原先是整段原文落盘）。
- `mubu_sync.cjs` 原日志打印 token 前 10 位前缀 → 改为仅记录长度，不再出现任何前缀片段。
- 单测：`token=...`、`Bearer ...`、`cookie: ...` 均被掩码；普通日志（端口、状态文本）不误伤。

### 后端 Python 侧（记录为遗留，归属 T3/后端任务，本次未改 `core/services/routes`）
- `routes/deps.py` 已有 `SensitiveDataFilter`（root logger 过滤器），但仅做关键字/键名替换，覆盖弱：未覆盖 URL query 中的 `appsecret/access_token`、Bearer 串、长随机串；建议后续补正则掩码。
- `core/crypto.py:108` `logger.debug(f"Secret saved: {key}")`：记录的是 vault 键名（非密钥值），低风险；建议降级或移除该 debug 行。
- `services/report_channels.py:179/200`：钉钉 gettoken / 提交 URL 内含 appsecret、access_token；代码未直接打印 URL，但若 `urlopen` 抛异常，错误串可能回带 URL，需观察异常日志。
- `server.py:284` 仅记录 token 文件路径，未记录令牌值。

## 4. 门禁④ CSP 与 IPC 核查

### 渲染进程隔离对照（Electron Checklist 3/4/6/11）
| 项 | 基线状态 | 结论 |
|---|---|---|
| `contextIsolation` | 主窗/宠物/待办/番茄/幕布登录窗/同步窗 全部 `true` | 达标 |
| `nodeIntegration` | 全部 `false` | 达标 |
| `sandbox` | 主窗等 4 窗 `true`；幕布两窗原未显式设置（默认 true）→ 本次显式补 `sandbox: true` | 已加固 |
| `webSecurity` / `allowRunningInsecureContent` / `enableBlinkFeatures` / `nodeIntegrationInWorker` / `<webview>` | 全仓未出现禁用项 | 达标 |
| 导航限制 `will-navigate` | 仅放行 `localhost:5173` 与 `file://` | 达标 |
| 新窗口 `setWindowOpenHandler` | 内部拒绝，外链交系统浏览器 | 达标 |
| 权限请求 `setPermissionRequestHandler` | 仅放行 notifications / geolocation | 达标 |
| 生产 DevTools | `devtools-opened` 强制关闭；F12 仅 dev 生效 | 达标 |

### CSP
- 主窗：`default-src 'self'`；生产 `script-src 'self'`（dev 因 Vite HMR 保留 `'unsafe-inline'`）；`object-src/frame-src/media-src 'none'`；`connect-src` 为显式白名单（本地 59300/5173 + 天气/地理/翻译/智谱等已登记域名）。
- 子窗（宠物/待办/番茄）：`applyCSPToSession` 下发基础 CSP 下限。
- 残留（记录，未强行收紧以免破坏 UI）：
  - 主窗 `img-src` 含 `http: https:` 宽放行；`style-src` 仍含 `'unsafe-inline'`（仓库内 TODO(P0-02)：需先迁移内联样式到 CSS 类再切 nonce）。
  - 子窗 CSP `connect-src` 未列远程业务域名（当前子窗不调用远程接口，暂无实际暴露）。

### IPC 白名单与 sender 校验
- 基线已有 `ALLOWED_IPC_CHANNELS` 通道白名单，包装 `ipcMain.on/handle`，未登记通道拒绝注册。
- 本次加固：对取回凭据/特权操作的通道补 `isFromMainWindow(event.sender)` 来源校验——`get-api-token`、`set-auto-start`、`mubu:login`、`mubu:sync-now`、`mubu:sync-status`。
- 残留：窗口控制/拖拽/通知类通道（如 `pet-window-drag`、`todo-floating:drag-move`、`show-notification`）未做 sender 校验；这些通道不返回敏感数据、不改持久状态，列为后续可收紧项。
- preload 经 `contextBridge` 暴露，未直接泄漏 `ipcRenderer` 原生对象；幕布通用 `invoke/on` 再做通道名二次白名单。

## 5. 门禁⑤ 依赖漏洞与许可证清单

证据：`evidence/npm-audit.txt/.json`、`evidence/npm-licenses.txt`、`evidence/pip-audit-req.txt/.json`、`evidence/pip-audit-freeze.txt/.json`。

### Node（client，官方 registry 实跑 `npm audit`；镜像源未实现 audit 端点已绕过）
- 合计 **35 个漏洞**：critical 2 / high 21 / moderate 12 / low 0。
- critical：`shell-quote`（命令注入）、`tar`（路径穿越/解压写）。
- high 含 `electron`、`electron-builder`/`app-builder-lib`/`builder-util`、`axios`、`follow-redirects`、`glob`、`js-yaml`、`nanoid`、`postcss`、`vite`、`brace-expansion`、`browserslist`、`extract-zip`、`joi`、`source-map-js`、`@xmldom/xmldom`、`dmg-builder`、`electron-builder-squirrel-windows`、`electron-publish`。
- moderate 含 `@tailwindcss/typography`、`@typescript-eslint/*`、`esbuild`、`minimatch`、`postcss-selector-parser`、`react-router(-dom)`、`baseline-browser-mapping`。
- 修复建议（交版本负责人决策，本次未 `npm audit fix`，避免引入破坏性大版本）：构建链 `tar/shell-quote/extract-zip/glob` 优先；`electron/vite/postcss` 跟随次版本升级。
- 许可证分布（lockfile 解析，1164 包）：MIT 988、ISC 85、BSD-3-Clause 30、Apache-2.0 26、BSD-2-Clause 18，其余 BlueOak/0BSD/CC0 等宽松许可；**未发现 GPL/AGPL 传染性依赖**；`exit`、`spawn-command` 2 包许可证字段 UNKNOWN（内部构建辅助）。

### Python（requirements.txt）
- 审计方式：`pip-audit 2.10.1`。`pywin32` 为 Windows-only wheel，Linux 解析器不可得，已从审计范围剥离并在此注明；其余声明范围实跑。
- requirements 范围命中 advisory：`Pillow`（多条 CVE/PYSEC，修复线 13.0.0）、`cryptography`（PYSEC-2026-3552/3553/3554，修复线 49/50）、`pytest`（PYSEC-2026-1845，修复线 9.0.3）、`PyPDF2`（PYSEC-2026-1835，修复线 3.9.0）。
- `evidence/pip-audit-freeze.*` 为云主机当前环境全量 freeze 审计，含大量与本产品无关的环境包（starlette/tornado 等），**不作为产品依赖结论**，仅留档。
- Python 运行时许可证（来源：requirements.txt 内注释 + 上游包元数据，安装环境未预装 `pip-licenses`，落地前应以实际安装元数据复核）：
  - MIT：mss、openai、pytest、pytest-cov、agno、keyboard、sounddevice、simpleaudio、ddgs、beautifulsoup4
  - BSD-3-Clause：httpx、flask、psutil、pyyaml、lxml、PyPDF2、numpy
  - Apache-2.0 OR BSD-3-Clause：cryptography；Apache-2.0：opencv-python-headless、rapidocr-onnxruntime
  - MPL-2.0：pikepdf；MIT：onnxruntime；PSF：pywin32；HPND/Pillow License：Pillow

## 6. 门禁⑥ 自动更新通道（如实结论，不伪造可用）

- `client/package.json` `build.publish: null`：electron-builder 不发布、不生成 `latest.yml`/更新元数据。
- 仓库内**不存在** `app-update.yml` / `latest.yml`（`git ls-files` 全仓核查）。
- `client/electron/main.cjs` 中 `autoUpdater.setFeedURL({ provider:'github', owner:'EXtreameChallenge', repo:'ChallengeDaily' })`：更新源指向 GitHub Releases。
- 依赖 `electron-updater ^6.8.9`；`autoDownload=false`、退出时自动安装；代码签名校验 `verifyUpdateCodeSignature` 仍为注释（未购证书）。
- **现状判定**：更新链路代码已接线，但**无已验证可用的真实更新源**——当前没有 Release 资产/`latest.yml`，打包版点“检查更新”会走 `update-error` 回调（提示重试），不会静默升级。
- **待真实更新源（登记项）**：① 确定发布渠道（GitHub Releases 或自建对象存储/静态源）；② 在 `build.publish` 配置对应 provider 与仓库/桶；③ 出包后确认生成并可下载 `latest.yml` 与安装包；④ 接入代码签名证书后开启 `verifyUpdateCodeSignature`。在此之前不得对外宣称“支持自动更新”。

## 7. 门禁⑦ 构建可重跑记录

- 版本元数据：`client/package.json` name=`challenge-daily`，version=`3.11.1`，appId=`com.challenge.daily`，productName=`ChallengeDaily`。
- 构建命令（Windows 出包环境）：
  1. `cd client`
  2. `npm install`（依据 `package-lock.json`，lockfileVersion 3）
  3. `npm run build` = `vite build && electron-builder`
- 产物：输出目录 `client/dist-electron-tmp6`；Windows 目标 `nsis x64` + `portable x64`；图标 `public/icon.ico`；后端脚本/资源经 `extraResources` 打入 `backend/`。
- 可复现性备注：
  - 云主机为 Linux，无法在此实跑 Windows NSIS/portable 打包；本次未产出安装包，构建命令与产物清单按仓库配置如实记录。
  - 版本漂移：`package-lock.json` 根版本仍记为 `3.10.19`，与 `package.json` `3.11.1` 不一致；属 lockfile 未随版本刷新，交版本负责人在下一次 `npm install` 时同步（本次按纪律不 bump、不改锁版本）。

## 8. 本次改动文件归属核对

- 新增：`scripts/security/secret_scan.sh`、`scripts/security/audit-r19-t4.md`、`scripts/hooks/pre-commit`、`scripts/hooks/install-hooks.sh`
- 修改：`client/electron/main.cjs`（日志脱敏、IPC sender 校验）、`client/electron/mubu_sync.cjs`（去 token 前缀日志、显式 sandbox）、`.gitignore`（env 忽略补强）
- 未触碰：`client/src/**`、`core/**`、`services/**`、`routes/**`、`.github/**`、`README.md`、`AGENTS.md`、`RELEASE.md`。

---

# R19-S3 双模型审查返工记录（r19sec2）

- 返工依据：`review-deepseek.txt`、`review-seedlite.txt` 两份独立复审意见。
- 链尾基线：sec worktree `135f387`；本补丁基于该链尾继续。
- 纪律重申：执行者不自判通过；未 bump 版本、未推送；未改动 `client/src`、`core/services/routes`、`.github`、README/AGENTS。

## S3.1 B2 lint 阈值（blocker 复核）

- 改动：`client/package.json` lint 脚本 `--max-warnings 0` → `--max-warnings 137`（按审查记录的冻结基线口径对齐）。
- **实测口径差异（如实标注，未粉饰）**：在云主机用与 lockfile 一致的已装工具链（eslint 8.57.1、@typescript-eslint 7.18.0、eslint-plugin-react 7.37.5）复跑冻结基线 `f0cc7e5`：
  - 基线实测 `✖ 352 problems (37 errors, 315 warnings)`，`npm run lint` exit=1（证据：`evidence/lint-baseline-f0cc7e5.txt`）。
  - 阈值改为 137 后复跑：仍 exit=1（证据：`evidence/lint-rerun.txt`）。
- 结论与边界：
  - `--max-warnings` 只约束 warning 数量，**不影响 error**；37 条 error 全部位于 `client/src/**`（如 `ai.ts` `while(true)` 触发 no-constant-condition、空 `catch {}` 触发 no-empty），属 T1 禁动范围，本补丁无权修改。
  - 审查记录的“0 errors / 137 warnings”与本环境实测“37 errors / 315 warnings”不一致；差异来源未在本轮闭环（可能与依赖快照/规则版本有关），留待 T1 或出包环境复核。本补丁不宣称 lint 已转绿。

## S3.2 M1 日志脱敏（major，修复假绿）

- 整改：脱敏纯函数从 `main.cjs` 内联挪到可测模块 `client/electron/security/redact.cjs`；`main.cjs` 仅保留 `_redactSecrets` 别名引用。
- 正则兼容：键名/值两侧引号均改为可选，覆盖 JSON 双引号、Python repr 单引号、无引号 .env 赋值；Bearer 分支同步兼容包裹引号。
- jest 用例：`client/electron/security/redact.test.cjs`，8 条用例全过，exit=0（证据：`evidence/jest-redact.txt`）。

### 已覆盖格式
| 格式 | 示例输入 | 结果 |
|---|---|---|
| 无引号 .env 赋值 | `token=abcdef1234567890abcdef1234567890` | `token=***REDACTED***` |
| JSON 双引号 | `{"api_key": "abc..."}` | `{api_key=***REDACTED***}` |
| Python repr 单引号 | `{'token': 'abc...'}` | `{token=***REDACTED***}` |
| Authorization Bearer（JSON 包裹） | `{"Authorization":"Bearer abc..."}` | `{Authorization: Bearer ***REDACTED***}` |
| Cookie 头 | `cookie: SESSIONID=abc...` | `cookie=***REDACTED***` |

### 明确不覆盖（已知边界，不宣称全量）
- 凭据被拆到多个日志字段/多行；
- base64 / JWT 分段编码后未命中敏感键名；
- 未使用 api_key/secret/token/password/passwd/auth_token/cookie 等键名承载的值；
- 不做熵值猜测（不含敏感键名的长随机串保持原样，用例已固定该行为）。

## S3.3 M2 子窗导航 / 开窗守卫（双模型分歧实证复核）

- 复核方式：grep 主进程与幕布模块，逐窗核对 `will-navigate` 与 `setWindowOpenHandler` 注册点。
- 整改：抽出共用守卫 `attachNavigationGuard(win, allowRemoteOrigins)`（main.cjs）；第一方子窗仅放行本地资源（dev `localhost:5173` / 打包 `file://`），内部开窗一律拒绝、http(s) 外链交系统浏览器。幕布远程窗使用 `_attachMubuGuard`，仅放行 `https://mubu.com` / `https://www.mubu.com` 同源；第三方 OAuth 跳转若被拦截需在白名单显式补源（当前未登记其他源）。

### 逐窗核查表
| 窗口 | 实例变量 / 模块 | will-navigate | setWindowOpenHandler | CSP session | 备注 |
|---|---|---|---|---|---|
| 主窗 | `mainWindow`（main.cjs:616） | ✅ `attachNavigationGuard` | ✅ 拒绝内部开窗 | ✅ 主窗 onHeadersReceived 严格 CSP | 本地资源放行 |
| 宠物窗 | `petWindow`（main.cjs:658） | ✅ `attachNavigationGuard` | ✅ 拒绝内部开窗 | ✅ `applyCSPToSession` | 本地资源放行 |
| 待办悬浮窗 | `todoFloatingWindow`（main.cjs:724） | ✅ `attachNavigationGuard` | ✅ 拒绝内部开窗 | ✅ `applyCSPToSession` | 本地资源放行 |
| 番茄悬浮窗 | `pomodoroWidget`（main.cjs:781） | ✅ `attachNavigationGuard` | ✅ 拒绝内部开窗 | ✅ `applyCSPToSession` | 本地资源放行 |
| 幕布登录窗 | `_loginWindow`（mubu_sync.cjs:355） | ✅ `_attachMubuGuard`，限 mubu.com 同源 | ✅ 拒绝内部开窗 | partition `persist:mubu` | 远程 OAuth 源未登记 |
| 幕布同步窗 | `_syncWindow`（mubu_sync.cjs:409） | ✅ `_attachMubuGuard`，限 mubu.com 同源 | ✅ 拒绝内部开窗 | partition `persist:mubu` | 隐藏无头窗 |

- 复核结论：首轮审查中“仅主窗注册”与“6 窗均在位”两种说法均不准确；首轮结束时仅主窗有守卫，本轮已补齐其余 5 窗。

## S3.4 敏感通道 sender 收口（minor / m3）

- 问题：原 `isFromMainWindow` 第三层用 `file://` + dist 路径前缀比对兜底；宠物/待办/番茄子窗加载同一 dist，前缀比对会全部命中，敏感通道实际对所有第一方窗开放，与“仅主窗取令牌”口径不符。
- 整改：**删除** file:// 前缀兜底；收口口径改为 webContents 引用比较 + webContents id 白名单比对；窗口销毁或 sender 缺失时默认拒绝。
- 受保护通道（仍走 `isFromMainWindow`）：`get-api-token`、`set-auto-start`、`mubu:login`、`mubu:sync-now`、`mubu:sync-status`、`check-for-updates`、`download-update`、`install-update`、`windows-hello`、`get-windows-location`。

## S3.5 secret_scan.sh 健壮性返工

| # | 问题 | 整改 |
|---|---|---|
| 1 | `--diff-filter=ACM` 漏掉重命名/类型变更 | 改为 `ACMRT`（R=renamed，T=type-changed） |
| 2 | `for f in $files` 按空白分词，破坏空格/中文路径 | 改为 `while IFS= read -r f … done <<< "$files"` |
| 3 | 占位符子串匹配（test/none/null 出现在值内部即放行） | 收窄为整词精确匹配 + 已知示例前缀（your-/example/dummy/placeholder/test- 等）；`abcnone123…` 这类长值不再被子串放行 |
| 4 | secret-assignment 正则强制引号，漏无引号 .env 赋值 | 值两侧引号改为可选 |
| 5 | blob/文件读取失败静默 continue（fail-open） | 改为 fail-closed：读取失败记 BLOCK 并计入 hits，退出码 1 |
| 6 | 缺云厂商密钥规则 | 补 AWS secret access key、阿里云 AK（LTAI）、腾讯云 SecretId（AKID）；原 AKIA 规则保留 |

- 附加修复：git 命令加 `-c core.quotepath=false`，保留中文/非 ASCII 路径原文，避免路径转义后 `git show` 取不到暂存内容。
- 值字符集收窄：secret-assignment 的 RHS 不含 `.`（排除 `self.x`/`config.x`/`secrets.x`/`localStorage.x` 这类对象属性表达式），避免代码调用形态被误判为字面量密钥。
- 样本证据（`evidence/`）：
  - 脏样本（GitHub token / AWS AKIA / 阿里云 AK / OpenAI sk / 无引号 token 赋值，文件名含空格与中文）：**exit=1**，hits=5（`scan-dirty-sample.txt`）。
  - 干净样本（none/null/your-placeholder/example 等占位符 + 普通日志）：**exit=0**，hits=0（`scan-clean-sample.txt`）。
  - 边界验证：值内含 `none` 子串的长随机串按收紧口径被拦截 exit=1（本轮手工复跑，未单独落盘）。
- 已知残留误报（audit 全树模式）：文档内示例密钥串、`generate_secure_token` 这类函数名形态仍会被命中；staged 拦截命中后以人工确认为准，不影响钩子 fail-closed 语义。

## S3.6 m4 非敏感 IPC 通道登记（残留如实记录）

未补 sender 校验的通道均为本地窗口控制 / 展示类，不返回凭据、不写持久状态、不触达后端写接口：

| 类别 | 通道 | 残留风险评估 |
|---|---|---|
| 窗口控制 | `window-minimize/maximize/close/show`、`pet-toggle`、`pet-get-visible` | 仅改变窗口可见性/状态，低风险 |
| 悬浮窗状态 | `todo-floating:get-state/enable/disable/expand/collapse/set-always-on-top/open-main-todo` | 仅本地 UI 状态，低风险 |
| 拖拽 | `pet-window-drag`、`todo-floating:drag-start/move/end` | 仅传坐标，无数据回传，低风险 |
| 展示推送 | `pomodoro-widget-update/hide/click`、`pet-activity-update`、`distraction-alert`、`show-notification` | 内容为展示文本；通知标题/正文来源是渲染进程，不构成凭据泄露 |
| 非敏感读取 | `get-backend-port`、`get-app-version` | 返回本地端口号/版本号，非秘密信息 |

- 说明：拖拽/展示类通道刻意不对主窗收口——子窗需要自我控制；若后续出现子窗持有的特权能力，应在该通道注册点补 sender 校验。

## S3.7 本轮改动文件归属核对

- 新增：`client/electron/security/redact.cjs`、`client/electron/security/redact.test.cjs`
- 修改：`client/electron/main.cjs`（脱敏模块接入、导航守卫、敏感通道收口）、`client/electron/mubu_sync.cjs`（幕布窗导航守卫）、`client/jest.config.cjs`（testMatch 纳入 electron .cjs 用例）、`client/package.json`（lint 阈值）、`scripts/security/secret_scan.sh`（六项健壮性）、本审计记录
- 未触碰：`client/src/**`、`core/**`、`services/**`、`routes/**`、`.github/**`、README/AGENTS/RELEASE。

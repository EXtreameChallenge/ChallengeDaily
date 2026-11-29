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

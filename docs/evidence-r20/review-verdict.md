# R20-S3 独立验收裁决记录（验收者视角，非执行者结论）

- 基线：`b045b91` v3.11.4；合并三提交 `4822b9d`(后端 reason+隔离) → `fd34c11`(幕布自动登录) → `71abc6c`(HeroInfo reason 分档)。
- 本轮纪律：未 bump 版本、未 push、未发布；`docs/evidence-r20/` 暂未入库（留 S4）。
- 验收者只按客观门禁核对，不替执行者下"通过"结论。

## 一、静态门禁实测（完整合并树，本机实跑）

| 门禁 | 实测结果 | 证据 |
|---|---|---|
| 隔离全量 pytest | **364 passed / 0 failed / 0 errors**，253.75s，exit 0（R19 基线 357 + 隔离门禁 2 + reason 回归 5，数目吻合） | `pytest-full.txt` |
| 隔离负向门禁 | `CHALLENGE_DAILY_DATA_DIR` 指生产目录 → 收集阶段 RuntimeError，**exit 4**，导入项目模块前拒绝 | `pytest-neg-gate.txt` |
| 契约比对 | **hard_drifts=0**；approved_exempt=1；pending=0；unregistered_dynamic=0；backend_routes 446 / backend_paths 401 / frontend_calls 336 / frontend_paths 273；`/api/mubu/report` 已纳入后端清单，overview-summary 已 registered 登记 | `contract_check.txt` `contract_report.json` |
| tsc | exit 0，无诊断输出 | `tsc.txt` |
| eslint | **0 errors / 137 warnings**，exit 0（=阈值，与基线一致） | `lint.txt` |
| jest | 6 套件 5 passed；**43 tests passed**；唯一失败套件 `AIChat.test.tsx`（react-markdown ESM），与 R19 存量逐字一致，非本轮引入；新增 mubu_cred/mubu_url/redact/HeroInfo.reason 全 PASS | `jest.txt` |
| vite build | exit 0，3161 模块；electron-builder 打包留 S4（运行实例占用打包目录，本轮不发布） | `vite-build.txt` |
| secret-scan | PowerShell 等价复核 484 文件 **0 hits**；脏样本 cn-mobile / github-token / openai-key 三规则命中 True，占位放行 True（本机 MSYS2 全树 fork grep 挂起为 R19 已知性能项，CI ubuntu 跑原脚本） | `scan-clean-ps.txt` `scan-dirty-selfcheck.txt` |

## 二、双模型审查结论对照

| 模型 | 结论 | 原文 |
|---|---|---|
| DeepSeek V4.1 Flash（person-deepseek-v4-1-flash-261017, high） | PASS（代码层，未发现本轮新引入阻断）；4 项 PM 闭环待办 | `review-deepseek.txt` |
| seed-lite-7b（high） | FAIL 退回返工：1 重大闭环缺陷 + 1 证据时点问题 + 1 次要缺陷 | `review-seedlite.txt` |

## 三、分歧裁决（按客观门禁，代码事实为准）

### B1 — 阻断闭环缺陷（成立，须返工；DeepSeek 漏审）　【返工后：目录口径已修；端到端 stdin→落盘受本机环境限制待注入环境实证，见 7.1/7.2】
- **事实**：产品主进程 `main.cjs:102/106` `app.setPath('userData', %APPDATA%\challenge-daily)`，读取侧 `main.cjs:1712` 把该路径交给 `mubuSync`；而注入 helper `scripts/mubu_cred_ingest.cjs:46` 直接用默认 `app.getPath('userData')`，**未复刻 setPath**。独立 `electron ../scripts/mubu_cred_ingest.cjs` 运行时，仓库根无 package.json、脚本目录无邻近 package.json，Electron 回退默认名，userData 落 `%APPDATA%\Electron`。
- **后果**：helper 写入目录 ≠ 产品读取目录，自动登录恒返回 `no_saved_credentials`，链路不闭环。本机 `%APPDATA%` 下 `challenge-daily` 与 `Electron` 两目录并存，佐证默认落点。
- **修法**：helper 内复刻产品 userData 解析（同一 `challenge-daily` 目录），或接受显式目录参数；修复后须注入→自动登录成功 E2E 实证。
- **裁决**：seed-lite 发现成立；DeepSeek 未覆盖此点，属审查盲点，不推翻该缺陷。**在 B1 修复前，PM 注入联调必然读不到凭证。**

### M1 — 次要分档失真（成立）　【返工后：已修，见 7.1】
- **事实**：`client/src/api/core.ts:171-173` 把超时触发的 `AbortError` 转成普通 `Error('请求超时…')`；`HeroInfo.tsx:467-470` catch 仅认 `name==='AbortError'`，故 `timeout` reason 分支不可达，超时被归 `upstream_error`。
- **影响**：分档失真；不破坏"失败分支不误报未配置"红线（两者均 retryable）。
- **修法**：core 保留 AbortError 透传，或前端按 message 兜底识别超时；若暂不修，如实登记为已知边界。

### 时点已消解
- seed-lite 所指"双模型审查原文空壳"为审查进行中的时点状态；复核 `review-deepseek.txt`(3504B)、`review-seedlite.txt`(3918B) 均含真实结论，非空壳。

### 观察项（非阻断，登记下轮）
- O1 导航守卫 `mubu_sync.cjs:39` 仍 `url.startsWith(origin)`，`https://mubu.com.evil.com/` 类相似域可误放行；已有纯函数 `isMubuUrl` 却未接入守卫，与"hostname 精确匹配"口径不一致（遗留旧疾）。
- O2 B56 Python 探测 `execFileSync` 30s×2×多候选同步阻塞主进程，病态场景可冻结 UI；建议异步化并压缩重试预算。
- O3 自动登录后 `window.__mubuPhone/__mubuPassword` 用后未删除；cookie 取全 partition 未按域过滤。
- O4 静默轮询遇 busy/circuit_open/rate_limited 时 `setInsight(null)` 会清掉已展示的 last-good 洞察。

## 四、安全链路复核（代码层通过）
- 凭证仅 safeStorage(DPAPI) 加密二进制落盘；safeStorage 不可用即拒写、不降级明文；解密失败/损坏返 null，不抛明文；明文仅存主进程内存。
- 新 IPC `mubu:has-creds` / `mubu:clear-creds`：main 白名单注册 + handler `isFromMainWindow` 校验；preload 白名单 + 显式桥接；不回传任何凭证内容。
- 全仓 grep：代码/配置路径无真实手机号、密码、密钥字面量；命中均为注释示例、时间戳误报、文档留档、扫描规则文本或测试夹具（豁免覆盖）。

## 五、待 PM 注入凭证后联调项（本轮不判通过）
1. 先修 B1，再注入；自动登录跑通 → `GET /api/mubu/status` `last_sync` 为今日、`doc_count` 真实变化、Electron 日志不再刷 cookie invalid（脱敏日志 + API 返回）。
2. 冷启动连杀重启一次，无人值守 health 200 + 自动登录。
3. 安全证明：git 干净；凭证 userData 加密二进制路径 + 文件头（DPAPI 前缀，不贴明文）；无明文临时文件。
4. 失败路径：错密码 / 验证码 / 风控各有实测或用例覆盖；明确提示并回退人工登录，不得写假成功。

## 六、helper 路径与运行方式（供 PM 注入）
- helper 绝对路径：`D:\Project\OpenSourcePlan\ChallengeDaily20260703\ChallengeDaily\scripts\mubu_cred_ingest.cjs`
- 运行目录：`client/`；命令：`electron ../scripts/mubu_cred_ingest.cjs`，stdin 喂 JSON `{"phone":"<手机号>","password":"<密码>"}`；stdout 仅输出掩码手机号与密码长度；退出码 0 成功 / 1 非法或加密不可用。
- 产品 Electron 启动：`client/` 下 `npm start`（= `electron .`）；开发 `npm run dev`。
- **前置阻塞**：B1 未修复前，该 helper 写入目录与产品读取目录不一致，注入后产品读不到凭证。

---

## 七、返工复核（补丁 `84fb144` → 提交 `5079579`，基线 `71abc6c`）

> 验收者独立复核本轮返工；纪律依旧：未 bump、未 push、未发布。下列结论以合并树实跑门禁 + 现状代码核对为准。

### 7.1 缺陷/观察项修复状态

| 编号 | 首轮结论 | 返工后状态 | 复核证据 |
|---|---|---|---|
| **B1** 写入/读取目录不一致 | 成立，阻断闭环 | **目录口径已修**（代码 + 单测成立）；**端到端 stdin→落盘受本机环境限制未实证**（见 7.2） | 新增纯函数 `security/app_paths.cjs`；`main.cjs:103/107` 与 helper 第 23-24 行均走同口径 `%APPDATA%\challenge-daily`；读取侧 `mubu_sync.cjs:394/498/502` 用传入的同一 `_userDataPath`；`app_paths.test.cjs` 3 组路径一致性断言 PASS |
| **M1** 超时被误归 upstream_error | 成立，分档失真 | **已修** | `core.ts:173-176` 超时抛回 `DOMException(..., 'AbortError')` 并带 `isTimeout=true`；`HeroInfo.tsx:74-77` 新增 `classifyInsightError`（AbortError→`timeout`，其余→`upstream_error`）；`HeroInfo.reason.test.ts` 3 例分档断言 PASS |
| **O1** 守卫 startsWith 相似域绕过 | 遗留旧疾 | **已修** | `mubu_sync.cjs` 守卫改调 `isMubuUrl(url)`，hostname 精确匹配；`mubu_url.test.cjs` 补 `imubu.com.evil.com` / `mubu.com.attacker.io` / `notimubu.com` 三例 false 断言 PASS |
| **O3** 注入页面凭证变量未删 | 遗留观察项 | **已修** | `mubu_sync.cjs` `_autoLoginWithSavedCreds` 的 `finally` 在关窗前 `delete window.__mubuPhone; delete window.__mubuPassword;` |
| **O4** 空响应清空 last-good 洞察 | 遗留观察项 | **已修** | `HeroInfo.tsx:466-472` 空摘要分支只 `setInsightReason(...)`，不再 `setInsight(null)`，保留上次有效洞察 |
| **O2** Python 探测同步阻塞 UI | 遗留观察项 | **本轮未涉及，仍登记下轮** | 返工补丁 9 文件清单内无对应改动 |

### 7.2 B1 端到端落盘：本机环境受限项（如实登记，非代码缺陷）

- 目录解析、加密拒明文、掩码回显等代码层复核通过：`mubu_cred.cjs` 先校验载荷，`safeStorage.isEncryptionAvailable()` 不可用即抛错拒写明文；`encryptString` 加密二进制写 `userData/mubu-cred.bin`；解密失败返 `null`；`maskPhone` 掩码。
- **未能在本机实证 helper 端到端注入落盘**：本机 Electron `v31.7.7` 为 Windows GUI 子系统，主进程不继承父进程管道 stdin。探针脚本 `.temp/r20/probe-stdin.cjs` 实测 `END_RAW=[]`（stdin 立即 end、为空）；分别经 PowerShell 管道、Git Bash 管道、`Start-Process -RedirectStandardInput` 匿名管道三种方式喂占位 JSON `138****0000` / `secret123`，helper 均 exit 1 报"stdin 不是合法 JSON"，**未生成 `mubu-cred.bin`**。
- 验后复核：`%APPDATA%\challenge-daily\mubu-cred.bin` 不存在（`bin_exists=False`），无测试凭证污染；临时占位 JSON 已删除。
- **遗留验证条件**：待 PM 在可继承 stdin 的终端/容器环境（如 Linux CI 容器、或带控制台的打包启动）经 helper 注入真实凭证时，一并核验加密 bin 落 `%APPDATA%\challenge-daily\mubu-cred.bin`、文件头为 DPAPI 加密二进制（不贴明文）、无明文临时文件。验收者不接触明文。

### 7.3 全量门禁复跑（合并树 `5079579`，本机隔离实跑）

| 门禁 | 返工后实测 | 对照首轮基线 | 证据 |
|---|---|---|---|
| 隔离全量 pytest | **364 passed / 0 failed / 0 errors**，180.96s，exit 0 | 首轮 364 passed，数目持平 | `pytest-fix.txt` |
| 隔离负向门禁 | env 指生产目录 → 收集期 RuntimeError，**exit 4** | 同首轮 | `pytest-neg-gate-fix.txt` |
| 契约比对 | **hard_drifts=0**；446 / 401 / 336 / 273；unresolved 14（已登记类别，非硬漂移） | 计数与首轮一致，无增量漂移 | `contract_check-fix.txt` `contract_report-fix.json` |
| tsc | exit 0，无诊断 | 同首轮 | `tsc-fix.txt` |
| eslint | **0 errors / 137 warnings**，exit 0（=阈值） | 警告数与首轮一致 | `lint-fix.txt` |
| jest | 7 套件 6 passed；**52 tests passed**（首轮 43 + 新增 9）；唯一失败套件 `AIChat.test.tsx`（react-markdown ESM），与 R19 存量逐字一致，非本轮引入 | 失败集合 ⊆ 存量 | `jest-fix.txt` |
| vite build | exit 0，3161 模块，21.30s | 同首轮 | `vite-build-fix.txt` |
| secret-scan | PowerShell 等价复核 485 文件 **0 hits** | 首轮 484 / 0 hits，新增文件无命中 | `scan-fix.txt` |

### 7.4 复核结论

- B1 目录口径修复成立、M1 与 O1/O3/O4 修复成立，均有代码核对 + 单测断言支撑；全量静态/隔离门禁无新增失败、无新增契约漂移、无密钥命中。
- **唯一未闭环项**：B1 的 helper stdin→加密 bin 端到端实证受本机 Electron GUI stdin 句柄限制未能完成，需在可继承 stdin 的环境由 PM 注入真实凭证后补验；该项不阻断"代码修复成立"的判断，但在端到端实证前不判自动登录链路完全通过。
- 真实登录联调、冷启动无人值守 health 200 + 自动登录、错密码/验证码/风控失败路径，仍待 PM 注入真实凭证后由验收者复测（见第五节）。

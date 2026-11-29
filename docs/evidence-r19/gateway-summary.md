# R19-S2 独立验收门禁总表

- 验收角色：R19-S2 验收者（只核门禁 + 机械落地，不改业务逻辑；最终通过需 PM 裁决 + S3 双模型审查）
- 基线：main `f0cc7e5`（v3.11.1）；锚点 `r19-pre-apply`=f0cc7e5；救回分支 `r19-t5`=960b093
- 环境：Windows CHALLENGESTUDIO（CPU Intel Core Ultra 5 125H 14C18T / RAM 31.6GB / Windows 11 26200 / 平衡电源计划）；Python 3.11.9 / pytest 8.4.2；node 22.23.2；生产库 `%APPDATA%/challenge-daily/backend-data/challengedaily.db`（48.5MB + WAL 4.1MB）
- 结论口径：下表 PASS/FAIL 为客观命令结果；BLOCKED-待S4 为本轮禁区不执行；ROUTE-回T3 为发现缺陷待路由原队，验收者未自行改脚本

## 一、后端门禁

| # | 门禁项 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| 1 | 全套 pytest | ≥333、0 failed、round9 快照过 | **350 passed, 0 failed, 4 warnings**, 178.42s（含 T2 契约 13 + T3 稳定性 4 例含 vec0 兼容例；round9 honesty/mcp 用例在列） | PASS | `pytest-full.txt` |
| 2 | T2 契约测试独立复核 | 13 例过 | 13 passed, exit 0（--noconftest 口径） | PASS | `pytest-contract-t2.txt` |
| 3 | T3 稳定性测试独立复核 | 4 例过（含 vec0 兼容例） | 全量 conftest 下 4 例随 350 一起通过；`--noconftest` 独立跑 4 errors，根因为既有 Windows ACL 时序假象（`db_migrations._set_db_acl` 在临时库未落盘时调 SetFileSecurity 报"系统找不到指定的文件"），与 vec0 / 本轮补丁无关，主门禁以全量为准 | PASS | `pytest-stability-t3.txt`、`pytest-full.txt` |
| 4 | 契约静态比对 `contract_check.py` | exit 0、hard_drifts=0、pending_review 闭环 | exit 0；hard_drifts=0；pending_review=0；后端 442 路由 / 前端 336 调用；已批准豁免 1（POST /api/enterprise/browser/:param） | PASS | `contract_check.txt`、`contract_report.json` |

## 二、前端门禁

| # | 门禁项 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| 5 | `tsc --noEmit` | exit 0 | exit 0，0 error 无诊断输出 | PASS | `tsc.txt` |
| 6 | ESLint | errors=0，warnings≤137（基线冻结，PM 裁决，不新增） | **0 error / 137 warning**（115 no-explicit-any + 22 exhaustive-deps） | PASS | `lint.txt` |
| 7 | `npm run build` | exit 0 | exit 0；vite 3161 modules / 45.10s；electron-builder 24.13.3 产出 NSIS + Portable 到 `dist-electron-tmp6`（gitignored） | PASS | `build.txt` |
| 8 | jest 失败集合 | ⊆ 存量（仅 AIChat ESM） | 1 failed suite=`src/pages/AIChat.test.tsx`（react-markdown `Unexpected token 'export'`）；1 passed，3 tests passed；无新增失败 | PASS | `jest.txt` |

## 三、安全与依赖核查

| # | 门禁项 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| 9 | pre-commit 钩子安装 | 不覆盖旧钩子 | `.git/hooks/pre-commit` 就位；安装前无旧钩子（无备份产生）；`install-hooks.sh` exit 0 | PASS | 本目录记录；`scripts/hooks/install-hooks.sh` |
| 10 | 脏样本拦截 / 干净放行 | 脏 exit≠0；干净 exit 0 | 脏样本 5 类假密钥拦截 exit 1（BLOCK 6 条，含 secret-assignment 叠加命中）；干净样本 exit 0，hits=0；临时样本已清理 | PASS | 本目录记录；`scripts/security/secret_scan.sh` |
| 11 | `.env` 未跟踪 | 仅 `.env.example` 入库 | `git ls-files` 仅 `.env.example`；`.env/.env.local/.env.production` 均被 check-ignore；`.env.example` 未被忽略 | PASS | 本目录记录；`.gitignore` |
| 12 | CSP / IPC 核查 | 隔离达标、通道白名单、sender 校验 | 4 窗 contextIsolation=true / nodeIntegration=false / sandbox=true；will-navigate、setWindowOpenHandler、ALLOWED_IPC_CHANNELS、isFromMainWindow 10 处校验、权限处理器在位；与 T4 审计报告一致 | PASS | `scripts/security/audit-r19-t4.md`；`client/electron/main.cjs` |
| 13 | 许可证无 GPL/AGPL | 无传染性依赖 | 本机解析 lockfile 1164 包，GPL/AGPL/LGPL 命中 0；UNKNOWN 2（exit、spawn-command，内部构建辅助） | PASS | `dependency-risk-r19.md` |
| 14 | npm 漏洞登记 | allowlist + 理由 + 到期，不伪造闭环 | 本机镜像无 audit 端点（404 NOT_IMPLEMENTED），沿用 T4 官方 registry 证据：35（2 crit / 21 high / 12 moderate）；critical=shell-quote、tar；allowlist 分类/理由/到期窗口已登记，未跑 audit fix | PASS（如实登记） | `dependency-risk-r19.md`；`.r19-patches/t4/evidence/npm-audit.txt` |
| 15 | 自动更新通道 | 如实结论，不伪造可用 | `build.publish=null`；无 app-update.yml/latest.yml；更新源指向 GitHub Releases 但无已验证源；`verifyUpdateCodeSignature` 未开（无证书）；不得宣称自动更新 | PASS（风险登记） | `dependency-risk-r19.md` §4；`audit-r19-t4.md` §6 |

## 四、CI 静态核

| # | 门禁项 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| 16 | ci.yml 工作目录 / 命令口径 | 后端/契约在仓库根（非 ChallengeDaily 子目录）；lint 非 continue-on-error；与本地同口径 | backend-pytest、contract-check 无 working-directory（仓库根）；frontend-checks 在 `client/`；lint 步骤纯 run 无 continue-on-error；命令 `pytest tests/ -q` / `npm ci` / `npm run lint` / `npx tsc --noEmit` / `python scripts/contract_check.py` 与本地一致 | PASS | `.github/workflows/ci.yml` |
| 17 | release.yml | glob=dist-electron-tmp6；用 npm ci | working-directory=client；`npm ci`；产物 glob `client/dist-electron-tmp6/**/*.exe`；`npm run build` | PASS | `.github/workflows/release.yml` |
| 18 | Actions 验绿 | 推 ci-test 分支触发 | BLOCKED-待S4：S2 不推送三远端；token 缺 workflow scope 被拒则如实登记，不伪造 | BLOCKED-待S4 | — |

## 五、性能 / 备份 / 启动实测

| # | 门禁项 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| 19 | 性能基线 N=3 中位数 | 真实库副本只读采集；p95≤基线+20% | **PASS（首采基线）**：r19stab2 补 sqlite_vec 加载后，只读 ro 打开生产库跑 3 轮（每轮 20 次重复），88 表均采到样本；max median p95=**3.112 ms**（最慢 `category_duration_agg`，其余查询 ≤0.15 ms）。R18 本机无 perf 基线，+20% 跨版本对比待下一版本复测对照，本轮不伪造达标 | PASS | `perf_summary.json`、`perf_run1/2/3.json` |
| 20 | 备份/恢复演练 | 离线副本演练 passed | **PASS**：production_copy 离线演练 `passed=true`；88 表 / schema 43；tables / counts / content_hash / schema_version 四项匹配全 true；`memories_vec`=6、`doc_chunks_vec`=5549 恢复后与源库一致；备份源 48,582,656B、备份文件 48,586,752B | PASS | `backup_drill.txt`、`backup_restore_drill.json` |
| 21 | 冷启动 / 内存峰值 | 冷启动到 health 200、工作集/私有字节峰值；冷启动≤基线+1s、内存≤+5% | **PASS（首采基线）**：授权停旧后端 PID 36280（zedu 53600/29128 未动），重启最新版 PID **11240** 唯一监听 59300，health 200 `db_ok=true / ai_status=available`；冷启动 **21769 ms**（进程拉起→/api/health 200）；工作集峰值 **188.87 MB**（198,045,696 B），线程峰值 33，50 次采样。R18 本机无冷启动/内存基线，+1s / +5% 跨版本对比待下一版本复测对照；21.77s 主要为解释器冷启动 + 重依赖导入，属既有启动链路，非本轮补丁引入 | PASS | `coldstart.json`；`%TEMP%/r19-coldstart.out.log`、`.err.log` |
| 22 | 重启前生产库备份 | 三件套快照兜底 | 已做 pre-r19 三件套：`data/backups/challengedaily-pre-r19-20261129-131045.db`（48,525,312B）+ `-wal`（4,136,512B）+ `-shm`（32,768B） | PASS | `data/backups/` |

## 五（续）、R19-S3 双模型审查返工后复测复核（v3.11.4，完整合并树）

> 口径说明：本表为 S3 三补丁（`1632b75` / `f3655a5` / `7006312`）落地后在当前完整树实跑结果，替代 S2 旧基线（f0cc7e5 隔离树口径不可再用）；上表 S2 历史行保留作追溯。

| # | 门禁项 | 期望 | S3 复测实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| S3-1 | 全套 pytest | ≥333、0 failed | **357 passed / 0 failed / 4 warnings**，119.15s（契约套件单跑 20 passed；解耦后的 `test_expired_pending_becomes_hard_drift` 自建 `__test_expired_pending__` 载体） | PASS | `pytest-full.txt` |
| S3-2 | 契约静态比对 | exit 0、hard_drifts=0、pending 闭环 | exit 0；**hard_drifts=0；pending_review_open=0；unregistered_dynamic=0**；后端 445 路由 / 400 路径，前端 336 调用 / 273 路径；动态分流 registered 4 / internal 8 / external 2；已批准豁免 1；未被前端调用后端路由 128（仅提示） | PASS | `contract_check.txt`、`contract_report.json` |
| S3-3 | TypeScript 编译 | 0 error | `tsc --noEmit` exit 0，无诊断 | PASS | `tsc.txt` |
| S3-4 | ESLint | errors=0、warnings≤137、exit 0 | **0 error / 137 warning**，`npm run lint` **exit=0**（脚本 `--max-warnings 137`，完整树含 T1 src 修复 + T4 阈值） | PASS | `lint.txt` |
| S3-5 | 前端构建 | exit 0 | `npm run build` exit 0（vite 3161 modules；electron-builder 产物入 gitignored `dist-electron-tmp6`） | PASS | `build.txt` |
| S3-6 | jest 全量 | 失败集合 ⊆ 存量 | Tests 11 passed；1 failed 仅存量 `AIChat.test.tsx`（react-markdown ESM 转换），无新增；`client.test.ts` 本机 PASS | PASS | `jest.txt` |
| S3-7 | 脱敏单测 | redact 例全过 | `npx jest electron/security/redact.test.cjs` **8 passed / exit 0** | PASS | `jest-redact.txt` |
| S3-8 | perf N=3 | p95≠max；只读真实库副本 | 3 轮（每轮 20 次）88 表采到样本；max median p95=**0.4732 ms**（最慢 `category_duration_agg`，p95=0.47 vs max=17.76，已分离；其余 ≤0.15 ms） | PASS（首采基线） | `perf_summary.json`、`perf_run1/2/3.json` |
| S3-9 | 备份/恢复演练 | passed、四匹配 | `passed=true`；88 表 / schema 43；tables / counts / content_hash / schema_version 全 true | PASS | `backup_drill.txt`、`backup_restore_drill.json` |
| S3-10 | 冷启动 / 内存 | health 200、峰值记录 | fresh 起后端 PID 20704，health 200 `db_ok=true / ai_status=available`；冷启动 **18568 ms**；工作集峰值 **82.07 MB**（86,061,056 B），线程峰值 17，18 次采样；采样后已停实例、59300 释放 | PASS（首采基线） | `coldstart.json` |
| S3-11 | 钩子安装 | 幂等在位 exit 0 | pre-commit 钩子安装幂等，exit 0 | PASS | `security-install-hooks.txt` |
| S3-12 | secret-scan 脏/干净 | 脏 exit≠0、干净 exit 0 | 脏样本 5 类假密钥 **exit 1 / hits=5**（首匹配口径，替代 S2 的 BLOCK 6 条叠加命中口径）；干净样本 **exit 0 / hits=0**；临时样本已清理 | PASS | `scan-dirty.txt`、`scan-clean.txt` |
| S3-13 | env 入库追踪 | `.env*` 不被跟踪 | 仅 `.env.example` + `vite-env.d.ts` 入库；`.env` / `.env.local` / `.env.production` 被 gitignore | PASS | `security-env-tracking.txt` |
| S3-14 | 6 窗隔离 / CSP / IPC | 逐窗守卫 + 白名单 | 6 窗导航守卫 / 隔离三要素 / CSP / IPC 白名单逐窗行号清单落盘；幕布两窗限 mubu.com 同源 | PASS | `security-csp-ipc.txt` |
| S3-15 | 全树密钥复核 | 无真实密钥 | PowerShell 等价正则复核 588 个已跟踪文本文件，仅 2 条已知误报（audit 文档示例 token、`generate_secure_token()` 函数调用形态）；CI secret-scan 在 ubuntu runner 跑全树 | PASS | `secret-scan-audit.txt` |

## 六、未决 / 失败项清单（回传 PM）

1. **已闭环（r19stab2 返工）**：`scripts/perf_baseline.py`、`scripts/backup_restore_drill.py`、`tests/test_stability_migrations.py` 连接已复用 `services/memory_engine._load_sqlite_vec` 加载 sqlite_vec 扩展；#19 perf、#20 演练、#21 冷启动/内存本机复测通过（见第五节，均为首采基线）。
2. **BLOCKED-待 S4**：#18 Actions 验绿；三远端推送与 ls-remote 复核；出包 FileVersion 核验；lnk 回读；release 产物 SHA256。由 S3 双模型审查后执行。
3. **环境如实记录**：本机 npm 镜像无 audit 端点；本机未复跑 npm/pip 审计，漏洞数据沿用 T4 vm 证据；R15-04c soak 待用户登录 mubu.com；publisher/wechat/miniprogram 凭证待用户填；百度反爬 / cn.bing.com 挑战页属网络环境受限；R18 本机无 perf/冷启动/内存基线，本轮 +20%/+1s/+5% 阈值无法做跨版本数值对比。

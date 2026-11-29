# R19-S2 独立验收门禁总表

- 验收角色：R19-S2 验收者（只核门禁 + 机械落地，不改业务逻辑；最终通过需 PM 裁决 + S3 双模型审查）
- 基线：main `f0cc7e5`（v3.11.1）；锚点 `r19-pre-apply`=f0cc7e5；救回分支 `r19-t5`=960b093
- 环境：Windows CHALLENGESTUDIO；Python 3.11.9 / pytest 8.4.2；node 20 系；生产库 `%APPDATA%/challenge-daily/backend-data/challengedaily.db`（48.5MB + WAL 4.1MB）
- 结论口径：下表 PASS/FAIL 为客观命令结果；BLOCKED-待S4 为本轮禁区不执行；ROUTE-回T3 为发现缺陷待路由原队，验收者未自行改脚本

## 一、后端门禁

| # | 门禁项 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| 1 | 全套 pytest | ≥333、0 failed、round9 快照过 | **349 passed, 0 failed, 4 warnings**, 306.41s（含 T2 契约 13 + T3 稳定性 3；round9 honesty/mcp 用例在列） | PASS | `pytest-full.txt` |
| 2 | T2 契约测试独立复核 | 13 例过 | 13 passed, exit 0（--noconftest 口径） | PASS | `pytest-contract-t2.txt` |
| 3 | T3 稳定性测试独立复核 | 3 例过（--noconftest 口径） | --noconftest 下 3 errors（vec0 扩展缺口，见 #11）；全量 conftest 下 3 例随 349 一起通过 | PARTIAL | `pytest-stability-t3.txt`、`pytest-full.txt` |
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
| 19 | 性能基线 N=3 中位数 | 真实库副本只读采集；p95≤基线+20% | **ROUTE-回T3**：`perf_baseline.py` 连接未加载 sqlite_vec，遍历表 count 撞 vec0 表报 `no such module: vec0`，exit 1；未采集到延迟样本。探针证实加载扩展后 `memories_vec`=6、`doc_chunks_vec`=5549 可读 | FAIL-待路由 | `perf_run1.txt`、`backup_restore_drill.json`；探针 `C:/Users/Challenge/AppData/Local/Temp/probe_vec_r19.py` |
| 20 | 备份/恢复演练 | 离线副本演练 passed | **ROUTE-回T3**：同 #19 根因，`backup_restore_drill.py` 快照连接未加载扩展，vec0 表 SELECT 报错，exit 1；未完成前后对比 | FAIL-待路由 | `backup_drill.txt`、`backup_restore_drill.json` |
| 21 | 冷启动 / 内存峰值 | 冷启动到 health 200、工作集/私有字节峰值；冷启动≤基线+1s、内存≤+5% | BLOCKED-待S4：S2 不重启生产实例；旧项目后端 PID 36280（59300）未动，其余 modex/zedu 进程未触碰 | BLOCKED-待S4 | — |
| 22 | 重启前生产库备份 | 三件套快照兜底 | 已做 pre-r19 三件套：`data/backups/challengedaily-pre-r19-20261129-131045.db`（48,525,312B）+ `-wal`（4,136,512B）+ `-shm`（32,768B） | PASS | `data/backups/` |

## 六、未决 / 失败项清单（回传 PM）

1. **ROUTE-回 T3（2 项）**：`scripts/perf_baseline.py`、`scripts/backup_restore_drill.py` 的 DB 连接需补 sqlite_vec 扩展加载（`enable_load_extension(True)` → `sqlite_vec.load(conn)` → `enable_load_extension(False)`，可复用 `services/memory_engine.py:_load_sqlite_vec`）；否则本机真实库无法跑通性能与备份门禁。验收者未改 T3 脚本。
2. **BLOCKED-待 S4**：#18 Actions 验绿、#21 冷启动/内存实测；三远端推送、出包 FileVersion 核验、lnk 回读、产物 SHA256。
3. **环境如实记录**：本机 npm 镜像无 audit 端点；本机未复跑 npm/pip 审计，漏洞数据沿用 T4 vm 证据；R15-04c soak 待用户登录 mubu.com；publisher/wechat/miniprogram 凭证待用户填；百度反爬 / cn.bing.com 挑战页属网络环境受限。

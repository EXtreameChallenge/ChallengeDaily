# R19-S2/S3 批次 → 版本 → 提交表

- 基线锚点：`r19-pre-apply` = `f0cc7e5`（main，v3.11.1）
- 版本口径（附录 A 第 7 条）：CI/契约属基础设施，**只用小版本 +1**，主版本不动；3.11.1 → 3.11.2 → 3.11.3 → **3.11.4**
- S3/S4 禁区：不推三远端、不回读 lnk；本轮返工已授权本机重启最新版测冷启动/内存（留 S4：Actions 验绿、出包 FileVersion+SHA256、lnk 回读、账本卡）

| 批次 | 归属 | 改动范围 | 提交 HEAD | 版本 | 门禁结果 |
|---|---|---|---|---|---|
| T3 稳定性 | core/services/main.py、scripts/perf_baseline.py、scripts/backup_restore_drill.py、tests/test_stability_migrations.py、evidence/r19/* | `a969ddc` | 3.11.1（补丁批未 bump） | 全量 pytest 3 例在 conftest 下通过；--noconftest 下本机触发 vec0 扩展缺口（见下） |
| T4 安全 | client/electron/main.cjs、mubu_sync.cjs、scripts/hooks/*、scripts/security/*、.gitignore | `ddbe0f5` | 3.11.1 | 钩子脏样本拦截 exit1 / 干净放行 exit0；.env 未跟踪；隔离/IPC 抽查一致 |
| T2 CI 契约 | .github/workflows/ci.yml、release.yml、scripts/contract_check.py、contract_whitelist.json、tests/test_contract_sync.py、coverage-baseline.json | `a57ff4a` | 3.11.2 | 契约 13 例 passed；hard_drifts=0、pending_review=0；CI 静态核通过 |
| T1 前端质量 | client/.eslintrc.cjs、client/src/** | `8598695` | 3.11.1 | tsc 0 error；lint 0 err/137 warn；build exit0；jest 仅存量 AIChat ESM |
| T5 文档 | README/AGENTS/CLAUDE/CHANGELOG、docs/archive/** | `cc85cbd` | 3.11.1 | 21 文件归档；话术留 docs/ |
| S2 修正 + 收尾 | .gitignore 去 .github 忽略；package.json/lock 3.11.2；whitelist 闭环；manifest 修正；话术 mv；docs/evidence-r19/*；账本 R19 行 | `574c1e9` | 3.11.2 | 见门禁总表 `gateway-summary.md` |
| r19stab2 补丁 | scripts/perf_baseline.py、scripts/backup_restore_drill.py、tests/test_stability_migrations.py 连接补 sqlite_vec 加载（复用 `memory_engine._load_sqlite_vec`）；vec0 快照兼容例（缺扩展则 skip） | `5bbc665` | 3.11.2（补丁批未 bump） | vec0 `no such module` 修复；全量 pytest 350 例在列 |
| S2 返工收尾 | 版本 bump 3.11.3；perf N=3 / 演练 / 冷启动 / 内存复测证据；gateway、批次表、02/03 账本回填 | `9b706b0` | 3.11.3 | 见门禁总表 `gateway-summary.md` 第五节 |
| r19stab3 补丁 | `scripts/perf_baseline.py` p95 真分位 `ceil(0.95*n)-1`；平台条件化标记；schema 版本常量化；`main.py` API 就绪改 `/api/health` 轮询 | `1632b75` | 3.11.3（补丁批未 bump） | p95≠max；轮询 0.5s/30s 超时；perf N=3 max median p95=0.4732 ms |
| r19ci2 补丁 | `requirements.txt` qrcode[pil] 安装行；ci.yml 增 secret-scan 作业；契约白名单 v2（动态分流/pending 到期/exit 分层）；coverage 降级登记；release 前置校验口径 | `f3655a5` | 3.11.3（补丁批未 bump） | 契约 exit 0 / hard_drifts=0 / unregistered=0；动态分流 registered 4 / internal 8 / external 2 |
| r19sec2 补丁 | 脱敏正则补引号/JSON/repr/Bearer/Cookie + 抽纯函数补 8 例；4 本地子窗导航守卫 + 幕布两窗同源；IPC 白名单 + 主窗 id sender 校验；扫描器健壮性六项 + 注释跳过 + 夹具豁免；lint 阈值 137 | `7006312` | 3.11.3（补丁批未 bump） | redact 8 passed；6 窗守卫在位；lint exit=0；脏 exit1 / 干净 exit0 |
| S3 返工收尾 | 版本 bump 3.11.4；全门禁复测证据；4 份安全证据；02/03/批次表/CHANGELOG 回填；两份审查原文入库 | 本地收尾提交（当前 HEAD，见 `git log -1`） | 3.11.4 | 见本节 R19-S3 段 |

## 已闭环 / 留 S4 项

- **已闭环（r19stab2）**：`perf_baseline.py` / `backup_restore_drill.py` 连接已加载 sqlite_vec 扩展；本机真实库 perf N=3 采集（max median p95=3.112 ms）、备份/恢复演练 passed（四项匹配全 true）、冷启动 21769 ms / 工作集峰值 188.87 MB 均已复测落证据。R18 本机无 perf/冷启动/内存基线，本轮为首采基线，+20%/+1s/+5% 跨版本对比待下一版本复测对照。
- **留 S4**：Actions 验绿（推 ci-test；token 缺 workflow scope 被拒则如实登记）；三远端推送与 ls-remote 复核；出包核验 FileVersion；lnk 回读；release 产物 SHA256；账本卡。
- **依赖风险**：npm 35 漏洞（2 crit / 21 high / 12 moderate）allowlist + 理由 + 到期见 `dependency-risk-r19.md`；许可证本机复核 1164 包 0 GPL/AGPL/LGPL；自动更新无已验证源、签名缺失。

# R19-S2 批次 → 版本 → 提交表

- 基线锚点：`r19-pre-apply` = `f0cc7e5`（main，v3.11.1）
- 版本口径（附录 A 第 7 条）：CI/契约属基础设施，**只用小版本 +1**，主版本不动；3.11.1 → **3.11.2**
- S2 禁区：不推三远端、不重启生产、不出包、不回读 lnk（均留 S4，S3 双模型审查后）

| 批次 | 归属 | 改动范围 | 提交 HEAD | 版本 | 门禁结果 |
|---|---|---|---|---|---|
| T3 稳定性 | core/services/main.py、scripts/perf_baseline.py、scripts/backup_restore_drill.py、tests/test_stability_migrations.py、evidence/r19/* | `a969ddc` | 3.11.1（补丁批未 bump） | 全量 pytest 3 例在 conftest 下通过；--noconftest 下本机触发 vec0 扩展缺口（见下） |
| T4 安全 | client/electron/main.cjs、mubu_sync.cjs、scripts/hooks/*、scripts/security/*、.gitignore | `ddbe0f5` | 3.11.1 | 钩子脏样本拦截 exit1 / 干净放行 exit0；.env 未跟踪；隔离/IPC 抽查一致 |
| T2 CI 契约 | .github/workflows/ci.yml、release.yml、scripts/contract_check.py、contract_whitelist.json、tests/test_contract_sync.py、coverage-baseline.json | 待 S2 commit 回填 | 3.11.2 | 契约 13 例 passed；hard_drifts=0、pending_review=0；CI 静态核通过 |
| T1 前端质量 | client/.eslintrc.cjs、client/src/** | `8598695` | 3.11.1 | tsc 0 error；lint 0 err/137 warn；build exit0；jest 仅存量 AIChat ESM |
| T5 文档 | README/AGENTS/CLAUDE/CHANGELOG、docs/archive/** | `cc85cbd` | 3.11.1 | 21 文件归档；话术留 docs/ |
| S2 修正 + 收尾 | .gitignore 去 .github 忽略；package.json/lock 3.11.2；whitelist 闭环；manifest 修正；话术 mv；docs/evidence-r19/*；账本 R19 行 | 待 S2 commit 回填 | 3.11.2 | 见门禁总表 `gateway-summary.md` |

## 待路由 / 留 S4 项（不伪造闭环）

- **待路由 T3**：`perf_baseline.py` / `backup_restore_drill.py` 打开连接未加载 sqlite_vec 扩展，本机真实库（`memories_vec`=6、`doc_chunks_vec`=5549）对 vec0 表 SELECT 报 `no such module: vec0`；加载扩展后探针可读。需 T3 在脚本连接上补 `enable_load_extension` + `sqlite_vec.load(conn)`。
- **留 S4**：冷启动到 health 200 耗时、工作集/私有字节峰值实测；三远端推送与 Actions 验绿（token 缺 workflow scope 被拒则如实登记）；出包核验 FileVersion；lnk 回读；release 产物 SHA256。
- **依赖风险**：npm 35 漏洞（2 crit / 21 high / 12 moderate）allowlist + 理由 + 到期见 `dependency-risk-r19.md`；许可证本机复核 1164 包 0 GPL/AGPL/LGPL；自动更新无已验证源、签名缺失。

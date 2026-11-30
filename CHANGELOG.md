# Changelog

> 版本真源：`client/package.json`。本文件梳理近期版本 **3.10.x → 3.11.5** 的要点；更早历史见 `git log --oneline`。
> 每条要点来自对应提交信息；测试门禁与出包证据以 `docs/memory/03-轮次日志.md` 为准。

## v3.11.5 — 2026-11-30（R20 幕布自动登录链路 + 安全/分档/隔离门禁收口 · S3 真实联调通过）

- **幕布自动登录**：已存凭证自动登录链路落地；主进程拦截幕布请求建立登录态，cookie 有效态经新路由 `POST /api/mubu/report` 上报后端；登录被拒 / 无凭证 / 超时回退人工登录窗，明确 `cookie_invalid` reason，不伪造成功。
- **双域 URL 兼容**：新增纯函数 `mubu_url.isMubuUrl` 做 hostname 精确匹配（`mubu.com` / `imubu.com`）；导航守卫由 `startsWith` 改接该函数，相似域（`mubu.com.evil.com`、`mubu.com.attacker.io`、`notimubu.com`）拒放。
- **B56 修复（Python 探测）**：冷启动首次重依赖 import（mss/flask/waitress）可能超 5s 探测超时；探测超时提高到 30s、每个绝对路径候选重试 1 次、绝对路径优先于 PATH 兜底，修复冷启动解释器误判。
- **AI 洞察原因码分档**：前端 core 超时抛回 `AbortError`（带 `isTimeout`）；`HeroInfo` 新增 `classifyInsightError` 分 `timeout` / `upstream_error`，超时不再被误归上游错误；空响应分支保留上次有效洞察（last-good），不再清空已展示内容。
- **测试隔离硬门禁**：`CHALLENGE_DAILY_DATA_DIR` 指向生产目录时，pytest 收集阶段即 `RuntimeError` 拒绝（exit 4），导入项目模块前拦截，防止测试连生产库；隔离全量 pytest **364 passed / 0 failed**。
- **假 synced 修正**：`/api/mubu/report` 不沿用陈旧 `cookie_valid` 标记，状态新鲜度由时间窗判定，避免 Electron 已检测失效后后端仍回传 `cookie_valid=true` / `synced` 假状态。
- **返工闭环（B1/O1/O3/O4）**：userData 目录口径由纯函数 `security/app_paths.cjs` 统一，产品读取侧与注入 helper 走同一 `%APPDATA%\challenge-daily`；自动登录注入页面的凭证变量 `__mubuPhone/__mubuPassword` 在 `finally` 用后删除；守卫接入精确匹配；空响应不清空 last-good。
- **门禁复测（证据 `docs/evidence-r20/`）**：契约 `hard_drifts=0`（后端 446 路由 / 401 路径，前端 336 调用 / 273 路径）；`tsc --noEmit` 0 error；ESLint 0 error / 137 warning（exit 0）；vite build exit 0（3161 模块）；jest 失败仅存量 `AIChat.test.tsx`（react-markdown ESM），无新增；secret-scan 0 hits。
- **S3 本机真实联调（验收者实测，脱敏）**：新代码实例读生产 userData 自动登录跑通，`cookie_valid=true`、`last_sync` 刷新今日；拉取 1315 篇、增量入库、`content_fail=0`；冷启动连杀重启后端自动就绪 health 200、自动登录无需人工；无 cookie invalid / 401 / 风控 / 验证码记录。
- 如实登记：helper stdin→加密 bin 端到端受本机 Electron GUI 子系统不继承管道 stdin 限制未能本机实证（环境限制，非代码缺陷）；错密码 / 滑块 / OAuth 风控的触网负向降级未对真实账号实测（防风控），代码降级分支已核对；待隔离账号或受控窗口复测。

## v3.11.4 — 2026-11-29（R19-S3 双模型审查返工 · 三补丁落地 + 全门禁复测）

- **返工补丁**（按序 am：`1632b75` stab3 / `f3655a5` ci2 / `7006312` sec2）：
  - stab3：perf p95 改真分位 `ceil(0.95*n)-1`（不再退化为 max）；平台条件化标记；schema 版本常量化；`main.py` API 就绪改 `/api/health` 轮询（0.5s 间隔 / 2s 单次超时 / 30s 超时退出），替代固定 `sleep`。
  - ci2：`qrcode[pil]` 入 requirements 安装行；CI 增 secret-scan 服务端扫描作业；契约白名单 v2（动态 URL 分流 registered/internal/external、pending 到期字段、退出码分层）；coverage 基线降级登记（未设 fail_under）；release 前置校验口径。
  - sec2：脱敏正则补可选引号 / JSON / repr / Bearer / Cookie，抽纯函数模块并补 jest 8 例；4 个本地子窗补导航守卫（共用 `attachNavigationGuard`），幕布两窗限 mubu.com 同源；IPC 通道白名单 + 主窗 webContents id sender 校验；扫描器健壮性（`ACMRT` 过滤、`while read` 逐行、fail-closed、云厂商规则、注释行跳过、测试夹具豁免）；lint 阈值对齐 `--max-warnings 137`。
- **门禁复测（完整合并树，证据 `docs/evidence-r19/`）**：pytest **357 passed / 0 failed**（119.15s）；契约 `contract_check.py` exit 0、**hard_drifts=0、pending=0、unregistered_dynamic=0**（后端 445 路由 / 前端 336 调用，动态分流 registered 4 / internal 8 / external 2）；`tsc --noEmit` **0 error**；ESLint **0 error / 137 warning**，`npm run lint` **exit=0**；`npm run build` exit 0；jest 失败仅存量 `AIChat.test.tsx`（react-markdown ESM），无新增。
- **本机实测（真实库 production_copy，88 表 / schema 43）**：perf N=3（每轮 20 次）只读采集，max median p95=**0.4732 ms**（最慢 `category_duration_agg`），p95 与 max 已分离；备份/恢复演练 `passed=true`，tables / counts / content_hash / schema_version 四项匹配全 true；冷启动到 health 200 **18568 ms**，工作集峰值 **82.07 MB**，线程峰值 17。
- **安全证据（验收者可复跑）**：钩子安装幂等 exit 0；脏样本 5 类假密钥 exit 1 / 干净样本 exit 0；`.env` 仅 `.env.example` 入库；6 窗隔离三要素 + 导航守卫 + CSP/IPC 白名单逐窗核查落盘；全树等价正则复核无真实密钥。
- 如实登记：R18 本机无 perf / 冷启动 / 内存基线，本轮为真实库首采基线，`+20% / +1s / +5%` 跨版本对比待下版复测；npm 35 漏洞（2 crit / 21 high / 12 moderate）按 allowlist 列入下轮依赖升级；自动更新无已验证源、代码签名缺失，不对外宣称；覆盖率不下降门禁未落实（降级为记录）。三远端推送、Actions 验绿、出包 FileVersion+SHA256、lnk 回读留 S4。

## v3.11.3 — 2026-11-29（R19-S2 返工 · sqlite_vec 扩展加载修复 + 本机复测）

- **r19stab2 补丁**：`scripts/perf_baseline.py` / `scripts/backup_restore_drill.py` / `tests/test_stability_migrations.py` 的 DB 连接复用 `services/memory_engine._load_sqlite_vec`（`enable_load_extension` → `sqlite_vec.load` → 模块路径兜底 → 关闭），修复真实库 vec0 虚表 `no such module: vec0`；扩展不可用时降级普通连接，不阻断脚本；测试补 vec0 虚表快照兼容例（扩展缺失则 skip）。
- **本机复测（真实库 production_copy，88 表 / schema 43）**：备份/恢复演练 `passed=true`，tables / counts / content_hash / schema_version 四项匹配全 true，`memories_vec`=6、`doc_chunks_vec`=5549 恢复后与源库一致；性能基线 N=3（每轮 20 次重复）只读采集，max median p95=**3.112 ms**（最慢 `category_duration_agg`，其余查询 ≤0.15 ms）；冷启动到 `/api/health` 200 耗时 **21769 ms**，工作集峰值 **188.87 MB**，线程峰值 33。
- 门禁：全套 pytest **350 passed / 0 failed**（178.42s，含 vec0 兼容例与 round9 honesty/mcp 快照）。
- 如实登记：R18 本机未采集 perf / 冷启动 / 内存基线，本轮为真实库**首采基线**；`p95≤基线+20%`、`冷启动≤基线+1s`、`内存≤+5%` 的跨版本数值对比需下一版本复测对照，本轮不伪造达标。三远端推送、Actions 验绿、出包 FileVersion + SHA256、lnk 回读、账本卡留 S4（S3 双模型审查后）。

## v3.11.2 — 2026-11-29（R19 成熟化 · S2 落地验收）

- **T3 稳定性**：迁移幂等回归 3 例；备份/恢复离线演练脚本（SQLite Online Backup API）；性能基线快照脚本（只读模式）；`main.py` 单实例 / 端口占用 / 启动失败 / 线程探测加固。
- **T4 安全**：pre-commit 密钥扫描钩子（自写正则，占位符二次过滤）；Electron 日志脱敏；渲染进程隔离复核、CSP 白名单、IPC 通道白名单 + 主窗 sender 校验；依赖漏洞 / 许可证 / 更新通道核查记录。
- **T2 CI 契约**：`ci.yml`（后端 pytest / 前端 lint+tsc / 契约比对）、`release.yml`（npm ci、产物 glob 对齐 `dist-electron-tmp6`）；契约静态比对脚本 + 白名单 + 13 例契约测试；覆盖率基线。
- **T1 前端质量**：tsc 类型错误清零；ESLint 错误清零（warning 封顶 137：115 no-explicit-any + 22 exhaustive-deps）；备份接口前端调用补 `method: 'POST'` 对齐后端。
- **T5 文档**：README / AGENTS / CLAUDE / CHANGELOG 对齐实测口径；21 个根目录散落产物归档 `docs/archive/`；`答辩话术.txt` 属用户活跃材料保留在 `docs/`。
- 门禁（本机 CHALLENGESTUDIO）：pytest **349 passed / 0 failed**；`tsc --noEmit` **0 error**；lint **0 error / 137 warning**；`npm run build` exit 0；jest 失败仅存量 `AIChat.test.tsx`（react-markdown ESM）；契约 `hard_drifts=0`、`pending_review=0`。
- 如实遗留 / 待办：perf 基线与备份演练脚本在本机真实库（含 vec0 向量表）未加载 sqlite_vec 扩展，待路由 T3 补扩展加载；冷启动耗时 / 内存峰值实测、三远端推送、Actions 验绿、出包与 lnk 回读留 S4；npm 35 漏洞（2 critical / 21 high）按 allowlist 列入下轮依赖升级；自动更新无已验证源、代码签名缺失，不对外宣称自动更新。

## v3.11.1 — 2026-11-29（R18 收口）

- 联网搜索 / 深度思考双路径接入 `/chat/stream`：web_search + deep_think；默认 agno 实例接线，搜索四级回退 ddgs → Bing(cookie 预热) → 百度 → 搜狗。
- 共享搜索预处理前置（事件 + 来源注入 system_content）；agno 流后补写 meta（`sources_json` / `thinking_json` 序列化字符串、空 null、flags dict）。
- 前端契约接线：chat 搜索 / 深度思考、PDF 压缩、relay 四动作、企业域模块真实状态。
- PDF 压缩（pikepdf 重开校验）、relay navigate / show_insight / take_break / block_app 预览；CV：OCR + 人脸 + QR 生成解码。
- 企业插件 V43 诚实化收口；向量补齐：缺向量块 1,647 → 0，`memories_vec` 孤儿 5 → 0。
- 门禁：pytest **333 passed / 0 failed**；出包 `ChallengeDaily-3.11.1-Setup.exe` / `-Portable.exe`，三远端 HEAD 一致。

## v3.11.0 — 2026-11-29（R18 大功能波，中位 +1 末位清零）

- R18 功能波封版基线：beb（PDF 压缩 / relay 四动作 / 企业 V43 / CV OCR+人脸+QR）、fe4（前端契约接线）等批次聚合，版本中位 +1。

## v3.10.33 — 2026-11-29（R17c）

- `/api/stats/focus-score`、`/api/stats/anomalies` 补 `days` 1–30 窗口参数：date 优先，非法 days 返回 400。
- 修复 days_param 桩测试的 `sys.modules` 隔离泄漏。
- 门禁：pytest **282 passed**；出包 `ChallengeDaily-3.10.33-Setup.exe` / `-Portable.exe`。

## v3.10.32 — 2026-11-29（R17）

- 新增 `/api/stats/focus-score` 五维加权聚合端点（子分全部来自真实落库数据）；`/api/stats/anomalies` 六类异常检测。
- 年度目标 `plan_type=year` 落盘持久化；`/api/week-plan/meta` 按 `plan_type+plan_key` 读回；通知历史与搜索建议 V41 迁移持久化；接力动作执行端点（6 类接现有 db 能力，4 类显式标 unsupported）；chat scene 场景提示词注入 + 白名单校验。
- 修复 B54 weakref 连接缓存（可弱引用连接子类 + 4 回归用例）；诚实化快照：蓝图 60→61、端点 430→435。
- 门禁：pytest **268 passed**。

## v3.10.31 — R16b

- 小黑待办按后端 `todos` 数组结构解析，修复列表恒空；接力卡片假按钮改禁用诚实态；清理 5 个无后端、无挂载点的孤儿组件；ReclassifyModal 补齐 preview/execute 封装并挂载；AIChat 四个假开关 / 假入口改为诚实态。
- 门禁：pytest 219 passed；三远端同步。

## v3.10.30 — R16

- 移除未生效的联网搜索开关；PDF 压缩文案纠偏；录音器补接转写端点；开发模式不检查更新；删除 RpgPanel / InventoryModal / FocusScoreRing / AnomalyAlert 等死组件与孤儿组件。
- 年度目标改为仅预览；OPML 导入补明确失败态（501/502/断网不再静默）；编辑工作记录改用 PUT 修 405；键盘统计读路径按日回查 `keyboard_stats_daily`；小黑删除按 rowcount 校验，不存在返回 404；benchmark 导入校验类型且缺字段不覆盖既有指标。
- 补齐断链 `POST /api/mubu/import-opml`；Agent 面板异常上抛路由层统一 502 + degraded；本地模型列表不可用返回 502 + unavailable；赛季排行榜显式标注 `synthetic_peers` / `peer_source`；剪贴板历史 V40 迁移落库；修复 B54 向量写入静默丢失（连接去重改对象身份校验，失败升 warning 并暴露计数）。
- 端点计数快照 429→430；门禁：pytest 219 passed。

## v3.10.29

- 修复窗口三按钮点击失效（按钮脱离拖拽区）；dev 模式不再加载旧 dist。

## v3.10.28

- 协作协议补丁：异步派工 + 工人身份命名 + CLI 全权限硬规矩。

## v3.10.27

- R15-04b 独立复审 PASS 关账；R15-04c soak 起跑记账。

## v3.10.26

- D1 健康检查内存阈值复用 collector 常量，对齐 private 口径。

## v3.10.25

- 止住幕布重索引 encode 泄漏与 vec 孤儿新增。

## v3.10.24

- R15-04a 根因诊断 PASS：幕布全量重索引逐块 encode 泄漏 + vec 孤儿块；落 ADR-011 / ADR-012。

## v3.10.23

- soak 判读不可签字（内存 / 活动 FAIL，lock PASS）；R15-04 升 P0；CLI 派活坑沉淀。

## v3.10.22

- 记录豆包桌面会话内 git 锁环境坑与解法。

## v3.10.21

- 灌入旧 PM 交接包，记忆体系对齐事实基准。

## v3.10.20

- 建立项目记忆与协作体系：`docs/memory` 六件套 + `AGENTS.md`。

---

### 更早版本

- v3.10.17 ~ v3.10.19：round13 安全加固轮（日志 / 备份脱敏、清醒覆盖率口径、报告分段、打包收口等），归档见 `docs/loop-engineering/`。
- v3.10.19 之前：见 `git log --oneline` 与 `docs/memory/03-轮次日志.md`。

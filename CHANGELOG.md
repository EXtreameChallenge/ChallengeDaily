# Changelog

> 版本真源：`client/package.json`。本文件梳理近期版本 **3.10.x → 3.11.1** 的要点；更早历史见 `git log --oneline`。
> 每条要点来自对应提交信息；测试门禁与出包证据以 `docs/memory/03-轮次日志.md` 为准。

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

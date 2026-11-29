# AGENTS.md — ChallengeDaily 项目协作总入口

> 任何 AI（网页端/桌面端/CLI）进入本仓库，**先按顺序读完这 4 个文件，再动手**：
> 1. `docs/memory/06-交接说明.md`（3 分钟上手清单）
> 2. `docs/memory/01-项目总览.md`（项目是什么、怎么跑）
> 3. `docs/memory/02-任务板.md`（现在该干什么、干到哪了）
> 4. `docs/memory/05-协作协议.md`（怎么干：角色、闸门、证据、日志）
>
> 本文件是规则唯一权威入口；`CLAUDE.md` 仅为指向本文件的指针，不重复维护规则。

---

## 一、核心原则（不可协商）

1. **项目为中心，不以任何智能体为中心**：记忆写在磁盘文件里，不依赖某个模型的上下文。模型只是临时工人，随时可换。
2. **一轮一个任务，过闸才进门**：拆成 task1…taskN，一次只开一个；每个任务必须有「交付物 + 证据 + 独立审查结论」，不通过就地返工，不允许"带着问题往下滚"。
3. **不虚报**：说"完成"必须给证据（命令输出、测试结果、文件内容、git diff）。审查者只看证据，不听执行者自述。
4. **先读后改、最小修改**：改前必须读相关文件；只改必要的行，不顺手重构。
5. **每次修改都落盘**：改完更新任务板、追加轮次日志；代码改动必须提交 git。

## 二、角色协议（团队模式）

| 角色 | 谁来做 | 职责 | 不做什么 |
|---|---|---|---|
| PM（项目经理） | 桌面端对话 / 任一会话 | 拆任务、写专业提示词、派活、收活、汇总、向用户汇报、维护任务板 | 不亲手改业务代码 |
| 工人（执行） | 独立 CLI 会话/窗口 | 只做被派的那一个任务，交付物+证据 | 不自行扩大范围、不自称通过 |
| 审查员（独立） | 另一个独立会话，**换模型** | 只验证据，输出 PASS/FAIL + 依据 | 不信执行者汇报、不帮忙修 |

闸门流程：`PM 派活 → 工人干 → 落盘证据 → 审查员验 → FAIL 则返工 → PASS 才更新任务板进入下一轮`

## 三、版本与提交规则（用户铁律）

- 版本号三段式 `x.y.z`，真源：`client/package.json` 的 `version`（当前 **v3.11.3**）。
- 语义化：大版本不兼容升级动首位；新功能动中位；bug 修复/小优化动末位。
- 版本递增命令：`cd client && npm run bump`（末位 +1，脚本 `client/scripts/bump-version.cjs`）。
- 提交信息沿用现有风格：`feat/fix/docs/chore(轮次): 一句话 (vX.Y.Z)`。
- 远端：origin=GitHub、gitee、gitcode（均 EXtreameChallenge/ChallengeDaily）；推送后以 `git ls-remote` 三远端同 hash 为准。
- **闸门约束**：版本 bump 与远端推送由 PM / 验收队统一执行；工人在隔离 worktree 内交付补丁（commit + format-patch），不在补丁里自行 bump、不自行推送。
- 回滚优先 `revert`，不重写公开历史、不 force push；回滚方法见 `docs/memory/06-交接说明.md`。

## 三·补 运行纪律（事故沉淀，违反即返工）

- 解释器优先用 `C:\Users\Challenge\AppData\Local\Programs\Python\Python311\python.exe`（PATH 的 python 可能是沙箱运行时，先核实再用）。
- Electron 独占后端生命周期，禁止并行独立起 main.py；重启前杀旧 python/node/electron 进程（曾发生双绑 59300、token 打架 401 事故）。
- 动数据先备份；生产库在 `%APPDATA%\challenge-daily\backend-data\`；后端端口 **59300**（`core/config.py` 的 `HTTP_PORT`），前端 Vite 5173。
- UI 改动必与 `../evidence-round12/visual-baseline/` 基线对比。
- 测试门禁：后端 `python -m pytest -o addopts="" -q`；最近一轮 R19 门禁 **357 passed / 0 failed**（历史 333 / 282 / 268 / 219 基线见 `docs/memory/03-轮次日志.md`）；前端 `cd client && npm test`（jest），现状以实测为准。
- 汇报 ≤10 行、第一行报账本；反假成功宪章见 `docs/memory/04-决策记录.md` ADR-005。

## 四、目录地图

| 路径 | 说明 |
|---|---|
| `main.py` / `server.py` | Python 后端入口（调度器 + Flask HTTP 服务，端口 59300） |
| `core/` | 内核：配置、DB、迁移、审计日志等 |
| `services/` | 业务服务（采集、分类、AI 客户端、备份、隐私等） |
| `routes/` | 后端 HTTP 蓝图路由 |
| `db_layers/` `report_layers/` | 数据访问层 / 报告生成层 |
| `integrations/` | 外部集成（平台对接等） |
| `enterprise_plugin/` | 企业仿真端点插件包（默认不注册） |
| `client/` | Electron + React 前端（`npm run dev` / `build` / `test`） |
| `tests/` | pytest 后端测试 |
| `scripts/` | 运维与一次性脚本 |
| `docs/memory/` | **项目记忆（本体系）** |
| `docs/loop-engineering/` | 2026-11「安全加固轮次」归档，其 RULES 仅适用于那一轮，**不约束新轮次** |
| `docs/archive/` | 历史截图、旧轮次方案、旧报告、演示 HTML/PDF 归档（只读参考，不代表现状） |

## 五、禁止改动范围（保护路径）

未经 PM 明确派活，不得改动：

- 后端源码：`core/`、`services/`、`routes/`、`db_layers/`、`report_layers/`、`integrations/`
- 前端源码：`client/src/`；`client/electron/`；`client/package.json`（版本真源，仅 bump 脚本可改）
- `.github/`（Token 无 workflow scope，含该目录的提交无法推送）
- 生产库与运行时数据目录（`data/`、`%APPDATA%\challenge-daily\`）

工人只在被指派的文件归属内改动；跨归属改动先回报 PM 裁决。

## 六、当前状态指针（PM 每轮更新）

- **事实基准**：`../工作区文档/00-交接/ChallengeDaily项目交接包-20261122.md`（旧 PM 14 节交接包）
- 当前版本：`client/package.json`（v3.11.3）
- 当前轮次与进度：`docs/memory/02-任务板.md`
- 最近发生了什么：`docs/memory/03-轮次日志.md` 末尾
- 版本变更要点：`CHANGELOG.md`

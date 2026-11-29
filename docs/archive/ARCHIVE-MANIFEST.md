# 归档清单（docs/archive/）

- 归档批次：R19-T5 文档与工作空间自解释
- 基线提交：`f0cc7e5`（v3.11.1）
- 归档方式：`git mv` 仅移动位置，**未删除、未修改文件内容**
- 归档日期：2026-11-29

## 一、已归档文件（21 个）

| # | 原根目录文件 | 归档后路径（本目录内） | 类别 | 归档原因 |
|---|---|---|---|---|
| 1 | screenshot.png | screenshot.png | 历史截图 | 开发期临时截图，不属于源码入口或必要配置 |
| 2 | screenshot2.png | screenshot2.png | 历史截图 | 同上 |
| 3 | screenshot3.png | screenshot3.png | 历史截图 | 同上 |
| 4 | screenshot4.png | screenshot4.png | 历史截图 | 同上 |
| 5 | screenshot5.png | screenshot5.png | 历史截图 | 同上 |
| 6 | screenshot6.png | screenshot6.png | 历史截图 | 同上 |
| 7 | screenshot7.png | screenshot7.png | 历史截图 | 同上 |
| 8 | screenshot8.png | screenshot8.png | 历史截图 | 同上 |
| 9 | screenshot9.png | screenshot9.png | 历史截图 | 同上 |
| 10 | screenshot10a.png | screenshot10a.png | 历史截图 | 同上 |
| 11 | screenshot10b.png | screenshot10b.png | 历史截图 | 同上 |
| 12 | screenshot11a.png | screenshot11a.png | 历史截图 | 同上 |
| 13 | screenshot11b.png | screenshot11b.png | 历史截图 | 同上 |
| 14 | functional_optimization_plan.md | functional_optimization_plan.md | 旧轮次方案 | 历史优化方案，非现状说明 |
| 15 | REVERSE_OPTIMIZATION_PLAN.md | REVERSE_OPTIMIZATION_PLAN.md | 旧轮次方案 | 同上 |
| 16 | WORKBENCH_LOOP_PLAN.md | WORKBENCH_LOOP_PLAN.md | 旧轮次方案（R1） | 已定稿归档，不得再当待办执行 |
| 17 | WORKBENCH_LOOP_PLAN_R2.md | WORKBENCH_LOOP_PLAN_R2.md | 旧轮次方案（R2） | 同上 |
| 18 | layout-demo.html | layout-demo.html | 演示页面 | 布局原型演示，不随产品分发 |
| 19 | layout-demo-raw.html | layout-demo-raw.html | 演示页面 | 同上 |
| 20 | ChallengeDaily_Frontend_Audit_Report.pdf | ChallengeDaily_Frontend_Audit_Report.pdf | 旧审计报告 | 历史审计报告，口径以轮次日志为准 |
| 21 | SECURITY_AUDIT_REPORT.pdf | SECURITY_AUDIT_REPORT.pdf | 旧审计报告 | 同上 |

> 任务单预估截图为 12 张，实测根目录 13 张，已全部归档；清单以本表为准。

## 二、保留在根目录的文件（未归档）

**源码入口与运行配置**：`main.py`、`server.py`、`mcp_server.py`、`legacy_aliases.py`、`sitecustomize.py`、`conftest.py`、`pytest.ini`、`requirements.txt`、`.env.example`、`.gitignore`、`deep_insight_frameworks.yaml`、`start.bat`、`start.vbs`

**常设文档**：`README.md`、`AGENTS.md`、`CLAUDE.md`、`CHANGELOG.md`、`RELEASE.md`、`ROUND_CONVENTION.md`、`AGENT_ARCHITECTURE.md`

**其他保留**：`ChallengeDaily.lnk`（启动快捷方式；R18 出包回读证据引用其 TargetExists，非临时产物，故保留）；`docs/答辩话术.txt`（用户活跃材料，按 S2 修正②从归档清单移出，保留在 `docs/`，不随本目录归档）

## 三、构建产物清理说明

- 本次 worktree 为 `f0cc7e5` 干净检出；磁盘上不存在 `.coverage`、`.coverage.*`、`__pycache__/`、`*.pyc`、`dist-electron*`、`node_modules/` 等未跟踪构建产物，无需清理（这些路径已在 `.gitignore` 排除）。

## 四、引用关系备注

- `ROUND_CONVENTION.md` 与 `services/` 下若干源码 docstring 以文本形式提及 `WORKBENCH_LOOP_PLAN.md` / `WORKBENCH_LOOP_PLAN_R2.md` 文件名，属历史出处记录，不是文件链接；归档后历史含义不变。
- 本目录内文件为历史只读参考，**不代表产品现状**；现状以 `README.md`、`AGENTS.md`、`docs/memory/` 为准。

# ChallengeDaily 路由组织规范

> 路径: `routes/`
> 版本: 3.10.8 (2026-11-21)

## 协议兼容层（B40）

| 蓝图 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| aw_compat_bp | `/api/v1/*` | 可选 `AW_COMPAT_TOKEN` / `settings.aw_compat_token`；默认无鉴权（与 aw-server 一致） | ActivityWatch aw-server REST 兼容：bucket CRUD、events 批量写入、heartbeat、CSV/JSON 导出 |
| wakatime_compat_bp | `/api/heartbeat`、`/api/v1/users/current/heartbeats` | WakaTime API Key（`X-API-Token`、`Authorization: Basic` 或 `?api_key=`） | WakaTime 心跳兼容；连续 2 分钟同 entity 自动合并 |
| wakatime_compat_bp | `/api/wakatime/status`、`/api/wakatime/key`、`/api/wakatime/test` | 全局 `X-API-Token`（前端管理端点） | 状态、Key 查看/重置、测试心跳 |
| web_tracker_bp | `/api/web-activity/*` | 可选 `CHALLENGE_WEB_TOKEN`（默认 localhost 不校验） | WebExtension 单条/批量网页活动与今日统计 |

> 注意：`/api/v1/*` 与 `/api/heartbeat` 由兼容层自行鉴权，不走全局 `X-API-Token` 叠加校验（B40 修复，否则 WakaTime/AW 客户端无法接入）。
> 回归测试：`tests/test_round12_compat.py`。


## 路由分组（按业务域）

### 核心域
| 蓝图 | 前缀 | 说明 |
|------|------|------|
| health_bp | /api/health | 健康检查 |
| activities_bp | /api/activities | 活动追踪 |
| stats_bp | /api/stats | 统计 |
| reports_bp | /api/reports | 日报/周报 |
| settings_bp | /api/settings | 设置 |

### 效率工具域
| 蓝图 | 前缀 | 说明 |
|------|------|------|
| pomodoro_bp | /api/pomodoro | 番茄钟 |
| todos_bp | /api/todos | 待办事项 |
| diaries_bp | /api/diaries | 日记 |
| habits_bp | /api/habits | 习惯 |
| week_plan_bp | /api/week-plan | 周计划 |
| goals_bp | /api/goals | 目标 |

### 积分成就域
| 蓝图 | 前缀 | 说明 |
|------|------|------|
| achievements_bp | /api/achievements | 成就 |
| countdowns_bp | /api/countdowns | 倒计时 |
| leaderboard_bp | /api/leaderboard | 排行榜 |

### AI 智能域
| 蓝图 | 前缀 | 说明 |
|------|------|------|
| agent_bp | /api/agent | AI Agent |
| chat_bp | /api/chat | 聊天 |
| coach_bp | /api/coach | AI教练 |
| insight_bp | /api/insight | 洞察 |
| deep_insight_bp | /api/deep-insight | 深度洞察 |
| ai_intel_bp | /api/ai-intel | AI情报（属插件仿真域，默认不注册，见下文） |
| ai_today_summary_bp | /api/ai-today | AI今日总结 |

### 系统平台域
| 蓝图 | 前缀 | 说明 |
|------|------|------|
| auth_bp | /api/auth | 认证 |
| privacy_bp | /api/privacy | 隐私 |
| backup_bp | /api/backup | 备份 |
| webhooks_bp | /api/webhooks | Webhook |
| notifications_bp | /api/notifications | 通知 |
| exports_bp | /api/exports | 导出 |
| calendar_bp | /api/calendar | 日历 |
| preferences_bp | /api/preferences | 偏好 |
| audit_bp | /api/audit | 审计 |

### 小黑逆向迁移域（本次新增）
| 蓝图 | 前缀 | 说明 |
|------|------|------|
| keyboard_bp | /api/keyboard | 键盘热力图+音效 |
| tools_bp | /api/tools | 工具中心(通知/录音/MD/PDF) |
| enterprise_bp | /api/enterprise | 企业功能(账号/积分/模板/发布/微信/浏览器/MCP/小程序/学生/效率节/问卷/遥测/应用锁/朋友) |

### 主进程注册的其余蓝图（`routes/`，随后端启动加载）
- study_room, rules_engine, data_import, imports, report_channels, auto_report, app_rules, profile
- git_integration, benchmark, local_model, platform_core_routes, daily_card, growth, ritual, scheduler
- mubu, memory, obsidian, reclassify, todo_extraction, report_templates, agent_routes, settings_routes
- xiaohei, aw_compat, wakatime_compat, web_tracker, user_profile

### 插件仿真域（`enterprise_plugin/`，默认不注册）

> 仅当环境变量 `CHALLENGEDAILY_ENTERPRISE_PLUGIN=1` 时加载；默认状态下以下蓝图与端点不进入 url_map。
> 共 43 个蓝图 / 811 个端点，覆盖：accessibility, advanced_data, ai_intel, analytics, cache_advanced, chaos_cap, collaboration, cost_compliance, cross_platform, cv, db_advanced, delight, deployment, devops, flags_adv, flow_control, infra_edge, integration, knowledge_graph, migration_i18n, ml_basic, mlops, mq_stream, network_dr, nlp, observability, offline, perf_apm, perf_routes, platform_routes, privacy_dq, quality_docs, realtime, rec_ab, resilience, security_advanced, security_routes2, smart_routes, smart_search, uiux_routes, version_control, viz, workflow。

## 统计
- 主进程（`routes/`）：60 个蓝图 / 434 个 method-path 端点（url_map 实测）
- 插件包（`enterprise_plugin/`）：43 个蓝图 / 811 个端点，默认不注册

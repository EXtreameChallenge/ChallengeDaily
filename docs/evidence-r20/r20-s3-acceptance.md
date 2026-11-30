# R20-S3 真实登录联调验收结论（验收者）

- 时间：2026-11-30 13:09–13:15（CST）；代码树 HEAD 5079579；本机 CHALLENGESTUDIO，Python311。
- 角色：验收者（非执行者）；不接触明文凭证，凭证由 PM 经 env 包装注入加密 bin。
- 纪律：本轮不 bump 版本、不 push、不发布；他项目（ZEdu-Duo / modex）进程未干预。

## 门禁逐项

| 门禁 | 结果 | 证据 |
|---|---|---|
| 停旧打包实例（旧 v3.11.4 无 R20） | 通过：旧主/子/后端进程全停，59300 释放；他项目存活 | 进程归属核查记录 |
| 起新代码实例读生产 userData | 通过：Electron 源码 + 仓库根 main.py，59300 唯一监听新后端；userData=`%APPDATA%\challenge-daily` | `live-login.txt` |
| 真实自动登录成功证据 | 通过：cookie_valid=true，last_sync 刷新今日 13:11:33；拉取 1315 篇、变更 73、content_fail=0；无 invalid/401/风控/验证码记录 | `live-login.txt` |
| 冷启动无人值守 | 通过：全杀后重启，后端自动起 health 200，自动登录无需人工；last_sync 13:14:55，变更 86、content_fail=0 | `cold-start.txt` |
| 失败路径明确降级 | 部分通过：无凭证/损坏凭证隔离实测返 null；错密码/验证码触网分支代码核对为 `cookie_invalid` + 人工窗、不假成功；**触网负向未对真实账号实测**（避免风控），待授权隔离账号复测 | `fail-path.txt` |
| 安全证明 0 命中 | 通过：真实手机号/密码字面量 0 命中；secret-scan 485 文件 0 hits；bin 83B v10 DPAPI 加密头复核一致 | `security-live.txt`、`scan-live.txt` |

## 关键实测数据

- 旧基线：doc_count=495，total=1316，last_sync 12:59:00。
- 首跑新代码：cookie_valid_at 13:11:33，变更 73，content_ok=495，content_fail=0。
- 冷启动：cookie_valid_at 13:14:55，变更 86，content_ok=495，content_fail=0，status=synced，last_error 空。
- 后端新路由 `POST /api/mubu/report` 实测 200（mubu_routes.py:108）。

## 如实登记项（不阻断本轮）

1. **stdin helper 本机不可用**：Electron GUI 子系统不继承父进程管道 stdin（PowerShell/Git Bash/Start-Process 重定向三种方式均失败），属环境限制非代码缺陷；PM 已用 env 包装绕过。建议后续给 helper 补 env/文件描述符注入通道。
2. **触网负向未实测**：错密码、滑块/验证码/OAuth 风控的真实触网降级，本轮未对真实账号发起（防风控）；代码降级分支已核对成立，建议 PM 授权后在隔离测试账号复测。
3. 后端唯一 WARNING 为 Obsidian 写出 `database is locked`（Obsidian 侧库锁，非致命，与幕布登录链路无关）。

## S4 是否需要重打包

**需要。** 本轮联调跑的是源码 dev 实例（Electron 直跑 client 源码 + 仓库根 `main.py`），不是打包安装包；旧 `dist-electron-tmp6` 内仍是 v3.11.4。R20 代码（含 B1/M1/守卫/新路由）要进入可分发产物，须在 S4 重新打包并复核打包后实例的登录链路。

## 当前运行态

- 冷启动实例仍在跑：Electron 家族 + 后端 PID 37556（59300 唯一监听），health 200，cookie_valid=true。是否保留/关闭由后续流程决定。

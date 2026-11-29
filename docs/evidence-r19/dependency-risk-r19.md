# R19-S2 依赖风险登记与豁免（allowlist）

- 登记时间：2026-11-29（本机 Windows / CHALLENGESTUDIO）
- 登记角色：R19-S2 独立验收者（只核对与如实登记，不替版本负责人拍板升级）
- 数据来源说明：本机 npm 走 `registry.npmmirror.com`，该镜像未实现 audit 端点（`/-/npm/v1/security/* NOT_IMPLEMENTED`，404），**本机无法复跑 `npm audit`**。下列漏洞数据沿用 T4 在官方 registry 实跑留档：`.r19-patches/t4/evidence/npm-audit.txt/.json`、`npm-licenses.txt`；本机未对该 35 条做二次联网复核，不伪造本机 audit 结论。

## 1. Node 漏洞汇总（来源：T4 vm 官方 registry）

合计 **35 个漏洞**：critical 2 / high 21 / moderate 12 / low 0。

| 级别 | 包（代表） | 漏洞类型 | R19 处置 | 豁免理由 | 到期/复核窗口 |
|---|---|---|---|---|---|
| critical | `shell-quote` | `quote()` 命令注入（行终止符）GHSA-pqg4-j6r4 | 暂不修复，列入优先项 | 属构建/打包链依赖，不进入渲染进程运行时；`npm audit fix` 在此链上可能引入破坏性大版本 | 下一依赖升级批次首个复核；不得留到正式对外分发前未处理 |
| critical | `tar` / `node-tar` | 路径穿越、硬链接/符号链任意文件读写、解压写 | 暂不修复，列入优先项 | 同上，仅打包/解压期使用；运行时不直接解压不可信归档 | 同上，与 shell-quote 同批优先升级 |
| high | `app-builder-lib` / `electron-builder` / `builder-util` / `builder-util-runtime` / `dmg-builder` / `electron-builder-squirrel-windows` / `electron-publish` | AppImage 搜索路径、传递依赖 tar/extract-zip 等 | 暂不修复 | 纯打包工具链；修复线 electron-builder@26.18.0 标注为 breaking change | 打包链大版本升级批次复核 |
| high | `electron` | 运行时渲染/进程相关公告 | 暂不修复 | 跟随 Electron 次版本升级；本轮 S2 不做运行时大版本跳动 | 下一 Electron 升级窗口复核 |
| high | `axios` / `follow-redirects` | 请求侧公告 | 暂不修复 | 调用方为本机本地后端与已登记远程域名；影响面有限 | 依赖升级批次复核 |
| high | `extract-zip` / `glob` / `js-yaml` / `nanoid` / `postcss` / `vite` / `brace-expansion` / `browserslist` / `joi` / `source-map-js` / `@xmldom/xmldom` | 解压/路径/ReDoS/解析器/构建链公告 | 暂不修复 | 多为构建期或间接依赖；本轮冻结依赖以保门禁稳定 | 依赖升级批次复核 |
| moderate | `@tailwindcss/typography` / `@typescript-eslint/*` / `esbuild` / `minimatch` / `postcss-selector-parser` / `react-router(-dom)` / `baseline-browser-mapping` | 工具链/路由公告 | 暂不修复 | 级别 moderate，构建期为主 | 依赖升级批次复核 |

**未执行动作（如实记录）**：本轮未跑 `npm audit fix` / `--force`，未改动 `package.json` 依赖版本；豁免不等于无风险，critical 两项在对外正式分发前必须复核并升级或提供缓解证据。

## 2. 许可证核查（本机独立复核 package-lock.json）

- 解析 `client/package-lock.json` 共 **1164** 个包；正则扫描 license 字段含 `GPL / AGPL / LGPL`：**命中 0**。
- 许可证分布（T4 留档）：MIT 988、ISC 85、BSD-3-Clause 30、Apache-2.0 26、BSD-2-Clause 18，其余 BlueOak/0BSD/CC0/Python-2.0/CC-BY/WTFPL 等宽松许可。
- UNKNOWN 2 包：`exit`、`spawn-command`（内部构建辅助，非分发运行时依赖）；无 GPL/AGPL 传染性依赖结论成立。

## 3. Python 依赖（来源：T4 留档，本机未复跑 pip-audit）

- `pip-audit 2.10.1`，`pywin32` 为 Windows-only wheel 已从 Linux 解析范围剥离。
- requirements 范围命中 advisory：`Pillow`（修复线 13.0.0）、`cryptography`（PYSEC-2026-3552/3553/3554，修复线 49/50）、`pytest`（PYSEC-2026-1845，修复线 9.0.3）、`PyPDF2`（PYSEC-2026-1835，修复线 3.9.0）。
- `evidence/pip-audit-freeze.*` 为云主机环境全量 freeze，含大量与产品无关环境包，不作为产品依赖结论。

## 4. 自动更新通道风险（不伪造可用）

- `client/package.json` `build.publish: null`；仓库内无 `app-update.yml` / `latest.yml`。
- `main.cjs` `autoUpdater.setFeedURL` 指向 GitHub Releases；`autoDownload=false`；`verifyUpdateCodeSignature` 仍为注释（未购代码签名证书）。
- **现状**：更新链路代码已接线，但**无已验证可用的真实更新源**，打包版点“检查更新”走 `update-error` 回调，不会静默升级；在此之前不得对外宣称“支持自动更新”。
- 待办（留 S4/后续）：确定发布渠道 → 配置 provider/仓库或桶 → 出包后确认 `latest.yml` 与安装包可下载 → 接入签名证书后开启 `verifyUpdateCodeSignature`。

# 🖥️ ChallengeDaily

<p align="center">
  <img src="https://img.shields.io/github/stars/EXtreameChallenge/ChallengeDaily?style=for-the-badge&color=fedc2e" />
  <img src="https://img.shields.io/github/forks/EXtreameChallenge/ChallengeDaily?style=for-the-badge&color=3296ff" />
  <img src="https://img.shields.io/badge/Electron-31-47848f?style=for-the-badge&logo=electron" />
  <img src="https://img.shields.io/badge/Python-3.11-3776ab?style=for-the-badge&logo=python" />
  <img src="https://img.shields.io/badge/AI-OpenAI兼容协议-8b5cf6?style=for-the-badge&logo=openai" />
  <img src="https://img.shields.io/badge/Windows-11-0078d6?style=for-the-badge&logo=windows11" />
  <img src="https://img.shields.io/badge/License-MIT-97ca00?style=for-the-badge" />
</p>

<p align="center"><b>AI 替你记录每一天。你只管活。</b></p>

---

> 🥟 你打开抖音想刷个五分钟。45 分钟后你在看怎么做锅包肉。你连锅包肉都没吃过。
>
> 📖 你点开 B 站搜 Rust 教程。两个小时后，你在看「猫咪第一次见到雪」。你没有猫。
>
> 💀 你告诉自己今天要写完那个模块。凌晨 1 点你躺在床上刷手机，VSCode 还开着——今天新建了一个文件，删了，又新建了一个，写了 11 行，全删了。

**这不是效率问题。这是你不知道自己在浪费时间。而你不知道的原因，是你不敢知道。**

---

## 😨 没人愿意面对这件事

你想过用时间记录软件。你装过 Toggl、试过番茄钟、甚至买过 RescueTime 的订阅。

三天后你都卸载了。原因是同一个：**它们让你手动记录，但你根本不想记。**

——因为你隐约知道，记录下来的数字会让你难堪。

| 😇 你以为 | 💀 真实 |
|-----------|--------|
| 今天学了 4 个小时 | 学了 1.5 小时，剩余 2.5 小时在"打开教程 → 切 B 站 → 切抖音 → 再也没回去" |
| 只回了"几条消息" | 短视频和消息流实打实吞了你 2.3 小时 |
| 下午一直在码代码 | 中间切了 17 次到浏览器 |
| 这周很努力 | 趋势线在往下走，已经连续三周了 |

> 🧠 **人类对时间的感知，烂到连自己都骗得过。**
>
> 人脑天生不擅长感知时间跨度——你能感觉到 5 分钟和 1 小时的区别，但你不能感觉到「今天有效工作 4.2 小时还是 6.5 小时」。没有外部数据，你永远不知道这个差距。

---

## 👀 所以 ChallengeDaily 不问你"在干什么"

它直接看你的屏幕。

```
┌─────────────────────────────────────────────┐
│  📸 每 60 秒截一张屏幕                        │
│              ↓                               │
│  🤖 AI 视觉模型识别内容（12 个类别）           │
│              ↓                               │
│  📊 自动归档 → 生成日报 / 周报 / 深度洞察       │
└─────────────────────────────────────────────┘
```

**全程不用你点任何按钮。连"开始"都省了。**

这不是"自动记录"——这是**把你变成旁观者，让你从上帝视角看自己的一天。**

> 🔥 **你不需要读时间管理书。你不需要学什么方法论。你只需要看见你自己。**
>
> 看见一次，胜过自我反思一年。

---

## 🛠️ 但"看见"只是第一步

你看见自己每天有 2.3 小时被短视频吞掉。然后呢？

**ChallengeDaily 不是只告诉你「你废了」，它给你工具让你不再废。**

### 🍅 番茄钟 —— 让你没法不努力

你最大的敌人不是懒惰，是**切换**。

`VSCode → 抖音 → 浏览器 → VSCode → GitHub → 短视频`，一天切 200 次，每次认知成本 3~5 分钟——你三分之一的时间不是在工作，是在**找回工作状态**。

> 🎯 番茄钟把 25 分钟锁死在一个任务上。到了弹窗提醒休息。白噪音工作室辅助。**专注模式三档硬锁机：L1 弹窗提醒，L2 直接关闭 B 站/抖音等分心应用进程，L3 全屏蒙层锁机。**

### ✅ 待办 + 周计划 —— 让你知道然后干什么

你最大的时间黑洞：**不是不想干，是不知道干什么，于是打开手机刷十分钟等灵感。**

| 模式 | 适合场景 | 比如 |
|------|---------|------|
| ⏱️ 计时型 | 有明确截止时间的任务 | "25 分钟内搞定登录表单" |
| 🎯 目标型 | 结果导向（没明确时长） | "重构到单元测试全绿为止" |
| 🔁 习惯型 | 每日重复性积累 | "每天背 20 个单词" |

周计划按月 → 周 → 日三级层级，拖拽分配。**打开电脑第一眼看到的是今天要做什么，不是今天要看什么视频。**

### 🏆 习惯打卡 + 成就 —— 让你想回来

单独的习惯 App 你装了 3 个，全弃了。为什么？**因为它们跟你的工作数据完全割裂——你打不打卡，和你的时间流向毫无关系。**

ChallengeDaily 这边：
- 🍅 今天 8 个番茄 → 自动累计「🔥 专注达人」勋章
- 📝 连续 7 天写日记 → 解锁「🧘 自我觉醒者」
- 📅 连续打卡喝水 21 天 → 解锁「💧 生命之源」

> 这些不是游戏化噱头。是你的数据在替你说话。

### 🤖 AI 日报 —— 不用写日报

不是 ChatGPT 式的"今日总结"。是 AI 读完你今天**全部屏幕记录**后，按 12 个类别自动分类，写成的日报。

```
📅 2026年7月9日 · AI 日报
━━━━━━━━━━━━━━━━━━━━━━
💻 开发      3.2h  ██████████████░░░░░░░░
💬 沟通      1.8h  ████████░░░░░░░░░░░░░░
📚 学习      1.5h  ██████░░░░░░░░░░░░░░░░
☕ 摸鱼      0.8h  ███░░░░░░░░░░░░░░░░░░░
━━━━━━━━━━━━━━━━━━━━━━
✅ 有效时间 6.5h  🔥 8 个番茄  📈 比昨天 +12%
```

把同样数据喂给内置 AI 对话：

> 👤 *"我这周会议占比为什么涨了？明天怎么调？"*
> 🤖 *"本周会议占 28%（上周 15%），集中在新项目启动期的需求对齐。建议：把非决策性会议改为飞书异步沟通，可腾出每天 1~1.5 小时。"*

**它的回答基于你的真实行为数据，不是通用鸡汤。**

### 🐾 桌面宠物 + 📓 日记 + 🔬 深度洞察 —— 让你不孤独

角落里那只透明小宠物实时显示你当前的状态——「💻 正在写代码」「💬 刚切到浏览器」「☕ 已摸鱼 18 分钟」。

不是玩具。是你对"当下"的直觉锚点——**你看见它显示"摸鱼"的时候，会自动切回来。比任何提醒都管用。**

日记 AI 自动关联当天工作数据，你的反思不再对着空白文本框硬编。周报和深度洞察基于 **14 个心理学 / 教育学框架**（心流、刻意练习、布鲁姆认知分类、自我决定理论、超日节律、深度工作、结构洞、最近发展区、习惯回路、心理资本、MBTI、荣格八维、大五人格、认知风格）量化分析，告诉你"碎片化学习占比 60%，建议减少并行任务"——这不是 AI 拍脑袋，是框架算出来的。

---

## 🔒 隐私：不回避

| 🚫 不做 | ✅ 做 |
|---------|-----|
| 截图不存储，分析完立即删除 | 默认全量采集与分析（自用模式）；支持应用排除、截图脱敏，默认关闭、可配置开启 |
| 键盘热力图仅统计按键次数 | 不记录任何按键内容、不上传按键数据；默认关闭，需手动开启，关闭即卸载全局钩子 |
| API Key 不写 .env 明文 | Windows DPAPI 加密存储 |
| 数据不传云端 | 数据本地存储；天气拉取、更新检查、视觉分类按需外联，截图分析完即删 |
| 不接 Key 也能用的功能不锁 | 内置进程名与标题关键词分类规则（services/classifier.py，不配 AI 也能规则分类） |

---

## 🆚 同类产品对比

| | RescueTime | Toggl | Timing | ManicTime | 🔥 ChallengeDaily |
|---|:---:|:---:|:---:|:---:|:---:|
| 📸 自动记录 | ✅ | — | ✅ | ✅ | ✅ |
| 🤖 AI 识别屏幕 | — | — | — | — | ✅ |
| 🍅 番茄钟 | — | — | — | — | ✅ |
| ✅ 待办/周计划 | — | — | — | — | ✅ |
| 🏆 习惯/成就 | — | — | — | — | ✅ |
| 📊 AI 日报 | — | — | — | — | ✅ |
| 💬 AI 对话 | — | — | — | — | ✅ |
| 🐾 桌面宠物 | — | — | — | — | ✅ |
| 🔔 Webhook | — | — | — | — | ✅ |
| 🏠 本地存储 | ✅ | ✅ | ✅ | ✅ | 数据本地存储，天气/视觉分类/更新检查按需外联 |
| 💰 免费开源 | — | — | — | — | ✅ |

> 💡 其他工具解决"记录"。ChallengeDaily 解决 **记录 → 理解 → 优化 → 产出**一整条链。

---

## 🪟 为什么是 Windows，为什么是现在

<p align="center">
  🏆 <b>Timing</b> / <b>Rize</b> / <b>Daily</b> 全部 Mac 独占<br>
  👥 <b>Windows 桌面用户基数庞大</b>，自动记录却几乎空白
</p>

同时智谱 GLM-4V-Flash 视觉模型已能识别屏幕内容，调用成本极低。以前烧钱的 AI 能力现在成本趋零。技术窗口开了，市场缺口在那——这个坑，我们来填。

---

## 🚀 跑起来

### 环境要求

- Python 3.10+（开发实测 3.11）、Node.js 18+、Windows 10/11
- 后端默认监听 `127.0.0.1:59300`（端口定义见 `core/config.py` 的 `HTTP_PORT`，可用环境变量 `PORT` / `HTTP_PORT` 覆盖）；前端 Vite 开发端口 5173

### 安装与启动

```powershell
# 1. 克隆
git clone https://github.com/EXtreameChallenge/ChallengeDaily.git
cd ChallengeDaily

# 2. 后端依赖
pip install -r requirements.txt

# 3. 前端依赖
cd client
npm install
cd ..

# 4a. 后端独立启动（仅调试用；生产由 Electron 独占后端生命周期，禁止并行双起 main.py）
python main.py

# 4b. 前端开发模式（Vite + Electron 同起）
cd client
npm run dev
```

后端就绪后访问 `http://127.0.0.1:59300`；开发模式前端经 Vite 5173 对接。

### 构建与测试

```powershell
# 前端出包（vite build + electron-builder；产物目录见 client/package.json 的 build.directories）
cd client
npm run build

# 后端测试（pytest）
python -m pytest -o addopts="" -q

# 前端测试（jest）
cd client
npm test
```

> 📦 安装包自行构建：`cd client && npm run build`（electron-builder 产物目录 `client/dist-electron-tmp6`，见 package.json build.directories）。
>
> 🧠 不配 Key 也能用。AI 走单一 OpenAI 兼容 base_url（默认智谱端点），填兼容协议的 Key 即可开启视觉识别。
>
> 🧩 企业仿真端点默认不注册：43 个仿真域 / 811 个端点（含 17 个 P 系列僵尸域、CV 501 诚实实现）收在 `enterprise_plugin/`；需要联调时设置 `CHALLENGEDAILY_ENTERPRISE_PLUGIN=1`。
> MCP 服务默认关闭，在「设置 → 集成」打开后按 [docs/mcp-integration.md](docs/mcp-integration.md) 接入外部客户端。

---

## 📁 目录结构

| 路径 | 说明 |
|---|---|
| `main.py` / `server.py` | Python 后端入口：调度器 + Flask HTTP 服务（端口 59300） |
| `core/` | 内核：配置、DB、迁移、审计日志等 |
| `services/` | 业务服务：采集、分类、AI 客户端、备份、隐私、备份调度等 |
| `routes/` | 后端 HTTP 蓝图路由 |
| `db_layers/` `report_layers/` | 数据访问层 / 报告生成层 |
| `integrations/` | 外部集成（平台对接等） |
| `enterprise_plugin/` | 企业仿真端点插件包（默认不注册，见上文环境变量说明） |
| `client/` | Electron 31 + React 18 + Vite 5 + TS 前端（`npm run dev` / `build` / `test`） |
| `tests/` | pytest 后端测试 |
| `scripts/` | 运维与一次性脚本 |
| `docs/` | 项目记忆、交接说明、架构文档；历史截图/旧方案/旧报告归档在 `docs/archive/` |
| `browser-extension/` `ide-extension/` | 浏览器 / IDE 扩展（预留） |

## 🧰 技术栈

```
⚡ Electron 31  ·  ⚛️ React 18 + TS  ·  🐍 Python 3.11  ·  🌶️ Flask 3
🗄️ SQLite WAL（生产库 78 表 / 源码 62 条建表语句）  ·  🖼️ GLM-4V-Flash  ·  🔐 Windows DPAPI
```

✅ 当前版本 **v3.11.3**（版本真源：`client/package.json`）。R19 成熟化五补丁落地并经返工收口（sqlite_vec 扩展加载修复 + 本机 perf/演练/冷启动/内存复测），pytest 门禁 350 passed / 0 failed；轮次账本、遗留项与实测证据见 `docs/memory/03-轮次日志.md` 末尾，当前待办见 `docs/memory/02-任务板.md`。

---

| 平台 | 仓库 |
|------|------|
| 🐙 GitHub | [EXtreameChallenge/ChallengeDaily](https://github.com/EXtreameChallenge/ChallengeDaily) |
| 🏮 Gitee | [EXtreameChallenge/ChallengeDaily](https://gitee.com/EXtreameChallenge/ChallengeDaily) |
| 🦊 GitCode | [EXtreameChallenge/ChallengeDaily](https://gitcode.com/EXtreameChallenge/ChallengeDaily) |

📌 灵感：[samlaying/xiaohei-daily](https://github.com/samlaying/xiaohei-daily)（仅 macOS） ·  MIT License

<p align="center">
  <a href="./README.md">English</a> &nbsp;|&nbsp; <strong>简体中文</strong>
</p>

# Agent Roundtable · 多 Agent 圆桌讨论桌面端

> 把你电脑上已经装好的 Claude、Codex、Gemini、Antigravity、CodeBuddy、Qwen、Ollama 等本地 CLI Agent 请到同一张圆桌前：**先独立盲答，再交叉互评，最后总结查缺补漏**。  
> **零 API Key · 零中转代理 · 纯本地数据 · 一体化无边框桌面软件 · 原生 Agent Skill**

---

## 核心理念

1. **直接复用你本机已登录的 CLI**：不需要再花一份钱买 API Key，也不需要把凭据交给任何第三方。你电脑上装了哪些 AI CLI，打开软件就会**自动发现并上桌**。
2. **真·盲答与交叉互评**：第一阶段所有模型完全独立作答、互不可见，避免从众偏见；第二阶段互相读彼此的方案、指名道姓挑刺并修订；最后由总结成员合并共识、列出分歧并查缺补漏。
3. **极简架构，贵在精而不在多**：整个后端仅由 5 个职责单一的 Python 模块构成，核心 HTTP/SSE/Office 解析全部基于 Python 标准库，外部依赖仅 `pywebview` 和 `pypdf` 两个包。
4. **既是桌面端，也是标准 Agent Skill**：附带符合 `hermes-agent` / Antigravity / Claude Code / Codex 渐进式披露规范的 [`SKILL.md`](./SKILL.md)，任意支持 Skill 的 AI 助手都能帮你一键装好并拉起。

---

## 主要功能

- **一体化无边框桌面窗口**：顶部 `36px` 专属融合标题栏，浅色 / 深色 / 跟随系统三态胶囊切换（`220ms` 丝滑过渡），支持长按标题栏拖动、贴顶自动最大化、双击最大化与 8 方向边缘缩放。
- **开箱自动发现 12+ 本地 CLI Agent**：支持自动扫描、一键导入自定义 CLI、右键编辑名称 / 图标 / 色标 / 删除，以及每个成员独立的模型与推理强度选择。
- **真实周额度圆环 & 上下文占比**：侧边栏直接展示 Codex / Antigravity / Claude 的剩余周额度圆环（悬停查看周限额与 5 小时限额重置倒计时）；每轮发言实时展示 `上下文 xx% · 用时 xx.xs`。
- **完整圆桌讨论流程**：
  - 支持 **「盲答 → 互评 → 总结」** 与 **「自由发言」** 两种模式，支持 **1–20 轮自定义聊天轮次**；
  - 支持 **`@all`** 一键点名全体模型，或 `@单个成员` / 针对单条发言追问与重试；
  - 每次打开或新建群聊，从 **30 条**生活与工作高频场景中随机推荐 3 条提示想法。
- **多模态与全格式附件识别**：支持点击回形针、直接 `Ctrl+V` 粘贴截图或拖拽文件，原生识别 **图片（PNG/JPG/WebP/GIF）、PDF、Word（.docx）、Excel（.xlsx）、PPT（.pptx）及各类文本/代码文件**。
- **高效历史群聊管理**：
  - 左侧列表支持**双击内联改名**，以及**右键 7 项菜单**（重命名、置顶 `Alt+Shift+P`、标为未读、复制纪要、分支会话、停止、删除）；
  - 发送首条消息后自动按内容**提取主旨大意命名**（0ms 本地提炼 + 后台轻量 AI 精炼，手工改名后自动锁定不覆盖）；
  - 历史群聊旁提供 **`Ctrl+K` 全局检索面板**，毫秒级搜索历史标题、正文与代码块，支持 `全部 / 正文 / 代码与命令` 筛选、一键复制代码，点击直接跳转并高亮定位关键词。

---

## 支持的本地 CLI Agent 矩阵（12+ 生态）

打开软件会自动扫描本机已安装的 CLI 并直接上桌；其余未安装的 CLI 随时可通过侧边栏「**导入**」一键接入：

| Agent | CLI 命令 | 生态 / 厂商 | 多模态图片 | 周额度圆环 | 说明 |
| :--- | :--- | :--- | :---: | :---: | :--- |
| **Codex** | `codex` | OpenAI | ✅ (`-i`) | ✅ | 默认启用 1M 上下文 + 推理强度选择 |
| **Antigravity** | `agy` | Google / Anthropic | ✅ (`--add-dir`) | ✅ | 支持 Gemini 4 / Claude 5.5 系列与真实周/5h额度 |
| **Claude Code** | `claude` | Anthropic | ✅ (`stream-json`) | — | 官方独立 CLI，禁用工具防误改文件 |
| **CodeBuddy** | `codebuddy` | 腾讯 | ✅ (`stream-json`) | — | 支持 Kimi / DeepSeek / GLM / Hunyuan |
| **Gemini CLI** | `gemini` | Google 开源 | 文档/路径 | — | Google 官方开源终端 Agent |
| **Qwen Code** | `qwen` | 阿里通义 | 文档/路径 | — | 通义开源终端 Agent |
| **OpenCode** | `opencode` | 开源多模型 | 文档/路径 | — | 支持 `opencode run --format json` |
| **Aider** | `aider` | 开源多模型 | 文档/路径 | — | 禁用 Git 自动提交，纯讨论模式 |
| **GitHub Copilot** | `copilot` | GitHub | 文档/路径 | — | 官方终端 Copilot CLI |
| **Kiro / Amazon Q** | `kiro-cli` / `q` | AWS | 文档/路径 | — | 非交互对话模式 |
| **Ollama** | `ollama` | 本地离线模型 | 文档/路径 | 本地无限 | 自动读取 `ollama list` 已下载的本地模型 |
| **Custom CLI** | 任意可执行文件 | 自定义 | 文档/路径 | — | 支持 `{prompt}` / `{model}` 模板或 stdin 管道 |

---

## 快速开始（桌面端）

### 环境要求
- Python `3.11+`（推荐安装 [`uv`](https://docs.astral.sh/uv/)，秒级装好依赖）
- Windows 10/11（内置 Edge WebView2）、macOS 或 Linux
- 至少安装并登录 1 个上述本地 AI CLI 工具（建议 2 个以上体验互评碰撞）

### 一键安装并创建桌面快捷方式

```bash
git clone <your-repo-url> agent-roundtable
cd agent-roundtable
python scripts/install_desktop.py
```

安装完成后：
- **Windows**：直接双击桌面生成的 **`Agent 群聊室`** 图标即可无黑框启动；
- **macOS / Linux**：运行 `.venv/bin/python desktop.py` 启动桌面端；
- **Web 调试模式**：运行 `.venv/bin/python -m roundtable.server` 后访问 `http://127.0.0.1:18796`。

---

## 作为 Agent Skill 使用

本项目根目录即是一个标准的跨生态 Agent Skill（对标 `NousResearch/hermes-agent` 规范），可直接被 **Antigravity、Hermes Agent、Claude Code、Codex、Cursor** 等识别和调用：

```bash
# 示例：链接或复制到你的全局 skills 目录
# Antigravity:  ~/.gemini/config/skills/agent-roundtable
# Hermes Agent: ~/.hermes/skills/agent-roundtable
# Claude Code:  ~/.claude/skills/agent-roundtable
```

安装 Skill 后，直接对你的 AI 助手说：
> “帮我安装并启动 agent-roundtable 桌面端”

AI 助手会自动读取 [`SKILL.md`](./SKILL.md)，完成环境初始化、冒烟验证并拉起桌面软件。

---

## 极简目录结构

```text
agent-roundtable/
├── SKILL.md                   # 标准开源 Agent Skill 定义（渐进式披露入口）
├── README.md                  # 英文说明文档
├── README_ZH.md               # 简体中文说明文档
├── pyproject.toml             # 极简依赖（仅 pywebview + pypdf）
├── desktop.py                 # 原生无边框桌面壳（WebView2 + Win32 拖动/缩放 + 单实例自愈）
├── roundtable/                # 5 个职责单一的核心引擎模块
│   ├── adapters.py            # 12+ 本地 CLI 声明式适配器、自动发现、流式解析与额度读取
│   ├── attachments.py         # 图片与 PDF / Word / Excel / PPT / 代码解析
│   ├── prompts.py             # 盲答 / 互评 / 自由发言 / 总结 / 主旨命名 / Markdown 导出
│   ├── engine.py              # 会话持久化、并发调度、SSE 事件总线与毫秒级全文检索
│   └── server.py              # 极薄 HTTP/SSE 路由与 Windows 独占端口服务
├── static/                    # 最终版 Apple 极简桌面界面（零前端构建步骤）
├── scripts/install_desktop.py # 一键初始化与桌面快捷方式创建脚本
├── references/                # Skill 渐进式参考文档（适配器协议 & 排错指南）
└── assets/                    # 应用图标与作者赞赏收款码
```

---

## 隐私与安全边界

- 所有讨论记录、附件、配置均仅保存在项目本地 `data/` 目录，**不经过任何自建云端服务器**；
- 每次调用外部 CLI 均固定工作目录在空沙箱 `data/sandbox_empty/`，并尽可能关闭文件写入/工具权限；
- 绝不读取或透传任何 CLI 的登录密钥。

---

## 赞赏作者 · Sponsor

如果 **Agent Roundtable** 帮你提升日常决策与多模型协作效率，欢迎扫描下方二维码请作者喝杯咖啡，感谢支持开源持续维护！

<table>
  <tr>
    <td align="center" width="240">
      <img src="./assets/wechat-pay.jpg" alt="微信赞赏码" width="200" /><br />
      <strong>微信赞赏</strong>
    </td>
    <td align="center" width="240">
      <img src="./assets/alipay.jpg" alt="支付宝赞赏码" width="200" /><br />
      <strong>支付宝赞赏</strong>
    </td>
  </tr>
</table>

---

## License

MIT © Agent Roundtable Contributors

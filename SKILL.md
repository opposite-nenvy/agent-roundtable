---
name: agent-roundtable
description: "Deploy, launch, and call Agent Roundtable — a local-first native multi-agent discussion room for 12+ local AI CLIs with Alipay Machine Pay (HTTP 402 Payment-Needed / Payment-Proof / Payment-Validation) pay-per-use API support."
version: 1.0.0
author: Agent Roundtable Author
license: MIT
platforms: [windows, macos, linux]
metadata:
  hermes:
    tags: [multi-agent, roundtable, desktop, cli-orchestration, debate, synthesis, alipay-machine-pay, http-402]
    related_skills: [agent-roundtable]
---

# Agent Roundtable Skill

## Overview

**Agent Roundtable（Agent 群聊室）** 是一个零 API Key、纯本地运行的原生多 Agent 圆桌讨论桌面端软件。它直接复用用户本机已经登录好的各类 AI CLI 工具，在一个隔离空沙箱目录中组织多位模型先**独立盲答**、再**交叉互评**、最后**总结查缺补漏**，也支持**自由发言**、`@all` / `@成员` 点名追问、多模态附件识别与毫秒级历史全文检索。

触发本 Skill 的典型场景：
- 用户想在自己电脑上安装、初始化或启动 **Agent 群聊室** 桌面端应用；
- 用户想将自己电脑上已安装的多个本地 CLI（如 Claude Code、Codex、Gemini CLI、Antigravity、CodeBuddy、Qwen Code、Ollama 等）接入同一个圆桌讨论界面；
- 用户需要为桌面端创建免控制台快捷方式、导入新 CLI 适配器、或排查桌面端启动/额度/附件问题。

## Core Discipline & Guardrails

1. **零凭据暴露**：绝不读取、打印或上传用户本地 CLI 的认证文件或 Token（如 `~/.codex/auth.json`、`~/.claude/`、`~/.gemini/` 等）。所有调用均直接通过已安装的本地 CLI 官方命令完成。
2. **沙箱隔离**：所有讨论型 CLI 均在空目录 `data/sandbox_empty/` 中执行，不接触用户业务代码仓库；需要识别图片附件时仅放行 `data/uploads/`。
3. **如实呈现指标**：各 Agent 的周额度圆环、上下文占比和耗时均来自 CLI 真实返回；CLI 未提供某项指标时如实显示 `--`，绝不编造数据。
4. **保持最终版界面一致**：安装或部署本 Skill 时，直接使用仓库内现成的最终版桌面端界面（`desktop.py` + `static/`），不擅自增删多余页面元素。

## Step-by-Step Procedure

### Step 1: Preflight Check

检查当前目录是否为 `agent-roundtable` 仓库根路径，并确认 Python 3.11+（或 `uv`）与本机已安装的本地 CLI：

```bash
python --version
# Optional: check available local AI CLIs
for cmd in codex claude agy gemini codebuddy qwen opencode aider copilot kiro-cli ollama; do
  command -v "$cmd" && echo "FOUND: $cmd"
done
```

### Step 2: One-Click Environment & Desktop Setup

运行内置安装脚本自动创建 `.venv` 并安装依赖（包含 `pywebview`、`pypdf` 以及支付宝 AI 按量付费依赖包 `alipay-sdk-python>=3.7.0` 和 `pycryptodome>=3.20.0`，完整清单见 `pyproject.toml`），在 Windows 上还会创建无黑框桌面快捷方式 **Agent 群聊室.lnk**：

```bash
python scripts/install_desktop.py
# 或使用 pyproject.toml 同步全部依赖（含支付 SDK）
pip install -e .
```

- 如果用户只需要纯安装不创建桌面快捷方式，追加 `--no-shortcut`。
- Windows 若存在代理环境变量，正常继承即可；脚本优先使用 `uv`（更快），无 `uv` 时自动回退 `python -m venv` + `pip`。

### Step 3: Smoke Verification

运行内置冒烟测试，确认嵌入式独占端口服务、无边框桌面窗口与干净退出均正常：

```bash
# Windows
.venv\Scripts\python.exe desktop.py --smoke-test

# macOS / Linux
.venv/bin/python desktop.py --smoke-test
```

预期输出包含 `SMOKE_OK` 且退出码为 `0`，退出后无残留后台进程。

### Step 4: Launch the Desktop App

- **Windows**：直接双击桌面上的 **Agent 群聊室** 图标，或执行：
  ```powershell
  Start-Process -FilePath ".\.venv\Scripts\pythonw.exe" -ArgumentList "`"$PWD\desktop.py`"" -WorkingDirectory "$PWD"
  ```
- **macOS / Linux**：
  ```bash
  .venv/bin/python desktop.py
  ```
- **Web 调试模式（可选）**：
  ```bash
  .venv/bin/python -m roundtable.server --port 18796
  ```

### Step 5: Alipay AI 按量付费（HTTP 402 Machine Pay）接入与调用流程

本 Skill 已在 `roundtable/a2m_pay.py` 与 `roundtable/server.py` 中完整实现支付宝 AI 按量付费（Machine Pay / HTTP 402）协议，付费接口为 `GET /api/a2m/roundtable/brief`。

#### 支付依赖包
- **服务端依赖**（`pyproject.toml`）：`alipay-sdk-python>=3.7.0`、`pycryptodome>=3.20.0`
- **买方 Agent 支付技能**：`npx -y @alipay/agent-payment@latest install`（提供 `alipay-bot`）

#### 完整支付与履约闭环（probe → pay → retry → verify → confirm / ack）
1. **402 账单下发（Probe / Challenge）**：
   - 客户端首次请求 `GET /api/a2m/roundtable/brief` 且未携带 `Payment-Proof` 请求头时，服务端（`AlipayA2MService.handle_request`）生成唯一商户订单号 `out_trade_no` 与 30 分钟有效期 `pay_before`，使用商户 PKCS#1 私钥进行本地 RSA2 签名，返回 **HTTP `402 Payment Required`** 及 Base64URL 编码的 **`Payment-Needed`** 响应头（包含 `service_id`、`amount`、`currency`、`out_trade_no`、`resource_id`、`pay_before`、`seller_signature`）。
   - 同时将待支付订单写入持久化存储（`order_status = PENDING_PAYMENT`，`fulfill_status = UNFULFILLED`）。
2. **买方支付与携带凭证重试（Pay & Retry with `Payment-Proof`）**：
   - 买方 Agent 提取响应头 `Payment-Needed`，通过支付宝支付能力（如 `alipay-bot 402-buyer-pay` 与 `alipay-bot 402-query-payment-status`）完成用户授权扣款，获取 `Payment-Proof` 凭证。
   - 买方携带 `Payment-Proof: <base64url-proof>` 请求头重新发起 `GET /api/a2m/roundtable/brief`。
3. **验付调用（`alipay.aipay.agent.payment.verify`）**：
   - 服务端解码 `Payment-Proof`，通过官方 `alipay-sdk-python` 调用支付宝 **`alipay.aipay.agent.payment.verify`** 接口核验交易。
   - 严格校验 `active == true`、`trade_no`、`out_trade_no`、`amount`、`resource_id`、`pay_before` 及本地订单状态，拒绝伪造、篡改、过期或金额不匹配的凭证。
4. **订单持久化与幂等（SQLite WAL + 事务锁）**：
   - 订单持久化由 `SQLiteOrderRepository` 实现，存储于本地 SQLite WAL 数据库 `data/a2m_orders.db`。
   - 表结构使用 `PRIMARY KEY(out_trade_no)` 与 `UNIQUE(trade_no)` 约束，并在 `prepare_fulfillment` / `mark_fulfilled` 中通过 `BEGIN IMMEDIATE` 事务锁保证并发请求下的单次履约生成与幂等重放：同一笔已履约订单重试直接返回已持久化的结果，绝不重复扣款或重复生成。
5. **履约确认（`alipay.aipay.agent.fulfillment.confirm` & `Payment-Validation`）**：
   - 业务资源生成并落库后，服务端调用支付宝 **`alipay.aipay.agent.fulfillment.confirm`** 完成履约回执确认（complete / ack）。
   - 确认成功后标记订单为 `FULFILLED`，返回 **HTTP `200 OK`** 与 **`Payment-Validation`** 响应头；若支付宝履约确认暂时失败，则返回 `502 FULFILLMENT_CONFIRM_FAILED` 并保留 `PENDING_CONFIRM` 状态，以便买方携带同一 `Payment-Proof` 安全重试。

#### 运行模式与密钥配置（严禁硬编码私钥）
- **生产模式**：通过环境变量或本地未提交的 `.env.production` 配置 `ALIPAY_A2M_MODE=production`、`AIPAY_GATEWAY=https://openapi.alipay.com/gateway.do`、`AIPAY_APP_ID`、`AIPAY_PRIVATE_PKCS_KEY`、`AIPAY_ALIPAY_PUBLIC_KEY`、`AIPAY_SERVICE_ID`、`AIPAY_SELLER_ID`、`AIPAY_SELLER_NAME`。
- **沙箱联调模式**：默认读取本地未提交的 `.alipay-sandbox.json`（使用沙箱网关与 `api_mock_service_id`），与生产模式严格隔离，生产模式拒绝任何沙箱占位值或缺失字段。

### Step 6: Progressive Reference Loading

只有在需要深入配置或排错时，才按需读取以下参考文档：
- 接入/调试 12 种 CLI 适配器、模型与额度协议 → 读取 `references/adapters.md`
- 排查 WebView2、端口冲突、单实例锁、CLI 未发现等问题 → 读取 `references/troubleshooting.md`

## Verification (Definition of Done)

完成部署后，确认以下 5 项全部成立：
1. `.venv` 已创建且能正常导入 `webview`、`pypdf`、`alipay`、`Crypto` 与 `roundtable`。
2. `desktop.py --smoke-test` 输出 `SMOKE_OK` 并以退出码 `0` 干净退出。
3. 本机已安装的 CLI 在 `/api/status` 中能被自动发现并上桌（未安装的 CLI 仍可通过界面「导入」一键接入）。
4. Windows 桌面快捷方式（如适用）指向 `.venv\Scripts\pythonw.exe` 且无黑框闪屏。
5. 请求 `GET /api/a2m/roundtable/brief` 在未携带凭证时返回 HTTP `402` 与 `Payment-Needed` 响应头，完成支付并携带 `Payment-Proof` 重试后通过 `alipay.aipay.agent.payment.verify` 与 `alipay.aipay.agent.fulfillment.confirm` 返回 HTTP `200` 与 `Payment-Validation` 响应头。

## Support & Sponsor（赞赏作者）

如果这个开源项目和 Skill 帮你省下了大量来回切窗口的时间，欢迎请作者喝杯咖啡：

- 微信赞赏码：`assets/wechat-pay.jpg`
- 支付宝赞赏码：`assets/alipay.jpg`

详见 [README.md](./README.md#sponsor-the-author) / [README_ZH.md](./README_ZH.md#赞赏作者--sponsor)。

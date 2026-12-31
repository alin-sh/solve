# Solve Code

> **An open-source, local-first coding agent.** Think Claude Code / Codex / WorkBuddy — running on your own machine, with your own models, your own files, and zero mandatory API keys.

**Solve Code** 是一个面向开发者的开源自主编码 Agent：具备多轮工具调用、规划 / 执行分离、IDE 级代码编辑与编译诊断、MCP 协议总线、零 Key 混合语义检索、原生思考链可视化与模型故障转移链。后端基于 **Python 标准库零第三方依赖**构建，前端为单页轻量应用，开箱即用。

| 定位 | 技术关键词 |
|---|---|
| `Local-first Coding Agent` | `Python 3.9+ stdlib` · `SSE` · `ThreadingHTTPServer` · `Ollama Native API` · `OpenAI Compatible` · `MCP stdio` · `BM25 + Vector RAG` · `AST Code Map` · `Multi-Agent Crew` · `Permission Sandbox` |

---

## 与同类工具的差异

| 维度 | Solve Code | Claude Code / Codex | WorkBuddy |
|---|---|---|---|
| 部署形态 | 自托管单机 / 内网，源码完全开放 | 云端托管 SaaS | 桌面客户端 |
| 模型接入 | 本地运行时（Ollama / LM Studio / vLLM / llama.cpp 等 8 类）+ 11 家云端厂商，主备故障转移 | 绑定官方模型 | 多模型 |
| 零 Key 起步 | 支持，下载 GGUF 即可本地推理 | 需要账号与订阅 | 部分支持 |
| 代码编辑 | 内置 IDE 文件舱：懒加载文件树、Ctrl+P、多标签、查找替换、格式化、Diff、精确补丁、编译运行与诊断跳行 | 终端 / 补丁为主 | 工作台模式 |
| 协议扩展 | MCP stdio 总线 + `SKILL.md` 技能体系 | MCP | 插件 / 技能 |
| 可观测性 | 运行轨迹账本（成功率 / P50 / P95 / 工具排行 / 回放）、检查点时间旅行 | 会话日志 | 会话记录 |

---

## 技术栈与架构

**后端**：纯 Python 3.9+ 标准库（`http.server.ThreadingHTTPServer`、`urllib`、`sqlite` 无需、`ast`、`difflib`、`subprocess`、`threading`），无第三方包依赖。
**前端**：原生 HTML / CSS / JavaScript 单页应用，SSE 增量流式渲染 + token / reasoning 40–50ms 合批写入。
**协议**：SSE 事件流（`meta / plan / context / route / token / reasoning / tool / verify / approval / todos / memory / permission_request / error / done`）、OpenAI 兼容 `/chat/completions`、Ollama 原生 `/api/chat`（含 `thinking` / `tool_calls`）、MCP stdio JSON-RPC。

```
┌──────────────────────────────────────────────────────────────────────┐
│                     Browser UI (index.html, SPA)                     │
│   对话台 · IDE 文件舱 · 任务板 · 技能库 · 知识库 · 模型中枢 · 审计台      │
└─────────────────────────────┬────────────────────────────────────────┘
                              │ SSE + REST (+ Bearer Token)
┌─────────────────────────────▼────────────────────────────────────────┐
│                     server.py  ·  HTTP / SSE 内核                     │
│  ┌────────────┬────────────┬────────────┬────────────┬─────────────┐  │
│  │router_core │reasoning_  │permission_ │  v5_core   │ run_ledger  │  │
│  │故障转移链   │core 思考链  │core 授权闸门│ 规划/协作/MCP│ 轨迹账本     │  │
│  └────────────┴────────────┴────────────┴────────────┴─────────────┘  │
│  ┌────────────┬────────────┬────────────┬────────────┬─────────────┐  │
│  │ rag_core   │ ide_core   │ide_console │local_models│ memory_core │  │
│  │BM25+向量    │编译/诊断    │持久终端     │运行时探测   │ 长期记忆     │  │
│  └────────────┴────────────┴────────────┴────────────┴─────────────┘  │
└──────────────┬─────────────────────────────────┬─────────────────────┘
               │ 原生 / OpenAI 协议               │ stdio
┌──────────────▼──────────────┐   ┌──────────────▼──────────────┐
│ Ollama · LM Studio · vLLM   │   │  MCP Servers / 本地工具链     │
│ 智谱 · DeepSeek · OpenAI 等  │   │  Python / Node / Git / FFmpeg │
└─────────────────────────────┘   └─────────────────────────────┘
```

---

## 核心能力

### Agent 引擎
- **自主工具循环**：23 项原生工具 + 动态注册 MCP 工具，支持多轮调用、残缺 JSON 参数修补与工具输出兜底总结。
- **规划 / 执行分离**：先生成结构化 JSON 步骤，人工批准后再逐条落地并同步任务板。
- **多角色协作流水线**：架构师 → 实现工程师 → 代码审查员 → 验证工程师，独立上下文与工具白名单，SSE 实时产出。
- **质量门禁自愈**：`write_file` / `edit_file` 后自动校验 Python / JSON / JS / HTML 语法，失败时把诊断回灌模型自动修复。
- **上下文预算与压缩**：会话过长自动摘要早期历史，防止本地小模型上下文溢出。
- **模型故障转移链**：主模型 + 最多 8 级备选，鉴权失败 / 429 / 超时 / 5xx 自动切换并广播 `route` 事件；慢模型冷启动优先快模型即时响应。

### IDE 级编码体验
- 全深度懒加载文件树、`Ctrl+P` 模糊打开、可滚动多标签、语法高亮与行号。
- 查找替换（单文件 / 工作区批量）、格式化、注释、撤销、Diff、精确补丁。
- 20+ 语言编译运行与诊断行号提取，点击跳行，一键交给 Agent 修复。
- 持久 UTF-8 终端控制台，支持手输命令与 Git 提交记录查看。
- 代码地图：Python AST + 多语言正则构建符号 / 导入 / TODO 索引（`code_map` / `find_symbol`）。

### 模型与推理
- **零 Key 本地模型中心**：自动探测 Ollama(11434) / LM Studio(1234) / llama.cpp(8080) / LocalAI(8081) / vLLM(8000) / Jan(1337) / GPT4All(4891) / SGLang(30000)；可从 Hugging Face（`hf-mirror` 国内镜像或官方源）多线程分段下载 GGUF 并一键导入 Ollama。
- **11 家云端厂商**：OpenAI / 智谱 GLM / DeepSeek / Anthropic / 通义 / 豆包 / Moonshot 等，Key 仅服务端持有且响应脱敏。
- **原生思考链可视化**：解析 `<think>` / `reasoning_content` / `thinking_delta` 并流式广播；非原生模型支持前置结构化推理，三档思考强度可调。

### 检索、记忆与扩展
- **零 Key 混合语义检索 RAG**（`rag_core.py`）：BM25 词法打分 + 256 维哈希字符三元组语义向量 + 精确短语重排，按文件指纹增量缓存，中英文混合检索返回相关度、行号与高亮片段。
- **长期记忆**（`memory_core.py`）：`MEMORY.md` 持久化、对话事实自动沉淀、重复答案复用、事实直答与主观评价分流。
- **技能体系**：`SKILL.md` YAML frontmatter 解析、增删改查与 `load_skill` 注入。
- **MCP 协议总线**：按 `mcp.json` 拉起 stdio MCP Server，自动注册 `mcp__<服务>__<工具>`。

### 安全与可观测
- **权限闸门**：「最高权限 / 本会话允许 / 仅本次允许 / 拒绝」+ 5 类范围（本机环境、工作区读、工作区写、终端执行、外网访问），全程审计。
- 路径越界防护、写入前自动备份与一键撤销、SSRF 内网拦截、高危命令黑名单、可选 Bearer 访问令牌。
- **运行轨迹账本**（`run_ledger.py`）：成功率、P50 / P95、工具排行、降级次数与轨迹回放。
- **检查点时间旅行**：工作区文件 + 会话 + 任务 + 自动化配置整体快照与一键回滚。

**原生工具（23 项）**：`get_time`、`list_files`、`find_files`、`read_file`、`write_file`、`edit_file`、`run_command`、`git_status`、`git_diff`、`git_log`、`git_branch`、`search_files`、`calculate`、`list_skills`、`load_skill`、`search_knowledge`、`read_knowledge`、`fetch_url`、`todo_write`、`code_map`、`find_symbol`、`verify_file`、`system_info`。

---

## 快速开始

### 方式一：一键启动（推荐）

```bat
启动工作台.bat
```
Linux / macOS：`bash 启动工作台.sh`

脚本会自动检查 Python、缺少 Pillow 时自动 `pip install -r requirements.txt`，再检查 Ollama，拉起服务并打开 `http://localhost:8090/`。零 API Key 即可使用。

### 方式二：手动运行

```bash
# 环境要求：Python 3.9+；先装依赖（仅 Pillow 一个必需包）
pip install -r requirements.txt

python server.py
```

### 方式三：Docker

```bash
docker compose up -d --build
# 需要局域网访问时：
WB_ACCESS_TOKEN=your-long-random-secret docker compose up -d --build
```
容器含 `/api/health` 健康检查，默认仅映射 `127.0.0.1:8090`。

### 首次配置

1. 右上角模型选择器选择本地模型（如 `qwen3:1.7b`），或在「模型中枢」填入云端厂商 API Key。
2. 首次触碰本机能力时弹出授权卡，按需要选择权限范围。
3. 直接对话或按 `Ctrl+P` 打开代码开始编码。

---

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `WB_HOST` | `127.0.0.1` | 监听地址；暴露局域网时设为 `0.0.0.0` 并务必设置 `WB_ACCESS_TOKEN` |
| `WB_PORT` | `8090` | 服务端口 |
| `WB_ACCESS_TOKEN` | 空 | 共享密钥；设置后所有接口需 `Authorization: Bearer <token>` 或 `?token=` |
| `WB_WORK_ROOT` | 上级目录 | Agent 可操作的工作区根目录（路径沙箱边界） |
| `WB_DATA_DIR` | 当前目录 | 配置 / 会话 / 知识库 / 记忆 / 审计 / 调度持久化目录 |
| `WB_OLLAMA_HOST` | `127.0.0.1:11434` | Ollama 服务地址 |
| `OLLAMA_MODELS` | 上级 `ollama/models` | Ollama 模型存储路径 |

详见 `.env.example`。`config.json`、`sessions.json`、`.env`、`mcp.json` 等运行时数据已由 `.gitignore` 排除，**API Key 永不入库**；仓库仅提供 `config.example.json` 脱敏模板。

---

## 主要 API

- `GET /api/health` — 健康检查与引擎状态（无需鉴权）
- `GET /api/providers`、`/api/capabilities` — 厂商模型清单（Key 脱敏）与能力清单
- `POST /api/config`、`/api/test` — 配置校验落盘与连通性测试
- `POST /api/chat`、`/api/stop` — SSE 流式对话与停止生成
- `POST /api/approval`、`/api/plan/create`、`/api/plan/execute` — 审批与规划执行
- `POST /api/crew/run`、`GET /api/crew/roles` — 多角色协作流水线
- `GET|POST /api/index`、`/api/checkpoints`、`/api/mcp/status`、`/api/knowledge/query`、`/api/runs/metrics`
- `GET|POST /api/skills`、`/api/knowledge`、`/api/memory`、`/api/automations`、`/api/audit`、`/api/workspace`、`/api/permissions`

### 接入 MCP Server

编辑 `mcp.json` 后在「协议总线」点击重新加载：
```json
{"mcpServers":{"filesystem":{"command":"npx","args":["-y","@modelcontextprotocol/server-filesystem","D:/work"]}}}
```

---

## 回归测试

```bash
python tests/smoke_test.py
python tests/smoke_test.py --url http://localhost:8090 --token <WB_ACCESS_TOKEN>
```
后端全量回归达 **152 PASS / 0 FAIL**；另含 JS DOM / 会话 / 滚动测试与记忆、上下文、IDE 控制台专项测试。

---

## 目录结构

```
solve/
├── server.py            # HTTP / SSE 服务与 Agent 主循环（运行时仅依赖 Pillow）
├── v5_core.py           # 索引 / 验证 / 检查点 / MCP / 规划 / 上下文压缩
├── rag_core.py          # 零 Key 混合语义检索引擎（BM25 + 向量 + 重排）
├── router_core.py       # 模型路由与故障分类
├── run_ledger.py        # 结构化运行轨迹账本
├── ide_core.py          # IDE 编译运行与诊断解析内核
├── ide_console.py       # 持久终端控制台与 Git 提交记录
├── local_models.py      # 本地运行时探测 + HF GGUF 下载导入
├── permission_core.py   # 本地访问授权闸门与 5 类范围管理
├── reasoning_core.py    # 思考链解析与深度推理前置
├── memory_core.py       # 长期记忆、事实捕获与查询分流
├── media_core.py        # 图片 / 视频 / 附件处理
├── index.html           # 商务浅色单页前端
├── favicon.svg          # 品牌图标
├── 启动工作台.bat / .sh  # 一键启动
├── Dockerfile / docker-compose.yml
├── .env.example / config.example.json / requirements.txt
├── skills/              # SKILL.md 技能目录
└── tests/               # 后端与前端回归测试
```

---

## 许可证

MIT License — 详见 [LICENSE](LICENSE)。欢迎 Fork、提交 Issue 与 Pull Request。

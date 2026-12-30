# Solve · 本地智能工作台 v5.5

多模型本地编码 Agent 工作台，Python 标准库实现，**零第三方依赖**。面向个人与企业内网的「可直接部署」级成品：商务风界面、14 大功能模块、23 项原生工具、MCP 协议总线、多角色协作流水线、规划/执行分离、质量门禁自愈、检查点时间旅行、模型故障转移链、零 Key 混合语义检索与运行轨迹可观测性；V5.2 新增 **IDE 级代码编辑 / 编译运行 / 诊断跳行** 与 **零 Key 本地模型中心**，V5.3 补齐 **IDE 全局内容检索（Ctrl+Shift+F）** 与 **诊断一键交由 Agent 修复**；V5.4 重构为 **全深度懒加载文件树 + Ctrl+P 快速打开** 与 **完整代码编辑工具集（查找替换 / 格式化 / 注释 / 撤销 / Diff / 精确补丁 / 工作区批量替换）**，并新增免审批 `system_info` 本机环境查询工具；V5.5 补齐 **本地访问授权闸门** 与 **原生思考链 / 深度推理可视化**。

## 核心能力

| 模块 | 说明 |
|---|---|
| 对话台 | SSE 流式输出、**思考过程可视化与深度思考开关**、本地访问授权卡、多轮工具调用、会话管理/重命名/Markdown 导出 |
| 本地访问授权 | 首次访问弹出「是否允许访问本地？」：最高权限（始终允许）/ 本会话允许 / 仅本次允许 / 拒绝，5 类范围可独立勾选，随时在顶栏查看、调整或撤销 |
| 文件舱 | **IDE 级工作区**：全深度懒加载文件树、Ctrl+P 模糊快速打开、可关闭可滚动多标签、语法高亮与行号、查找替换（单文件/工作区批量）、格式化、注释/反注释、撤销编辑、JSON/HTML/CSS 校验、按语言编译运行、诊断跳行与一键 AI 修复 |
| 任务板 | `todo_write` 自动维护任务清单与进度条 |
| 技能库 | `SKILL.md` YAML frontmatter 解析、增删改查、`load_skill` 注入 |
| 知识库 | 文档增删改查 + **混合语义检索**（BM25 词法 + 本地字符向量 + 重排，零 Key），`search_knowledge` / `read_knowledge` |
| 调度器 | 后台调度线程，支持每小时/每天/每周/一次性，立即运行与运行日志 |
| 记忆库 | `MEMORY.md` 长期记忆，对话中「记住：」自动沉淀并注入上下文 |
| 终端台 | 工作区内命令执行，30s 超时、高危命令黑名单 |
| 审计台 | 运行轨迹账本（成功率 / P50 / P95 / 工具排行 / 降级次数 / 轨迹回放）+ `audit.jsonl` 操作审计 |
| 模型中枢 | 11 家厂商、Key 脱敏管理、**主备故障转移链**与整链探测、连通性测试、系统提示词、**零 Key 本地模型中心** |
| 协作台 | 架构师 → 实现工程师 → 代码审查员 → 验证工程师四角色流水线，独立上下文与工具白名单，SSE 实时产出 |
| 代码地图 | Python AST + 多语言正则构建符号/导入/TODO 索引；`code_map` / `find_symbol` 供 Agent 项目级理解 |
| 检查点 | 工作区文件 + 会话 + 任务 + 自动化配置整体快照与一键回滚（时间旅行） |
| 协议总线 | 按 `mcp.json` 拉起 stdio MCP Server，自动注册 `mcp__<服务>__<工具>` 到 Agent 工具集 |

**V5 代差能力**：
- **规划 / 执行分离**：顶栏「规划执行」先生成结构化 JSON 步骤，人工批准后再逐条落地并同步任务板
- **质量门禁自愈**：`write_file` / `edit_file` 后自动做 Python / JSON / JS / HTML 语法校验；失败时将诊断反馈给模型自动修复
- **上下文预算与压缩**：会话过长时自动摘要早期历史，避免本地小模型上下文溢出
- **Git 深度工具**：`git_status`、`git_diff`、`git_log`、`git_branch`

**V5.1 可靠性与智能化升级**：
- **模型故障转移链**：在模型中枢配置主模型 + 最多 8 级备选，遇到鉴权失败 / 429 限流 / 超时 / 网络不可达 / 5xx 时自动切换，SSE 广播 `route` 事件并丢弃残缺回答；支持一键探测整条链路
- **零 Key 混合检索 RAG**：`rag_core.py` 以 BM25 词法打分 + 256 维哈希字符三元组语义向量 + 精确短语重排实现中文/英文混合检索，按文件指纹增量缓存，返回相关度分数、行号与高亮片段
- **结构化运行轨迹账本**：`run_ledger.py` 记录每次对话、计划执行、协作与调度的耗时、轮次、工具调用、审批、降级、门禁结果与估算 Token，提供成功率、P50/P95 与回放详情

**V5.2 IDE 与零 Key 本地模型升级**：
- **IDE 级文件舱**：`ide_core.py` 自动识别 20+ 语言并探测本机 Python / Node / Java / Go / GCC / Rust 工具链；支持语法编译、运行、内置 JSON/HTML/CSS 校验、编译错误行号提取与点击跳转、全局内容检索点击直达行号、诊断与输出一键送入对话台由 Agent 自动修复；工作区路径隔离 + 超时强杀，输入栏已移除冗余预设按钮
- **零 Key 本地模型中心**：`local_models.py` 自动探测 Ollama(11434) / LM Studio(1234) / llama.cpp(8080) / LocalAI(8081) / vLLM(8000) / Jan(1337) / GPT4All(4891) / SGLang(30000) 八类本机运行时，在线引擎自动注册到右上角模型选择器；可从 Hugging Face（`hf-mirror` 国内镜像或官方源）多线程分段零 Key 下载 GGUF 到本地 `local-models/`，再通过 Modelfile 一键导入 Ollama 运行

**V5.5 权限边界与推理升级**：
- **本地访问授权闸门**：`permission_core.py` 在 Agent 触碰本机能力前要求显式授权，支持「最高权限（始终允许）/ 本会话允许 / 仅本次允许 / 拒绝」与 5 类范围（本机环境、工作区读取、工作区写入、终端执行、外网访问）；未授权时通过 SSE `permission_request` 弹出授权卡，授权状态与决策全程审计
- **推理与思考链**：`reasoning_core.py` 解析原生 `<think>` / `reasoning_content` / `thinking_delta` 并流式广播 `reasoning` 事件；非原生思考模型在开启「深度思考」时先执行结构化取证分析；思考过程在对话台可折叠展示，不污染最终回答。GGUF 导入不再写入冲突的 Modelfile `SYSTEM`，避免覆盖动态系统提示词；下载增加分段重试与 GGUF 稀疏文件完整性校验
- **零 Key 思考模型落地**：已从 `Qwen/Qwen3-4B-GGUF` 拉取 2.50 GB `Qwen3-4B-Q4_K_M.gguf` 并导入为 `qwen3-4b-reason-local:latest`，具备原生思考链与工具调用能力，可在右上角模型选择器直接切换

**工具链（23 项原生 + N 项 MCP）**：`get_time`、`list_files`、`find_files`、`read_file`、`write_file`、`edit_file`、`run_command`、`git_status`、`search_files`、`calculate`、`list_skills`、`load_skill`、`search_knowledge`、`read_knowledge`、`fetch_url`、`todo_write`、`code_map`、`find_symbol`、`verify_file`、`git_diff`、`git_log`、`git_branch`。

**安全机制**：本地访问授权闸门与范围隔离、路径越界防护、写入/执行前审批（询问/自动双模式）、写入前自动备份与一键撤销、API Key 仅服务端持有并在响应中脱敏、可选访问令牌、SSRF 内网地址拦截、高危破坏性命令拦截、请求体 5MB 限制、原子 JSON 写入、安全响应头与 gzip 压缩。

## 快速启动（本机）

```bat
启动工作台.bat
```

脚本自动检查 Python 与 Ollama，拉起服务并打开 `http://localhost:8090/`。默认模型 `Ollama · qwen2.5:3b`，零 API Key 即可使用。

Linux / macOS：`bash 启动工作台.sh`

手动启动：
```bash
python server.py
```

## 环境变量

见 `.env.example`：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `WB_HOST` | `127.0.0.1` | 监听地址；暴露到局域网时设为 `0.0.0.0` 并务必设置 `WB_ACCESS_TOKEN` |
| `WB_PORT` | `8090` | 服务端口 |
| `WB_ACCESS_TOKEN` | 空 | 共享密钥；设置后所有接口需 `Authorization: Bearer <token>` 或 `X-Access-Token` |
| `WB_WORK_ROOT` | 上级目录 | Agent 可操作的工作区根目录（路径沙箱边界） |
| `WB_DATA_DIR` | 当前目录 | 配置/会话/知识库/记忆/审计/调度持久化目录 |
| `WB_OLLAMA_HOST` | `127.0.0.1:11434` | Ollama 服务地址 |
| `OLLAMA_MODELS` | 上级 `ollama/models` | Ollama 模型存储路径 |

## 接口一览

- `GET /api/health` — 健康检查、版本、运行时长、引擎状态（无需鉴权）
- `GET /api/providers` — 厂商与模型清单（Key 已脱敏）
- `GET /api/capabilities` — 模块与工具清单
- `POST /api/config` — 保存厂商 Key/Base URL/模型/系统提示词/权限模式
- `POST /api/chat` — SSE 对话（`meta / plan / context / route / token / tool / verify / approval / todos / memory / error / done`）
- `POST /api/approval` — 审批放行 / 本次会话自动 / 拒绝
- `POST /api/plan/create`、`/api/plan/execute` — 结构化计划生成与批准执行
- `POST /api/crew/run`、`GET /api/crew/roles` — 多角色协作流水线
- `GET|POST /api/index`、`/api/index/rebuild`、`/api/index/search` — 代码符号索引
- `GET|POST /api/checkpoints`、`/api/checkpoint/restore`、`/api/checkpoint/delete` — 检查点时间旅行
- `GET|POST /api/mcp/status`、`/api/mcp/reload` — MCP 协议服务与工具注册
- `GET /api/context`、`POST /api/verify` — 上下文预算与语法质量门禁
- `GET|POST /api/skills`、`/api/knowledge`、`/api/memory`、`/api/automations`、`/api/audit`、`/api/workspace`、`/api/usage`
- `GET|POST /api/router`、`POST /api/router/probe` — 故障转移链配置与整链探测
- `GET /api/knowledge/query`、`/api/knowledge/stats`、`POST /api/knowledge/reindex` — 混合语义检索与索引管理
- `GET /api/runs`、`/api/runs/detail`、`/api/runs/metrics`，`POST /api/runs/clear` — 运行轨迹与质量指标
- `POST /api/undo`、`/api/run`、`/api/test`、`/api/ollama/pull`、`/api/session/*`

### 接入 MCP Server

编辑 `mcp.json` 后点「协议总线 → 重新加载 MCP 服务」：
```json
{"mcpServers":{"filesystem":{"command":"npx","args":["-y","@modelcontextprotocol/server-filesystem","D:/work"]}}}
```

## Docker 部署

```bash
docker compose up -d --build
# 若需局域网访问：
WB_ACCESS_TOKEN=your-long-random-secret docker compose up -d --build
```

容器内置 `/api/health` 健康检查，默认仅映射 `127.0.0.1:8090`。

## 回归测试

```bash
python tests/smoke_test.py
python tests/smoke_test.py --url http://localhost:8090 --token <WB_ACCESS_TOKEN>
```

## 目录结构

```
wb-agent/
├── server.py            # 后端服务（零第三方依赖）
├── v5_core.py           # 协作引擎：索引/验证/检查点/MCP/规划/压缩
├── rag_core.py          # 零 Key 混合语义检索引擎
├── router_core.py       # 模型路由与故障分类
├── run_ledger.py        # 结构化运行轨迹账本
├── ide_core.py          # IDE 编译运行与诊断解析内核
├── local_models.py      # 零 Key 本地运行时探测 + HF GGUF 下载导入
├── permission_core.py   # 本地访问授权闸门与 5 类范围管理
├── reasoning_core.py    # 思考链解析与深度推理前置
├── index.html           # 商务风前端单页（含 IDE、本地模型中心与授权弹窗）
├── mcp.json             # MCP stdio 服务配置
├── favicon.svg          # Solve 品牌图标（薄荷青绿圆角徽章 + 白色几何 S + 星芒，对齐 WorkBuddy 视觉语言）
├── 启动工作台.bat / .sh  # 一键启动
├── Dockerfile / docker-compose.yml
├── .env.example / requirements.txt
├── skills/              # SKILL.md 技能目录
├── tests/smoke_test.py  # 全量回归测试
└── config.json 等        # 本机持久化数据（可整体备份）
```

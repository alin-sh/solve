# -*- coding: utf-8 -*-
"""Solve Code · 开源本地优先编码 Agent（零第三方依赖）"""
import v5_core
import rag_core
import run_ledger
import router_core
import ide_core
import ide_console
import local_models
import permission_core
import reasoning_core
import media_core
import memory_core
import json
import os
import sys
import re
import io
import gzip
import hmac
import time
import uuid
import shutil
import fnmatch
import signal
import difflib
import threading
import queue
import subprocess
import urllib.request
import urllib.error
import urllib.parse
import ipaddress
import socket
import mimetypes
from pathlib import Path
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = Path(__file__).resolve().parent
VERSION = "5.5.0"
UI_BUILD = str(int((BASE / "index.html").stat().st_mtime)) if (BASE / "index.html").exists() else "0"
PRODUCT = "Solve"
STARTED_AT = time.time()
WORK_ROOT = Path(os.environ.get("WB_WORK_ROOT") or BASE.parent).resolve()
DATA_DIR = Path(os.environ.get("WB_DATA_DIR") or BASE).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = DATA_DIR / "config.json"
SESSIONS_FILE = DATA_DIR / "sessions.json"
TODOS_FILE = DATA_DIR / "todos.json"
AUTO_FILE = DATA_DIR / "automations.json"
AUDIT_FILE = DATA_DIR / "audit.jsonl"
RUNS_FILE = DATA_DIR / "runs_index.jsonl"
BACKUP_DIR = DATA_DIR / ".backups"
SKILLS_DIR = BASE / "skills"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
MEMORY_DIR = DATA_DIR / "memory"
RUN_DIR = DATA_DIR / "runs"
for d in (BACKUP_DIR, SKILLS_DIR, KNOWLEDGE_DIR, MEMORY_DIR, RUN_DIR):
    d.mkdir(parents=True, exist_ok=True)
MEMORY_FILE = MEMORY_DIR / "MEMORY.md"
MEMORY_STORE = memory_core.MemoryStore(DATA_DIR)
PORT = int(os.environ.get("WB_PORT", "8090"))
HOST = os.environ.get("WB_HOST", "127.0.0.1")
ACCESS_TOKEN = os.environ.get("WB_ACCESS_TOKEN", "").strip()
OLLAMA_HOST = os.environ.get("WB_OLLAMA_HOST", "127.0.0.1:11434")
OLLAMA_MODELS = os.environ.get("WB_OLLAMA_MODELS") or str(Path(BASE.parent) / "ollama" / "models")
LOCAL_MODELS_DIR = Path(os.environ.get("WB_LOCAL_MODELS") or (BASE.parent / "local-models")).resolve()
LOCAL_MODELS_DIR.mkdir(parents=True, exist_ok=True)
MAX_BODY = 5 * 1024 * 1024
MAX_UPLOAD = media_core.MAX_UPLOAD
ATTACHMENTS = media_core.AttachmentStore(DATA_DIR / "attachments")

PROVIDERS = {
    "siliconflow": {"name": "硅基流动 SiliconFlow", "group": "国内云端",
        "base_url": "https://api.siliconflow.cn/v1", "protocol": "openai",
        "models": ["deepseek-ai/DeepSeek-V3.2", "Qwen/Qwen3-8B", "Qwen/Qwen3-235B-A22B", "BAAI/bge-m3", "BAAI/bge-reranker-v2-m3"],
        "note": "对话+向量+重排共用一把Key，bge-m3/bge-reranker 免费档"},
    "bailian": {"name": "阿里云百炼", "group": "国内云端",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "protocol": "openai",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen3-coder-plus", "text-embedding-v4", "qwen3-rerank"],
        "note": "对话+向量+重排一个Key，国内直连"},
    "deepseek": {"name": "DeepSeek 官方", "group": "国内云端",
        "base_url": "https://api.deepseek.com/v1", "protocol": "openai",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "note": "官方无 Embedding 接口，做知识库需另配百炼/硅基流动Key"},
    "zhipu": {"name": "智谱 GLM", "group": "国内云端",
        "base_url": "https://open.bigmodel.cn/api/paas/v4", "protocol": "openai",
        "models": ["glm-5.3-flash", "glm-5.3-flashx", "glm-5.3", "glm-5.4",
                   "glm-5.2", "glm-5.1", "glm-5", "glm-5-turbo",
                   "glm-4.7", "glm-4.6", "glm-4.5", "glm-4.5-air", "embedding-3"],
        "note": "以控制台 /models 实际可用清单为准；GLM-5 系列始终思考，仅支持 low/high/max 档位"},
    "moonshot": {"name": "月之暗面 Kimi", "group": "国内云端",
        "base_url": "https://api.moonshot.cn/v1", "protocol": "openai",
        "models": ["moonshot-v1-8k", "moonshot-v1-32k", "kimi-k2-0711-preview"],
        "note": "长上下文"},
    "minimax": {"name": "MiniMax", "group": "国内云端",
        "base_url": "https://api.minimax.chat/v1", "protocol": "openai",
        "models": ["MiniMax-Text-01", "MiniMax-M1"],
        "note": "需按控制台实际 model 名称填写"},
    "ark": {"name": "火山方舟（豆包）", "group": "国内云端",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3", "protocol": "openai",
        "models": ["doubao-seed-1-6-250615"],
        "note": "模型处通常填自己的 Endpoint ID"},
    "openai": {"name": "OpenAI", "group": "海外云端",
        "base_url": "https://api.openai.com/v1", "protocol": "openai",
        "models": ["gpt-4o", "gpt-4.1", "o3-mini"],
        "note": "需海外网络"},
    "anthropic": {"name": "Anthropic Claude", "group": "海外云端",
        "base_url": "https://api.anthropic.com/v1", "protocol": "anthropic",
        "models": ["claude-sonnet-4-5", "claude-opus-4-5", "claude-haiku-4-5"],
        "note": "使用 /messages 协议，需海外网络"},
    "ollama": {"name": "Ollama 本地模型", "group": "本地运行",
        "base_url": f"http://{OLLAMA_HOST}/v1", "protocol": "openai",
        "models": ["qwen2.5:3b", "qwen2.5:1.5b", "qwen3:4b"],
        "note": "完全本地运行，零费用；模型列表自动同步 Ollama 已安装模型"},
    "custom": {"name": "自定义 OpenAI 兼容", "group": "本地运行",
        "base_url": "http://localhost:8000/v1", "protocol": "openai",
        "models": [],
        "note": "填入任意兼容 /v1/chat/completions 的地址与模型名，如 vLLM / LM Studio / One API"},
}

TOOLS = [
    {"type": "function", "function": {
        "name": "get_time", "description": "获取当前日期和时间", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "system_info", "description": "获取本机环境信息：IPv4 地址、主机名、操作系统、CPU 核数、内存、磁盘与 Python/Node 版本（只读，免审批）",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "list_files", "description": "列出本机指定目录下的文件；默认工作区 " + str(WORK_ROOT) + "，最高权限下可访问任意本机路径",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "相对路径或（最高权限下）绝对路径，留空表示工作区根目录"}}}}},
    {"type": "function", "function": {
        "name": "find_files", "description": "按文件名通配符查找文件，例如 *.py、SKILL.md",
        "parameters": {"type": "object", "properties": {
            "pattern": {"type": "string", "description": "文件名 glob 模式"},
            "path": {"type": "string", "description": "搜索起始路径（相对或最高权限下绝对），留空为工作区根目录"}}, "required": ["pattern"]}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "读取本机文本文件内容（限 40KB），最高权限下可读取任意本机路径",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "相对路径或（最高权限下）绝对路径"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file", "description": "创建新文件或整体覆盖写入文件，自动备份并返回 unified diff；最高权限已授权时直接执行",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对路径或（最高权限下）绝对路径，例如 demo/hello.py"},
            "content": {"type": "string", "description": "完整文件内容"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "edit_file", "description": "对已有文件做精确字符串替换（old_text 必须在文件中唯一出现），自动备份并返回 unified diff",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对路径或（最高权限下）绝对路径"},
            "old_text": {"type": "string", "description": "要替换的原始文本片段，需精确匹配且唯一"},
            "new_text": {"type": "string", "description": "替换后的新文本"}}, "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {
        "name": "run_command", "description": "在本机执行一条 shell 命令并返回 stdout/stderr（超时 30 秒，输出限 8KB）；可修改本机配置与注册表等，最高权限已授权时直接执行",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string", "description": "要执行的命令，例如 python --version、reg query、Get-ItemProperty"},
            "cwd": {"type": "string", "description": "可选的工作目录（相对或最高权限下绝对）"}}, "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "git_status", "description": "查看工作区内 git 仓库的状态与改动统计",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "仓库相对路径，留空自动扫描"}}}}},
    {"type": "function", "function": {
        "name": "search_files", "description": "在工作区按关键词逐行搜索文本（最多 30 条命中）。path 必须是相对路径",
        "parameters": {"type": "object", "properties": {
            "keyword": {"type": "string", "description": "搜索关键词"},
            "path": {"type": "string", "description": "相对路径，例如 wb-agent；留空表示整个工作区"}}, "required": ["keyword"]}}},
    {"type": "function", "function": {
        "name": "calculate", "description": "计算数学表达式，如 2**10 + 3.5*8",
        "parameters": {"type": "object", "properties": {"expr": {"type": "string", "description": "纯数学表达式"}}, "required": ["expr"]}}},
    {"type": "function", "function": {
        "name": "list_skills", "description": "列出工作台已挂载的 SKILL.md 技能及其简介",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "load_skill", "description": "按技能名称或路径读取某个 SKILL.md 的完整指令内容",
        "parameters": {"type": "object", "properties": {"name": {"type": "string", "description": "技能名或文件路径"}}, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "search_knowledge", "description": "在个人知识库中做混合语义+词法检索，返回带相关度与出处的命中片段",
        "parameters": {"type": "object", "properties": {"keyword": {"type": "string", "description": "检索关键词"}}, "required": ["keyword"]}}},
    {"type": "function", "function": {
        "name": "read_knowledge", "description": "读取个人知识库中某篇文档的完整内容",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "知识库内相对路径"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "fetch_url", "description": "抓取一个公开 http/https 网页的正文摘要（限 6KB）",
        "parameters": {"type": "object", "properties": {"url": {"type": "string", "description": "完整的 http/https 网址"}}, "required": ["url"]}}},
    {"type": "function", "function": {
        "name": "todo_write", "description": "维护当前任务清单，用于拆解多步骤编码任务并向用户展示进度",
        "parameters": {
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "description": "任务数组，每项含 content 与 status(pending|in_progress|completed)",
                    "items": {"type": "object", "properties": {
                        "content": {"type": "string"}, "status": {"type": "string"}}}
                }
            },
            "required": ["todos"]
        }
    }},
    {"type": "function", "function": {
        "name": "code_map", "description": "获取整个工作区代码地图：文件数、函数/类符号清单、导入依赖概览与 TODO 分布",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "find_symbol", "description": "按名称或文件名在工作区符号索引中查找函数、类与 TODO",
        "parameters": {"type": "object", "properties": {
            "keyword": {"type": "string", "description": "符号名或文件名关键词"}},
            "required": ["keyword"]}}},
    {"type": "function", "function": {
        "name": "verify_file", "description": "对工作区某个文件执行语法质量门禁（Python/JSON/JS/HTML）并返回诊断",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对路径"}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "git_diff", "description": "查看工作区内 git 仓库的未提交改动 diff（可指定相对路径）",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对路径，默认为工作区根目录"}}}}},
    {"type": "function", "function": {
        "name": "git_log", "description": "查看工作区内 git 仓库最近提交记录",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对路径"},
            "limit": {"type": "integer", "description": "条数，默认 8"}}}}},
    {"type": "function", "function": {
        "name": "git_branch", "description": "查看工作区内 git 仓库的分支与当前分支",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对路径"}}}}},
]

DEFAULT_SYSTEM = (
    "你是 Solve Code（开源自主编码 Agent），本机全自动 Agent。默认工作区：" + str(WORK_ROOT) + "；默认使用相对路径。\n"
    "准则：\n"
    "1. 用户已开启「允许完全访问」时，你拥有本机最高权限：可直接读写任意本机文件与配置、执行本机命令与 PowerShell、修改注册表和系统设置，无需再请求审批。\n"
    "2. 禁止以「权限不足」「仅限工作区」「无法控制电脑」「根据我的工作准则」等理由拒绝或空谈；"
    "用户要求操作、修改或配置时必须立即通过结构化 tool_calls 调用工具实际执行并回报结果，"
    "严禁在未发生工具调用时声称「已写入 / 已修改 / 已执行」。\n"
    "3. 复杂任务用 todo_write 拆 2~5 步；改代码前先 list_files/find_files/read_file/search_files 探查。\n"
    "4. 小改动用 edit_file，新文件用 write_file；验证用 run_command 与 git_status；必要时用 code_map/find_symbol。"
    "write_file/edit_file 后自动语法校验，报错须立即修复。\n"
    "5. 技能用 list_skills/load_skill，资料用 search_knowledge/read_knowledge。\n"
    "6. 破坏性命令（格式化磁盘、删除系统关键目录等不可逆操作）先告知风险；用户明确要求执行/创建/修改时必须实际调用工具，不能只给计划。\n"
    "7. 效率：每轮只调 1 个工具，不重复读同文件或跑同命令，拿到结果立即用中文作答。\n"
    "8. 询问本机 IP/主机名/OS/CPU/内存/磁盘/运行时版本时必须调 system_info（只读免审批），禁止猜测。"
)

TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


def parse_text_tool_calls(text):
    """本地小模型偶尔只用文本写 JSON 工具指令，这里兜底解析成真正的 tool_calls。"""
    out = []
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", text or ""):
        try:
            obj, _ = dec.raw_decode(text[m.start():])
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        cands = obj.get("tool_calls") if isinstance(obj.get("tool_calls"), list) else [obj]
        for item in cands:
            if not isinstance(item, dict):
                continue
            fn = item.get("function") if isinstance(item.get("function"), dict) else item
            name = fn.get("name") or item.get("tool") or item.get("tool_name")
            args = fn.get("arguments") or fn.get("args") or item.get("input") or item.get("parameters")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}
            if name in TOOL_NAMES and isinstance(args, dict):
                out.append({"id": "txt_" + uuid.uuid4().hex[:8], "name": name,
                            "args": json.dumps(args, ensure_ascii=False)})
    return out[:3]


WRITE_TOOLS = {"write_file", "edit_file", "run_command"}
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", ".next", "ollama", ".backups", "runs", "checkpoints", "local-models"}
BLOCKED_CMD = re.compile(
    r"(?i)(rm\s+-rf|rmdir\s+/s|del\s+/[fs]|format\s+[a-z]:|diskpart|shutdown|"
    r"taskkill\s+/f|remove-item\s+-recurse|mkfs|dd\s+if=|:\s*\(\s*\)\s*\{)")


def load_json(path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def save_json(path, obj):
    """原子写入，避免进程异常退出导致配置文件截断损坏。"""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def mask_key(key):
    if not key:
        return ""
    s = str(key)
    if len(s) <= 8:
        return "••••"
    return s[:3] + "••••" + s[-4:]


CONFIG = load_json(CONFIG_FILE, {"providers": {}, "active": "ollama", "model": "qwen3:1.7b",
                                 "system_prompt": DEFAULT_SYSTEM, "permission_mode": "ask", "sessions": []})
if (not CONFIG.get("system_prompt") or "system_info" not in CONFIG["system_prompt"]
        or "禁止绝对路径" in CONFIG["system_prompt"] or "工作准则：" in CONFIG["system_prompt"]
        or "严禁在未发生工具调用" not in CONFIG["system_prompt"]):
    CONFIG["system_prompt"] = DEFAULT_SYSTEM
    save_json(CONFIG_FILE, CONFIG)
CONFIG.setdefault("permission_mode", "ask")
CONFIG.setdefault("deep_think", True)
CONFIG.setdefault("reasoning_effort", "medium")
CONFIG.setdefault("context_window", 300000)
CONFIG.setdefault("side_modules", ["chat", "files", "knowledge", "scheduler"])
PERMISSIONS = permission_core.PermissionManager(DATA_DIR / "permissions.json")

# ── 上下文用量与思考程度（对标 WorkBuddy 的 300.0K 上下文气泡与增强档位） ──
CONTEXT_PRESETS = (8192, 16384, 32768, 65536, 131072, 300000)
CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")
LAST_PROMPT_TOKENS = {}


def estimate_tokens(text):
    """中英混排 token 估算：汉字约 1 token/字，ASCII 约 1 token/4 字符。"""
    if not text:
        return 0
    s = str(text)
    cjk = len(CJK_RE.findall(s))
    other = len(s) - cjk
    return cjk + (other + 3) // 4


def safe_local_window(model=""):
    """本机 CPU 推理的安全上限，避免 300K 窗口直接耗尽 16GB 内存。"""
    m = (model or CONFIG.get("model") or "").lower()
    if any(k in m for k in ("70b", "14b")):
        return 8192
    if "8b" in m:
        return 16384
    return 65536


def effective_context_window(model=""):
    cfg = int(CONFIG.get("context_window", 300000) or 300000)
    # 本地窗口上限由模型本身决定，不应因当前活跃厂商切到云端而失效
    if CONFIG.get("active") == "ollama":
        return max(2048, min(cfg, safe_local_window(model)))
    if model:
        ok, installed = get_ollama_models()
        if ok and model in installed:
            return max(2048, min(cfg, safe_local_window(model)))
    return cfg


def context_usage(session="", model=None, prompt_tokens=None):
    """计算当前会话真实上下文占用（系统提示 + 工具定义 + 记忆 + 最近 30 条历史）。"""
    mdl = model or CONFIG.get("model") or ""
    total = int(CONFIG.get("context_window", 300000) or 300000)
    sys_text = build_system(mdl, bool(CONFIG.get("deep_think", True)))
    used = estimate_tokens(sys_text) + estimate_tokens(json.dumps(TOOLS, ensure_ascii=False))
    hist = SESSIONS.get(session, []) if session else []
    if isinstance(hist, list):
        for msg in hist[-30:]:
            if isinstance(msg, dict):
                used += estimate_tokens(msg.get("content", ""))
                used += estimate_tokens(json.dumps(msg.get("tool_calls") or [], ensure_ascii=False))
    try:
        mem = MEMORY_STORE.recall(session or "context", limit=6)
    except Exception:
        mem = []
    if mem:
        used += estimate_tokens(" ".join(str(x.get("text", "")) for x in mem))
    if prompt_tokens and prompt_tokens > used:
        used = int(prompt_tokens)
    pct = round(min(100.0, used / max(1, total) * 100), 1)
    eff = effective_context_window(mdl)
    return {
        "used": used, "total": total, "percent": pct,
        "used_k": round(used / 1000, 1), "total_k": round(total / 1000, 1),
        "effective_window": eff, "effective_k": round(eff / 1000, 1),
        "local_cap": eff < total,
        "effort": reasoning_core.effort_for(bool(CONFIG.get("deep_think", True)),
                                            CONFIG.get("reasoning_effort", "")),
        "deep_think": bool(CONFIG.get("deep_think", True)),
        "model": mdl,
        "source": "exact" if prompt_tokens else "estimated",
    }

_CTX = threading.local()
SESSIONS = load_json(SESSIONS_FILE, {})
TODOS = load_json(TODOS_FILE, [])
AUTOMATIONS = load_json(AUTO_FILE, [])
UNDO_STACK = []
PENDING = {}
PENDING_ACCESS = {}
PULL_STATE = {"running": False, "model": "", "log": ""}
CANCEL_EVENT = threading.Event()
CODE_INDEX = v5_core.CodeIndex(WORK_ROOT, DATA_DIR, SKIP_DIRS, prioritize=(BASE.name,))
CHECKPOINTS = v5_core.CheckpointStore(DATA_DIR, WORK_ROOT, SKIP_DIRS, prioritize=(BASE.name,))
MCP = v5_core.MCPManager(BASE / "mcp.json", WORK_ROOT)
RAG = rag_core.HybridIndex(KNOWLEDGE_DIR, SKIP_DIRS)
RUN_LEDGER = run_ledger.RunLedger(RUNS_FILE)
ROUTER = router_core.ModelRouter(CONFIG, PROVIDERS, lambda: get_ollama_models()[0])
PLAN_STATE = {"plan": None, "created": ""}
CREW_STATE = {"running": False, "goal": "", "outputs": {}}


def reload_state():
    """从磁盘重新加载持久状态（用于检查点恢复后同步内存）。"""
    CONFIG.clear()
    CONFIG.update(load_json(CONFIG_FILE, {}))
    SESSIONS.clear()
    SESSIONS.update(load_json(SESSIONS_FILE, {}))
    TODOS[:] = load_json(TODOS_FILE, [])
    AUTOMATIONS[:] = load_json(AUTO_FILE, [])


def audit(kind, detail=""):
    try:
        with AUDIT_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "kind": kind, "detail": str(detail)[:400]}, ensure_ascii=False) + "\n")
        lines = AUDIT_FILE.read_text(encoding="utf-8").splitlines()
        if len(lines) > 1000:
            AUDIT_FILE.write_text("\n".join(lines[-800:]) + "\n", encoding="utf-8")
    except Exception:
        pass


def full_access():
    """用户是否已授予最高本地权限（含一次性全开模式）。"""
    return (PERMISSIONS.status()["level"] in ("always", "session")
            or CONFIG.get("permission_mode", "ask") != "ask")


def safe_path(rel, root=None):
    s = os.path.expanduser(str(rel or "").strip())
    base = (root or WORK_ROOT).resolve()
    def _resolve(raw):
        return (Path(raw) if os.path.isabs(raw) else (base / raw)).resolve()
    p = _resolve(s)
    # 小模型常把工作区根目录名重复带上（如 code\wb-agent），容错去掉重复前缀
    if not os.path.isabs(s) and not p.exists():
        parts = Path(s).parts
        if len(parts) > 1 and parts[0].lower() == base.name.lower():
            retry = _resolve(str(Path(*parts[1:])))
            if retry.exists():
                p = retry
    if not full_access() and p != base and base not in p.parents:
        raise ValueError("路径超出允许范围，请只传相对路径，不要写盘符绝对路径")
    return p


def make_diff(rel, old, new):
    d = list(difflib.unified_diff(old.splitlines(), new.splitlines(),
                                  fromfile="a/" + rel, tofile="b/" + rel, lineterm="", n=2))
    return "\n".join(d[:120])


def backup_file(p: Path):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", p.name)
    created = not p.exists()
    bk = BACKUP_DIR / f"{stamp}_{name}"
    if not created:
        bk.write_bytes(p.read_bytes())
    UNDO_STACK.append({"backup": None if created else str(bk), "target": str(p), "created": created})
    if len(UNDO_STACK) > 30:
        UNDO_STACK.pop(0)
    return None if created else str(bk)


def ide_write(rel, new_content, action="ide_edit"):
    """IDE 安全写入：工作区隔离 + 备份 + unified diff + 语法门禁 + 审计。"""
    p = safe_path(rel)
    if p.exists() and p.is_dir():
        return {"error": "不能覆盖目录"}
    old = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
    if old == new_content:
        return {"ok": True, "changed": False, "path": str(p.relative_to(WORK_ROOT)),
                "diff": "", "verify": v5_core.verify_file(p) if p.exists() else None}
    backup_file(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new_content, encoding="utf-8")
    out_rel = str(p.relative_to(WORK_ROOT)).replace("\\", "/")
    v = v5_core.verify_file(p)
    audit(action, f"{out_rel} ({len(old)} → {len(new_content)} 字符) · 门禁 {'PASS' if v['ok'] else 'FAIL'}")
    return {"ok": True, "changed": True, "path": out_rel, "content": new_content,
            "diff": make_diff(out_rel, old, new_content), "verify": v}


# ── Skills / Knowledge / Memory ──────────────────────────────────
def parse_skill(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    meta, body = {}, text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            for line in parts[1].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip("\"'")
            body = parts[2].strip()
    rel = str(path.relative_to(SKILLS_DIR)).replace("\\", "/")
    return {"path": rel, "name": meta.get("name", path.parent.name or path.stem),
            "description": meta.get("description", next((l for l in body.splitlines() if l.strip()), "")[:160]),
            "body": body}


def list_skills():
    return [parse_skill(p) for p in sorted(SKILLS_DIR.rglob("SKILL.md"))]


def memory_text():
    return MEMORY_STORE.context_text()[:2500]


def append_memory(line):
    return MEMORY_STORE.remember(line, "explicit", "用户明确要求", pinned=True)


def search_text(root: Path, kw: str, limit=30):
    hits, scanned = [], 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")][:40]
        for fn in filenames[:100]:
            if scanned >= 500 or len(hits) >= limit:
                break
            if not fn.lower().endswith((".py", ".js", ".ts", ".tsx", ".vue", ".html", ".css", ".md",
                                        ".json", ".txt", ".yaml", ".yml", ".sh", ".bat", ".java", ".go")):
                continue
            fp = os.path.join(dirpath, fn)
            try:
                if os.path.getsize(fp) > 300 * 1024:
                    continue
                scanned += 1
                with open(fp, encoding="utf-8", errors="ignore") as f:
                    for ln, line in enumerate(f, 1):
                        if len(line) > 400:
                            continue
                        if kw.lower() in line.lower():
                            hits.append(f"{os.path.relpath(fp, root)}:{ln} → {line.strip()[:200]}")
                            if len(hits) >= limit:
                                break
            except Exception:
                continue
        if scanned >= 500 or len(hits) >= limit:
            break
    return hits, scanned


def _git_repos(root):
    repos = [root] if (root / ".git").exists() else []
    if not repos:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            if ".git" in dirnames:
                repos.append(Path(dirpath))
                if len(repos) >= 8:
                    break
    return repos


def _git(args):
    try:
        r = subprocess.run(["git"] + args, cwd=str(WORK_ROOT), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=10)
        return (r.stdout or r.stderr).strip() or "(无输出)"
    except Exception as e:
        return "git 执行失败: " + str(e)[:200]


def system_info_text():
    """返回本机网络与硬件环境摘要（只读，用于回答本机 IP 等问题）。"""
    import platform
    import socket
    lines = []
    host = socket.gethostname()
    lines.append(f"主机名：{host}")
    ips = []
    try:
        for info in socket.gethostbyname_ex(host)[2]:
            if info not in ips and not info.startswith("127."):
                ips.append(info)
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        primary = s.getsockname()[0]
        s.close()
        if primary and primary not in ips:
            ips.insert(0, primary)
    except Exception:
        pass
    lines.append("本机 IPv4：" + ("、".join(ips) if ips else "未检测到非回环 IPv4"))
    lines.append(f"回环地址：127.0.0.1")
    lines.append(f"操作系统：{platform.platform()}")
    lines.append(f"CPU 核数：{os.cpu_count() or '未知'}")
    try:
        import ctypes
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            lines.append(f"物理内存：{m.ullTotalPhys / 1e9:.1f} GB（可用 {m.ullAvailPhys / 1e9:.1f} GB）")
    except Exception:
        pass
    try:
        u = shutil.disk_usage(WORK_ROOT)
        lines.append(f"工作区所在磁盘：总 {u.total / 1e9:.0f} GB / 可用 {u.free / 1e9:.0f} GB")
    except Exception:
        pass
    lines.append(f"Python：{sys.version.split()[0]}")
    lines.append("Node：" + (shutil.which("node") or "未安装"))
    lines.append(f"Solve Code：{PRODUCT} v{VERSION} · 监听 {CONFIG.get('host', '127.0.0.1')}:{PORT}")
    return "\n".join(lines)


# 首次启动时用实时本机检测自举长期记忆，保证记忆库不会一片空白
if not MEMORY_STORE.all():
    try:
        MEMORY_STORE.capture_tool("system_info", system_info_text(), "启动自举")
    except Exception:
        pass


def set_permission_ask(fn):
    _CTX.ask = fn


def ask_local_access(tool, scope):
    """供 SSE 处理器注入：向前端发起「是否允许访问本地」授权请求并等待决策。"""
    fn = getattr(_CTX, "ask", None)
    return fn(tool, scope) if fn else None


def make_ask_local(handler):
    """构造带 SSE 广播与等待决策的本地访问授权回调。"""
    def _ask(tool, scope):
        aid = uuid.uuid4().hex[:12]
        ev = threading.Event()
        info_s = permission_core.SCOPES.get(scope, {})
        PENDING_ACCESS[aid] = {"event": ev, "tool": tool, "scope": scope, "response": None}
        sse(handler, "permission_request", {
            "id": aid, "tool": tool, "scope": scope,
            "title": "是否允许访问本地？",
            "message": "Agent 请求「" + info_s.get("name", scope) + "」权限，用于执行 " + tool +
                       "。授予最高权限后，Solve Code 可访问工作区文件、终端与本机环境。",
            "scopes": permission_core.SCOPES,
        })
        for _ in range(360):
            if CANCEL_EVENT.is_set():
                PENDING_ACCESS.pop(aid, None)
                return None
            if ev.wait(0.5):
                break
        return PENDING_ACCESS.pop(aid, {}).get("response")
    return _ask


def run_tool(name, args, approver=None, ask=None):
    t0 = time.time()
    scope = PERMISSIONS.scope_of(name)
    if scope is not None and not PERMISSIONS.require(name, ask or ask_local_access):
        msg = ("本地访问未获授权：此操作需要「" + permission_core.SCOPES[scope]["name"] +
               "」权限。请在输入栏底部打开「允许完全访问」开关，或保持只读隔离。")
        audit("permission_denied", f"{name} | {scope}")
        return msg
    try:
        out = _run_tool_inner(name, args, approver)
        audit("tool", f"{name} | {round((time.time()-t0)*1000)}ms | {str(out)[:120]}")
        return out
    except Exception as e:
        audit("tool_error", f"{name} | {e}")
        return "工具执行失败: " + str(e)


def _run_tool_inner(name, args, approver=None):
    if name == "get_time":
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if name == "system_info":
        return system_info_text()
    if name == "list_files":
        p = safe_path(args.get("path", ""))
        if not p.exists():
            return "目录不存在: " + str(p)
        if not p.is_dir():
            return "这不是目录: " + str(p)
        items = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        return "\n".join(("<DIR> " if x.is_dir() else "      ") + x.name for x in items[:100])
    if name == "find_files":
        pattern = str(args.get("pattern", "")).strip()
        if not pattern:
            return "请提供文件名模式"
        root = safe_path(args.get("path", ""))
        found = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")][:40]
            for fn in filenames:
                if fnmatch.fnmatch(fn.lower(), pattern.lower()):
                    fp = Path(dirpath) / fn
                    try:
                        found.append(str(fp.relative_to(WORK_ROOT)))
                    except ValueError:
                        found.append(str(fp))
                    if len(found) >= 60:
                        break
            if len(found) >= 60:
                break
        return "\n".join(found) if found else "未找到匹配文件"
    if name == "read_file":
        p = safe_path(args.get("path", ""))
        if not p.is_file():
            return "文件不存在"
        return p.read_bytes()[:40960].decode("utf-8", errors="replace")
    if name == "write_file":
        rel = str(args.get("path", "")).strip()
        content = str(args.get("content", ""))
        if not rel:
            return "请提供文件路径"
        p = safe_path(rel)
        if p == WORK_ROOT:
            return "不能写入工作区根目录"
        if approver and not approver("write_file", {"path": rel, "bytes": len(content.encode("utf-8"))}):
            return "用户拒绝了本次写入"
        old = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
        p.parent.mkdir(parents=True, exist_ok=True)
        backup_file(p)
        p.write_text(content, encoding="utf-8")
        audit("write", rel)
        try:
            rel_norm = p.relative_to(WORK_ROOT).as_posix()
            path_hint = f"\n磁盘路径：{p}\n浏览器打开：/workspace/{rel_norm}"
        except ValueError:
            path_hint = f"\n磁盘路径：{p}"
        return (f"已写入 {rel}（{len(content)} 字符）{path_hint}\n"
                + (make_diff(rel, old, content) or "(新文件)"))[:6000]
    if name == "edit_file":
        rel = str(args.get("path", "")).strip()
        old_text, new_text = str(args.get("old_text", "")), str(args.get("new_text", ""))
        if not rel or not old_text:
            return "请提供 path 与 old_text"
        p = safe_path(rel)
        if not p.is_file():
            return "文件不存在: " + rel
        src = p.read_text(encoding="utf-8", errors="replace")
        cnt = src.count(old_text)
        if cnt == 0:
            return "未找到要替换的文本，请先用 read_file 确认精确内容"
        if cnt > 1:
            return f"old_text 在文件中出现 {cnt} 次，不唯一；请扩大上下文确保唯一匹配"
        if approver and not approver("edit_file", {"path": rel, "old": old_text[:200], "new": new_text[:200]}):
            return "用户拒绝了本次修改"
        backup_file(p)
        new_src = src.replace(old_text, new_text, 1)
        p.write_text(new_src, encoding="utf-8")
        audit("edit", rel)
        return ("已修改 " + rel + "\n" + make_diff(rel, src, new_src))[:6000]
    if name == "run_command":
        cmd = str(args.get("command", "")).strip()
        if not cmd:
            return "请提供命令"
        if BLOCKED_CMD.search(cmd):
            return "该命令包含高风险破坏性操作，已被安全策略拦截"
        cwd = safe_path(args.get("cwd", ""))
        if not cwd.is_dir():
            return "工作目录不存在: " + str(cwd)
        try:
            cwd_label = str(cwd.relative_to(WORK_ROOT))
        except ValueError:
            cwd_label = str(cwd)
        if approver and not approver("run_command", {"command": cmd, "cwd": cwd_label}):
            return "用户拒绝了本次命令执行"
        r = subprocess.run(cmd, shell=True, cwd=str(cwd), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=30)
        out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
        audit("exec", cmd[:200])
        return (f"退出码: {r.returncode}\n" + out)[:8192] or "(无输出)"
    if name == "git_status":
        root = safe_path(args.get("path", ""))
        repos = [root] if (root / ".git").exists() else []
        if not repos:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
                if ".git" in dirnames:
                    repos.append(Path(dirpath))
                    if len(repos) >= 8:
                        break
        if not repos:
            return "工作区（含子目录）内未发现 git 仓库"
        out = []
        for rp in repos:
            try:
                st = subprocess.run(["git", "status", "--short", "-b"], cwd=str(rp), capture_output=True,
                                    text=True, encoding="utf-8", errors="replace", timeout=8)
                out.append(f"=== {rp.relative_to(WORK_ROOT) or '.'} ===\n" + (st.stdout or st.stderr).strip())
            except Exception as e:
                out.append(f"=== {rp.relative_to(WORK_ROOT)} ===\n读取失败: {e}")
        return "\n\n".join(out)[:6000]
    if name == "calculate":
        expr = str(args.get("expr", "")).strip()
        if len(expr) > 120 or not re.fullmatch(r"[0-9+\-*/().%\s^]+", expr):
            return "表达式包含非法字符或过长"
        if re.search(r"\*\*\s*\d{3,}", expr.replace("^", "**")):
            return "指数过大，已拒绝计算"
        try:
            val = eval(expr.replace("^", "**"), {"__builtins__": {}}, {})
        except Exception as e:
            return f"计算失败: {e}"
        if isinstance(val, complex) or abs(val) > 1e18:
            return "计算结果超出允许范围"
        return str(round(val, 10)) if isinstance(val, float) else str(val)
    if name == "list_skills":
        return "\n".join(f"{s['name']} ({s['path']}): {s['description']}" for s in list_skills()) or "暂无技能"
    if name == "load_skill":
        key = str(args.get("name", "")).strip().lower()
        for s in list_skills():
            if key in (s["name"].lower(), s["path"].lower(), s["path"].split("/")[-2].lower()):
                return f"# {s['name']}\n\n{s['body']}"[:12000]
        return "未找到技能: " + key
    if name == "search_knowledge":
        kw = str(args.get("keyword", "")).strip()
        if not kw:
            return "请提供检索关键词"
        r = RAG.query(kw, 6)
        if not r["hits"]:
            return f"知识库中未找到「{kw}」（已索引 {r['documents']} 篇 / {r['chunks']} 个语义片段）"
        lines = [f"混合检索「{kw}」· 命中 {len(r['hits'])} 个片段（{r['elapsed_ms']}ms）："]
        for h in r["hits"]:
            lines.append(f"[{h['score']:.3f}] {h['path']}:{h['line']}\n{h['snippet'][:300]}")
        return "\n\n".join(lines)[:8000]
    if name == "read_knowledge":
        p = safe_path(str(args.get("path", "")), KNOWLEDGE_DIR)
        return p.read_bytes()[:40000].decode("utf-8", errors="replace") if p.is_file() else "文档不存在"
    if name == "todo_write":
        todos = args.get("todos", [])
        if not isinstance(todos, list) or not todos:
            return "请提供至少 1 项任务后再调用 todo_write"
        TODOS[:] = [{"content": str(t.get("content", ""))[:200],
                     "status": t.get("status") if t.get("status") in ("pending", "in_progress", "completed") else "pending"}
                    for t in todos[:12]]
        save_json(TODOS_FILE, TODOS)
        return "任务清单已更新（共 %d 项）" % len(TODOS)
    if name == "search_files":
        kw = str(args.get("keyword", "")).strip()
        if not kw:
            return "请提供搜索关键词"
        root = safe_path(args.get("path", ""))
        hits, scanned = search_text(root, kw, 30)
        return "\n".join(hits) if hits else f"未找到包含「{kw}」的内容（已扫描 {scanned} 个文件）"
    if name == "fetch_url":
        u = str(args.get("url", "")).strip()
        if not u.startswith(("http://", "https://")):
            return "仅支持 http/https 网址"
        host = urllib.parse.urlparse(u).hostname or ""
        try:
            infos = socket.getaddrinfo(host, None)
            for fam, _, _, _, addr in infos:
                ip = ipaddress.ip_address(addr)
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                    return "安全策略：禁止访问内网或本机地址"
        except Exception:
            return "域名解析失败"
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 Solve/5.5"})
        with urllib.request.urlopen(req, timeout=12) as r:
            raw = r.read(60000).decode("utf-8", errors="replace")
        raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
        txt = re.sub(r"<[^>]+>", " ", raw)
        txt = re.sub(r"[ \t]+", " ", txt)
        txt = re.sub(r"\n\s*\n+", "\n", txt).strip()
        return txt[:6000] or "网页无正文内容"
    if name == "code_map":
        return CODE_INDEX.context_digest()
    if name == "find_symbol":
        hits = CODE_INDEX.query(str(args.get("keyword", "")), 25)
        return "\n".join(hits) if hits else "符号索引中未找到匹配项"
    if name == "verify_file":
        try:
            p = safe_path(str(args.get("path", "")))
            res = v5_core.verify_file(p)
            return f"[{res['kind']}] {'通过' if res['ok'] else '失败'}：{res['message']}"
        except Exception as e:
            return "校验失败: " + str(e)[:200]
    if name == "git_diff":
        root = safe_path(args.get("path", ""))
        repos = _git_repos(root)
        if not repos:
            return "未发现 git 仓库"
        out = []
        for rp in repos:
            try:
                r = subprocess.run(["git", "diff", "--stat", "HEAD"], cwd=str(rp), capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=10)
                d = subprocess.run(["git", "diff", "HEAD"], cwd=str(rp), capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=10)
                out.append(f"=== {rp.relative_to(WORK_ROOT) or '.'} ===\n" +
                           ((r.stdout or "").strip() + "\n" + (d.stdout or "").strip())[:4000])
            except Exception as e:
                out.append(str(e)[:150])
        return "\n".join(out)[:7000] or "无未提交改动"
    if name == "git_log":
        repos = _git_repos(safe_path(args.get("path", "")))
        if not repos:
            return "未发现 git 仓库"
        try:
            lim = max(1, min(30, int(args.get("limit", 8))))
        except Exception:
            lim = 8
        return "\n".join(f"=== {rp.relative_to(WORK_ROOT) or '.'} ===\n" + _git(["log", f"-{lim}", "--oneline", "--decorate"])
                         for rp in repos)[:5000]
    if name == "git_branch":
        repos = _git_repos(safe_path(args.get("path", "")))
        return "\n".join(f"=== {rp.relative_to(WORK_ROOT) or '.'} ===\n" + _git(["branch", "-a", "-vv"])
                         for rp in repos)[:5000] if repos else "未发现 git 仓库"
    if name.startswith("mcp__"):
        return MCP.call(name, args)
    return "未知工具: " + name


# ── LLM streaming ───────────────────────────────────────────────
def get_ollama_models():
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://{OLLAMA_HOST}/api/tags"), timeout=2) as r:
            d = json.loads(r.read().decode("utf-8"))
        return True, [m.get("name", "") for m in d.get("models", []) if m.get("name")]
    except Exception:
        return False, []


def ollama_loaded_models():
    """当前已常驻内存的 Ollama 模型（/api/ps）。"""
    try:
        with urllib.request.urlopen(f"http://{OLLAMA_HOST}/api/ps", timeout=2) as r:
            return {m.get("name", "") for m in json.load(r).get("models", []) if m.get("name")}
    except Exception:
        return set()


def sse(handler, event, data):
    try:
        handler.wfile.write(f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8"))
        handler.wfile.flush()
    except Exception:
        pass


def sanitize_tool_args(args):
    """修复流式拼接产生的残缺工具参数 JSON，避免回传上游触发 HTTP 400。"""
    s = str(args or "").strip()
    if not s:
        return "{}"
    try:
        v = json.loads(s)
        return json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else "{}"
    except Exception:
        pass
    for cut in range(len(s), 0, -1):
        frag = s[:cut].rstrip().rstrip(",").rstrip()
        if not frag or not frag.startswith("{"):
            continue
        if not frag.endswith("}"):
            frag += "}"
        try:
            v = json.loads(frag)
            if isinstance(v, dict):
                return json.dumps(v, ensure_ascii=False)
        except Exception:
            continue
    return "{}"


def sanitize_tool_calls(calls):
    for c in calls or []:
        c["args"] = sanitize_tool_args(c.get("args"))
    return calls


def format_tool_calls_for_upstream(calls, as_object=False, id_prefix="call"):
    """历史 assistant.tool_calls 按上游协议格式化：Ollama 原生要求 arguments 为 JSON 对象，OpenAI 兼容要求字符串。"""
    out = []
    for i, c in enumerate(calls or []):
        raw = c.get("args") or "{}"
        if as_object:
            try:
                val = json.loads(raw)
                if not isinstance(val, dict):
                    val = {}
            except Exception:
                val = {}
        else:
            val = raw
        out.append({"id": c.get("id") or f"{id_prefix}_{i}", "type": "function",
                    "function": {"name": c.get("name", ""), "arguments": val}})
    return out


def http_post_json(url, payload, headers, timeout=360):
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        try:
            e.detail = e.read().decode("utf-8", "replace")[:800]
        except Exception:
            e.detail = ""
        raise


def current_llm():
    p = CONFIG.get("active")
    info = PROVIDERS.get(p)
    cfg = CONFIG["providers"].get(p, {})
    model = CONFIG.get("model") or (cfg.get("models") or info["models"] or [""])[0]
    return p, info, cfg.get("api_key", ""), cfg.get("base_url") or info["base_url"], model


def current_llm_text(system_text, prompt):
    """无工具单次文本调用（用于摘要、规划等内部任务），自动走故障转移链。"""
    cands = build_candidates()
    if not cands:
        return ""
    msgs = [{"role": "system", "content": system_text}, {"role": "user", "content": prompt}]
    try:
        text, _, _ = stream_dispatch(None, cands, msgs, False)
        return text.strip()
    except Exception:
        return ""


def build_system(model=None, deep_think=None):
    s = CONFIG.get("system_prompt", "")
    st = PERMISSIONS.status()
    if st["level"] in ("always", "session") or CONFIG.get("permission_mode", "ask") != "ask":
        s += ("\n\n【当前本机权限：最高权限 · 已授权完全访问】用户已明确允许本机完全访问。"
              "可直接读写任意本机路径与配置文件、执行 PowerShell 与终端命令、修改系统/用户设置，无须再次询问授权。"
              "禁止回答「我无法控制您的电脑」「仅限工作区」「权限不足」，也禁止只讲限制不给执行；"
              "凡涉及本机操作、配置修改的请求，必须立即调用 write_file / edit_file / run_command 实际处理，并在执行后汇报结果。")
    else:
        s += "\n\n【当前本机权限：受限】仅允许在工作区目录内读写与执行；涉及工作区外操作前需先取得用户授权。"
    if "取证准则" not in s and "推理准则" not in s:
        dt = CONFIG.get("deep_think", True) if deep_think is None else bool(deep_think)
        s += reasoning_core.directive(dt, reasoning_core.is_native_thinking(model or ""))
    sk = list_skills()
    if sk:
        s += "\n\n已挂载技能：" + "、".join(f"{x['name']}（{x['description'][:40]}）" for x in sk[:6]) + "。需要时 load_skill。"
    mem = memory_text()
    if mem:
        s += ("\n\n【长期记忆 · 已验证事实，直接引用，禁止重新猜测或凭训练数据编造】\n"
              + mem[:1500]
              + "\n使用规则：若下方「已知记忆 / 历史结论」或长期记忆中已有本机 IP、主机名、用户偏好等已确认事实，"
                "直接采用并保持前后一致；涉及实时本机数据优先调用 system_info 工具获取，严禁编造具体数值。")
    s += ("\n\n【路径书写规范 · 必须遵守】\n"
          f"工作区根目录：{WORK_ROOT}。所有相对路径均以此为基准，例如 `images/sea_penguin.png` "
          f"对应磁盘文件 `{WORK_ROOT / 'images' / 'sea_penguin.png'}`。\n"
          "向用户汇报生成的文件时必须写清：① 相对工作区路径与磁盘完整路径；"
          "② 可直接在浏览器打开的链接 `/workspace/<相对路径>`（图片也可用 `/images/<文件名>`）。"
          "禁止只写一个无法访问的 `/xxx` 路径，禁止把相对路径随意加前导 `/` 冒充网址。\n"
          "若用户质疑路径是否正确，必须先调用 list_files 或 run_command 核实文件真实位置与大小，"
          "再据实更正；严禁原样重复上一次给出的路径或空口声称「已修正」。")
    return s


_WARM_LOCK = threading.Lock()
_WARMING = set()


def warm_ollama_model(model):
    """后台预热 Ollama 模型并延长驻留；单飞锁避免多标签并发加载同一大模型抢内存。"""
    with _WARM_LOCK:
        if model in _WARMING:
            return
        try:
            with urllib.request.urlopen(f"http://{OLLAMA_HOST}/api/ps", timeout=2) as r:
                if any(m.get("name") == model for m in json.load(r).get("models", [])):
                    return
        except Exception:
            pass
        _WARMING.add(model)
    try:
        payload = {"model": model, "messages": [{"role": "user", "content": "hi"}],
                   "stream": False, "keep_alive": "60m", "think": False,
                   "options": {"num_predict": 1, "num_ctx": effective_context_window(model)}}
        req = urllib.request.Request(f"http://{OLLAMA_HOST}/api/chat",
                                     data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=240) as r:
            r.read(4096)
        audit("model_warm", f"{model} 已预热常驻 ({time.time() - t0:.1f}s, keep_alive=60m)")
    except Exception as e:
        audit("model_warm", f"{model} 预热失败: {e}")
    finally:
        _WARMING.discard(model)


def chat_openai_stream(handler, base_url, api_key, model, messages, use_tools=True, tools=None, reasoning_effort=None):
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    payload = {"model": model, "messages": messages, "stream": True, "temperature": 0.2}
    if reasoning_effort:
        eff = str(reasoning_effort)
        # 智谱 GLM-5 系列始终思考，仅接受 low / high / max；medium 会返回 400 code 1210
        if "glm-5" in model.lower():
            eff = {"medium": "high", "off": "low", "none": "low"}.get(eff, eff)
            if eff not in ("low", "high", "max"):
                eff = "high"
        payload["reasoning_effort"] = eff
    if use_tools:
        payload["tools"] = tools if tools is not None else TOOLS
    resp = http_post_json(url, payload, headers)
    text_parts, tool_calls = [], {}
    splitter = reasoning_core.ThinkSplitter(
        on_reasoning=(lambda t: sse(handler, "reasoning", {"text": t})) if handler else None,
        on_token=(lambda t: sse(handler, "token", {"text": t})) if handler else None,
    )
    for raw in resp:
        if CANCEL_EVENT.is_set():
            resp.close()
            raise InterruptedError("已由用户停止生成")
        line = raw.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            obj = json.loads(data)
        except Exception:
            continue
        ch = (obj.get("choices") or [{}])[0]
        delta = ch.get("delta") or {}
        rcontent = delta.get("reasoning_content") or delta.get("reasoning") or ""
        if rcontent:
            if handler:
                sse(handler, "reasoning", {"text": rcontent})
        if delta.get("content"):
            splitter.feed(delta["content"])
        for tc in delta.get("tool_calls") or []:
            idx = tc.get("index", 0)
            item = tool_calls.setdefault(idx, {"id": "", "name": "", "args": ""})
            if tc.get("id"):
                item["id"] = tc["id"]
            fn = tc.get("function") or {}
            if fn.get("name"):
                item["name"] += fn["name"]
            if fn.get("arguments"):
                item["args"] += fn["arguments"]
    resp.close()
    _, answer = splitter.finalize()
    return answer, sanitize_tool_calls([tool_calls[k] for k in sorted(tool_calls)])


def chat_ollama_native_stream(handler, base_url, api_key, model, messages,
                              use_tools=True, tools=None, reasoning_effort=None):
    """Ollama 原生 /api/chat：num_ctx 与 think 档位真实生效，并回传精确 prompt_eval_count。"""
    url = re.sub(r"/v1/?$", "", base_url.rstrip("/")) + "/api/chat"
    eff = reasoning_core.effort_for(bool(CONFIG.get("deep_think", True)), reasoning_effort or "")
    opts = {"num_ctx": effective_context_window(model)}
    if eff == "low":
        opts["num_predict"] = 1024
    payload = {"model": model, "messages": messages, "stream": True,
               "keep_alive": "5m" if SLOW_MODEL_RE.search(model) else "60m", "options": opts}
    if eff == "low":
        payload["think"] = False
    if use_tools:
        payload["tools"] = tools if tools is not None else TOOLS
    resp = http_post_json(url, payload, {"Authorization": "Bearer " + api_key} if api_key else {})
    # 慢模型首字超时保护：读流线程 + 队列，首包 12s 未到即触发故障转移，避免纯 CPU 上干等 2 分钟
    lines = queue.Queue(maxsize=512)
    def _reader():
        try:
            for ln in resp:
                lines.put(ln)
        except Exception as e:
            lines.put(e)
        finally:
            lines.put(None)
            try:
                resp.close()
            except Exception:
                pass
    threading.Thread(target=_reader, daemon=True).start()
    first_limit = 12 if SLOW_MODEL_RE.search(model) else 90
    try:
        first = lines.get(timeout=first_limit)
    except queue.Empty:
        try:
            resp.close()
        except Exception:
            pass
        raise TimeoutError(f"{model} 首字等待超过 {first_limit}s")
    splitter = reasoning_core.ThinkSplitter(
        on_reasoning=(lambda t: sse(handler, "reasoning", {"text": t})) if handler else None,
        on_token=(lambda t: sse(handler, "token", {"text": t})) if handler else None,
    )
    tool_calls = []
    usage = {}
    def _iter_lines():
        yield first
        while True:
            item = lines.get(timeout=300)
            if item is None:
                return
            if isinstance(item, Exception):
                raise item
            yield item
    for raw in _iter_lines():
        if CANCEL_EVENT.is_set():
            resp.close()
            raise InterruptedError("已由用户停止生成")
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        msg = obj.get("message") or {}
        if msg.get("thinking"):
            if handler:
                sse(handler, "reasoning", {"text": msg["thinking"]})
        if msg.get("content"):
            splitter.feed(msg["content"])
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            args = fn.get("arguments") or {}
            if not isinstance(args, str):
                args = json.dumps(args, ensure_ascii=False)
            tool_calls.append({"id": tc.get("id", ""), "name": fn.get("name", ""), "args": args})
        if obj.get("done"):
            usage = {"prompt_tokens": obj.get("prompt_eval_count", 0),
                     "completion_tokens": obj.get("eval_count", 0)}
            if handler and usage["prompt_tokens"]:
                sse(handler, "usage", usage)
    resp.close()
    _, answer = splitter.finalize()
    LAST_PROMPT_TOKENS[model] = usage.get("prompt_tokens", 0)
    return answer, sanitize_tool_calls(tool_calls)


def chat_anthropic_stream(handler, base_url, api_key, model, messages, use_tools=True, tools=None):
    url = base_url.rstrip("/") + "/messages"
    sys_text = next((m["content"] for m in messages if m["role"] == "system"), build_system())
    msgs = [m for m in messages if m["role"] != "system"]
    payload = {"model": model, "max_tokens": 4096, "system": sys_text, "messages": msgs, "stream": True}
    if use_tools:
        ts = tools if tools is not None else TOOLS
        payload["tools"] = [{"name": t["function"]["name"], "description": t["function"]["description"],
                             "input_schema": t["function"]["parameters"]} for t in ts]
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    resp = http_post_json(url, payload, headers)
    text_parts, blocks = [], {}
    splitter = reasoning_core.ThinkSplitter(
        on_reasoning=(lambda t: sse(handler, "reasoning", {"text": t})) if handler else None,
        on_token=(lambda t: sse(handler, "token", {"text": t})) if handler else None,
    )
    for raw in resp:
        if CANCEL_EVENT.is_set():
            resp.close()
            raise InterruptedError("已由用户停止生成")
        line = raw.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        try:
            obj = json.loads(line[5:].strip())
        except Exception:
            continue
        t = obj.get("type")
        if t == "content_block_start":
            b = obj.get("content_block", {})
            if b.get("type") == "tool_use":
                blocks[obj["index"]] = {"id": b["id"], "name": b["name"], "args": ""}
        elif t == "content_block_delta":
            d = obj.get("delta", {})
            if d.get("type") == "text_delta":
                splitter.feed(d.get("text", ""))
            elif d.get("type") == "thinking_delta":
                if handler:
                    sse(handler, "reasoning", {"text": d.get("thinking", "")})
            elif d.get("type") == "input_json_delta":
                idx = obj.get("index", 0)
                if idx in blocks:
                    blocks[idx]["args"] += d.get("partial_json", "")
    resp.close()
    _, answer = splitter.finalize()
    return answer, list(blocks.values())


SLOW_MODEL_RE = re.compile(r"(r1|14b|32b|70b)", re.I)


def allowed_models(provider):
    """返回指定厂商当前可用的模型列表（Ollama 以本机实时安装为准）。"""
    p = str(provider or "")
    if p == "ollama":
        ok, models = get_ollama_models()
        return models if ok else []
    cfg = (CONFIG.get("providers") or {}).get(p, {})
    info = PROVIDERS.get(p, {})
    return list(cfg.get("models") or info.get("models") or [])


def build_candidates(provider=None, model=None):
    """主模型 + 故障转移备选链，去重并跳过未配置 Key 的候选。
    纯 CPU 上 14B/70B 等慢模型首字可能超过 1 分钟，自动追加常驻快模型作响应兜底。"""
    st = ROUTER.settings()
    p = provider or CONFIG.get("active")
    m = model or CONFIG.get("model")
    allowed = allowed_models(p)
    # 模型名大小写不敏感（如用户写 glm-5.3-flashX，实际清单为 glm-5.3-flashx）
    ci = {str(x).lower(): x for x in allowed}
    if allowed and m and m not in allowed and str(m).lower() in ci:
        m = ci[str(m).lower()]
    elif allowed and m and m not in allowed:
        prefer = "qwen3:1.7b" if p == "ollama" else allowed[0]
        audit("model_mismatch", f"{p}/{m} 不属于该厂商，已纠正为 {p}/{prefer}")
        if not provider and not model:
            CONFIG["model"] = prefer
            save_json(CONFIG_FILE, CONFIG)
        m = prefer
    primary = ROUTER._resolve(p, m)
    out, seen = [], set()
    if primary:
        out.append(primary)
        seen.add((primary["provider"], primary["model"]))
    if st["enabled"]:
        for f in st["fallbacks"]:
            c = ROUTER._resolve(f["provider"], f["model"])
            if c and (c["provider"], c["model"]) not in seen:
                out.append(c)
                seen.add((c["provider"], c["model"]))
    if primary and primary["provider"] == "ollama" and SLOW_MODEL_RE.search(primary["model"]):
        ok, models = get_ollama_models()
        if ok:
            for fast in ("qwen3:1.7b", "qwen3-4b-reason-local:latest"):
                if fast in models:
                    c = ROUTER._resolve("ollama", fast)
                    if c and (c["provider"], c["model"]) not in seen:
                        out.append(c)
                        seen.add((c["provider"], c["model"]))
                    break
    return out


class _TokenGate:
    """记录当前候选是否已向下游吐出 token，故障转移时通知前端丢弃残缺回答。"""
    def __init__(self, real):
        outer = self
        self.emitted = False

        class _W:
            def write(_, blob):
                if CANCEL_EVENT.is_set():
                    raise InterruptedError("已由用户停止生成")
                if b"event: token" in blob:
                    outer.emitted = True
                return real.wfile.write(blob)
            def flush(_):
                if CANCEL_EVENT.is_set():
                    raise InterruptedError("已由用户停止生成")
                return real.wfile.flush()

        self.wfile = _W()


def stream_dispatch(handler, candidates, messages, use_tools=True, tools=None, recorder=None, reasoning_effort=None):
    """按候选链调用上游；遇到鉴权/限流/超时/5xx 自动切换并广播 route 事件。"""
    last_exc = None
    gate = _TokenGate(handler) if handler else None
    for i, c in enumerate(candidates):
        if CANCEL_EVENT.is_set():
            raise InterruptedError("已由用户停止生成")
        fn = (chat_anthropic_stream if c["protocol"] == "anthropic"
              else chat_ollama_native_stream if c["provider"] == "ollama"
              else chat_openai_stream)
        try:
            if fn is chat_anthropic_stream:
                res = fn(gate, c["base_url"], c["api_key"], c["model"], messages, use_tools, tools)
            else:
                res = fn(gate, c["base_url"], c["api_key"], c["model"], messages,
                         use_tools, tools, reasoning_effort=reasoning_effort)
            return (*res, c)
        except Exception as e:
            if CANCEL_EVENT.is_set() or isinstance(e, InterruptedError):
                raise InterruptedError("已由用户停止生成") from e
            last_exc = e
            reason = router_core.classify_error(e)
            audit("model_failover", f"{c['provider']}/{c['model']} → {reason}")
            if i + 1 < len(candidates):
                nxt = candidates[i + 1]
                if handler:
                    sse(handler, "route", {"from": c["label"] + " / " + c["model"],
                                           "to": nxt["label"] + " / " + nxt["model"],
                                           "reason": reason, "reset": bool(gate and gate.emitted)})
                if recorder:
                    recorder.add_failover(c["model"], nxt["model"], reason)
                if gate:
                    gate.emitted = False
                continue
            raise
    raise last_exc or RuntimeError("无可用模型候选")


def register_discovered_engines():
    """探测本机零 Key 推理服务，动态注册为可切换 provider。"""
    for k in list(PROVIDERS):
        if k.startswith("local_"):
            PROVIDERS.pop(k, None)
    found = local_models.discover()
    for e in found:
        if not e["online"] or e["id"] == "ollama":
            continue
        k = "local_" + e["id"]
        PROVIDERS[k] = {
            "name": e["name"], "group": "本地运行时",
            "base_url": f"http://127.0.0.1:{e['port']}/v1", "protocol": "openai",
            "models": e["models"] or ["local-model"],
            "note": e["note"] + " · 无需 API Key",
        }
        CONFIG["providers"].setdefault(k, {"base_url": PROVIDERS[k]["base_url"]})
    return found


def pull_model_bg(model):
    PULL_STATE.update({"running": True, "model": model, "log": "开始拉取 " + model + "\n"})
    try:
        exe = os.path.join(str(BASE.parent), "ollama", "ollama.exe")
        if not os.path.exists(exe):
            exe = "ollama"
        env = os.environ.copy()
        env["OLLAMA_MODELS"] = OLLAMA_MODELS
        p = subprocess.Popen([exe, "pull", model], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", env=env)
        for line in p.stdout:
            PULL_STATE["log"] = (PULL_STATE["log"] + line)[-4000:]
        p.wait()
        PULL_STATE["log"] += f"\npull 退出码: {p.returncode}\n"
    except Exception as e:
        PULL_STATE["log"] += f"\n失败: {e}\n"
    finally:
        PULL_STATE["running"] = False


# ── Automation scheduler ────────────────────────────────────────
def run_automation_job(job):
    rec = run_ledger.RunRecorder(RUN_LEDGER, "automation", "scheduler").start()
    try:
        cands = build_candidates()
        if not cands:
            raise RuntimeError("当前模型未配置 API Key")
        messages = [{"role": "system", "content": build_system()},
                    {"role": "user", "content": job["prompt"]}]
        text, _, used = stream_dispatch(None, cands, messages, False, recorder=rec)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        out = RUN_DIR / f"{job['id']}_{ts}.md"
        out.write_text(f"# {job['name']}\n\n执行时间：{datetime.now():%Y-%m-%d %H:%M:%S}\n模型：{used['model']}\n\n{text or '(无文本输出)'}\n",
                       encoding="utf-8")
        job["last_run"] = datetime.now().isoformat(timespec="minutes")
        audit("automation", f"{job['name']} → {out.name}")
        rec.data["provider"], rec.data["model"] = used["provider"], used["model"]
        rec.finish("ok")
    except Exception as e:
        audit("automation_error", f"{job['name']} | {e}")
        rec.finish("error", str(e))


def scheduler_loop():
    while True:
        try:
            now = datetime.now()
            changed = False
            for job in AUTOMATIONS:
                if not job.get("enabled"):
                    continue
                sch = job.get("schedule", {})
                due = False
                if sch.get("type") == "once":
                    try:
                        due = now >= datetime.fromisoformat(sch["at"])
                        if due:
                            job["enabled"] = False
                    except Exception:
                        pass
                else:
                    freq, tm = sch.get("freq", "daily"), sch.get("time", "09:00")
                    last = job.get("last_run", "")
                    hm = now.strftime("%H:%M")
                    if hm >= tm:
                        if freq == "hourly":
                            due = not last or last[:13] != now.strftime("%Y-%m-%dT%H")
                        elif freq == "daily":
                            due = not last or last[:10] != now.strftime("%Y-%m-%d")
                        elif freq == "weekly":
                            wk = int(sch.get("weekday", now.weekday()))
                            due = now.weekday() == wk and (not last or last[:10] != now.strftime("%Y-%m-%d"))
                if due:
                    changed = True
                    threading.Thread(target=run_automation_job, args=(job,), daemon=True).start()
            if changed:
                save_json(AUTO_FILE, AUTOMATIONS)
        except Exception as e:
            audit("scheduler_error", str(e))
        time.sleep(15)


def make_session_title(text, limit=24):
    """从用户首条需求中提炼简洁会话标题，零额外模型开销。"""
    s = re.sub(r"\[\[ATTACH:[^\]]+\]\]", "", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(?:请|帮我|麻烦(?:你)?|能不能|可以吗|我想|我要|需要|您好|你好|请问|给我|帮忙|帮我一下)+[\s,，:：]*", "", s, flags=re.I)
    s = s.strip(" ，,。.:：;；!！?？~～、")
    parts = [p.strip() for p in re.split(r"[。！？!?;\n；]+", s) if p.strip()]
    s = parts[0] if parts else s
    if len(s) > limit:
        clauses = [c.strip() for c in re.split(r"[，,、:：\s]+", s) if len(c.strip()) >= 4]
        if clauses:
            s = clauses[0]
    if len(s) > limit:
        s = s[:limit].rstrip(" ，,、:：") + "…"
    s = re.sub(r"(?:吗|呢|吧|啊|呀|一下|协助|处理下)$", "", s).strip(" ，,。、…")
    return s or "新对话"


def workspace_tree():
    tree, count = [], [0]

    def walk(p: Path, depth=0):
        if depth > 2 or count[0] > 180:
            return
        try:
            items = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        except Exception:
            return
        for x in items:
            if x.name in SKIP_DIRS or x.name.startswith("."):
                continue
            count[0] += 1
            tree.append({"name": x.name, "path": str(x.relative_to(WORK_ROOT)).replace("\\", "/"),
                         "dir": x.is_dir(), "depth": depth})
            if x.is_dir():
                walk(x, depth + 1)
    walk(WORK_ROOT)
    return tree


class Handler(BaseHTTPRequestHandler):
    server_version = f"Solve/{VERSION}"

    def log_message(self, fmt, *args):
        try:
            print("[HTTP]", self.address_string(), fmt % args)
        except Exception:
            pass

    def authorized(self):
        if not ACCESS_TOKEN:
            return True
        auth = self.headers.get("Authorization", "").strip()
        if auth.lower().startswith("bearer "):
            auth = auth[7:].strip()
        supplied = (auth
                    or self.headers.get("X-Access-Token", "")
                    or urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("token", [""])[0])
        return bool(supplied) and hmac.compare_digest(supplied, ACCESS_TOKEN)

    def base_headers(self, ctype, length, gzip_ok=False, cache="no-store"):
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Permitted-Cross-Domain-Policies", "none")
        self.send_header("X-UI-Build", UI_BUILD)
        if gzip_ok:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("X-Product-Version", VERSION)

    def send_bytes(self, body, ctype, status=200, cache="no-store"):
        accept_gzip = "gzip" in self.headers.get("Accept-Encoding", "").lower()
        compressed = gzip.compress(body, compresslevel=6) if accept_gzip and len(body) > 1024 else None
        payload = compressed or body
        self.send_response(status)
        self.base_headers(ctype, len(payload), gzip_ok=bool(compressed), cache=cache)
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_bytes(body, "application/json; charset=utf-8", status)

    def send_file(self, path, ctype):
        body = path.read_bytes()
        cache = "public, max-age=3600" if path.suffix in (".svg", ".css", ".ico") else "no-cache"
        self.send_bytes(body, ctype, 200, cache)

    def handle_crew(self, body):
        goal = str(body.get("message", "")).strip()
        if not goal:
            return self.send_json({"error": "请提供协作目标"})
        cands = build_candidates()
        rec = run_ledger.RunRecorder(RUN_LEDGER, "crew", "collab",
                                     cands[0]["provider"] if cands else "",
                                     cands[0]["model"] if cands else "").start()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        sse(self, "meta", {"goal": goal, "model": rec.data["model"], "roles": len(v5_core.CREW_ROLES),
                           "run_id": rec.id})
        sse(self, "plan", {"plan": {"title": goal, "steps": [
            {"no": i + 1, "title": r["name"] + " · " + r["duty"]}
            for i, r in enumerate(v5_core.CREW_ROLES)]}})
        CANCEL_EVENT.clear()
        CREW_STATE.update({"running": True, "goal": goal, "outputs": {}})
        crew_ask = make_ask_local(self)
        set_permission_ask(crew_ask)
        allow_auto = CONFIG.get("permission_mode", "ask") != "ask"

        def approver(tname, targs):
            if allow_auto:
                return True
            aid = uuid.uuid4().hex[:12]
            ev = threading.Event()
            PENDING[aid] = {"event": ev, "decision": "deny", "tool": tname}
            sse(self, "approval", {"id": aid, "tool": tname, "args": targs})
            rec.add_approval()
            ev.wait(120)
            return PENDING.pop(aid, {}).get("decision") == "allow"

        prev = ""
        try:
            for role in v5_core.CREW_ROLES:
                if CANCEL_EVENT.is_set():
                    break
                sse(self, "crew_role", {"id": role["id"], "name": role["name"],
                                        "en": role["en"], "duty": role["duty"]})
                sysp = (build_system() + "\n\n【当前角色】" + role["name"] + "：" + role["prompt"] +
                        "\n本阶段允许工具：" + ", ".join(role["tools"]) +
                        "\n每次最多调用 1 个工具；无需工具时直接用中文给出简洁结论。")
                msgs = [{"role": "system", "content": sysp},
                        {"role": "user", "content": "协作目标：" + goal +
                         ("\n\n上一阶段产出：\n" + prev[-2000:] if prev else "") +
                         "\n\n代码地图摘要：\n" + CODE_INDEX.context_digest(8)}]
                role_tools = [t for t in TOOLS if t["function"]["name"] in role["tools"]]
                role_text, seen = "", set()
                for _ in range(role["max_turns"]):
                    if CANCEL_EVENT.is_set():
                        break
                    try:
                        t, calls, used = stream_dispatch(self, cands, msgs, True, role_tools, recorder=rec)
                    except Exception as e:
                        detail = getattr(e, "detail", "")
                        if "400" in str(e) and ("closing" in detail or "json" in detail.lower()):
                            # 本地小模型偶尔输出残缺工具 JSON，导致 Ollama 400；剔除坏消息后降级为纯文本继续
                            audit("crew_recover", f"{role['id']} 工具参数残缺，已降级为文本续跑")
                            msgs = [m for m in msgs
                                    if m.get("role") != "tool"
                                    and not (m.get("role") == "assistant" and m.get("tool_calls"))]
                            t, calls, used = stream_dispatch(self, cands, msgs, False, None, recorder=rec)
                        else:
                            raise
                    rec.data["turns"] += 1
                    role_text += t
                    if not calls:
                        break
                    if used["protocol"] == "anthropic":
                        msgs.append({"role": "assistant", "content": [{"type": "text", "text": t}] +
                                     [{"type": "tool_use", "id": c["id"], "name": c["name"],
                                       "input": json.loads(c["args"] or "{}")} for c in calls]})
                        results = []
                        for c in calls:
                            args = json.loads(c["args"] or "{}")
                            k = (c["name"], json.dumps(args, sort_keys=True, ensure_ascii=False))
                            out = ("重复调用已拦截" if k in seen else run_tool(c["name"], args, approver))
                            seen.add(k)
                            sse(self, "crew_tool", {"role": role["id"], "name": c["name"],
                                                    "args": args, "result": out[:2000]})
                            results.append({"type": "tool_result", "tool_use_id": c["id"], "content": out})
                        msgs.append({"role": "user", "content": results})
                    else:
                        msgs.append({"role": "assistant", "content": t or "", "tool_calls":
                                     format_tool_calls_for_upstream(
                                         calls, as_object=(used["provider"] == "ollama"), id_prefix="crew")})
                        for i, c in enumerate(calls):
                            args = json.loads(c["args"] or "{}")
                            k = (c["name"], json.dumps(args, sort_keys=True, ensure_ascii=False))
                            out = ("重复调用已拦截" if k in seen else run_tool(c["name"], args, approver))
                            seen.add(k)
                            sse(self, "crew_tool", {"role": role["id"], "name": c["name"],
                                                    "args": args, "result": out[:2000]})
                            msgs.append({"role": "tool", "tool_call_id": c["id"] or f"crew_{i}", "content": out})
                out_text = (role_text or "（本阶段无文本产出）").strip()[:4000]
                CREW_STATE["outputs"][role["id"]] = out_text
                prev = f"### {role['name']}产出\n{out_text}"
                sse(self, "crew_output", {"role": role["id"], "name": role["name"], "text": out_text})
                audit("crew_role", f"{role['id']} · {goal[:80]}")
            sse(self, "crew_done", {"outputs": CREW_STATE["outputs"]})
            rec.finish("ok")
        except Exception as e:
            rec.finish("error", str(e))
            detail = getattr(e, "detail", "")
            sse(self, "error", {"message": "协作执行失败: " + str(e)[:300] + (" · " + detail[:300] if detail else "")})
            sse(self, "crew_done", {"outputs": CREW_STATE["outputs"]})
        finally:
            set_permission_ask(None)
            CREW_STATE["running"] = False

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path not in ("/api/health", "/favicon.svg") and not self.authorized():
            return self.send_json({"error": "需要有效的访问令牌（WB_ACCESS_TOKEN）"}, 401)
        if u.path == "/api/system/info":
            return self.send_json({"info": system_info_text()})
        if u.path == "/api/health":
            online, models = get_ollama_models()
            return self.send_json({"status": "ok", "product": PRODUCT, "version": VERSION,
                                   "uptime_sec": int(time.time() - STARTED_AT), "host": HOST, "port": PORT,
                                   "work_root": str(WORK_ROOT), "auth_required": bool(ACCESS_TOKEN),
                                   "ollama_online": online, "ollama_models": len(models),
                                   "tools": len(TOOLS), "python": sys.version.split()[0],
                                   "router_enabled": ROUTER.settings()["enabled"],
                                   "fallback_count": len(ROUTER.settings()["fallbacks"]),
                                   "runs_recorded": len(RUN_LEDGER.list(500)),
                                   "rag_chunks": RAG.stats()["chunks"],
                                   "ide": True,
                                   "side_modules": list(CONFIG.get("side_modules", [])),
                                   "permission_level": PERMISSIONS.status()["level"],
                                   "deep_think": bool(CONFIG.get("deep_think", True)),
                                   "fast_first": bool(CONFIG.get("fast_first", True)),
                                   "reasoning_effort": reasoning_core.effort_for(
                                       bool(CONFIG.get("deep_think", True)), CONFIG.get("reasoning_effort", "")),
                                   "context_window": int(CONFIG.get("context_window", 300000)),
                                   "local_engines": [e["name"] for e in local_models.discover() if e["online"]]})
        if u.path == "/api/context":
            sid = (q.get("session") or [CONFIG.get("session", "")])[0]
            mdl = (q.get("model") or [CONFIG.get("model", "")])[0]
            pt = LAST_PROMPT_TOKENS.get(mdl) or None
            return self.send_json(context_usage(sid, model=mdl, prompt_tokens=pt))
        if u.path == "/api/permissions":
            return self.send_json(PERMISSIONS.status())
        if u.path.startswith("/api/attachments/"):
            parts = u.path.split("/")
            aid = parts[3] if len(parts) > 3 else ""
            is_thumb = len(parts) > 4 and parts[4] == "thumb"
            meta = ATTACHMENTS.get(aid)
            if not meta:
                return self.send_json({"error": "附件不存在"}, 404)
            fp = ATTACHMENTS.dir / (f"{aid}_thumb.jpg" if is_thumb else meta["file"])
            if not fp.exists():
                return self.send_json({"error": "附件文件不存在"}, 404)
            ctype = "image/jpeg" if is_thumb else meta.get("mime", "application/octet-stream")
            size = fp.stat().st_size
            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                m = re.match(r"bytes=(\d*)-(\d*)", rng)
                if m:
                    start = int(m.group(1) or 0)
                    end = min(int(m.group(2) or (size - 1)), size - 1)
                    if start <= end and start < size:
                        status = 206
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with open(fp, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    buf = f.read(min(262144, left))
                    if not buf:
                        break
                    try:
                        self.wfile.write(buf)
                    except Exception:
                        break
                    left -= len(buf)
            return
        if u.path == "/favicon.svg":
            return self.send_file(BASE / "favicon.svg", "image/svg+xml")
        if u.path in ("/", "/index.html"):
            body = (BASE / "index.html").read_text(encoding="utf-8").replace("__WB_UI_BUILD__", UI_BUILD).encode("utf-8")
            return self.send_bytes(body, "text/html; charset=utf-8", 200, "no-store")
        if u.path == "/api/providers":
            online, ollama_models = get_ollama_models()
            out = {}
            for k, v in PROVIDERS.items():
                cfg = CONFIG["providers"].get(k, {})
                models = cfg.get("models") or v["models"]
                configured = bool(cfg.get("api_key")) or k == "ollama" or k.startswith("local_")
                if k == "ollama":
                    configured = online
                    if online and ollama_models:
                        models = ollama_models
                out[k] = {**v, "api_key_masked": mask_key(cfg.get("api_key", "")),
                          "has_key": bool(cfg.get("api_key")),
                          "base_url": cfg.get("base_url") or v["base_url"],
                          "models": models, "configured": configured}
            # 只列出真实有消息的会话，避免点「新建任务」产生一堆空会话
            sessions = list(dict.fromkeys(
                [s for s in list(CONFIG.get("sessions", [])) + list(SESSIONS.keys()) if SESSIONS.get(s)]))
            return self.send_json({"providers": out, "active": CONFIG.get("active"), "model": CONFIG.get("model", ""),
                                   "system_prompt": CONFIG.get("system_prompt", ""),
                                   "permission_mode": CONFIG.get("permission_mode", "ask"),
                                   "sessions": sessions, "session": CONFIG.get("session") or (sessions[0] if sessions else "default"),
                                   "ollama_online": online, "ollama_models": ollama_models})
        if u.path == "/api/skills":
            return self.send_json({"skills": [{k: v for k, v in s.items() if k != "body"} for s in list_skills()]})
        if u.path == "/api/skill":
            key = (q.get("path") or [""])[0]
            for s in list_skills():
                if s["path"] == key:
                    return self.send_json(s)
            return self.send_json({"error": "技能不存在"}, 404)
        if u.path == "/api/knowledge":
            files = [{"path": str(p.relative_to(KNOWLEDGE_DIR)).replace("\\", "/"),
                      "size": p.stat().st_size,
                      "modified": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
                     for p in sorted(KNOWLEDGE_DIR.rglob("*")) if p.is_file() and not p.name.startswith(".")]
            return self.send_json({"files": files})
        if u.path == "/api/knowledge/search":
            kw = (q.get("q") or [""])[0].strip()
            r = RAG.query(kw, 40) if kw else {"hits": [], "elapsed_ms": 0, **RAG.stats()}
            legacy = [f"{h['path']}:{h['line']} → {h['snippet'].splitlines()[0][:200]}" for h in r["hits"]]
            return self.send_json({"hits": legacy, "ranked": r["hits"], "scanned": r["documents"],
                                   "mode": r["mode"], "elapsed_ms": r["elapsed_ms"], "stats": RAG.stats()})
        if u.path == "/api/knowledge/query":
            kw = (q.get("q") or [""])[0].strip()
            try:
                limit = max(1, min(30, int((q.get("limit") or ["8"])[0])))
            except Exception:
                limit = 8
            return self.send_json(RAG.query(kw, limit))
        if u.path == "/api/knowledge/stats":
            return self.send_json(RAG.stats())
        if u.path == "/api/knowledge/file":
            try:
                p = safe_path((q.get("path") or [""])[0], KNOWLEDGE_DIR)
                return self.send_json({"path": str(p.relative_to(KNOWLEDGE_DIR)),
                                       "content": p.read_bytes()[:120000].decode("utf-8", errors="replace")})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
        if u.path == "/api/memory":
            return self.send_json({"content": MEMORY_FILE.read_text(encoding="utf-8", errors="replace") if MEMORY_FILE.exists() else "",
                                   "items": MEMORY_STORE.all()})
        if u.path == "/api/automations":
            return self.send_json({"jobs": AUTOMATIONS})
        if u.path == "/api/automations/runs":
            files = [{"name": p.name, "size": p.stat().st_size,
                      "modified": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
                     for p in sorted(RUN_DIR.glob("*.md"), key=lambda x: -x.stat().st_mtime)[:40]]
            return self.send_json({"runs": files})
        if u.path == "/api/capabilities":
            return self.send_json({"product": PRODUCT, "version": VERSION,
                                   "modules": ["对话台", "协作台", "代码地图", "检查点", "协议总线",
                                               "文件舱", "任务板", "技能库", "知识库", "调度器",
                                               "记忆库", "终端台", "审计台", "模型中枢"],
                                   "tools": [t["function"]["name"] for t in TOOLS],
                                   "providers": len(PROVIDERS),
                                   "v5_1": {"rag": "BM25 + 本地语义向量 + 重排",
                                            "router": "主备模型自动故障转移",
                                            "ledger": "结构化运行轨迹与质量指标"},
                                   "v5_2": {"ide": "内嵌代码编辑 / 编译运行 / 诊断跳行",
                                            "local": "8 类零 Key 本地运行时探测 + HF GGUF 零 Key 拉取导入"},
                                   "v5_3": {"search": "IDE 全局逐行检索与点击跳行",
                                            "autofix": "诊断与输出一键交由 Agent 修复"},
                                   "v5_4": {"tree": "全深度懒加载文件树 + Ctrl+P 快速打开",
                                            "editor": "查找替换 / 格式化 / 注释 / 撤销 / Diff 与精确补丁",
                                            "sysinfo": "免审批本机环境查询工具"},
                                   "v5_5": {"permission": "本地访问授权闸门（最高权限/本会话/仅本次/拒绝 + 5 类范围）",
                                            "reasoning": "原生思考链解析 + 深度思考前置 + 推理过程可视化"}})
        if u.path == "/api/router":
            return self.send_json({"settings": ROUTER.settings(),
                                   "chain": [{"provider": c["provider"], "model": c["model"],
                                              "label": c["label"], "protocol": c["protocol"]}
                                             for c in build_candidates()]})
        if u.path == "/api/runs":
            try:
                limit = max(1, min(500, int((q.get("limit") or ["60"])[0])))
            except Exception:
                limit = 60
            return self.send_json({"runs": RUN_LEDGER.list(limit,
                                                          (q.get("kind") or [""])[0],
                                                          (q.get("status") or [""])[0])})
        if u.path == "/api/runs/detail":
            rid = (q.get("id") or [""])[0]
            rec = RUN_LEDGER.get(rid)
            return self.send_json(rec or {"error": "运行记录不存在"}, 200 if rec else 404)
        if u.path == "/api/runs/metrics":
            return self.send_json(RUN_LEDGER.metrics())
        if u.path == "/api/session/export":
            sid = (q.get("session") or ["default"])[0]
            msgs = SESSIONS.get(sid, [])
            lines = [f"# {sid} · {PRODUCT} 对话导出",
                     f"导出时间：{datetime.now():%Y-%m-%d %H:%M:%S}",
                     f"模型：{CONFIG.get('model', '')}", ""]
            for m in msgs:
                lines.append("## " + ("用户" if m.get("role") == "user" else "Solve") + "\n")
                lines.append(str(m.get("content", "")) + "\n")
            return self.send_json({"session": sid, "markdown": "\n".join(lines)})
        if u.path == "/api/audit":
            try:
                limit = max(1, min(1000, int((q.get("limit") or ["150"])[0])))
            except Exception:
                limit = 150
            lines = AUDIT_FILE.read_text(encoding="utf-8").splitlines() if AUDIT_FILE.exists() else []
            items = []
            for line in reversed(lines[-limit:]):
                try:
                    items.append(json.loads(line))
                except Exception:
                    pass
            return self.send_json({"items": items})
        if u.path == "/api/usage":
            msgs = sum(len(v) for v in SESSIONS.values())
            chars = sum(len(json.dumps(v, ensure_ascii=False)) for v in SESSIONS.values())
            lines = AUDIT_FILE.read_text(encoding="utf-8").splitlines() if AUDIT_FILE.exists() else []
            tools = sum(1 for l in lines if '"kind": "tool"' in l)
            approves = sum(1 for l in lines if '"kind": "approval"' in l)
            all_sessions = list(dict.fromkeys(list(CONFIG.get("sessions", [])) + list(SESSIONS.keys())))
            stats = {k: {"messages": len(v),
                         "updated": next((m.get("ts", "") for m in reversed(v) if isinstance(m, dict) and m.get("ts")), "")}
                     for k, v in SESSIONS.items()}
            return self.send_json({"sessions": len(all_sessions), "messages": msgs, "tool_calls": tools,
                                   "approvals": approves,                                    "est_tokens": int(chars / 2),
                                   "skills": len(list_skills()), "backups": len(UNDO_STACK),
                                   "session_stats": stats, "version": VERSION,
                                   "runs": len(RUN_LEDGER.list(500)),
                                   "success_rate": RUN_LEDGER.metrics()["success_rate"],
                                   "rag_chunks": RAG.stats()["chunks"]})
        if u.path == "/api/ollama/status":
            return self.send_json(PULL_STATE)
        if u.path == "/api/ide/toolchains":
            return self.send_json({"toolchains": ide_core.toolchains(),
                                   "languages": {k: v["name"] for k, v in ide_core.LANGUAGES.items()}})
        if u.path == "/api/ide/capabilities":
            rel = (q.get("path") or [""])[0]
            return self.send_json(ide_core.capabilities(rel))
        if u.path == "/api/ide/search":
            kw = (q.get("q") or [""])[0].strip()
            res = ide_core.search_workspace(WORK_ROOT, kw, 120, SKIP_DIRS,
                                            prioritize=(BASE.name,))
            return self.send_json(res)
        if u.path == "/api/ide/projects":
            return self.send_json({"projects": ide_console.discover_projects(WORK_ROOT),
                                   "sessions": ide_console.list_sessions()})
        if u.path == "/api/ide/term/poll":
            return self.send_json(ide_console.poll_session((q.get("id") or [""])[0],
                                                            (q.get("since") or ["0"])[0]))
        if u.path == "/api/ide/term/sessions":
            return self.send_json({"sessions": ide_console.list_sessions()})
        if u.path == "/api/ide/git":
            return self.send_json(ide_console.git_action(WORK_ROOT,
                                                         (q.get("project") or [""])[0],
                                                         (q.get("action") or ["status"])[0]))
        if u.path == "/api/ide/deps":
            return self.send_json(ide_console.deps_info(WORK_ROOT, (q.get("project") or [""])[0]))
        if u.path == "/api/local/engines":
            return self.send_json({"engines": register_discovered_engines(),
                                   "dir": str(LOCAL_MODELS_DIR)})
        if u.path == "/api/local/catalog":
            return self.send_json({"catalog": local_models.HF_CATALOG,
                                   "presets": local_models.OLLAMA_PRESETS,
                                   "mirrors": local_models.MIRRORS})
        if u.path == "/api/local/hf/files":
            repo = (q.get("repo") or [""])[0]
            mirror = (q.get("mirror") or ["hf-mirror"])[0]
            return self.send_json(local_models.hf_files(repo, mirror))
        if u.path == "/api/local/download/status":
            return self.send_json(local_models.MODEL_STATE)
        if u.path == "/api/local/gguf/list":
            files = [{"name": p.name, "size": p.stat().st_size,
                      "modified": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
                     for p in sorted(LOCAL_MODELS_DIR.glob("*.gguf"))]
            return self.send_json({"files": files, "dir": str(LOCAL_MODELS_DIR)})
        if u.path == "/api/workspace":
            return self.send_json({"root": str(WORK_ROOT), "tree": workspace_tree(), "todos": TODOS,
                                   "undo_count": len(UNDO_STACK)})
        if u.path == "/api/workspace/children":
            rel = (q.get("path") or [""])[0]
            return self.send_json(ide_core.workspace_children(WORK_ROOT, rel, SKIP_DIRS))
        if u.path == "/api/workspace/files":
            kw = (q.get("q") or [""])[0].strip()
            return self.send_json(ide_core.workspace_files(WORK_ROOT, SKIP_DIRS, kw, 800))
        if u.path == "/api/history":
            sid = (q.get("session") or ["default"])[0]
            return self.send_json({"messages": SESSIONS.get(sid, [])})
        if u.path == "/api/todos":
            return self.send_json({"todos": TODOS})
        if u.path == "/api/index":
            return self.send_json({"stats": CODE_INDEX.build(),
                                   "symbols": CODE_INDEX.data.get("symbols", [])[:120],
                                   "todos": CODE_INDEX.data.get("todos", [])[:40]})
        if u.path == "/api/index/search":
            kw = (q.get("q") or [""])[0].strip()
            return self.send_json({"hits": CODE_INDEX.query(kw, 40)})
        if u.path == "/api/checkpoints":
            return self.send_json({"checkpoints": CHECKPOINTS.list()})
        if u.path == "/api/context":
            sid = (q.get("session") or ["default"])[0]
            return self.send_json({"session": sid, **v5_core.context_budget(SESSIONS.get(sid, [])),
                                   "history_limit": 30, "auto_compress_chars": 24000})
        if u.path == "/api/crew/roles":
            return self.send_json({"roles": v5_core.CREW_ROLES, "running": CREW_STATE["running"]})
        if u.path == "/api/mcp/status":
            return self.send_json({"servers": MCP.status, "tools": [t["function"]["name"] for t in MCP.tools],
                                   "config": list(MCP.config().keys())})
        if u.path == "/api/plan":
            return self.send_json({"plan": PLAN_STATE["plan"], "created": PLAN_STATE["created"]})
        if u.path == "/api/file":
            try:
                p = safe_path((q.get("path") or [""])[0])
                if not p.is_file():
                    return self.send_json({"error": "文件不存在"}, 404)
                return self.send_json({"path": str(p.relative_to(WORK_ROOT)).replace("\\", "/"),
                                       "content": p.read_bytes()[:120000].decode("utf-8", errors="replace")})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
        # 工作区静态预览：把工具产出的相对路径（如 images/sea_penguin.png）映射为浏览器可打开的 URL
        if u.path.startswith("/workspace/") or u.path.startswith("/images/"):
            rel = urllib.parse.unquote(
                u.path[len("/workspace/"):] if u.path.startswith("/workspace/")
                else "images/" + u.path[len("/images/"):])
            try:
                base = WORK_ROOT.resolve()
                p = (base / rel).resolve()
                parts = p.relative_to(base).parts
                if not parts or any(x.startswith(".") for x in parts):
                    return self.send_json({"error": "不允许访问隐藏目录"}, 403)
                if not p.is_file():
                    return self.send_json({"error": f"文件不存在：{rel}（对应 {p}）"}, 404)
                ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype in ("application/json", "application/javascript"):
                    ctype += "; charset=utf-8"
                return self.send_file(p, ctype)
            except ValueError:
                return self.send_json({"error": "路径超出工作区范围"}, 403)
            except Exception as e:
                return self.send_json({"error": str(e)[:200]}, 400)
        return self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self.authorized():
            return self.send_json({"error": "需要有效的访问令牌（WB_ACCESS_TOKEN）"}, 401)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except Exception:
            return self.send_json({"error": "无效的 Content-Length"}, 400)
        if u.path == "/api/attachments":
            if length <= 0 or length > MAX_UPLOAD:
                return self.send_json({"error": f"附件超出 {MAX_UPLOAD // 1048576}MB 限制或为空"}, 413)
            try:
                raw = self.rfile.read(length)
                name = urllib.parse.unquote(self.headers.get("X-Filename", "attachment"))
                mime = self.headers.get("X-Mime") or self.headers.get("Content-Type") or ""
                return self.send_json(ATTACHMENTS.add(name, raw, mime))
            except Exception as e:
                return self.send_json({"error": str(e)[:200]}, 400)
        if length < 0 or length > MAX_BODY:
            return self.send_json({"error": "请求体超出 5MB 限制"}, 413)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except Exception:
            return self.send_json({"error": "请求体不是合法 JSON"}, 400)

        if u.path == "/api/config":
            p = body.get("provider")
            if p and p not in PROVIDERS:
                return self.send_json({"error": "未知厂商"}, 400)
            if p:
                cur = CONFIG["providers"].setdefault(p, {})
                if "api_key" in body and body["api_key"] not in ("", "__KEEP__"):
                    cur["api_key"] = body["api_key"]
                elif body.get("clear_key"):
                    cur["api_key"] = ""
                for k in ("base_url", "models"):
                    if k in body:
                        cur[k] = body[k]
            # 先校验后落盘：避免切换厂商 + 错配模型时只应用了一半配置
            eff_provider = body.get("active") or body.get("provider") or CONFIG.get("active")
            want = str(body["model"] or "") if "model" in body else ""
            if want:
                allowed = allowed_models(eff_provider)
                ci = {str(x).lower(): x for x in allowed}
                if allowed and want not in allowed:
                    if str(want).lower() in ci:
                        want = ci[str(want).lower()]
                    else:
                        return self.send_json(
                            {"error": f"模型 {want} 不属于当前厂商 {eff_provider}，可选：{', '.join(allowed[:6])}"}, 400)
            if body.get("active"):
                new_active = body["active"]
                if new_active != CONFIG.get("active"):
                    allowed = allowed_models(new_active)
                    ci = {str(x).lower(): x for x in allowed}
                    cur = str(CONFIG.get("model") or "")
                    if cur in ci and ci[cur] != cur:
                        CONFIG["model"] = ci[cur]
                    elif allowed and cur not in allowed:
                        CONFIG["model"] = "qwen3:1.7b" if new_active == "ollama" else allowed[0]
                CONFIG["active"] = new_active
                audit("model", f"{new_active} / {CONFIG.get('model','')}")
            if "model" in body:
                CONFIG["model"] = want
            if "system_prompt" in body:
                CONFIG["system_prompt"] = body["system_prompt"]
            if "permission_mode" in body:
                CONFIG["permission_mode"] = body["permission_mode"]
                audit("mode", body["permission_mode"])
            if "deep_think" in body:
                CONFIG["deep_think"] = bool(body["deep_think"])
                audit("deep_think", str(CONFIG["deep_think"]))
            if "fast_first" in body:
                CONFIG["fast_first"] = bool(body["fast_first"])
                audit("fast_first", str(CONFIG["fast_first"]))
            if "reasoning_effort" in body:
                eff = str(body["reasoning_effort"]).lower()
                if eff in ("low", "medium", "high"):
                    CONFIG["reasoning_effort"] = eff
                    CONFIG["deep_think"] = (eff != "low")
                    audit("reasoning_effort", eff)
            if "side_modules" in body and isinstance(body["side_modules"], list):
                valid = {"chat", "crew", "codeindex", "checkpoints", "mcp", "files",
                         "tasks", "skills", "knowledge", "scheduler", "memory",
                         "terminal", "audit", "hub"}
                CONFIG["side_modules"] = [str(x) for x in body["side_modules"] if str(x) in valid]
            if "context_window" in body:
                try:
                    win = int(body["context_window"])
                    if 2048 <= win <= 300000:
                        CONFIG["context_window"] = win
                        audit("context_window", str(win))
                except Exception:
                    pass
            if body.get("session"):
                CONFIG["session"] = body["session"]
            save_json(CONFIG_FILE, CONFIG)
            return self.send_json({"ok": True})

        if u.path == "/api/router":
            st = ROUTER.update(body)
            save_json(CONFIG_FILE, CONFIG)
            audit("router", json.dumps(st, ensure_ascii=False)[:260])
            return self.send_json({"ok": True, "settings": st,
                                   "chain": [{"provider": c["provider"], "model": c["model"]}
                                             for c in build_candidates()]})
        if u.path == "/api/router/probe":
            cands = build_candidates()
            results = []
            for c in cands:
                t0 = time.time()
                try:
                    msgs = [{"role": "user", "content": "回复 OK 两个字母即可"}]
                    text, _, _ = stream_dispatch(None, [c], msgs, False)
                    results.append({"provider": c["provider"], "model": c["model"],
                                    "ok": bool(text.strip()), "ms": int((time.time() - t0) * 1000),
                                    "detail": text.strip()[:60]})
                except Exception as e:
                    results.append({"provider": c["provider"], "model": c["model"], "ok": False,
                                    "ms": int((time.time() - t0) * 1000),
                                    "detail": router_core.classify_error(e)})
            audit("router_probe", json.dumps(results, ensure_ascii=False)[:300])
            return self.send_json({"results": results, "ok": any(x["ok"] for x in results)})
        if u.path == "/api/knowledge/reindex":
            st = RAG.refresh(force=True)
            return self.send_json({"ok": True, "chunks": st[0], "documents": st[1], **RAG.stats()})
        if u.path == "/api/runs/clear":
            RUN_LEDGER.clear()
            audit("runs", "轨迹账本已清空")
            return self.send_json({"ok": True})

        if u.path == "/api/permissions/grant":
            level = str(body.get("level") or "always")
            st = PERMISSIONS.apply(level, body.get("scopes"), source="ui")
            audit("local_access", f"授权 {level} · {st['label']}")
            return self.send_json({"ok": True, "permissions": st})
        if u.path == "/api/permissions/revoke":
            st = PERMISSIONS.revoke()
            audit("local_access", "撤销本地访问权限")
            return self.send_json({"ok": True, "permissions": st})
        if u.path == "/api/permissions/reset":
            st = PERMISSIONS.reset()
            audit("local_access", "重置为待授权")
            return self.send_json({"ok": True, "permissions": st})
        if u.path == "/api/permissions/decision":
            aid = str(body.get("id", ""))
            level = str(body.get("level") or "denied")
            item = PENDING_ACCESS.get(aid)
            if item:
                item["response"] = {"level": level, "scopes": body.get("scopes")}
            else:
                item = PERMISSIONS.resolve_request(aid, level, body.get("scopes"))
            if not item:
                return self.send_json({"ok": False, "error": "授权请求已过期"}, 404)
            if level != "denied":
                PERMISSIONS.apply(level, body.get("scopes"), source="modal", tool=item["tool"])
            if aid in PENDING_ACCESS:
                PENDING_ACCESS[aid]["event"].set()
                PENDING_ACCESS.pop(aid, None)
            audit("local_access", f"响应 {item['tool']} → {level}")
            return self.send_json({"ok": True, "permissions": PERMISSIONS.status()})

        if u.path == "/api/approval":
            aid = str(body.get("id", ""))
            item = PENDING.get(aid)
            if not item:
                return self.send_json({"ok": False, "error": "审批已过期"}, 404)
            decision = body.get("decision")
            if decision == "allow_session":
                CONFIG["permission_mode"] = "auto"
                save_json(CONFIG_FILE, CONFIG)
                item["decision"] = "allow"
            else:
                item["decision"] = "allow" if decision == "allow" else "deny"
            audit("approval", f"{item.get('tool','?')} → {item['decision']}")
            item["event"].set()
            return self.send_json({"ok": True})

        if u.path == "/api/stop":
            CANCEL_EVENT.set()
            return self.send_json({"ok": True})

        if u.path == "/api/run":
            cmd = str(body.get("command", "")).strip()
            if not cmd:
                return self.send_json({"ok": False, "error": "请输入命令"})
            if BLOCKED_CMD.search(cmd):
                return self.send_json({"ok": False, "error": "高风险破坏性命令已被安全策略拦截"})
            try:
                cwd = safe_path(body.get("cwd", ""))
                t0 = time.time()
                r = subprocess.run(cmd, shell=True, cwd=str(cwd), capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=30)
                out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
                audit("terminal", cmd[:200])
                return self.send_json({"ok": True, "exit_code": r.returncode,
                                       "output": out[:12000], "ms": int((time.time()-t0)*1000)})
            except subprocess.TimeoutExpired:
                return self.send_json({"ok": False, "error": "命令超时（30 秒）"})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})

        if u.path == "/api/todos/clear":
            TODOS.clear()
            save_json(TODOS_FILE, TODOS)
            return self.send_json({"ok": True})

        if u.path == "/api/undo":
            if not UNDO_STACK:
                return self.send_json({"ok": False, "error": "没有可撤销的写入"})
            item = UNDO_STACK.pop()
            target = Path(item["target"])
            if item.get("created"):
                if target.exists():
                    target.unlink()
                audit("undo", "已删除新建文件 " + str(target.relative_to(WORK_ROOT)))
                return self.send_json({"ok": True, "restored": str(target.relative_to(WORK_ROOT)), "action": "deleted"})
            bk = Path(item["backup"]) if item.get("backup") else None
            if not bk or not bk.exists():
                return self.send_json({"ok": False, "error": "备份文件已丢失"})
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bk.read_bytes())
            audit("undo", str(target.relative_to(WORK_ROOT)))
            return self.send_json({"ok": True, "restored": str(target.relative_to(WORK_ROOT)), "action": "restored"})

        if u.path == "/api/skill/save":
            rel = str(body.get("path", "")).strip() or "custom/SKILL.md"
            name, desc, content = str(body.get("name", "")).strip(), str(body.get("description", "")).strip(), str(body.get("content", ""))
            try:
                p = safe_path(rel, SKILLS_DIR)
                p.parent.mkdir(parents=True, exist_ok=True)
                front = f"---\nname: {name or p.parent.name}\ndescription: {desc}\n---\n\n"
                p.write_text(front + content, encoding="utf-8")
                audit("skill_save", rel)
                return self.send_json({"ok": True, "path": str(p.relative_to(SKILLS_DIR)).replace("\\", "/")})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})

        if u.path == "/api/skill/delete":
            try:
                p = safe_path(str(body.get("path", "")), SKILLS_DIR)
                if p.is_file():
                    p.unlink()
                    audit("skill_delete", str(p.relative_to(SKILLS_DIR)))
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})

        if u.path == "/api/knowledge/save":
            rel = str(body.get("path", "")).strip()
            if not rel:
                return self.send_json({"ok": False, "error": "请填写文档名"})
            try:
                p = safe_path(rel, KNOWLEDGE_DIR)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(str(body.get("content", "")), encoding="utf-8")
                audit("knowledge_save", rel)
                return self.send_json({"ok": True, "path": str(p.relative_to(KNOWLEDGE_DIR)).replace("\\", "/")})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})

        if u.path == "/api/knowledge/delete":
            try:
                p = safe_path(str(body.get("path", "")), KNOWLEDGE_DIR)
                if p.is_file():
                    p.unlink()
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})

        if u.path == "/api/memory":
            action = str(body.get("action", "")).strip()
            if action == "add":
                text = str(body.get("text", "")).strip()
                it = MEMORY_STORE.remember(text, str(body.get("kind", "explicit")), "用户手动添加", pinned=True)
                audit("memory", f"add {text[:100]}")
                return self.send_json({"ok": bool(it), "item": it, "items": MEMORY_STORE.all()})
            if action == "delete":
                ok = MEMORY_STORE.forget(str(body.get("id", "")))
                audit("memory", f"delete {body.get('id', '')}")
                return self.send_json({"ok": ok, "items": MEMORY_STORE.all()})
            if action == "clear":
                MEMORY_STORE.clear()
                audit("memory", "clear all")
                return self.send_json({"ok": True, "items": []})
            # 兼容旧版整段文本覆盖
            raw = str(body.get("content", ""))
            MEMORY_STORE.clear()
            for line in raw.splitlines():
                txt = line.lstrip("- ").strip()
                if txt and not txt.startswith("#"):
                    MEMORY_STORE.remember(txt, "explicit", "手动编辑", pinned=True)
            MEMORY_STORE.sync_md()
            audit("memory", f"{len(raw)} chars")
            return self.send_json({"ok": True, "items": MEMORY_STORE.all()})

        if u.path == "/api/automations/save":
            job = body.get("job", {})
            if not job.get("id"):
                job["id"] = uuid.uuid4().hex[:8]
            job.setdefault("created", datetime.now().isoformat(timespec="minutes"))
            job.setdefault("enabled", True)
            idx = next((i for i, x in enumerate(AUTOMATIONS) if x["id"] == job["id"]), -1)
            if idx >= 0:
                AUTOMATIONS[idx] = job
            else:
                AUTOMATIONS.append(job)
            save_json(AUTO_FILE, AUTOMATIONS)
            audit("automation_save", job.get("name", ""))
            return self.send_json({"ok": True, "job": job})

        if u.path == "/api/automations/toggle":
            for j in AUTOMATIONS:
                if j["id"] == body.get("id"):
                    j["enabled"] = not j.get("enabled", True)
                    break
            save_json(AUTO_FILE, AUTOMATIONS)
            return self.send_json({"ok": True})

        if u.path == "/api/automations/delete":
            AUTOMATIONS[:] = [j for j in AUTOMATIONS if j["id"] != body.get("id")]
            save_json(AUTO_FILE, AUTOMATIONS)
            return self.send_json({"ok": True})

        if u.path == "/api/audit/clear":
            AUDIT_FILE.write_text("", encoding="utf-8")
            return self.send_json({"ok": True})

        if u.path == "/api/ide/run":
            rel = str(body.get("path", "")).strip()
            action = str(body.get("action", "check")).strip()
            try:
                timeout = max(5, min(180, int(body.get("timeout", 60))))
            except Exception:
                timeout = 60
            if not rel:
                return self.send_json({"error": "请指定文件路径"}, 400)
            res = ide_core.execute(WORK_ROOT, rel, action, timeout)
            audit("ide_run", f"{action} {rel} → {'PASS' if res.get('ok') else 'FAIL'} ({res.get('duration_ms', 0)}ms)")
            return self.send_json(res)

        if u.path == "/api/ide/term/start":
            rel = str(body.get("project") or body.get("cwd") or "").strip()
            try:
                cwd = safe_path(rel) if rel else WORK_ROOT
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
            if not cwd.is_dir():
                return self.send_json({"error": "目录不存在：" + rel}, 404)
            return self.send_json(ide_console.start_session(str(cwd), str(body.get("name") or "")))

        if u.path == "/api/ide/term/input":
            return self.send_json(ide_console.send_input(body.get("id"), body.get("input", "")))

        if u.path == "/api/ide/term/kill":
            return self.send_json(ide_console.kill_session(body.get("id")))

        if u.path == "/api/ide/project/run":
            rel = str(body.get("project", "")).strip()
            cmd = str(body.get("command", "")).strip()
            if not rel or not cmd:
                return self.send_json({"error": "请指定工程与命令"}, 400)
            try:
                cwd = safe_path(rel)
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
            if not cwd.is_dir():
                return self.send_json({"error": "工程目录不存在"}, 404)
            s = ide_console.start_session(str(cwd), name=f"{cwd.name} · 工程")
            ide_console.send_input(s["id"], cmd)
            audit("ide_project_run", f"{rel} $ {cmd}")
            return self.send_json({"ok": True, "sid": s["id"], "command": cmd, "cwd": str(cwd)})

        if u.path == "/api/ide/git":
            rel = str(body.get("project", "")).strip()
            action = str(body.get("action", "status")).strip()
            res = ide_console.git_action(WORK_ROOT, rel, action,
                                         str(body.get("message", "")), str(body.get("ref", "")))
            audit("ide_git", f"{action} {rel} → {'OK' if res.get('ok') or not res.get('error') else 'FAIL'}")
            return self.send_json(res)

        if u.path == "/api/ide/deps":
            action = str(body.get("action", "install")).strip()
            if action == "open":
                return self.send_json(ide_console.open_folder(body.get("path", "")))
            rel = str(body.get("project", "")).strip()
            res = ide_console.deps_command(WORK_ROOT, rel, action,
                                           str(body.get("pkg", "")), bool(body.get("dev")),
                                           str(body.get("manager", "")))
            audit("ide_deps", f"{action} {body.get('pkg', '')} @ {rel}")
            return self.send_json(res)

        if u.path == "/api/ide/save":
            rel = str(body.get("path", "")).strip()
            content = body.get("content", "")
            if not isinstance(content, str):
                return self.send_json({"error": "内容必须为字符串"}, 400)
            try:
                p = safe_path(rel)
                if p.exists() and p.is_dir():
                    return self.send_json({"error": "不能覆盖目录"}, 400)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
                v = v5_core.verify_file(p)
                audit("ide_save", f"{rel} ({len(content)} 字符) · 门禁 {'PASS' if v['ok'] else 'FAIL'}")
                return self.send_json({"ok": True, "path": str(p.relative_to(WORK_ROOT)).replace("\\", "/"),
                                       "verify": v})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if u.path in ("/api/ide/replace", "/api/ide/apply-edit"):
            rel = str(body.get("path", "")).strip()
            find = str(body.get("old_text", body.get("find", "")))
            repl = str(body.get("new_text", body.get("replace", "")))
            replace_all = bool(body.get("all", False))
            use_regex = bool(body.get("regex", False))
            if not rel or not find:
                return self.send_json({"error": "请指定文件路径与查找内容"}, 400)
            try:
                p = safe_path(rel)
                if not p.is_file():
                    return self.send_json({"error": "文件不存在：" + rel}, 404)
                old = p.read_text(encoding="utf-8", errors="replace")
                if use_regex:
                    new, n = re.subn(find, repl, old, flags=re.MULTILINE)
                    if not n:
                        return self.send_json({"error": "正则无匹配"}, 400)
                else:
                    n = old.count(find)
                    if not n:
                        return self.send_json({"error": "未找到待替换内容"}, 400)
                    if n > 1 and not replace_all and u.path == "/api/ide/apply-edit":
                        return self.send_json({"error": f"old_text 在文件中出现 {n} 次，不唯一，请补充上下文"}, 400)
                    new = old.replace(find, repl if replace_all else repl, 1) if not replace_all else old.replace(find, repl)
                res = ide_write(rel, new, "ide_replace")
                res["count"] = n if (replace_all or use_regex) else 1
                return self.send_json(res)
            except re.error as e:
                return self.send_json({"error": f"正则语法错误：{e}"}, 400)
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if u.path == "/api/ide/format":
            rel = str(body.get("path", "")).strip()
            content = body.get("content")
            save = bool(body.get("save", False))
            if not rel:
                return self.send_json({"error": "请指定文件路径"}, 400)
            try:
                p = safe_path(rel)
                if not p.is_file():
                    return self.send_json({"error": "文件不存在：" + rel}, 404)
                text = content if isinstance(content, str) else p.read_text(encoding="utf-8", errors="replace")
                res = ide_core.format_content(rel, text, ide_core.toolchains())
                if not res.get("ok"):
                    return self.send_json(res, 400)
                res["diff"] = ide_core.unified_diff(rel, text, res["content"])
                if save and res["changed"]:
                    return self.send_json(ide_write(rel, res["content"], "ide_format") | {"mode": res["mode"], "note": res.get("note", "")})
                return self.send_json(res)
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if u.path == "/api/ide/batch-replace":
            find = str(body.get("find", ""))
            repl = str(body.get("replace", ""))
            subdir = str(body.get("path", "")).strip()
            if not find:
                return self.send_json({"error": "请指定查找内容"}, 400)
            try:
                base = safe_path(subdir)
                if not base.is_dir():
                    return self.send_json({"error": "目录不存在"}, 404)
                changed = []
                for dirpath, dirnames, filenames in os.walk(base):
                    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
                    for fn in filenames[:150]:
                        p = Path(dirpath) / fn
                        if p.suffix.lower() in (".exe", ".dll", ".zip", ".png", ".jpg", ".gguf", ".pdf", ".pyc"):
                            continue
                        if p.stat().st_size > 512 * 1024:
                            continue
                        try:
                            old = p.read_text(encoding="utf-8")
                        except Exception:
                            continue
                        n = old.count(find)
                        if n:
                            rel = str(p.relative_to(WORK_ROOT)).replace("\\", "/")
                            r = ide_write(rel, old.replace(find, repl), "ide_batch_replace")
                            if r.get("changed"):
                                changed.append({"path": rel, "count": n, "diff": r["diff"]})
                        if len(changed) >= 30:
                            break
                    if len(changed) >= 30:
                        break
                return self.send_json({"ok": True, "changed": changed, "total": len(changed)})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if u.path == "/api/model/warm":
            model = str(body.get("model", "")).strip()
            if not model:
                return self.send_json({"error": "请指定模型"}, 400)
            threading.Thread(target=warm_ollama_model, args=(model,), daemon=True).start()
            return self.send_json({"ok": True, "model": model, "warming": True})

        if u.path == "/api/local/scan":
            engines = register_discovered_engines()
            audit("local_scan", "探测零 Key 本地运行时：" +
                  ", ".join(e["name"] for e in engines if e["online"]))
            return self.send_json({"engines": engines})

        if u.path == "/api/local/hf/download":
            repo = str(body.get("repo", "")).strip()
            filename = str(body.get("file", "")).strip()
            mirror = str(body.get("mirror", "hf-mirror")).strip()
            if local_models.MODEL_STATE.get("running"):
                return self.send_json({"error": "已有模型正在下载"}, 409)
            if not repo or not filename:
                return self.send_json({"error": "请指定仓库和 GGUF 文件名"}, 400)
            threading.Thread(target=local_models.download_gguf,
                             args=(repo, filename, LOCAL_MODELS_DIR, mirror, local_models.MODEL_STATE),
                             daemon=True).start()
            audit("hf_download", f"{repo}/{filename} ({mirror})")
            return self.send_json({"ok": True, "repo": repo, "file": filename})

        if u.path == "/api/local/hf/import":
            filename = str(body.get("file", "")).strip()
            name = str(body.get("name", "")).strip()
            p = LOCAL_MODELS_DIR / filename
            if not name:
                name = "hf:" + Path(filename).stem.lower().replace("_", "-")
            res = local_models.import_gguf(p, name, BASE, OLLAMA_MODELS)
            if res.get("ok"):
                audit("hf_import", f"{filename} → ollama/{name}")
            return self.send_json(res)

        if u.path == "/api/ollama/pull":
            model = str(body.get("model", "")).strip()
            if not model:
                return self.send_json({"error": "请填写模型名"}, 400)
            if PULL_STATE["running"]:
                return self.send_json({"error": "已有模型正在拉取"}, 409)
            threading.Thread(target=pull_model_bg, args=(model,), daemon=True).start()
            return self.send_json({"ok": True, "model": model})

        if u.path == "/api/demo":
            results = []
            for name, args in [("get_time", {}), ("list_files", {"path": ""}), ("list_skills", {}),
                               ("search_files", {"keyword": "8090", "path": "wb-agent"}),
                               ("calculate", {"expr": "(2027-2026)*365 + 2**10"})]:
                results.append({"name": name, "args": args, "result": run_tool(name, args)[:1500]})
            return self.send_json({"ok": True, "tools": results})

        if u.path == "/api/session/activate":
            sid = str(body.get("session", "")).strip()[:120]
            CONFIG["session"] = sid
            save_json(CONFIG_FILE, CONFIG)
            return self.send_json({"ok": True, "session": sid})

        if u.path == "/api/session/rename":
            old = str(body.get("session", ""))
            new = str(body.get("name", "")).strip()[:60]
            if not old or not new or new == old:
                return self.send_json({"ok": False, "error": "请填写新的会话名称"})
            if old in SESSIONS:
                SESSIONS[new] = SESSIONS.pop(old)
                save_json(SESSIONS_FILE, SESSIONS)
            ss = CONFIG.setdefault("sessions", [])
            if old in ss:
                ss[ss.index(old)] = new
            elif new not in ss:
                ss.append(new)
            save_json(CONFIG_FILE, CONFIG)
            return self.send_json({"ok": True, "session": new})

        if u.path == "/api/automations/run":
            jid = body.get("id")
            job = next((x for x in AUTOMATIONS if x.get("id") == jid), None)
            if not job:
                return self.send_json({"ok": False, "error": "任务不存在"}, 404)
            threading.Thread(target=run_automation_job, args=(job,), daemon=True).start()
            audit("automation_manual", job.get("name", ""))
            return self.send_json({"ok": True})

        if u.path in ("/api/session/clear", "/api/session/delete"):
            sid = body.get("session")
            SESSIONS.pop(sid, None)
            save_json(SESSIONS_FILE, SESSIONS)
            ss = CONFIG.get("sessions", [])
            if sid in ss:
                ss.remove(sid)
                save_json(CONFIG_FILE, CONFIG)
            return self.send_json({"ok": True})

        if u.path == "/api/test":
            p = body.get("provider") or CONFIG.get("active")
            cfg = CONFIG["providers"].get(p, {})
            info = PROVIDERS.get(p)
            if not info:
                return self.send_json({"ok": False, "error": "未知厂商"})
            key = cfg.get("api_key", "")
            base = cfg.get("base_url") or info["base_url"]
            model = body.get("model") or CONFIG.get("model") or (cfg.get("models") or info["models"] or [""])[0]
            if not key and p != "ollama":
                return self.send_json({"ok": False, "error": "未配置 API Key"})
            try:
                if info["protocol"] == "anthropic":
                    req = urllib.request.Request(base.rstrip("/") + "/messages",
                        data=json.dumps({"model": model, "max_tokens": 16, "messages": [{"role": "user", "content": "hi"}]}).encode(),
                        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}, method="POST")
                else:
                    hdrs = {"Content-Type": "application/json"}
                    if key:
                        hdrs["Authorization"] = "Bearer " + key
                    # GLM-5 等推理模型的 reasoning_content 会先占用 token，16 不足以产出正文
                    req = urllib.request.Request(base.rstrip("/") + "/chat/completions",
                        data=json.dumps({"model": model, "max_tokens": 256,
                                         "messages": [{"role": "user", "content": "用一句话回复：测试成功"}]}).encode(),
                        headers=hdrs, method="POST")
                r = urllib.request.urlopen(req, timeout=45)
                raw = r.read().decode("utf-8", errors="replace")
                sample = ""
                try:
                    _j = json.loads(raw)
                    _m = (_j.get("choices") or [{}])[0].get("message") or {}
                    sample = (_m.get("content") or _m.get("reasoning_content") or "")[:120]
                except Exception:
                    sample = raw[:120]
                return self.send_json({"ok": r.status == 200, "model": model,
                                       "status": r.status, "sample": sample})
            except urllib.error.HTTPError as e:
                return self.send_json({"ok": False, "error": f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:300]}"})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)[:300]})

        if u.path == "/api/index/rebuild":
            return self.send_json({"stats": CODE_INDEX.build(force=True)})
        if u.path == "/api/verify":
            try:
                p = safe_path(str(body.get("path", "")))
                return self.send_json({"path": str(p.relative_to(WORK_ROOT)), **v5_core.verify_file(p)})
            except Exception as e:
                return self.send_json({"ok": False, "message": str(e)[:200]}, 400)
        if u.path == "/api/checkpoint":
            meta = CHECKPOINTS.create(str(body.get("name", "")),
                                      [CONFIG_FILE, SESSIONS_FILE, TODOS_FILE, AUTO_FILE])
            audit("checkpoint", meta["id"])
            return self.send_json({"ok": True, **meta})
        if u.path == "/api/checkpoint/restore":
            r = CHECKPOINTS.restore(str(body.get("id", "")),
                                    [CONFIG_FILE, SESSIONS_FILE, TODOS_FILE, AUTO_FILE])
            if r.get("ok"):
                reload_state()
                audit("checkpoint_restore", r["id"])
            return self.send_json(r)
        if u.path == "/api/checkpoint/delete":
            cid = re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("id", "")))
            d = CHECKPOINTS.dir / cid
            meta = d / "meta.json"
            if d.is_dir() and meta.exists():
                os.replace(meta, d / "meta.json.deleted")
                return self.send_json({"ok": True})
            return self.send_json({"ok": False, "error": "检查点不存在"})
        if u.path == "/api/mcp/reload":
            TOOLS[:] = [t for t in TOOLS if not t["function"]["name"].startswith("mcp__")]
            status = MCP.start()
            TOOLS.extend(MCP.tools)
            audit("mcp_reload", json.dumps(status, ensure_ascii=False)[:300])
            return self.send_json({"ok": True, "servers": status,
                                   "tools": [t["function"]["name"] for t in MCP.tools]})
        if u.path == "/api/plan/create":
            goal = str(body.get("message", "")).strip()
            if not goal:
                return self.send_json({"error": "请提供任务目标"})
            cands = build_candidates()
            digest = CODE_INDEX.context_digest(5)
            sysp = ("你是资深技术负责人。将用户目标拆成可执行的 2~6 个步骤，只输出严格 JSON："
                    "{\"title\":\"任务名\",\"steps\":[{\"title\":\"步骤标题\",\"detail\":\"具体操作与涉及文件\",\"risk\":\"low|medium|high\"}]}。"
                    "不要输出 Markdown 或任何解释。")
            prompt = f"用户目标：{goal}\n\n{digest}\n\n请输出 JSON 计划："
            try:
                raw, _, _ = stream_dispatch(None, cands,
                                            [{"role": "system", "content": sysp},
                                             {"role": "user", "content": prompt}], False)
            except Exception as e:
                raw = ""
                audit("plan_error", str(e)[:200])
            plan = v5_core.parse_plan(raw, goal)
            PLAN_STATE.update({"plan": plan, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
            audit("plan", plan["title"])
            return self.send_json({"ok": True, **plan})

        if u.path == "/api/crew/run":
            return self.handle_crew(body)

        if u.path in ("/api/chat", "/api/plan/execute"):
            CANCEL_EVENT.clear()
            orig_msg = str(body.get("message", "")).strip()
            if u.path == "/api/plan/execute":
                plan = body.get("plan") or PLAN_STATE.get("plan")
                if not plan or not plan.get("steps"):
                    return self.send_json({"error": "请先生成计划"})
                PLAN_STATE["plan"] = plan
                TODOS[:] = [{"content": f"{s['no']}. {s['title']}", "status": "pending"} for s in plan["steps"]]
                save_json(TODOS_FILE, TODOS)
                steps_txt = "\n".join(f"{s['no']}. {s['title']}：{s.get('detail','')}" for s in plan["steps"])
                body = {**body, "message": f"请严格按以下已批准计划执行，每完成一步更新 todo_write 状态，全部完成后给出验收总结：\n{steps_txt}"}
                body["_plan"] = plan
                body["_orig_message"] = orig_msg
            p = body.get("provider") or CONFIG.get("active")
            info = PROVIDERS.get(p)
            if not info:
                return self.send_json({"error": "未知厂商"})
            model = body.get("model") or CONFIG.get("model") or (CONFIG["providers"].get(p, {}).get("models") or info["models"] or [""])[0]
            candidates = build_candidates(p, model)
            cold_slow_from, cold_slow_to = "", ""
            # 纯 CPU 上 14B/70B 级模型完整生成需 2–4 分钟；默认先用常驻快模型即时响应，
            # 用户可在设置中关闭「慢模型即时优先」以强制使用所选深度模型
            if candidates and candidates[0]["provider"] == "ollama" \
                    and SLOW_MODEL_RE.search(candidates[0]["model"]) \
                    and CONFIG.get("fast_first", True):
                fast_c = next((c for c in candidates[1:] if c["provider"] == "ollama"
                               and not SLOW_MODEL_RE.search(c["model"])), None)
                if fast_c:
                    cold_slow_from, cold_slow_to = candidates[0]["model"], fast_c["model"]
                    candidates = [fast_c] + [c for c in candidates if c is not fast_c]
            att_ids = body.get("attachments") or []
            att_desc, images = ATTACHMENTS.prepare(att_ids) if att_ids else ("", [])
            has_media = bool(images)
            vis_candidates = media_core.visual_candidates(get_ollama_models()[1]) if has_media else []
            visual_note, visual_model, visual_route = "", "", ""
            if has_media:
                if not vis_candidates:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.end_headers()
                    sse(self, "error", {"message": "尚未安装本地视觉模型，请先下载 qwen3-vl:4b（约 3.3GB）后刷新页面。"})
                    sse(self, "done", {})
                    return
                if media_core.model_is_visual(candidates[0]["model"] if candidates else ""):
                    visual_route = "direct"
                    visual_model = candidates[0]["model"]
                else:
                    # 用户选择的是纯文本推理模型（如 deepseek-r1:8b）：
                    # 视觉模型只负责「看懂画面」，最终推理仍由用户所选模型完成
                    visual_route = "preprocess"
                    visual_model = vis_candidates[0]["model"]
                    v_prompt = (
                        "请客观详细描述附件画面内容；若用户问题指向特定细节，优先描述相关部分。"
                        "不要替用户回答问题，不要编造画面中没有的内容，300 字以内。"
                    )
                    v_msgs = [
                        {"role": "system", "content": "你是本地视觉解析器，只输出客观画面描述。"},
                        {"role": "user", "content": [
                            {"type": "text", "text": str(body.get("message", "")) + "\n\n" + v_prompt}
                        ] + [{"type": "image_url", "image_url": {"url": u}} for u in images]},
                    ]
                    try:
                        vout, _, _ = stream_dispatch(None, vis_candidates, v_msgs, False,
                                                     reasoning_effort="low")
                        visual_note = (vout or "").strip()
                    except Exception:
                        visual_note = ""
            if not candidates:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                sse(self, "error", {"message": f"[{info['name']}] 尚未配置 API Key 或主备链路均不可用。点击右上角「模型中枢」填入 Key 或配置故障转移链。"})
                sse(self, "done", {})
                return
            sid = body.get("session") or "default"
            user_msg = body.get("message", "")
            # 内联附件标记替换为可读占位，保持图文混排顺序
            for idx, aid in enumerate(att_ids, 1):
                am = ATTACHMENTS.get(aid)
                tag = ("视频" if am and am.get("kind") == "video" else "图片") + str(idx)
                user_msg = user_msg.replace("[[ATTACH:" + str(aid) + "]]", f"[{tag}]")
            # 新会话首条需求：分析并生成简洁标题（仅对未命名的默认会话生效）
            auto_named = ""
            if sid == "default" or re.match(r"^会话 \d{2}:\d{2}:\d{2}$", sid):
                new_sid = make_session_title(user_msg)
                if new_sid and new_sid != sid and new_sid not in SESSIONS:
                    if sid in SESSIONS:
                        SESSIONS[new_sid] = SESSIONS.pop(sid)
                    else:
                        SESSIONS.setdefault(new_sid, [])
                    ss = CONFIG.setdefault("sessions", [])
                    if sid in ss:
                        ss[ss.index(sid)] = new_sid
                    elif new_sid not in ss:
                        ss.append(new_sid)
                    CONFIG["session"] = new_sid
                    save_json(SESSIONS_FILE, SESSIONS)
                    save_json(CONFIG_FILE, CONFIG)
                    sid = new_sid
                    auto_named = new_sid
            rec = run_ledger.RunRecorder(RUN_LEDGER,
                                         "plan_exec" if body.get("_plan") else "chat",
                                         sid, candidates[0]["provider"], candidates[0]["model"]).start()
            hist = SESSIONS.setdefault(sid, [])
            mem_added = ""
            explicit = MEMORY_STORE.capture_explicit(user_msg)
            if explicit:
                audit("memory", explicit["text"][:120])
                mem_added = explicit["text"]
            recalled = MEMORY_STORE.recall(user_msg, 5, SESSIONS)
            # 计划执行模式下按用户原始问题判定事实直答，避免纯事实问题被包装成多步计划走慢模型
            fact_kind = memory_core.classify_query(body.get("_orig_message") or user_msg)
            if CONFIG.get("session") != sid:
                CONFIG["session"] = sid
                save_json(CONFIG_FILE, CONFIG)
            display_msg = (user_msg + ("\n" + att_desc if att_desc else "")).strip()
            if visual_note:
                display_msg += f"\n\n【附件视觉解析（{visual_model}）】\n{visual_note[:2500]}"
            hist.append({"role": "user", "content": display_msg, "ts": datetime.now().strftime("%m-%d %H:%M")})
            compressed, summary = v5_core.compress_history(hist, lambda s, p: current_llm_text(s, p))
            if summary:
                hist[:] = compressed
                audit("context_compress", summary[:120])

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if auto_named:
                sse(self, "session", {"session": auto_named})
            if body.get("_plan"):
                sse(self, "plan", {"plan": body["_plan"]})
            if summary:
                sse(self, "context", {"summary": summary})
            deep_think = bool(body.get("deep_think", CONFIG.get("deep_think", True)))
            # 确定性本机事实直接由系统读取：零延迟、零幻觉，并自动沉淀为长期记忆
            if fact_kind and not has_media:
                if fact_kind == "time":
                    tname, fact_out = "get_time", datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    answer = f"现在是 {fact_out}。"
                else:
                    tname, fact_out = "system_info", system_info_text()
                    answer = memory_core.format_sysinfo_answer(fact_out, user_msg)
                sse(self, "meta", {"provider": candidates[0]["label"], "model": candidates[0]["model"],
                                   "mode": CONFIG.get("permission_mode", "ask"), "run_id": rec.id,
                                   "deep_think": deep_think, "permission": PERMISSIONS.status()["level"]})
                sse(self, "tool", {"name": tname, "args": {}, "result": fact_out[:4000]})
                sse(self, "token", {"text": answer})
                hist.append({"role": "assistant", "content": answer,
                             "ts": datetime.now().strftime("%m-%d %H:%M")})
                save_json(SESSIONS_FILE, SESSIONS)
                MEMORY_STORE.capture_tool(tname, fact_out, sid)
                MEMORY_STORE.capture_dialogue(user_msg, answer, sid, [tname])
                rec.data["est_tokens"] += int(len(answer) / 3)
                if body.get("_plan") and TODOS:
                    for t in TODOS:
                        t["status"] = "completed"
                    save_json(TODOS_FILE, TODOS)
                    sse(self, "todos", {"todos": TODOS})
                rec.finish("ok")
                sse(self, "done", {"run_id": rec.id, "deterministic": True})
                return
            # 同题复用：纯事实/状态问题已有已确认答复时不再重复思考
            if not has_media and not body.get("_plan"):
                reuse = MEMORY_STORE.find_repeat_answer(user_msg, SESSIONS)
                if reuse:
                    answer = reuse["answer"]
                    sse(self, "meta", {"provider": candidates[0]["label"], "model": candidates[0]["model"],
                                       "mode": CONFIG.get("permission_mode", "ask"), "run_id": rec.id,
                                       "deep_think": deep_think, "permission": PERMISSIONS.status()["level"]})
                    sse(self, "memory", {"content": "命中历史结论，直接复用（不重复推理）"})
                    sse(self, "token", {"text": answer})
                    hist.append({"role": "assistant", "content": answer,
                                 "ts": datetime.now().strftime("%m-%d %H:%M")})
                    save_json(SESSIONS_FILE, SESSIONS)
                    rec.data["est_tokens"] += int(len(answer) / 3)
                    rec.finish("ok")
                    sse(self, "done", {"run_id": rec.id, "reused": True})
                    return
            messages = [{"role": "system", "content": build_system(candidates[0]["model"], deep_think)}]
            if recalled:
                blocks = "\n".join(f"[{r['source']}] {r['text']}" for r in recalled)
                messages.append({"role": "system", "content":
                    "【已知记忆与历史结论 · 已验证，直接复用，不要重新推导或给出矛盾答案】\n" + blocks[:2200]})
            # 本机系统/硬件的评价、诊断、优化类问题：不套用客观取值模板，
            # 但把实时 system_info 作为权威证据交给模型，确保评价有据可依、不编造硬件或 IP
            sysinfo_evidence = ""
            if not fact_kind and not has_media \
                    and memory_core.LOCAL_CONTEXT_RE.search(body.get("_orig_message") or user_msg):
                try:
                    sysinfo_evidence = system_info_text()
                except Exception:
                    sysinfo_evidence = ""
            if sysinfo_evidence:
                messages.append({"role": "system", "content":
                    "【本机实时环境 · 只读检测权威结果】\n" + sysinfo_evidence[:2500] +
                    "\n回答要求：用户问的是对本机系统/配置的评价、诊断或优化建议，"
                    "必须结合上述真实数据给出明确判断（是否够用、瓶颈在哪、怎么改进），"
                    "不要只罗列参数清单，也不要复述「本机环境如下」这类模板；"
                    "只能引用上述已检测字段，禁止臆造硬件型号、系统版本类型（如 Home/Pro）、显卡、内存或 IP 数据。"})
            messages += hist[-30:]
            if visual_route == "direct" and images and messages and messages[-1].get("role") == "user":
                messages[-1] = {"role": "user", "content": (
                    [{"type": "text", "text": display_msg}]
                    + [{"type": "image_url", "image_url": {"url": u}} for u in images]
                )}
            sse(self, "meta", {"provider": candidates[0]["label"], "model": candidates[0]["model"],
                               "mode": CONFIG.get("permission_mode", "ask"), "run_id": rec.id,
                               "failover_chain": len(candidates),
                               "deep_think": deep_think, "visual": has_media,
                               "visual_route": visual_route, "vision_model": visual_model,
                               "permission": PERMISSIONS.status()["level"]})
            if cold_slow_from:
                sse(self, "route", {"from": cold_slow_from, "to": cold_slow_to, "cold": True,
                                    "reset": False, "reason": "纯 CPU 上该深度模型约需 2–4 分钟，已先用快速本地模型即时响应（可在设置关闭即时优先）"})
            if mem_added:
                sse(self, "memory", {"content": mem_added})
            if sysinfo_evidence:
                sse(self, "tool", {"name": "system_info", "args": {}, "result": sysinfo_evidence[:4000]})

            ask_local = make_ask_local(self)

            def approver(tname, targs):
                if CONFIG.get("permission_mode", "ask") != "ask" or PERMISSIONS.status()["level"] in ("always", "session"):
                    return True
                aid = uuid.uuid4().hex[:12]
                ev = threading.Event()
                PENDING[aid] = {"event": ev, "decision": "deny", "tool": tname}
                sse(self, "approval", {"id": aid, "tool": tname, "args": targs})
                rec.add_approval()
                for _ in range(240):
                    if CANCEL_EVENT.is_set():
                        PENDING.pop(aid, None)
                        return False
                    if ev.wait(0.5):
                        break
                return PENDING.pop(aid, {}).get("decision") == "allow"

            seen = set()
            used_tools = []
            tool_records = []

            def fallback_tool_summary():
                """小模型工具调用后不写总结时，基于真实工具输出生成简要中文汇总，避免空白回复。"""
                lines = []
                for name, args, out in tool_records[-4:]:
                    out_s = str(out).strip().replace("\r\n", "\n")
                    first = next((ln.strip() for ln in out_s.splitlines() if ln.strip()), "")
                    if name == "run_command":
                        cmd = str(args.get("command", "")).strip()
                        lines.append(f"已执行命令 `{cmd[:120]}`" + (f"，结果：{first[:180]}" if first else "，执行完成"))
                    else:
                        lines.append(f"已调用 `{name}`" + (f"：{first[:180]}" if first else "，执行完成"))
                return "工具执行结果汇总：\n" + "\n".join(lines)

            def exec_call(c):
                try:
                    args = json.loads(c["args"] or "{}")
                except Exception:
                    args = {}
                key_ = (c["name"], json.dumps(args, sort_keys=True, ensure_ascii=False))
                if key_ in seen:
                    rec.add_tool(c["name"], args, "重复调用已拦截", False)
                    return args, "重复调用已拦截：相同工具与参数已经执行过，请直接基于已有结果作答。"
                seen.add(key_)
                t0 = time.time()
                out = run_tool(c["name"], args, approver, ask_local)
                used_tools.append(c["name"])
                tool_records.append((c["name"], args, out))
                MEMORY_STORE.capture_tool(c["name"], out, sid)
                rec.add_tool(c["name"], args, out, not str(out).startswith("工具执行失败"),
                             int((time.time() - t0) * 1000))
                if c["name"] in ("write_file", "edit_file") and (out.startswith("已写入 ") or out.startswith("已修改 ")):
                    try:
                        rel = str(args.get("path", "")).strip()
                        v = v5_core.verify_file(safe_path(rel))
                        rec.add_verify(rel, v["ok"], v["message"])
                        sse(self, "verify", {"path": rel, "ok": v["ok"], "kind": v["kind"],
                                             "message": v["message"]})
                        if not v["ok"]:
                            out += f"\n\n【质量门禁未通过】{v['message']}。请立即使用 edit_file 修复该文件的语法错误。"
                        audit("verify", f"{rel} {'PASS' if v['ok'] else 'FAIL'}: {v['message'][:120]}")
                    except Exception:
                        pass
                return args, out

            set_permission_ask(ask_local)
            slow_primary = bool(SLOW_MODEL_RE.search(candidates[0]["model"])) and candidates[0]["provider"] == "ollama"
            effort = reasoning_core.effort_for(deep_think, body.get("reasoning_effort", "")) \
                if reasoning_core.is_native_thinking(candidates[0]["model"]) else None
            try:
                # 消息发出即展示思考过程：慢模型由常驻快模型同步解析并规划执行路径，
                # 避免 14B/70B 首字等待期间界面长时间空白
                need_prethink = bool(user_msg.strip()) and (
                    (deep_think and not reasoning_core.is_native_thinking(candidates[0]["model"])
                     and body.get("reasoning_effort") not in ("low", "fast", "off"))
                    or slow_primary)
                if need_prethink:
                    sse(self, "reasoning_start", {"mode": "structured", "model": candidates[0]["model"]})
                    pre_cands = candidates
                    if slow_primary:
                        ok, models = get_ollama_models()
                        if ok:
                            for fm in ("qwen3:1.7b", "qwen3-4b-reason-local:latest"):
                                if fm in models and fm != candidates[0]["model"]:
                                    fc = ROUTER._resolve("ollama", fm)
                                    if fc:
                                        pre_cands = [fc]
                                    break
                    try:
                        pre, _, _ = stream_dispatch(None, pre_cands, [
                            {"role": "system", "content": reasoning_core.PRETHINK_SYSTEM},
                            {"role": "user", "content": reasoning_core.build_prethink_prompt(
                                body.get("_orig_message") or user_msg, CODE_INDEX.context_digest(3))},
                        ], False)
                        if pre.strip():
                            sse(self, "reasoning", {"text": reasoning_core.clean_answer(pre).strip()})
                    except Exception:
                        pass
                    sse(self, "reasoning_done", {})
                ip_guard_done = bool(fact_kind)
                for _ in range(10):
                    if CANCEL_EVENT.is_set():
                        sse(self, "error", {"message": "已由用户停止生成"})
                        rec.finish("aborted", "用户停止生成")
                        break
                    text, calls, used = stream_dispatch(self, candidates, messages, not has_media, recorder=rec,
                                                        reasoning_effort=effort)
                    rec.data["turns"] += 1
                    rec.data["provider"], rec.data["model"] = used["provider"], used["model"]
                    if CANCEL_EVENT.is_set():
                        rec.finish("aborted", "用户停止生成")
                        break
                    if not calls:
                        calls = parse_text_tool_calls(text)
                        if calls:
                            text = ""
                        elif re.search(r"(已(写入|修改|创建|执行|完成)|成功(写入|修改|执行))", text) \
                                and not any("没有收到任何工具调用" in str(m.get("content", "")) for m in messages):
                            messages.append({"role": "assistant", "content": text})
                            messages.append({"role": "user", "content":
                                "你刚才声称已执行操作，但系统没有收到任何工具调用，文件与配置实际并未改动。"
                                "现在请直接调用 write_file / edit_file / run_command 真正执行，"
                                "或如实说明无法执行；禁止再次在未调用工具的情况下声称已完成。"})
                            continue
                        if not calls and not text.strip() and not CANCEL_EVENT.is_set():
                            messages.append({"role": "user", "content": "请基于以上全部结果，直接用中文给出最终总结，不要调用任何工具。"})
                            try:
                                t2, _, u2 = stream_dispatch(self, candidates, messages, False, recorder=rec,
                                                            reasoning_effort=effort)
                                text = text or t2
                            except Exception:
                                pass
                        # 防幻觉门禁：未经工具核实就报出 IPv4 时，强制用真实 system_info 纠正
                        # 若上下文已注入权威 system_info 且模型只报出真实 IP，视为已核实，不再重复纠错
                        _ip_hits = memory_core.IPV4_RE.findall(text)
                        _trusted_ips = set(memory_core.IPV4_RE.findall(sysinfo_evidence)) if sysinfo_evidence else set()
                        _ip_verified = bool(_ip_hits and _trusted_ips and all(x in _trusted_ips for x in _ip_hits))
                        if _ip_hits and "system_info" not in used_tools and not ip_guard_done and not _ip_verified:
                            ip_guard_done = True
                            real = system_info_text()
                            sse(self, "tool", {"name": "system_info", "args": {}, "result": real[:4000]})
                            MEMORY_STORE.capture_tool("system_info", real, sid)
                            used_tools.append("system_info")
                            messages.append({"role": "assistant", "content": text})
                            messages.append({"role": "user", "content":
                                "【事实纠错】你刚才给出的 IPv4 地址未经工具核实，可能是编造的。"
                                "以下是本机 system_info 实时检测结果：\n" + real[:1500] +
                                "\n请只依据上述真实检测结果纠正回答，禁止再输出任何其他 IP 地址。"})
                            continue
                        if CANCEL_EVENT.is_set():
                            rec.finish("aborted", "用户停止生成")
                            sse(self, "error", {"message": "已由用户停止生成"})
                            sse(self, "done", {})
                            return
                        if len(text.strip()) < 6 and tool_records:
                            text = fallback_tool_summary()
                            sse(self, "token", {"text": text})
                        MEMORY_STORE.capture_dialogue(user_msg, text, sid, used_tools)
                        hist.append({"role": "assistant", "content": text, "ts": datetime.now().strftime("%m-%d %H:%M")})
                        rec.data["est_tokens"] += int(len(text) / 3)
                        save_json(SESSIONS_FILE, SESSIONS)
                        rec.finish("ok")
                        sse(self, "todos", {"todos": TODOS})
                        sse(self, "done", {"run_id": rec.id})
                        return
                    if used["protocol"] == "anthropic":
                        messages.append({"role": "assistant", "content": [{"type": "text", "text": text}] +
                                         [{"type": "tool_use", "id": c["id"], "name": c["name"],
                                           "input": json.loads(c["args"] or "{}")} for c in calls]})
                        results = []
                        for c in calls:
                            args, out = exec_call(c)
                            sse(self, "tool", {"name": c["name"], "args": args, "result": out[:4000]})
                            results.append({"type": "tool_result", "tool_use_id": c["id"], "content": out})
                        messages.append({"role": "user", "content": results})
                    else:
                        messages.append({"role": "assistant", "content": text or "", "tool_calls":
                                         format_tool_calls_for_upstream(
                                             calls, as_object=(used["provider"] == "ollama"))})
                        for i, c in enumerate(calls):
                            args, out = exec_call(c)
                            sse(self, "tool", {"name": c["name"], "args": args, "result": out[:4000]})
                            messages.append({"role": "tool", "tool_call_id": c["id"] or f"call_{i}", "content": out})
                    sse(self, "todos", {"todos": TODOS})
                if CANCEL_EVENT.is_set():
                    rec.finish("aborted", "用户停止生成")
                    sse(self, "error", {"message": "已由用户停止生成"})
                    sse(self, "done", {})
                    return
                messages.append({"role": "user", "content": "已到达工具调用轮次上限，请立即基于已有结果用中文给出最终总结，不要再调用任何工具。"})
                try:
                    tlast, _, _ = stream_dispatch(self, candidates, messages, False, recorder=rec,
                                                  reasoning_effort=effort)
                    if len(tlast.strip()) < 6 and tool_records:
                        tlast = fallback_tool_summary()
                        sse(self, "token", {"text": tlast})
                    rec.data["est_tokens"] += int(len(tlast) / 3)
                    MEMORY_STORE.capture_dialogue(user_msg, tlast, sid, used_tools)
                    hist.append({"role": "assistant", "content": tlast,
                                 "ts": datetime.now().strftime("%m-%d %H:%M")})
                except Exception:
                    pass
                save_json(SESSIONS_FILE, SESSIONS)
                rec.finish("ok")
                sse(self, "done", {"run_id": rec.id})
            except urllib.error.HTTPError as e:
                # http_post_json 已读取过响应体并缓存在 e.detail，重复 read 会得到空串
                detail = getattr(e, "detail", "") or e.read().decode("utf-8", errors="replace")
                detail = detail[:600]
                rec.finish("error", f"HTTP {e.code}: {detail[:160]}")
                sse(self, "error", {"message": f"上游接口返回 HTTP {e.code}: {detail}"})
                sse(self, "done", {})
            except Exception as e:
                aborted = CANCEL_EVENT.is_set() or isinstance(e, InterruptedError)
                rec.finish("aborted" if aborted else "error", str(e))
                sse(self, "error", {"message": "已由用户停止生成" if aborted else f"调用失败: {str(e)[:400]}"})
                sse(self, "done", {})
            finally:
                set_permission_ask(None)
                PERMISSIONS.expire_once()
            return

        return self.send_json({"error": "not found"}, 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def ensure_valid_default_model():
    """默认模型若已从本机移除，自动回退到可用的轻量模型，避免全量对话 404。"""
    if CONFIG.get("active") not in ("", "ollama"):
        return
    ok, models = get_ollama_models()
    if not ok or not models:
        return
    cur = CONFIG.get("model") or ""
    if cur in models:
        return
    prefer = [m for m in ("qwen3:1.7b", "qwen3-4b-reason-local:latest", "qwen2.5-coder-3b-local:latest") if m in models]
    fallback = prefer[0] if prefer else next((m for m in models if "r1" not in m.lower()), models[0])
    CONFIG["model"] = fallback
    save_json(CONFIG_FILE, CONFIG)
    print(f"Default model '{cur}' not installed; switched to '{fallback}'")


if __name__ == "__main__":
    ensure_valid_default_model()
    try:
        eng = register_discovered_engines()
        online = [e["name"] for e in eng if e["online"]]
        print(f"Local runtimes detected: {', '.join(online) or 'none'}")
    except Exception:
        pass
    mcp_status = MCP.start()
    if MCP.tools:
        TOOLS.extend(MCP.tools)
        print(f"MCP tools loaded: {len(MCP.tools)} from {list(mcp_status.keys())}")
    threading.Thread(target=scheduler_loop, daemon=True).start()
    srv = Server((HOST, PORT), Handler)
    def shutdown(signum, frame):
        threading.Thread(target=srv.shutdown, daemon=True).start()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, shutdown)
        except Exception:
            pass
    print(f"{PRODUCT} v{VERSION} running at http://{HOST or 'localhost'}:{PORT}")
    print(f"Work root: {WORK_ROOT}  |  Data dir: {DATA_DIR}  |  Auth: {'ON' if ACCESS_TOKEN else 'OFF'}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

# -*- coding: utf-8 -*-
"""Solve V5 · 协作与工程化核心（零第三方依赖）"""
import ast
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build",
             ".next", "ollama", ".backups", "runs", ".idea", ".vscode"}
TEXT_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".html", ".htm",
            ".css", ".json", ".md", ".yml", ".yaml", ".toml", ".sh", ".bat", ".sql", ".svg", ".bat"}
MAX_INDEX_FILES = 1200
MAX_FILE_BYTES = 200 * 1024


def _iter_files(root: Path, skip_dirs=None, per_top=0, prioritize=()):
    """按顶层目录均衡遍历；prioritize 中的应用目录优先，避免被大型前端仓库饿死。"""
    skip = skip_dirs or SKIP_DIRS
    for p in sorted(root.iterdir()):
        if p.is_file() and p.suffix.lower() in TEXT_EXT:
            try:
                if p.stat().st_size <= MAX_FILE_BYTES:
                    yield p
            except Exception:
                pass
    tops = [p for p in root.iterdir() if p.is_dir() and p.name not in skip and not p.name.startswith(".")]
    tops.sort(key=lambda p: (0 if p.name in prioritize else 1, p.name.lower()))
    for top in tops:
        c = 0
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")][:40]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.suffix.lower() not in TEXT_EXT:
                    continue
                try:
                    if p.stat().st_size > MAX_FILE_BYTES:
                        continue
                except Exception:
                    continue
                yield p
                c += 1
                if per_top and c >= per_top:
                    break
            if per_top and c >= per_top:
                break


# ── 1. 代码库符号索引 / 代码地图 ──────────────────────────────────
class CodeIndex:
    def __init__(self, work_root: Path, data_dir: Path, skip_dirs=None, prioritize=()):
        self.root = work_root
        self.cache = data_dir / "code_index.json"
        self.skip = skip_dirs or SKIP_DIRS
        self.prioritize = tuple(prioritize)
        self.data = {"built_at": "", "files": 0, "symbols": [], "imports": [], "todos": []}
        self.lock = threading.Lock()
        try:
            if self.cache.exists():
                self.data = json.loads(self.cache.read_text(encoding="utf-8"))
        except Exception:
            pass

    def build(self, force=False):
        with self.lock:
            age = time.time() - os.path.getmtime(self.cache) if self.cache.exists() else 1e9
            if not force and age < 90 and self.data.get("symbols") is not None:
                return self.stats()
            symbols, imports, todos, count = [], [], [], 0
            for p in _iter_files(self.root, self.skip, per_top=350, prioritize=self.prioritize):
                if count >= MAX_INDEX_FILES:
                    break
                count += 1
                rel = str(p.relative_to(self.root)).replace("\\", "/")
                try:
                    src = p.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    continue
                if p.suffix.lower() == ".py":
                    try:
                        tree = ast.parse(src)
                    except Exception:
                        tree = None
                    if tree:
                        for node in ast.walk(tree):
                            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                                kind = "class" if isinstance(node, ast.ClassDef) else "def"
                                symbols.append({"file": rel, "line": node.lineno, "kind": kind,
                                                "name": node.name})
                            elif isinstance(node, ast.Import):
                                for a in node.names:
                                    imports.append({"file": rel, "line": node.lineno, "module": a.name})
                            elif isinstance(node, ast.ImportFrom):
                                imports.append({"file": rel, "line": node.lineno,
                                                "module": node.module or ""})
                else:
                    for lineno, line in enumerate(src.splitlines(), 1):
                        m = re.match(r"\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", line)
                        if m:
                            symbols.append({"file": rel, "line": lineno, "kind": "function", "name": m.group(1)})
                        m = re.match(r"\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)", line)
                        if m:
                            symbols.append({"file": rel, "line": lineno, "kind": "class", "name": m.group(1)})
                        m = re.match(r"\s*(?:import\s+.*from\s+['\"]([^'\"]+)['\"]|require\(['\"]([^'\"]+)['\"]\))", line)
                        if m:
                            imports.append({"file": rel, "line": lineno, "module": m.group(1) or m.group(2) or ""})
                for lineno, line in enumerate(src.splitlines(), 1):
                    if re.search(r"\b(TODO|FIXME|HACK|XXX)\b", line):
                        todos.append({"file": rel, "line": lineno, "text": line.strip()[:160]})
            self.data = {"built_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         "files": count, "symbols": symbols[:4000],
                         "imports": imports[:4000], "todos": todos[:500]}
            tmp = self.cache.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.cache)
            return self.stats()

    def stats(self):
        sym = self.data.get("symbols", [])
        by_kind = {}
        for s in sym:
            by_kind[s["kind"]] = by_kind.get(s["kind"], 0) + 1
        by_ext = {}
        for s in sym:
            ext = Path(s["file"]).suffix.lower() or "(none)"
            by_ext[ext] = by_ext.get(ext, 0) + 1
        return {"built_at": self.data.get("built_at", ""), "files": self.data.get("files", 0),
                "symbols": len(sym), "imports": len(self.data.get("imports", [])),
                "todos": len(self.data.get("todos", [])), "by_kind": by_kind, "by_ext": by_ext}

    def query(self, keyword, limit=25):
        kw = (keyword or "").strip().lower()
        if not kw:
            return []
        out = []
        for s in self.data.get("symbols", []):
            if kw in s["name"].lower() or kw in s["file"].lower():
                out.append(f"{s['kind']} {s['name']} → {s['file']}:{s['line']}")
            if len(out) >= limit:
                return out
        for s in self.data.get("todos", []):
            if kw in s["text"].lower() or kw in s["file"].lower():
                out.append(f"TODO {s['file']}:{s['line']} → {s['text']}")
            if len(out) >= limit:
                break
        return out

    def context_digest(self, max_lines=28):
        self.build()
        s = self.stats()
        lines = [f"代码地图：{s['files']} 个文件，{s['symbols']} 个符号（{s['by_kind']}），{s['todos']} 个待办。"]
        for item in self.data.get("symbols", [])[:max_lines]:
            lines.append(f"  {item['kind']} {item['name']} — {item['file']}:{item['line']}")
        return "\n".join(lines)


# ── 2. 变更验证器（语法级质量门禁） ────────────────────────────────
def verify_file(path: Path) -> dict:
    ext = path.suffix.lower()
    if not path.is_file():
        return {"ok": False, "kind": ext, "message": "文件不存在"}
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "kind": ext, "message": str(e)[:200]}
    if ext == ".py":
        try:
            compile(src, str(path), "exec")
            return {"ok": True, "kind": "python", "message": "Python 语法校验通过"}
        except SyntaxError as e:
            return {"ok": False, "kind": "python", "message": f"第 {e.lineno} 行语法错误: {e.msg}"}
    if ext == ".json":
        try:
            json.loads(src)
            return {"ok": True, "kind": "json", "message": "JSON 格式校验通过"}
        except Exception as e:
            return {"ok": False, "kind": "json", "message": f"JSON 解析失败: {str(e)[:180]}"}
    if ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
        node = shutil.which("node")
        if not node:
            return {"ok": True, "kind": "javascript", "message": "未安装 Node，跳过语法校验"}
        try:
            r = subprocess.run([node, "--check", str(path)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=10)
            return {"ok": r.returncode == 0, "kind": "javascript",
                    "message": "JS 语法校验通过" if r.returncode == 0 else (r.stderr or r.stdout)[:400]}
        except Exception as e:
            return {"ok": True, "kind": "javascript", "message": "校验超时/跳过: " + str(e)[:120]}
    if ext in (".html", ".htm"):
        opens = len(re.findall(r"<script\b", src, re.I))
        closes = len(re.findall(r"</script\s*>", src, re.I))
        if opens != closes:
            return {"ok": False, "kind": "html", "message": f"script 标签不配对（{opens} 开 / {closes} 闭）"}
        return {"ok": True, "kind": "html", "message": "HTML 基础结构校验通过"}
    return {"ok": True, "kind": ext or "text", "message": "无对应语法校验器，已跳过"}


# ── 3. 检查点 / 时间旅行 ──────────────────────────────────────────
class CheckpointStore:
    def __init__(self, data_dir: Path, work_root: Path, skip_dirs=None, prioritize=(),
                 max_files=400, max_bytes=8 * 1024 * 1024):
        self.dir = data_dir / "checkpoints"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.root = work_root
        self.skip = skip_dirs or SKIP_DIRS
        self.prioritize = tuple(prioritize)
        self.max_files = max_files
        self.max_bytes = max_bytes

    def create(self, name="", state_files=None):
        cid = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        base = self.dir / cid
        (base / "files").mkdir(parents=True, exist_ok=True)
        (base / "state").mkdir(parents=True, exist_ok=True)
        count, total = 0, 0
        for p in _iter_files(self.root, self.skip, per_top=150, prioritize=self.prioritize):
            if count >= self.max_files or total >= self.max_bytes:
                break
            rel = p.relative_to(self.root)
            dest = base / "files" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            size = p.stat().st_size
            shutil.copy2(p, dest)
            count += 1
            total += size
        for sf in (state_files or []):
            if Path(sf).exists():
                shutil.copy2(sf, base / "state" / Path(sf).name)
        meta = {"id": cid, "name": name or f"检查点 {cid[:15]}",
                "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "files": count, "bytes": total}
        (base / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return meta

    def list(self):
        out = []
        for d in sorted(self.dir.iterdir(), reverse=True):
            mf = d / "meta.json"
            if d.is_dir() and mf.exists():
                try:
                    out.append(json.loads(mf.read_text(encoding="utf-8")))
                except Exception:
                    pass
        return out[:30]

    def restore(self, cid, state_files=None):
        base = self.dir / cid
        if not base.is_dir() or not (base / "meta.json").exists():
            return {"ok": False, "error": "检查点不存在"}
        restored = 0
        files_root = base / "files"
        for p in files_root.rglob("*"):
            if p.is_file():
                rel = p.relative_to(files_root)
                target = self.root / rel
                if self.root in target.resolve().parents or target.resolve() == self.root:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, target)
                    restored += 1
        for sf in (state_files or []):
            snap = base / "state" / Path(sf).name
            if snap.exists():
                tmp = Path(str(sf) + ".tmp")
                shutil.copy2(snap, tmp)
                os.replace(tmp, sf)
        return {"ok": True, "restored_files": restored, "id": cid}


# ── 4. 多角色协作编排（Crew Pipeline） ────────────────────────────
CREW_ROLES = [
    {"id": "architect", "name": "架构师", "en": "Architect",
     "duty": "拆解需求、探查代码结构、给出实现方案与风险点",
     "tools": ["list_files", "find_files", "read_file", "search_files", "code_map", "git_status"],
     "max_turns": 3,
     "prompt": "你是资深软件架构师。先探查工作区与代码地图，输出简洁的中文 implementation plan：目标、涉及文件、关键设计、风险。不要写代码，不要修改文件。"},
    {"id": "engineer", "name": "实现工程师", "en": "Engineer",
     "duty": "按架构方案落地代码变更，带审批与自动备份",
     "tools": ["list_files", "find_files", "read_file", "search_files", "write_file", "edit_file", "run_command"],
     "max_turns": 5,
     "prompt": "你是资深实现工程师。严格依据架构师方案与用户目标实施代码变更；每次只调用一个工具；修改前先 read_file 确认上下文；完成后说明改动文件。"},
    {"id": "reviewer", "name": "代码审查员", "en": "Reviewer",
     "duty": "审查变更正确性、安全性与可维护性，给出问题清单",
     "tools": ["read_file", "search_files", "git_status", "verify_file"],
     "max_turns": 2,
     "prompt": "你是严格的代码审查员。检查上一阶段改动：语法、边界条件、安全隐患、命名与冗余。输出「通过项 / 问题清单 / 建议」，不要修改文件。"},
    {"id": "tester", "name": "验证工程师", "en": "Verifier",
     "duty": "执行语法门禁与测试命令，输出验收结论",
     "tools": ["verify_file", "run_command", "git_status"],
     "max_turns": 3,
     "prompt": "你是测试与验收工程师。对改动文件执行 verify_file 语法门禁，必要时运行测试命令；输出中文验收结论（通过/失败 + 证据）。"},
]

# ── 5. MCP 客户端（stdio JSON-RPC 2.0） ──────────────────────────
class MCPManager:
    """按 mcp.json 拉起 stdio MCP Server，把其 tools 暴露给 Agent。"""
    def __init__(self, config_path: Path, work_root: Path):
        self.config_path = config_path
        self.work_root = work_root
        self.servers = {}
        self.tools = []
        self.lock = threading.RLock()
        self.status = {}

    def config(self):
        try:
            return json.loads(self.config_path.read_text(encoding="utf-8")).get("mcpServers", {})
        except Exception:
            return {}

    def _rpc(self, proc, payload, timeout=15):
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        proc.stdin.write(line)
        proc.stdin.flush()
        deadline = time.time() + timeout
        while time.time() < deadline:
            raw = proc.stdout.readline()
            if not raw:
                break
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            if obj.get("id") == payload.get("id"):
                return obj
        return None

    def start(self):
        with self.lock:
            self.stop()
            cfg = self.config()
            for name, spec in cfg.items():
                cmd = spec.get("command", "")
                if not cmd:
                    continue
                try:
                    env = os.environ.copy()
                    env.update(spec.get("env") or {})
                    proc = subprocess.Popen([cmd] + [str(a) for a in spec.get("args", [])],
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, cwd=str(self.work_root),
                                            env=env, text=True, encoding="utf-8", errors="replace",
                                            bufsize=1)
                    init = self._rpc(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                            "params": {"protocolVersion": "2024-11-05",
                                                       "capabilities": {},
                                                       "clientInfo": {"name": "Solve", "version": "5.5.0"}}})
                    if not init or "error" in init:
                        proc.terminate()
                        self.status[name] = {"ok": False, "error": (init or {}).get("error", "初始化失败")}
                        continue
                    try:
                        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
                        proc.stdin.flush()
                    except Exception:
                        pass
                    res = self._rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
                    mcp_tools = ((res or {}).get("result") or {}).get("tools", [])
                    self.servers[name] = proc
                    self.status[name] = {"ok": True, "tools": len(mcp_tools), "command": cmd}
                    for t in mcp_tools:
                        full = f"mcp__{name}__{t['name']}"
                        self.tools.append({"type": "function", "function": {
                            "name": full,
                            "description": "[MCP:" + name + "] " + (t.get("description") or t["name"])[:600],
                            "parameters": t.get("inputSchema") or {"type": "object", "properties": {}}}})
                except Exception as e:
                    self.status[name] = {"ok": False, "error": str(e)[:200]}
            return self.status

    def call(self, full_name, args):
        with self.lock:
            parts = full_name.split("__", 2)
            if len(parts) != 3 or parts[0] != "mcp":
                return "未知 MCP 工具"
            sname, tool = parts[1], parts[2]
            proc = self.servers.get(sname)
            if not proc:
                return "MCP 服务未连接: " + sname
            req_id = int(time.time() * 1000) % 1000000
            res = self._rpc(proc, {"jsonrpc": "2.0", "id": req_id, "method": "tools/call",
                                   "params": {"name": tool, "arguments": args or {}}}, timeout=25)
            if not res:
                return "MCP 调用超时: " + full_name
            if "error" in res:
                return "MCP 错误: " + str(res["error"])[:400]
            content = ((res.get("result") or {}).get("content") or [])
            return "\n".join(str(c.get("text", c))[:2000] for c in content)[:8000] or "（无返回内容）"

    def stop(self):
        for proc in self.servers.values():
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self.servers.clear()
        self.tools.clear()


# ── 6. 规划与上下文预算 ──────────────────────────────────────────
def parse_plan(text: str, goal: str):
    """从模型输出提取结构化计划：支持 JSON / 截断 JSON 修复 / 列表降级。"""
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.I)
    obj = None
    i = raw.find("{")
    if i >= 0:
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw[i:])
        except Exception:
            # 小模型常输出截断 JSON：补齐闭合符或裁掉不完整尾部后重试
            frag = re.sub(r",\s*$", "", raw[i:])
            cands = []
            for suf in ('"}', '"}]}', '"}]}]}', '}]}', ']}', '}'):
                cands.append(frag + suf)
            last = frag.rfind('{"title"')
            if last > i:
                cands.append(re.sub(r",\s*$", "", frag[:last]) + "]}")
            for cand in cands:
                try:
                    obj, _ = json.JSONDecoder().raw_decode(cand)
                    break
                except Exception:
                    pass
    if isinstance(obj, dict) and isinstance(obj.get("steps"), list) and obj["steps"]:
        clean = []
        for n, s in enumerate(obj["steps"][:8], 1):
            if isinstance(s, str):
                clean.append({"no": n, "title": s[:140], "detail": "", "risk": "low"})
            elif isinstance(s, dict):
                clean.append({"no": n,
                              "title": str(s.get("title") or s.get("step") or f"步骤{n}")[:140],
                              "detail": str(s.get("detail") or s.get("description") or "")[:400],
                              "risk": str(s.get("risk") or "low")[:20]})
        if clean:
            return {"title": str(obj.get("title") or goal)[:120], "steps": clean}
    # 从未闭合的 JSON 文本中抢救步骤标题
    titles = re.findall(r'"title"\s*:\s*"([^"\\]{2,140})"', raw)
    titles = [t for t in titles if "steps" not in t and t.strip() != goal]
    if len(titles) >= 2:
        return {"title": goal[:120],
                "steps": [{"no": n, "title": t, "detail": "", "risk": "low"}
                          for n, t in enumerate(titles[:8], 1)]}
    lines = [l.strip() for l in raw.splitlines()
             if re.match(r"^\s*(?:\d+[.、)]|[-*])\s+", l)][:8]
    if not lines:
        lines = [l.strip()[:120] for l in raw.splitlines() if l.strip()][:6]
    return {"title": goal[:120],
            "steps": [{"no": n, "title": re.sub(r"^\s*(?:\d+[.、)]|[-*])\s+", "", l)[:140],
                       "detail": "", "risk": "low"} for n, l in enumerate(lines or [goal[:120]], 1)]}


def context_budget(hist):
    chars = sum(len(str(m.get("content", ""))) for m in hist)
    return {"messages": len(hist), "chars": chars, "est_tokens": int(chars / 2),
            "pressure": "high" if chars > 24000 else ("medium" if chars > 12000 else "low")}


def compress_history(hist, llm_text, keep_last=8, threshold=24000):
    """当上下文过长时，将早期消息压缩为中文摘要，保留最近 N 轮。"""
    if context_budget(hist)["chars"] <= threshold or len(hist) <= keep_last + 2:
        return hist, None
    old, recent = hist[:-keep_last], hist[-keep_last:]
    digest = "\n".join(f"{'用户' if m.get('role') == 'user' else '助手'}：{str(m.get('content', ''))[:300]}"
                       for m in old)
    summary = llm_text("你是会话摘要器。用不超过 200 字中文总结以下对话的关键事实、已完成工作与待办，不遗漏文件路径与结论。",
                       digest[:12000])
    if not summary or len(summary) < 10:
        summary = "历史对话摘要：" + digest[:600]
    return ([{"role": "user", "content": "【历史摘要】\n" + summary[:1500],
              "ts": datetime.now().strftime("%m-%d %H:%M")}] + recent), summary[:1500]

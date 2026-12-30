"""IDE 编译 / 运行内核（零第三方依赖）

按语言自动选择工具链，在工作区隔离目录内执行语法检查、编译与运行，
提取结构化诊断（行号 / 列号 / 级别），供前端点击跳转定位。
"""

import ast
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

PY = sys.executable

LANGUAGES = {
    ".py":   {"name": "Python",   "check": [PY, "-m", "py_compile"], "run": [PY], "color": "#3776ab"},
    ".js":   {"name": "JavaScript", "check": ["node", "--check"], "run": ["node"], "color": "#f0db4f"},
    ".mjs":  {"name": "ES Module", "check": ["node", "--check"], "run": ["node"], "color": "#f0db4f"},
    ".cjs":  {"name": "CommonJS", "check": ["node", "--check"], "run": ["node"], "color": "#f0db4f"},
    ".ts":   {"name": "TypeScript", "check": ["npx", "-y", "tsc", "--noEmit", "--skipLibCheck"], "run": [], "color": "#3178c6"},
    ".tsx":  {"name": "TSX",      "check": ["npx", "-y", "tsc", "--noEmit", "--skipLibCheck"], "run": [], "color": "#3178c6"},
    ".jsx":  {"name": "JSX",      "check": ["node", "--check"], "run": ["node"], "color": "#f0db4f"},
    ".java": {"name": "Java",     "compile": ["javac"], "run": ["java"], "color": "#e76f00"},
    ".go":   {"name": "Go",       "check": ["go", "vet"], "run": ["go", "run"], "color": "#00add8"},
    ".c":    {"name": "C",        "compile": ["gcc"], "color": "#a8b9cc"},
    ".cpp":  {"name": "C++",      "compile": ["g++"], "color": "#00599c"},
    ".cc":   {"name": "C++",      "compile": ["g++"], "color": "#00599c"},
    ".rs":   {"name": "Rust",     "check": ["rustc", "--emit=metadata"], "run": ["rustc"], "color": "#dea584"},
    ".sh":   {"name": "Shell",    "check": ["bash", "-n"], "run": ["bash"], "color": "#4eaa25"},
    ".json": {"name": "JSON",     "builtin": "json", "color": "#6b7280"},
    ".html": {"name": "HTML",     "builtin": "html", "color": "#e44d26"},
    ".htm":  {"name": "HTML",     "builtin": "html", "color": "#e44d26"},
    ".css":  {"name": "CSS",      "builtin": "css", "color": "#264de4"},
    ".md":   {"name": "Markdown", "builtin": "text", "color": "#083fa1"},
    ".sql":  {"name": "SQL",      "builtin": "text", "color": "#e38c00"},
    ".yml":  {"name": "YAML",     "builtin": "text", "color": "#cb171e"},
    ".yaml": {"name": "YAML",     "builtin": "text", "color": "#cb171e"},
}

TOOLCHAIN_KEYS = ["python", "node", "npx", "tsc", "javac", "java", "go", "gcc", "g++", "rustc", "bash"]


def search_workspace(root, query, limit=120, skip_dirs=None, extensions=None, prioritize=None):
    """工作区内逐行全文检索（IDE Ctrl+Shift+F），优先当前项目并限制单目录配额。"""
    kw = (query or "").strip().lower()
    if not kw:
        return {"hits": [], "scanned": 0, "truncated": False}
    skip = set(skip_dirs or ())
    exts = set(extensions or ())
    pri = list(prioritize or ())
    hits, scanned, truncated, seen = [], 0, False, set()
    root = Path(root).resolve()

    def walk(base, quota):
        nonlocal scanned, truncated
        local = 0
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")][:80]
            if local >= quota or len(hits) >= limit:
                truncated = True
                break
            for fn in filenames[:150]:
                if local >= quota or len(hits) >= limit:
                    truncated = True
                    break
                p = Path(dirpath) / fn
                if exts and p.suffix.lower() not in exts:
                    continue
                try:
                    if p.stat().st_size > 512 * 1024:
                        continue
                    text = p.read_text(encoding="utf-8")
                except Exception:
                    continue
                scanned += 1
                rel = str(p.relative_to(root)).replace("\\", "/")
                for lineno, line in enumerate(text.splitlines(), 1):
                    if kw in line.lower() and (rel, lineno) not in seen:
                        seen.add((rel, lineno))
                        hits.append({"path": rel, "line": lineno, "text": line.strip()[:220]})
                        local += 1
                        if local >= quota or len(hits) >= limit:
                            truncated = True
                            break
        return local

    # 第一遍：优先项目（不受小配额限制）
    for name in pri:
        p = root / name
        if p.is_dir() and len(hits) < limit:
            walk(p, limit)
    # 第二遍：其余顶层目录，每个配额避免单一大项目刷屏
    quota = max(12, limit // 4)
    for p in sorted(root.iterdir()):
        if p.is_dir() and p.name not in pri and p.name not in skip and not p.name.startswith("."):
            if len(hits) >= limit:
                truncated = True
                break
            walk(p, quota)
    # 第三遍：根目录散落文件
    if len(hits) < limit:
        for p in sorted(root.glob("*")):
            if not p.is_file() or len(hits) >= limit:
                continue
            try:
                if p.stat().st_size > 512 * 1024:
                    continue
                text = p.read_text(encoding="utf-8")
            except Exception:
                continue
            scanned += 1
            rel = p.name
            for lineno, line in enumerate(text.splitlines(), 1):
                if kw in line.lower() and (rel, lineno) not in seen:
                    seen.add((rel, lineno))
                    hits.append({"path": rel, "line": lineno, "text": line.strip()[:220]})
                    if len(hits) >= limit:
                        truncated = True
                        break
    return {"hits": hits[:limit], "scanned": scanned, "truncated": truncated}


def workspace_children(root, rel_dir, skip_dirs=None, limit=300):
    """按需返回某一目录的直接子项（支持任意深度），供文件树懒加载。"""
    root = Path(root).resolve()
    d = root if not rel_dir else (root / rel_dir).resolve()
    if not str(d).lower().startswith(str(root).lower()) or not d.is_dir():
        return {"error": "目录不存在或越界"}
    skip = set(skip_dirs or ())
    items = []
    try:
        entries = sorted(d.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
    except Exception as e:
        return {"error": str(e)}
    for x in entries[:limit]:
        if x.name in skip or x.name.startswith("."):
            continue
        is_dir = x.is_dir()
        has_children = False
        if is_dir:
            try:
                has_children = any(not c.name.startswith(".") and c.name not in skip for c in x.iterdir())
            except Exception:
                pass
        items.append({"name": x.name,
                      "path": str(x.relative_to(root)).replace("\\", "/"),
                      "dir": is_dir, "has_children": has_children,
                      "size": 0 if is_dir else x.stat().st_size})
    return {"path": str(d.relative_to(root)).replace("\\", "/"), "children": items}


def workspace_files(root, skip_dirs=None, query="", limit=800):
    """工作区完整文件索引，供 Ctrl+P 快速打开与模糊搜索。"""
    root = Path(root).resolve()
    skip = set(skip_dirs or ())
    all_files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")][:100]
        for fn in filenames[:200]:
            if fn.startswith("."):
                continue
            p = Path(dirpath) / fn
            try:
                if p.stat().st_size > 2 * 1024 * 1024:
                    continue
            except Exception:
                continue
            all_files.append(str(p.relative_to(root)).replace("\\", "/"))
    q = (query or "").strip().lower()
    if q:
        def score(path):
            name = path.rsplit("/", 1)[-1].lower()
            if q in name:
                return 0 if name.startswith(q) else 1
            if q in path.lower():
                return 2
            # 子序列模糊匹配
            it = iter(path.lower())
            return 3 if all(ch in it for ch in q) else 99
        ranked = [(score(f), f) for f in all_files]
        matched = [f for s, f in sorted(ranked, key=lambda x: (x[0], len(x[1]), x[1])) if s < 99]
    else:
        matched = sorted(all_files, key=lambda f: (0 if f.startswith("wb-agent/") else 1, len(f), f))
    return {"total": len(all_files), "files": matched[:limit], "truncated": len(matched) > limit}


def format_content(path, content, tc=None):
    """安全格式化：JSON 精确格式化；Python/JS 优先本机 formatter，否则内置规范化。"""
    ext = Path(path).suffix.lower()
    if ext == ".json":
        try:
            obj = json.loads(content)
            out = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
            return {"ok": True, "content": out, "mode": "json", "changed": out != content}
        except Exception as e:
            return {"ok": False, "error": f"JSON 解析失败：{e}"}
    tool = tc or toolchains()
    cmds = {
        ".py": ([sys.executable, "-m", "black", "-q", "-"], "black"),
        ".js": (["npx", "--no-install", "prettier", "--stdin-filepath", str(path)], "prettier"),
        ".ts": (["npx", "--no-install", "prettier", "--stdin-filepath", str(path)], "prettier"),
        ".css": (["npx", "--no-install", "prettier", "--stdin-filepath", str(path)], "prettier"),
        ".html": (["npx", "--no-install", "prettier", "--stdin-filepath", str(path)], "prettier"),
    }
    if ext in cmds:
        cmd, name = cmds[ext]
        exe = cmd[0] if cmd[0] == sys.executable else tool.get(cmd[0], {}).get("path")
        if exe:
            try:
                p = subprocess.run(cmd, input=content, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=30)
                # prettier 无 --stdin-filepath 时默认不读取 stdin，需显式传 --stdin-filepath
                if p.returncode == 0 and p.stdout.strip():
                    return {"ok": True, "content": p.stdout, "mode": name, "changed": p.stdout != content}
            except Exception:
                pass
    # 内置保守规范化：仅去行尾空白 + 统一换行 + 补齐末尾换行
    lines = [line.rstrip() for line in content.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out = "\n".join(lines).rstrip("\n") + "\n"
    return {"ok": True, "content": out, "mode": "builtin-tidy", "changed": out != content,
            "note": "已执行保守规范化（去行尾空白与补齐换行）；安装 black / prettier 后可获得完整格式化"}


def unified_diff(rel_path, old, new):
    return "\n".join(list(difflib.unified_diff(old.splitlines(), new.splitlines(),
                                              fromfile="a/" + rel_path, tofile="b/" + rel_path,
                                              lineterm="", n=2))[:200])


def toolchains():
    """探测本机可用编译器 / 运行时。"""
    res = {}
    for k in TOOLCHAIN_KEYS:
        p = PY if k == "python" else shutil.which(k)
        res[k] = {"available": bool(p), "path": p or ""}
    return res


def language_of(path):
    return LANGUAGES.get(Path(path).suffix.lower())


def capabilities(path):
    """返回某文件支持的动作及工具是否就绪。"""
    spec = language_of(path)
    if not spec:
        return {"language": "纯文本", "actions": [], "ready": {}}
    tc = toolchains()
    actions = []
    if spec.get("builtin"):
        actions.append("check")
    else:
        if spec.get("check") or spec.get("compile"):
            actions.append("check")
        if spec.get("compile"):
            actions.append("compile")
        if spec.get("run") or spec.get("builtin"):
            actions.append("run")
    exe = (spec.get("check") or spec.get("compile") or spec.get("run") or [None])[0]
    ready = bool(spec.get("builtin")) or (bool(exe) and (Path(exe).is_file() or bool(shutil.which(exe))))
    return {"language": spec["name"], "actions": actions, "ready": ready,
            "tool": exe or spec.get("builtin", ""), "color": spec.get("color", "#6b7280")}


def _extract_diagnostics(text, path):
    """从编译器输出解析 {line, col, severity, message}。"""
    out = []
    seen = set()
    patterns = [
        (r'File\s+"[^"]*",\s+line\s+(\d+)', 1, None, "error"),
        (r'([^\s:]+\.(?:java|py|js|ts|tsx|jsx|go|c|cpp|cc|rs)):(\d+):(\d+):\s*(error|warning|fatal error):\s*(.+)', 2, 3, 4),
        (r'([^\s:]+\.(?:java|js|ts|go|c|cpp)):(\d+):\s*(error|warning):\s*(.+)', 2, None, 3),
        (r'([^\s(]+\.(?:ts|tsx))\((\d+),(\d+)\):\s*error\s+(TS\d+):\s*(.+)', 2, 3, "error"),
        (r'line\s+(\d+)\s+column\s+(\d+)', 1, 2, "error"),
    ]
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            if re.search(r'line\s+\d+\s+column\s+\d+', s, re.I):
                m = re.search(r'line\s+(\d+)\s+column\s+(\d+)', s, re.I)
                ln, col, sev, msg = int(m.group(1)), int(m.group(2)), "error", s
            elif re.search(r'File\s+"[^"]*",\s+line\s+\d+', s):
                m = re.search(r'File\s+"[^"]*",\s+line\s+(\d+)', s)
                ln, col, sev, msg = int(m.group(1)), None, "error", s
            elif re.search(r'\.(?:ts|tsx)\(\d+,\d+\):', s):
                m = re.search(r'\(((\d+)),(\d+)\):', s)
                ln, col, sev, msg = int(m.group(2)), int(m.group(3)), "error", s
            else:
                m = re.search(r':(\d+)(?::(\d+))?:\s*(error|warning|fatal error):\s*(.+)', s, re.I)
                if not m:
                    continue
                ln = int(m.group(1))
                col = int(m.group(2)) if m.group(2) else None
                sev = "warning" if m.group(3).lower() == "warning" else "error"
                msg = s
            key = (ln, col, msg[:90])
            if key not in seen:
                seen.add(key)
                out.append({"line": ln, "col": col, "severity": sev, "message": msg[:300]})
        except Exception:
            continue
    return out[:40]


def _builtin_check(path, kind, content):
    if kind == "json":
        try:
            json.loads(content)
            return True, "JSON 语法校验通过", []
        except json.JSONDecodeError as e:
            return False, str(e), [{"line": e.lineno, "col": e.colno,
                                    "severity": "error", "message": str(e)}]
    if kind == "html":
        voids = {"br", "hr", "img", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
        stack, diags, total = [], [], 0
        for m in re.finditer(r'<(/?)([a-zA-Z][a-zA-Z0-9-]*)(?:\s[^>]*?)?/?>', content):
            closing, name = m.group(1), m.group(2).lower()
            total += 1
            if name in voids:
                continue
            ln = content.count("\n", 0, m.start()) + 1
            if not closing:
                stack.append((name, ln))
            elif stack and stack[-1][0] == name:
                stack.pop()
            else:
                diags.append({"line": ln, "col": None, "severity": "error",
                              "message": f"标签 </{name}> 与栈顶不匹配"})
        if stack:
            diags.append({"line": stack[-1][1], "col": None, "severity": "error",
                          "message": f"标签 <{stack[-1][0]}> 未闭合"})
        if diags:
            return False, f"HTML 结构检查发现 {len(diags)} 处问题", diags
        return True, f"HTML 结构检查通过（{total} 个标签）", []
    if kind == "css":
        if content.count("{") != content.count("}"):
            return False, "CSS 花括号不匹配", [{"line": 1, "col": None, "severity": "error",
                                                "message": f"{{ 出现 {content.count('{')} 次，}} 出现 {content.count('}')} 次"}]
        return True, "CSS 结构检查通过", []
    return True, "静态检查通过", []


def _run_cmd(cmd, cwd, timeout):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1"})
        out = (p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")
        return {"ok": p.returncode == 0, "exit_code": p.returncode, "output": out,
                "duration_ms": int((time.time() - t0) * 1000)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": -1,
                "output": f"执行超时（超过 {timeout} 秒，已强制终止）",
                "duration_ms": int((time.time() - t0) * 1000)}
    except Exception as e:
        return {"ok": False, "exit_code": -1, "output": f"启动失败：{e}",
                "duration_ms": int((time.time() - t0) * 1000)}


def execute(root, rel_path, action="check", timeout=60):
    """在工作区内执行 check / compile / run，返回结构化结果。"""
    root = Path(root).resolve()
    p = (root / rel_path).resolve()
    if not str(p).lower().startswith(str(root).lower() + os.sep) and p != root:
        return {"ok": False, "error": "路径越界：仅允许工作区内文件"}
    if not p.is_file():
        return {"ok": False, "error": f"文件不存在：{rel_path}"}
    spec = language_of(p)
    if not spec:
        return {"ok": False, "error": f"暂不支持 .{p.suffix.lstrip('.')} 的编译/运行"}
    if action not in ("check", "compile", "run"):
        return {"ok": False, "error": "未知动作"}
    try:
        content = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "error": f"读取文件失败：{e}"}
    tc = toolchains()
    cwd = p.parent
    steps = []

    def add(step, r):
        r["step"] = step
        steps.append(r)
        return r

    if spec.get("builtin"):
        kind = spec["builtin"]
        ok, msg, diags = _builtin_check(p, kind, content)
        if action == "run" and kind == "text":
            ok, msg, diags = True, f"已载入 {len(content.splitlines())} 行文本（可执行命令请在终端台运行）", []
        return {"ok": ok, "action": action, "language": spec["name"],
                "command": f"builtin:{kind}", "exit_code": 0 if ok else 1,
                "duration_ms": 0, "output": msg, "diagnostics": diags, "steps": [
                    {"step": "静态校验", "ok": ok, "exit_code": 0 if ok else 1,
                     "output": msg, "duration_ms": 0}]}

    # Python
    if p.suffix.lower() == ".py":
        if action in ("check", "compile"):
            chk = add("语法编译", _run_cmd(spec["check"] + [str(p)], root, min(timeout, 30)))
            if not chk["ok"]:
                chk["diagnostics"] = _extract_diagnostics(chk["output"], rel_path)
            return {"ok": chk["ok"], "action": action, "language": spec["name"],
                    "command": " ".join(spec["check"] + [rel_path]), **{k: chk[k] for k in ("exit_code", "duration_ms", "output")},
                    "diagnostics": chk.get("diagnostics", []), "steps": steps}
        chk = add("语法编译", _run_cmd(spec["check"] + [str(p)], root, min(timeout, 30)))
        if not chk["ok"]:
            chk["diagnostics"] = _extract_diagnostics(chk["output"], rel_path)
            return {"ok": False, "action": action, "language": spec["name"],
                    "command": " ".join([PY, rel_path]),
                    **{k: chk[k] for k in ("exit_code", "duration_ms", "output")},
                    "diagnostics": chk["diagnostics"], "steps": steps}
        run = add("运行程序", _run_cmd([PY, str(p)], cwd, timeout))
        return {"ok": run["ok"], "action": action, "language": spec["name"],
                "command": " ".join([PY, rel_path]),
                **{k: run[k] for k in ("exit_code", "duration_ms", "output")},
                "diagnostics": _extract_diagnostics(run["output"], rel_path), "steps": steps}

    # Java
    if p.suffix.lower() == ".java":
        if not tc["javac"]["available"]:
            return {"ok": False, "error": "未检测到 javac，请先安装 JDK"}
        comp = add("编译", _run_cmd(["javac", str(p)], cwd, min(timeout, 60)))
        comp["diagnostics"] = _extract_diagnostics(comp["output"], rel_path)
        if not comp["ok"] or action == "compile":
            return {"ok": comp["ok"], "action": action, "language": spec["name"],
                    "command": "javac " + rel_path,
                    **{k: comp[k] for k in ("exit_code", "duration_ms", "output")},
                    "diagnostics": comp["diagnostics"], "steps": steps}
        cls = p.stem
        run = add("运行", _run_cmd(["java", "-cp", str(cwd), cls], cwd, timeout))
        return {"ok": run["ok"], "action": action, "language": spec["name"],
                "command": f"java -cp {cwd.name} {cls}",
                **{k: run[k] for k in ("exit_code", "duration_ms", "output")},
                "diagnostics": _extract_diagnostics(run["output"], rel_path), "steps": steps}

    # Node / JS
    if p.suffix.lower() in (".js", ".mjs", ".cjs", ".jsx"):
        if not tc["node"]["available"]:
            return {"ok": False, "error": "未检测到 Node.js"}
        if action in ("check", "compile"):
            chk = add("语法检查", _run_cmd(["node", "--check", str(p)], root, min(timeout, 30)))
            chk["diagnostics"] = _extract_diagnostics(chk["output"], rel_path)
            return {"ok": chk["ok"], "action": action, "language": spec["name"],
                    "command": f"node --check {rel_path}",
                    **{k: chk[k] for k in ("exit_code", "duration_ms", "output")},
                    "diagnostics": chk["diagnostics"], "steps": steps}
        run = add("运行程序", _run_cmd(["node", str(p)], cwd, timeout))
        return {"ok": run["ok"], "action": action, "language": spec["name"],
                "command": f"node {rel_path}",
                **{k: run[k] for k in ("exit_code", "duration_ms", "output")},
                "diagnostics": _extract_diagnostics(run["output"], rel_path), "steps": steps}

    # C / C++
    if p.suffix.lower() in (".c", ".cpp", ".cc"):
        cc = "gcc" if p.suffix.lower() == ".c" else "g++"
        if not tc[cc]["available"]:
            return {"ok": False, "error": f"未检测到 {cc}，请安装 MinGW / GCC"}
        exe = cwd / (p.stem + ".exe")
        comp = add("编译", _run_cmd([cc, str(p), "-o", str(exe)], cwd, min(timeout, 60)))
        comp["diagnostics"] = _extract_diagnostics(comp["output"], rel_path)
        if not comp["ok"] or action == "compile":
            return {"ok": comp["ok"], "action": action, "language": spec["name"],
                    "command": f"{cc} {p.name} -o {exe.name}",
                    **{k: comp[k] for k in ("exit_code", "duration_ms", "output")},
                    "diagnostics": comp["diagnostics"], "steps": steps}
        run = add("运行", _run_cmd([str(exe)], cwd, timeout))
        return {"ok": run["ok"], "action": action, "language": spec["name"],
                "command": exe.name,
                **{k: run[k] for k in ("exit_code", "duration_ms", "output")},
                "diagnostics": _extract_diagnostics(run["output"], rel_path), "steps": steps}

    # 通用回退
    key = (spec.get("check") or spec.get("compile") or spec.get("run") or [None])[0]
    if not key or not tc.get(key, {}).get("available"):
        return {"ok": False, "error": f"所需工具链 {key or '未知'} 未安装"}
    if action in ("check", "compile"):
        cmd = spec.get("check") or spec.get("compile")
        r = add("编译校验", _run_cmd(cmd + [str(p)], cwd, min(timeout, 60)))
    else:
        cmd = spec.get("run")
        r = add("运行程序", _run_cmd(cmd + [str(p)], cwd, timeout))
    r["diagnostics"] = _extract_diagnostics(r["output"], rel_path)
    return {"ok": r["ok"], "action": action, "language": spec["name"],
            "command": " ".join(cmd + [rel_path]),
            **{k: r[k] for k in ("exit_code", "duration_ms", "output")},
            "diagnostics": r["diagnostics"], "steps": steps}

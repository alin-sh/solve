"""V5.5 IDE 工程化能力：持久化控制台、项目识别与启停、Git、依赖与插件。"""
from __future__ import annotations

import codecs
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

WIN = os.name == "nt"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*\x07")
PKG_RE = re.compile(r"^[@\w][\w@./~^><=*-]{0,120}$")
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "__pycache__", ".venv", "venv", ".idea", ".vscode"}
MARKERS = {
    "package.json": "node",
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "setup.py": "python",
    "pom.xml": "java",
    "Cargo.toml": "rust",
    "go.mod": "go",
}


def _env():
    e = os.environ.copy()
    e.update({"PYTHONIOENCODING": "utf-8", "NO_COLOR": "1", "FORCE_COLOR": "0",
              "CI": "1", "TERM": "dumb"})
    return e


def _run(cmd, cwd, timeout=25):
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=_env(),
                           creationflags=(subprocess.CREATE_NO_WINDOW if WIN else 0))
        out = (p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")
        return p.returncode, ANSI_RE.sub("", out)[:30000]
    except subprocess.TimeoutExpired:
        return -1, f"命令超时（>{timeout}s）: {' '.join(cmd)}"
    except Exception as e:
        return -1, f"执行失败: {e}"


class TermSession:
    """可交互的持久化终端会话，逐块收集输出供前端增量拉取。"""

    def __init__(self, sid, cwd, cmd, name=""):
        self.id = sid
        self.cwd = str(cwd)
        self.name = name or Path(cwd).name
        self.created = time.time()
        self.lock = threading.Lock()
        self.buf = ""
        self.trim = 0
        self.total = 0
        self.alive = True
        self.proc = subprocess.Popen(
            cmd, cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, env=_env(), bufsize=0,
            creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if WIN else 0,
        )
        self.dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        threading.Thread(target=self._reader, daemon=True).start()

    def _append(self, s):
        if not s:
            return
        s = ANSI_RE.sub("", s).replace("\r\r\n", "\r\n")
        with self.lock:
            self.buf += s
            self.total += len(s)
            if len(self.buf) > 160000:
                drop = len(self.buf) - 120000
                self.buf = self.buf[drop:]
                self.trim += drop

    def _reader(self):
        fd = self.proc.stdout.fileno()
        while True:
            try:
                chunk = os.read(fd, 8192)
            except Exception:
                break
            if not chunk:
                break
            self._append(self.dec.decode(chunk, final=False))
        self._append(self.dec.decode(b"", final=True))
        code = self.proc.poll()
        if code is None:
            try:
                code = self.proc.wait(timeout=2)
            except Exception:
                pass
        self._append(f"\r\n[进程结束 · 退出码 {code}]\r\n")
        self.alive = False

    def send(self, line, echo=False):
        if not self.alive or self.proc.poll() is not None:
            return False
        line = str(line).rstrip("\r\n")
        if echo and line:
            self._append(f"\r\n> {line}\r\n")
        try:
            self.proc.stdin.write((line + ("\r\n" if WIN else "\n")).encode("utf-8", "replace"))
            self.proc.stdin.flush()
            return True
        except Exception as e:
            self._append(f"\r\n[输入失败: {e}]\r\n")
            return False

    def poll(self, since=0):
        with self.lock:
            start = max(int(since or 0), self.trim)
            return {"id": self.id, "cwd": self.cwd, "name": self.name,
                    "output": self.buf[start - self.trim:], "seq": self.total,
                    "alive": self.alive and self.proc.poll() is None}

    def kill(self):
        if self.proc.poll() is not None:
            self.alive = False
            return True
        if WIN:
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            try:
                self.proc.terminate()
            except Exception:
                pass
        try:
            self.proc.wait(timeout=3)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        self.alive = False
        self._append("\r\n[已终止终端会话]\r\n")
        return True


_SESSIONS: dict[str, TermSession] = {}
_SESS_LOCK = threading.Lock()


def _gc():
    dead = [k for k, v in _SESSIONS.items() if not (v.alive and v.proc.poll() is None)]
    for k in dead:
        _SESSIONS.pop(k, None)


def start_session(cwd, name=""):
    _gc()
    with _SESS_LOCK:
        if len(_SESSIONS) >= 8:
            oldest = min(_SESSIONS, key=lambda k: _SESSIONS[k].created)
            _SESSIONS[oldest].kill()
            _SESSIONS.pop(oldest, None)
        sid = uuid.uuid4().hex[:10]
        cmd = (["cmd.exe", "/d", "/q", "/c", "chcp 65001>nul & cmd"] if WIN
               else [os.environ.get("SHELL", "/bin/sh")])
        s = TermSession(sid, cwd, cmd, name)
        _SESSIONS[sid] = s
        s._append(f"Solve 控制台 · {cwd}\r\n{'─' * 56}\r\n")
        return s.poll(0)


def get_session(sid):
    return _SESSIONS.get(str(sid))


def send_input(sid, line):
    s = get_session(sid)
    if not s:
        return {"error": "终端会话不存在或已关闭，请新建终端"}
    ok = s.send(line)
    return {"ok": ok, **s.poll(0)}


def poll_session(sid, since=0):
    s = get_session(sid)
    if not s:
        return {"error": "终端会话不存在", "output": "", "seq": since, "alive": False}
    return s.poll(since)


def kill_session(sid):
    s = get_session(sid)
    if not s:
        return {"ok": False, "error": "终端会话不存在"}
    s.kill()
    _SESSIONS.pop(str(sid), None)
    return {"ok": True}


def list_sessions():
    _gc()
    return [{"id": s.id, "name": s.name, "cwd": s.cwd, "alive": s.alive} for s in _SESSIONS.values()]


def _read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {}


def discover_projects(root):
    """扫描工作区中的可运行工程（深度 2）。"""
    root = Path(root).resolve()
    found = []
    seen = set()
    for depth in (0, 1):
        for d in sorted(root.glob("*" if depth == 0 else "*/*")):
            if not d.is_dir() or any(part in SKIP_DIRS for part in d.relative_to(root).parts):
                continue
            if str(d.resolve()) in seen:
                continue
            markers = [m for m in MARKERS if (d / m).exists()]
            if not markers:
                continue
            seen.add(str(d.resolve()))
            rel = str(d.relative_to(root)).replace("\\", "/")
            kind = MARKERS[markers[0]]
            pkg = _read_json(d / "package.json") if kind == "node" else {}
            scripts = pkg.get("scripts") or {}
            pm = ("npm" if (d / "package-lock.json").exists() else
                  "pnpm" if (d / "pnpm-lock.yaml").exists() else
                  "yarn" if (d / "yarn.lock").exists() else "npm")
            run_scripts = [k for k in ("dev", "start", "serve", "preview", "run") if k in scripts]
            build_scripts = [k for k in ("build", "compile", "type:check", "lint") if k in scripts]
            start_cmd = f"{pm} run {run_scripts[0]}" if run_scripts else ""
            build_cmd = f"{pm} run {build_scripts[0]}" if build_scripts else ""
            if not start_cmd and kind == "python":
                for f in ("main.py", "app.py", "run.py", "server.py"):
                    if (d / f).exists():
                        start_cmd = f"{sys.executable} {f}"
                        break
            info = {
                "name": pkg.get("name") or d.name,
                "path": rel,
                "kind": kind,
                "manager": pm,
                "scripts": scripts,
                "run_scripts": run_scripts,
                "build_scripts": build_scripts,
                "start_cmd": start_cmd,
                "build_cmd": build_cmd,
                "deps_count": len(pkg.get("dependencies") or {}) + len(pkg.get("devDependencies") or {}),
                "installed": (d / "node_modules").is_dir() if kind == "node" else True,
                "git": (d / ".git").exists(),
                "markers": markers,
            }
            found.append(info)
    found.sort(key=lambda x: (-(int(x["git"]) + int(x["installed"]) + int(bool(x["start_cmd"]))), x["path"]))
    return found


def find_project(root, rel):
    for p in discover_projects(root):
        if p["path"] == str(rel).strip("/\\").replace("\\", "/"):
            return p
    return None


def _git_cmd(cwd, args, timeout=25):
    git = shutil.which("git")
    if not git:
        return -1, "未检测到 git，请先安装 Git"
    return _run([git] + args, cwd, timeout)


def git_action(root, rel, action="status", message="", ref=""):
    p = (Path(root).resolve() / str(rel)).resolve()
    if not p.is_dir() or not str(p).lower().startswith(str(Path(root).resolve()).lower() + os.sep) and p != Path(root).resolve():
        return {"error": "工程目录不存在或越界"}
    code, out = _git_cmd(p, ["rev-parse", "--is-inside-work-tree"])
    if code != 0 or out.strip() != "true":
        return {"error": f"{rel} 不是 Git 仓库", "hint": "当前目录未初始化 .git，可在控制台执行 git init"}
    if action == "status":
        c, porcelain = _git_cmd(p, ["status", "--porcelain=v1", "-b"])
        c2, branch = _git_cmd(p, ["branch", "--show-current"])
        c3, remote = _git_cmd(p, ["remote", "-v"])
        lines = [l for l in porcelain.splitlines() if l.strip() and not l.startswith("##")]
        staged = [l for l in lines if l[0] not in (" ", "?")]
        modified = [l for l in lines if l[1] == "M" or l[0] == "M"]
        untracked = [l for l in lines if l.startswith("??")]
        deleted = [l for l in lines if "D" in l[:2]]
        return {"branch": branch.strip() or "(detached)", "remote": remote.strip().splitlines()[:2],
                "staged": len(staged), "modified": len(modified), "untracked": len(untracked),
                "deleted": len(deleted), "files": lines[:120], "raw": porcelain[:20000]}
    if action == "diff":
        extra = ["--", str(ref)[3:]] if str(ref).startswith("-- ") else ([ref] if ref else [])
        c, out = _git_cmd(p, ["diff", "--stat"] + extra)
        c2, full = _git_cmd(p, ["diff"] + extra)
        return {"stat": out[:8000], "diff": full[:40000], "ok": c == 0}
    if action == "log":
        c, out = _git_cmd(p, ["log", "--oneline", "--decorate", "-20"])
        return {"log": out[:12000], "ok": c == 0}
    if action == "commit":
        msg = str(message or "").strip()
        if not msg:
            return {"error": "请填写提交说明"}
        c1, o1 = _git_cmd(p, ["add", "-A"])
        c2, o2 = _git_cmd(p, ["commit", "-m", msg])
        return {"ok": c2 == 0, "output": (o1 + "\n" + o2).strip()[:8000],
                "error": None if c2 == 0 else o2.strip()}
    if action in ("push", "pull", "fetch"):
        c, out = _git_cmd(p, [action] + ([ref] if ref else []), timeout=60)
        return {"ok": c == 0, "output": out.strip()[:12000], "error": None if c == 0 else out.strip()}
    if action in ("checkout", "branch"):
        c, out = _git_cmd(p, [action] + ([ref] if ref else []))
        return {"ok": c == 0, "output": out.strip()[:12000]}
    return {"error": "未知的 Git 操作"}


def deps_info(root, rel):
    p = (Path(root).resolve() / str(rel)).resolve()
    if not p.is_dir():
        return {"error": "工程目录不存在"}
    pkg = _read_json(p / "package.json")
    deps = pkg.get("dependencies") or {}
    dev_deps = pkg.get("devDependencies") or {}
    nm = p / "node_modules"
    installed = sorted([x.name for x in nm.iterdir() if x.is_dir() and not x.name.startswith(".")])[:400] if nm.is_dir() else []
    req = p / "requirements.txt"
    py_deps = [l.strip() for l in req.read_text(encoding="utf-8", errors="replace").splitlines()
               if l.strip() and not l.strip().startswith("#")][:120] if req.exists() else []
    ext_dirs = []
    home = Path.home()
    for label, path in (("VS Code 扩展", home / ".vscode" / "extensions"),
                        ("WorkBuddy 插件", home / ".workbuddy" / "plugins"),
                        ("本工程 node_modules", nm)):
        if path.exists():
            try:
                count = len(list(path.iterdir()))
            except Exception:
                count = 0
            ext_dirs.append({"label": label, "path": str(path), "count": count})
    tools = {}
    for k in ("node", "npm", "pnpm", "yarn", "git", "python", "javac"):
        tools[k] = shutil.which(k) or ""
    return {"name": pkg.get("name") or p.name, "path": str(rel),
            "manager": ("npm" if (p / "package-lock.json").exists() else
                        "pnpm" if (p / "pnpm-lock.yaml").exists() else
                        "yarn" if (p / "yarn.lock").exists() else "npm"),
            "scripts": pkg.get("scripts") or {}, "deps": deps, "dev_deps": dev_deps,
            "installed": installed, "installed_count": len(installed),
            "py_deps": py_deps, "extensions": ext_dirs, "tools": tools}


def open_folder(path):
    p = Path(str(path))
    if not p.exists():
        return {"error": "目录不存在：" + str(path)}
    try:
        if WIN:
            os.startfile(str(p))
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(p)])
        else:
            return {"error": "当前系统不支持打开目录"}
        return {"ok": True, "path": str(p)}
    except Exception as e:
        return {"error": str(e)}


def deps_command(root, rel, action, pkg="", dev=False, manager=""):
    p = (Path(root).resolve() / str(rel)).resolve()
    if not p.is_dir():
        return {"error": "工程目录不存在"}
    info = deps_info(root, rel)
    pm = manager or info["manager"] or "npm"
    pkg = str(pkg or "").strip()
    if pkg and not PKG_RE.match(pkg):
        return {"error": "包名包含非法字符"}
    if pm == "pip":
        cmd = f"{sys.executable} -m pip install {pkg}" if action == "install" else f"{sys.executable} -m pip uninstall -y {pkg}"
    elif action == "install":
        cmd = f"{pm} install" + ((" -D" if dev else "") + " " if pkg else "") + pkg
    elif action == "uninstall":
        if not pkg:
            return {"error": "请填写要卸载的包名"}
        cmd = f"{pm} uninstall {pkg}"
    elif action == "update":
        cmd = f"{pm} update" + (" " + pkg if pkg else "")
    else:
        return {"error": "未知依赖操作"}
    s = start_session(str(p), name=f"{p.name} · 依赖")
    send_input(s["id"], cmd)
    return {"ok": True, "sid": s["id"], "command": cmd, "cwd": str(p)}

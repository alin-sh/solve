"""本地访问权限闸门 —— 对标 WorkBuddy「是否允许访问本地」授权模型。

在 Agent 触碰任何本机能力前，先取得用户显式授权；支持按范围（scope）精细控制，
并提供「最高权限（始终允许）/ 本会话允许 / 仅本次允许 / 拒绝」四档决策。
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path

SCOPES = {
    "system_info": {
        "name": "本机环境信息",
        "desc": "读取本机 IP、主机名、操作系统、CPU/内存/磁盘与运行时版本",
        "risk": "低风险",
        "examples": "system_info",
    },
    "workspace_read": {
        "name": "工作区文件读取",
        "desc": "列出、搜索、读取工作区内源码与文档，以及代码地图与 Git 只读查询",
        "risk": "低风险",
        "examples": "list_files / read_file / search_files / code_map / git_*",
    },
    "workspace_write": {
        "name": "工作区文件写入",
        "desc": "新建、编辑、格式化工作区文件（自动备份 + 语法门禁 + 一键撤销）",
        "risk": "中风险",
        "examples": "write_file / edit_file",
    },
    "terminal": {
        "name": "终端命令执行",
        "desc": "在本机执行编译、测试、构建与系统配置命令（超时强杀 + 危险命令拦截）",
        "risk": "高风险",
        "examples": "run_command",
    },
    "network": {
        "name": "外网访问",
        "desc": "抓取公开网页与零 Key 模型拉取（仅访问白名单协议与域名）",
        "risk": "中风险",
        "examples": "fetch_url / 模型下载",
    },
}

ALL_SCOPES = list(SCOPES.keys())

TOOL_SCOPES = {
    "get_time": None,
    "calculate": None,
    "todo_write": None,
    "list_skills": None,
    "load_skill": None,
    "system_info": "system_info",
    "list_files": "workspace_read",
    "find_files": "workspace_read",
    "read_file": "workspace_read",
    "search_files": "workspace_read",
    "code_map": "workspace_read",
    "find_symbol": "workspace_read",
    "verify_file": "workspace_read",
    "git_status": "workspace_read",
    "git_diff": "workspace_read",
    "git_log": "workspace_read",
    "git_branch": "workspace_read",
    "write_file": "workspace_write",
    "edit_file": "workspace_write",
    "run_command": "terminal",
    "fetch_url": "network",
    "search_knowledge": None,
    "read_knowledge": None,
}


def level_label(level):
    return {
        "always": "最高权限 · 始终允许",
        "session": "本会话允许",
        "once": "仅本次允许",
        "denied": "已拒绝访问",
        "unset": "尚未授权",
    }.get(level, level)


class PermissionManager:
    """管理本地访问权限，线程安全，原子持久化。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.pending = {}
        self.decisions = []
        self.data = self._load()
        self._sync_runtime()

    def _load(self):
        default = {
            "level": "unset",
            "scopes": {k: True for k in ALL_SCOPES},
            "granted_at": "",
            "updated_at": "",
            "decisions": [],
        }
        if not self.path.is_file():
            return default
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                return default
            default.update(d)
            default["scopes"] = {k: bool(default["scopes"].get(k, True)) for k in ALL_SCOPES}
            return default
        except Exception:
            return default

    def _persist(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def _sync_runtime(self):
        # always 持久化；session / once / denied 仅本次进程有效，重启回归持久化状态
        self.level = self.data.get("level", "unset")
        self.scopes = dict(self.data.get("scopes") or {})
        self.decisions = list(self.data.get("decisions") or [])[-40:]

    def status(self):
        with self.lock:
            return {
                "level": self.level,
                "label": level_label(self.level),
                "granted": self.level in ("always", "session", "once"),
                "scopes": {k: {"enabled": bool(self.scopes.get(k, True)), **v} for k, v in SCOPES.items()},
                "granted_at": self.data.get("granted_at", ""),
                "updated_at": self.data.get("updated_at", ""),
                "decisions": self.decisions[-12:],
                "pending_count": len(self.pending),
            }

    def scope_of(self, tool):
        return TOOL_SCOPES.get(tool, "workspace_read")

    def allows(self, tool):
        scope = self.scope_of(tool)
        if scope is None:
            return True
        with self.lock:
            if self.level not in ("always", "session", "once"):
                return False
            return bool(self.scopes.get(scope, True))

    def apply(self, level, scopes=None, source="ui", tool=""):
        """接受用户授权决策。level: always | session | once | denied。"""
        if level not in ("always", "session", "once", "denied"):
            raise ValueError("未知授权级别")
        with self.lock:
            chosen = {k: True for k in ALL_SCOPES} if not scopes else {
                k: bool(scopes.get(k, False)) for k in ALL_SCOPES
            }
            if level == "denied":
                chosen = {k: False for k in ALL_SCOPES}
            now = datetime.now().isoformat(timespec="seconds")
            self.level = level
            self.scopes = chosen
            # 仅「最高权限 / 拒绝」持久化；本会话 / 仅本次重启后回归待授权
            self.data["level"] = level if level in ("always", "denied") else "unset"
            self.data["scopes"] = chosen if level == "always" else {k: True for k in ALL_SCOPES}
            self.data["updated_at"] = now
            if level == "always":
                self.data["granted_at"] = self.data.get("granted_at") or now
            elif level == "denied":
                self.data["granted_at"] = ""
            entry = {"ts": now, "level": level, "source": source, "tool": tool,
                     "scopes": [k for k, v in chosen.items() if v]}
            self.decisions.append(entry)
            self.data["decisions"] = self.decisions[-40:]
            self._persist()
            # 唤醒所有等待中的授权请求
            for item in self.pending.values():
                item["response"] = {"level": level, "scopes": chosen}
                item["event"].set()
            return self.status()

    def revoke(self):
        return self.apply("denied", None, source="revoke")

    def reset(self):
        with self.lock:
            self.level = "unset"
            self.scopes = {k: True for k in ALL_SCOPES}
            self.data["level"] = "unset"
            self.data["scopes"] = self.scopes
            self.data["granted_at"] = ""
            self.data["updated_at"] = datetime.now().isoformat(timespec="seconds")
            self._persist()
            return self.status()

    def open_request(self, tool):
        with self.lock:
            aid = uuid.uuid4().hex[:12]
            ev = threading.Event()
            self.pending[aid] = {"event": ev, "tool": tool, "scope": self.scope_of(tool),
                                 "response": None}
            return aid, ev

    def resolve_request(self, aid, level, scopes=None, source="ui"):
        with self.lock:
            item = self.pending.get(aid)
            if not item:
                return None
            resp = {"level": level, "scopes": scopes}
            item["response"] = resp
            item["event"].set()
            return item

    def require(self, tool, ask):
        """若工具需要本地权限且未授权，通过 ask 回调向用户请求授权。"""
        scope = self.scope_of(tool)
        if scope is None or self.allows(tool):
            return True
        resp = ask(tool, scope) if ask else None
        if self.allows(tool):
            return True
        if not resp:
            return False
        level = resp.get("level")
        scopes = resp.get("scopes")
        if level == "always" or level == "session" or level == "once":
            with self.lock:
                self.apply(level, scopes, source="agent", tool=tool)
            return bool(self.scopes.get(scope, True))
        return False

    def expire_once(self):
        """一次对话结束后收回 once 授权。"""
        with self.lock:
            if self.level == "once":
                self.level = "unset"
                self.data["level"] = "unset"
                self._persist()

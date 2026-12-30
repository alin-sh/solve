# -*- coding: utf-8 -*-
"""Solve · 结构化运行轨迹账本（可观测性与回放）"""
import json
import os
import statistics
import threading
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

MAX_RECORDS = 500


class RunRecorder:
    def __init__(self, ledger: "RunLedger", kind="chat", session="default", provider="", model=""):
        self.ledger = ledger
        self.id = uuid.uuid4().hex[:12]
        self.data = {
            "id": self.id,
            "kind": kind,
            "session": session,
            "provider": provider,
            "model": model,
            "status": "running",
            "started": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "duration_ms": 0,
            "turns": 0,
            "tool_calls": [],
            "approvals": 0,
            "failovers": [],
            "verifies": [],
            "est_tokens": 0,
            "error": "",
        }
        self._t0 = None

    def start(self):
        import time
        self._t0 = time.time()
        self.ledger.upsert(self.data)
        return self

    def add_tool(self, name, args, result, ok=True, ms=0):
        self.data["tool_calls"].append({
            "name": name,
            "arg": str((args or {}).get("path") or (args or {}).get("command") or (args or {}).get("keyword") or "")[:120],
            "ok": bool(ok), "ms": int(ms),
        })
        self.data["est_tokens"] += int(len(str(result)) / 3)

    def add_failover(self, frm, to, reason):
        self.data["failovers"].append({"from": frm, "to": to, "reason": str(reason)[:160]})

    def add_verify(self, path, ok, message):
        self.data["verifies"].append({"path": path, "ok": bool(ok), "message": str(message)[:160]})

    def add_approval(self):
        self.data["approvals"] += 1

    def finish(self, status="ok", error=""):
        import time
        if self._t0 is not None:
            self.data["duration_ms"] = int((time.time() - self._t0) * 1000)
        self.data["status"] = status
        self.data["error"] = str(error)[:400]
        self.ledger.upsert(self.data)
        return self.data


class RunLedger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._items = []
        self._load()

    def _load(self):
        with self._lock:
            if not self.path.exists():
                return
            try:
                for line in self.path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        self._items.append(json.loads(line))
            except Exception:
                pass
            self._items = self._items[-MAX_RECORDS:]

    def upsert(self, data: dict):
        with self._lock:
            for i, item in enumerate(self._items):
                if item.get("id") == data.get("id"):
                    self._items[i] = dict(data)
                    break
            else:
                self._items.append(dict(data))
            self._items = self._items[-MAX_RECORDS:]
            tmp = self.path.with_suffix(".jsonl.tmp")
            try:
                tmp.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in self._items) + "\n",
                               encoding="utf-8")
                os.replace(tmp, self.path)
            except Exception:
                pass

    def list(self, limit=60, kind="", status=""):
        with self._lock:
            items = list(reversed(self._items))
        if kind:
            items = [x for x in items if x.get("kind") == kind]
        if status:
            items = [x for x in items if x.get("status") == status]
        return items[:max(1, min(500, limit))]

    def get(self, rid):
        with self._lock:
            return next((dict(x) for x in self._items if x.get("id") == rid), None)

    def clear(self):
        with self._lock:
            self._items = []
        try:
            self.path.write_text("", encoding="utf-8")
        except Exception:
            pass

    def metrics(self):
        with self._lock:
            items = list(self._items)
        done = [x for x in items if x.get("status") != "running"]
        lat = sorted(x.get("duration_ms", 0) for x in done)
        tools = Counter(t.get("name", "?") for x in items for t in x.get("tool_calls", []))
        models = Counter(x.get("model") or x.get("provider") or "?" for x in done)
        hourly = Counter((x.get("started") or "")[:13] for x in items)
        return {
            "total": len(items),
            "completed": len(done),
            "ok": sum(1 for x in done if x.get("status") == "ok"),
            "error": sum(1 for x in done if x.get("status") in ("error", "aborted")),
            "success_rate": round(100 * sum(1 for x in done if x.get("status") == "ok") / max(1, len(done)), 1),
            "avg_ms": int(statistics.mean(lat)) if lat else 0,
            "p50_ms": int(lat[len(lat) // 2]) if lat else 0,
            "p95_ms": int(lat[min(len(lat) - 1, int(len(lat) * 0.95))]) if lat else 0,
            "tool_calls": sum(t.get("ms", 0) is not None and 1 or 0 for x in items for t in x.get("tool_calls", [])),
            "failovers": sum(len(x.get("failovers", [])) for x in items),
            "verifies": sum(len(x.get("verifies", [])) for x in items),
            "verify_pass": sum(1 for x in items for v in x.get("verifies", []) if v.get("ok")),
            "est_tokens": sum(x.get("est_tokens", 0) for x in items),
            "top_tools": [{"name": k, "count": v} for k, v in tools.most_common(8)],
            "models": [{"name": k, "count": v} for k, v in models.most_common(6)],
            "hourly": [{"hour": k, "count": v} for k, v in sorted(hourly.items())[-12:]],
        }

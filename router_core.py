# -*- coding: utf-8 -*-
"""Solve · 模型路由与自动故障转移链"""
import urllib.error


class ModelRouter:
    def __init__(self, config: dict, providers: dict, is_ollama_online=lambda: True):
        self.config = config
        self.providers = providers
        self.is_ollama_online = is_ollama_online

    def settings(self):
        r = self.config.get("router") or {}
        return {
            "enabled": bool(r.get("enabled", True)),
            "fallbacks": list(r.get("fallbacks") or []),
            "max_retries": max(1, min(4, int(r.get("max_retries", 1)))),
        }

    def update(self, body: dict):
        r = self.config.setdefault("router", {"enabled": True, "fallbacks": [], "max_retries": 1})
        if "enabled" in body:
            r["enabled"] = bool(body["enabled"])
        if "max_retries" in body:
            r["max_retries"] = max(1, min(4, int(body["max_retries"])))
        if "fallbacks" in body:
            clean = []
            for item in body["fallbacks"][:8]:
                if not isinstance(item, dict):
                    continue
                p, m = str(item.get("provider", "")).strip(), str(item.get("model", "")).strip()
                if p in self.providers and m:
                    clean.append({"provider": p, "model": m})
            r["fallbacks"] = clean
        return self.settings()

    def _resolve(self, p, m):
        info = self.providers.get(p)
        if not info:
            return None
        cfg = (self.config.get("providers") or {}).get(p, {})
        key = cfg.get("api_key", "")
        if p == "ollama":
            if not self.is_ollama_online():
                return None
        elif not key:
            return None
        model = m or cfg.get("model") or (cfg.get("models") or info["models"] or [""])[0]
        if not model:
            return None
        return {
            "provider": p, "model": model, "label": info["name"],
            "protocol": info["protocol"],
            "base_url": cfg.get("base_url") or info["base_url"],
            "api_key": key,
        }

    def chain(self, provider=None, model=None):
        """返回按优先级排序的可用候选链（主模型 + 备选链，自动去重并跳过未配 Key）。"""
        st = self.settings()
        specs = [(provider or self.config.get("active") or "ollama",
                  model or self.config.get("model") or "")]
        if st["enabled"]:
            specs.extend((f["provider"], f["model"]) for f in st["fallbacks"])
        seen, out = set(), []
        for p, m in specs:
            c = self._resolve(p, m)
            if not c:
                continue
            sig = (c["provider"], c["model"])
            if sig in seen:
                continue
            seen.add(sig)
            out.append(c)
        return out


def classify_error(exc):
    """把上游异常归类成简短可读的故障转移原因。"""
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        if code in (401, 403):
            return f"鉴权失败 HTTP {code}"
        if code == 429:
            return "上游限流 429"
        if code >= 500:
            return f"上游故障 HTTP {code}"
        return f"请求被拒 HTTP {code}"
    msg = str(exc).lower()
    if "timed out" in msg or "timeout" in msg:
        return "请求超时"
    if "connection" in msg or "refused" in msg or "unreachable" in msg:
        return "网络不可达"
    if "ssl" in msg or "certificate" in msg:
        return "TLS 证书异常"
    return str(exc)[:80]

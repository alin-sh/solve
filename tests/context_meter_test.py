"""上下文计量与思考档位接口回归测试。"""
import json
import urllib.parse
import urllib.request
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server

BASE = "http://127.0.0.1:8090"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=20) as r:
        return json.load(r)


def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def main():
    # 本地窗口保护断言需在 Ollama 场景下执行，结束后恢复原厂商/模型
    p0 = get("/api/providers")
    old_active, old_model = p0["active"], p0["model"]
    if old_active != "ollama":
        post("/api/config", {"active": "ollama", "model": "qwen3:1.7b"})
    try:
        _run_assertions()
    finally:
        if old_active != "ollama":
            post("/api/config", {"active": old_active, "model": old_model})


def _run_assertions():
    # 1. token 估算
    assert server.estimate_tokens("你好世界") == 4
    assert server.estimate_tokens("abcd") == 1
    assert server.estimate_tokens("") == 0
    # 2. 本地窗口保护
    assert server.effective_context_window("deepseek-r1:14b-local") <= 32768
    assert server.effective_context_window("qwen3:1.7b") <= 65536
    # 3. 用量结构
    u = server.context_usage("本机ip是多少")
    assert u["total"] == 300000 and u["total_k"] == 300.0
    assert 0 <= u["percent"] <= 100
    assert u["used"] > 0
    assert u["effort"] in ("low", "medium", "high")
    # 4. 精确计数优先
    u2 = server.context_usage("本机ip是多少", prompt_tokens=133900)
    assert u2["used"] == 133900 and u2["percent"] == 44.6 and u2["source"] == "exact"
    # 5. 接口
    h = get("/api/health")
    assert h["context_window"] == 300000 and h["reasoning_effort"] in ("low", "medium", "high")
    ctx = get("/api/context?session=" + urllib.parse.quote("本机ip是多少"))
    assert ctx["total"] == 300000 and ctx["local_cap"] is True
    # 6. 配置持久化（恢复原值）
    old_eff = h["reasoning_effort"]
    old_win = h["context_window"]
    try:
        post("/api/config", {"reasoning_effort": "high", "context_window": 65536})
        h2 = get("/api/health")
        assert h2["reasoning_effort"] == "high" and h2["deep_think"] is True
        assert h2["context_window"] == 65536
        c2 = get("/api/context")
        assert c2["total"] == 65536 and c2["effort"] == "high"
        post("/api/config", {"reasoning_effort": "low"})
        assert get("/api/health")["deep_think"] is False
    finally:
        post("/api/config", {"reasoning_effort": old_eff, "context_window": old_win})
    print("CONTEXT_METER_TEST_OK 6 items")


if __name__ == "__main__":
    main()

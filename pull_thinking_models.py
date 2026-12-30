"""批量拉取 Ollama 官方库中本机可加载的全部原生思考/推理模型。"""
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

OLLAMA = r"D:\Users\test\Desktop\code\ollama\ollama.exe"
BASE = Path(r"D:\Users\test\Desktop\code\wb-agent")
LOG = BASE / "thinking_models_status.json"

# 按 CPU 推理速度从快到慢；体积合计约 78 GB，均在 16 GB 内存可加载范围内
MODELS = [
    "qwen3:0.6b",
    "qwen3:1.7b",
    "qwen3:4b",
    "qwen3:8b",
    "qwen3:14b",
    "deepseek-r1:1.5b",
    "deepseek-r1:7b",
    "deepseek-r1:8b",
    "deepseek-r1:14b",
    "deepscaler:1.5b",
    "openthinker:7b",
    "phi4-mini-reasoning:3.8b",
    "phi4-reasoning:14b",
    "smallthinker:3b",
    "granite3.2:2b",
    "granite3.3:8b",
    "nemotron-3-nano:4b",
    "cogito:latest",
    "magistral:24b",
    "gpt-oss:20b",
    "gpt-oss-safeguard:20b",
]


def installed():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
            return {m["name"] for m in json.loads(r.read()).get("models", [])}
    except Exception:
        return set()


def main():
    state = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {}
    have = installed()
    for name in MODELS:
        if name in have or state.get(name) == "ok":
            print(f"[SKIP] {name}", flush=True)
            continue
        t0 = time.time()
        print(f"[PULL] {name}", flush=True)
        env = {**os.environ, "OLLAMA_HOST": "127.0.0.1:11434"}
        p = subprocess.run([OLLAMA, "pull", name], capture_output=True, text=True,
                           env=env, timeout=3600)
        ok = p.returncode == 0
        state[name] = "ok" if ok else (p.stderr or p.stdout)[-300:]
        LOG.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{'OK' if ok else 'FAIL'}] {name} {round(time.time()-t0,1)}s", flush=True)
        if not ok:
            print((p.stderr or p.stdout)[-400:], flush=True)
    print("[DONE] total=" + str(len(MODELS)), flush=True)


if __name__ == "__main__":
    main()

"""直连 registry.ollama.ai 拉取原生思考模型：单连接流式 + Range 断点续传 + 2 模型并行。
已排除：用户明确删除的 qwen2.5:3b / qwen2.5vl:3b / qwen3:0.6b，以及 16GB 内存无法加载的 32B/70B/120B 档。
"""
import concurrent.futures
import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path

REG = "https://registry.ollama.ai/v2/library"
MODELS_DIR = Path(r"D:\Users\test\Desktop\code\ollama\models")
BLOBS = MODELS_DIR / "blobs"
MANIFESTS = MODELS_DIR / "manifests" / "registry.ollama.ai" / "library"
STATUS = Path(__file__).with_name("thinking_models_status.json")

MODELS = [
    # 用户点名优先：8B 已完成；16GB 可运行最大档 14B 独占带宽优先下完，随后再拉其余档
    "deepseek-r1:8b", "deepseek-r1:14b",
    "deepseek-r1:1.5b", "deepseek-r1:7b",
    # Qwen3 原生思考
    "qwen3:4b", "qwen3:8b", "qwen3:14b",
    # 其他原生推理模型
    "deepscaler:1.5b", "openthinker:7b",
    "phi4-mini-reasoning:3.8b", "phi4-reasoning:14b",
    "smallthinker:3b", "granite3.2:2b", "granite3.3:8b",
    "nemotron-3-nano:4b", "cogito:latest",
    "gpt-oss:20b", "magistral:24b",
]


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Solve/5.5"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def download_blob(repo, digest, size):
    hex_ = digest.split(":", 1)[1]
    dest = BLOBS / ("sha256-" + hex_)
    if dest.exists() and dest.stat().st_size == size:
        return
    url = f"{REG}/{repo}/blobs/{digest}"
    tmp = BLOBS / ("sha256-" + hex_ + ".part")
    for attempt in range(8):
        pos = tmp.stat().st_size if tmp.exists() else 0
        if pos > size:
            tmp.unlink(missing_ok=True)
            pos = 0
        try:
            headers = {"User-Agent": "Solve/5.5"}
            if pos:
                headers["Range"] = f"bytes={pos}-"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=45) as r, open(tmp, "ab") as f:
                while pos < size:
                    buf = r.read(min(262144, size - pos))
                    if not buf:
                        break
                    f.write(buf)
                    pos += len(buf)
            if pos == size:
                break
            raise RuntimeError(f"未下完 {pos}/{size}")
        except Exception as e:
            if attempt == 7:
                raise
            time.sleep(min(1.0 * (attempt + 1), 5))
    h = hashlib.sha256()
    with open(tmp, "rb") as f:
        for buf in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(buf)
    if h.hexdigest() != hex_:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("SHA256 校验失败：" + digest)
    os.replace(tmp, dest)


def pull_one(model):
    repo, tag = model.split(":", 1)
    mf = fetch_json(f"{REG}/{repo}/manifests/{tag}")
    blobs = [mf["config"]] + mf["layers"]
    total = sum(b["size"] for b in blobs)
    print(f"[PULL] {model}  ({total/1e9:.2f} GB)", flush=True)
    t0 = time.time()
    for b in blobs:
        download_blob(repo, b["digest"], b["size"])
    path = MANIFESTS / repo / tag
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(mf, separators=(",", ":")), encoding="utf-8")
    st = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    st[model] = "ok"
    STATUS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[OK]   {model}  {time.time()-t0:.1f}s", flush=True)


def main():
    BLOBS.mkdir(parents=True, exist_ok=True)
    st = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    todo = [m for m in MODELS if st.get(m) != "ok"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        futs = {ex.submit(pull_one, m): m for m in todo}
        for f in concurrent.futures.as_completed(futs):
            m = futs[f]
            try:
                f.result()
            except Exception as e:
                print(f"[FAIL] {m}: {str(e)[:160]}", flush=True)
                st[m] = "FAIL " + str(e)[:200]
                STATUS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[ALL DONE]", flush=True)


if __name__ == "__main__":
    main()

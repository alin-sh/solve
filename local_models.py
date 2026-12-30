"""零 Key 本地模型中心

1) 自动探测本机所有 OpenAI 兼容 / Ollama 推理运行时
2) 通过 Hugging Face（含国内镜像）零 Key 下载 GGUF 到本地
3) 通过 Ollama Modelfile 将本地 GGUF 导入为可直接对话的模型
"""

import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ENGINES = [
    {"id": "ollama",   "name": "Ollama",          "port": 11434, "probe": "/api/tags",    "kind": "ollama",  "note": "零 Key · 官方模型库 / GGUF 导入"},
    {"id": "lmstudio", "name": "LM Studio",       "port": 1234,  "probe": "/v1/models",   "kind": "openai",  "note": "零 Key · 桌面 GUI 内置本地服务"},
    {"id": "llamacpp", "name": "llama.cpp server","port": 8080,  "probe": "/v1/models",   "kind": "openai",  "note": "零 Key · 原生 GGUF 推理，支持 -hf 直拉"},
    {"id": "localai",  "name": "LocalAI",         "port": 8081,  "probe": "/v1/models",   "kind": "openai",  "note": "零 Key · 自托管 OpenAI 兼容服务"},
    {"id": "vllm",     "name": "vLLM",            "port": 8000,  "probe": "/v1/models",   "kind": "openai",  "note": "零 Key · 高吞吐 GPU 推理服务"},
    {"id": "jan",      "name": "Jan",             "port": 1337,  "probe": "/v1/models",   "kind": "openai",  "note": "零 Key · 离线桌面模型平台"},
    {"id": "gpt4all",  "name": "GPT4All",         "port": 4891,  "probe": "/v1/models",   "kind": "openai",  "note": "零 Key · 本地模型运行时"},
    {"id": "sglang",   "name": "SGLang",          "port": 30000, "probe": "/v1/models",   "kind": "openai",  "note": "零 Key · 高性能推理服务器"},
]

HF_CATALOG = [
    {"repo": "Qwen/Qwen2.5-3B-Instruct-GGUF",           "name": "Qwen2.5 3B Instruct",  "size": "2.0 GB",  "tag": "轻量通用", "recommend": "qwen2.5-3b-instruct-q4_k_m.gguf"},
    {"repo": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF",     "name": "Qwen2.5 Coder 3B",     "size": "2.0 GB",  "tag": "代码专精", "recommend": "qwen2.5-coder-3b-instruct-q4_k_m.gguf"},
    {"repo": "Qwen/Qwen3-4B-GGUF",                      "name": "Qwen3 4B",             "size": "2.6 GB",  "tag": "推理增强", "recommend": "Qwen3-4B-Q4_K_M.gguf"},
    {"repo": "Qwen/Qwen3-8B-GGUF",                      "name": "Qwen3 8B",             "size": "5.2 GB",  "tag": "旗舰均衡", "recommend": "Qwen3-8B-Q4_K_M.gguf"},
    {"repo": "Qwen/Qwen2.5-7B-Instruct-GGUF",           "name": "Qwen2.5 7B Instruct",  "size": "4.7 GB",  "tag": "经典主力", "recommend": "qwen2.5-7b-instruct-q4_k_m.gguf"},
    {"repo": "unsloth/DeepSeek-R1-Distill-Qwen-7B-GGUF","name": "DeepSeek R1 Distill 7B","size": "4.7 GB", "tag": "深度推理", "recommend": "DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf"},
    {"repo": "ggml-org/gemma-3-4b-it-GGUF",             "name": "Gemma 3 4B IT",        "size": "3.0 GB",  "tag": "多模态",   "recommend": "gemma-3-4b-it-Q4_K_M.gguf"},
    {"repo": "microsoft/Phi-4-mini-instruct-GGUF",      "name": "Phi-4 Mini Instruct",  "size": "2.4 GB",  "tag": "微软小钢炮","recommend": "phi-4-mini-instruct-Q4_K_M.gguf"},
]

MIRRORS = {
    "hf-mirror": "https://hf-mirror.com",
    "huggingface": "https://huggingface.co",
}

OLLAMA_PRESETS = [
    {"model": "qwen2.5:3b", "name": "Qwen2.5 3B", "size": "~1.9 GB", "tag": "当前默认 · 零 Key"},
    {"model": "qwen3:4b", "name": "Qwen3 4B", "size": "~2.6 GB", "tag": "推理与工具调用更强"},
    {"model": "qwen3-coder:7b", "name": "Qwen3 Coder 7B", "size": "~4.7 GB", "tag": "代码专精"},
    {"model": "deepseek-r1:8b", "name": "DeepSeek R1 8B", "size": "~5.2 GB", "tag": "深度思考链"},
    {"model": "gemma3:4b", "name": "Gemma 3 4B", "size": "~3.3 GB", "tag": "Google 轻量多模态"},
    {"model": "nomic-embed-text", "name": "Nomic Embed", "size": "~274 MB", "tag": "本地向量嵌入"},
]

MODEL_STATE = {"running": False, "kind": "", "repo": "", "file": "", "total": 0,
               "downloaded": 0, "pct": 0.0, "speed_bps": 0, "error": "", "log": ""}


def _get_json(url, timeout=1.5):
    req = urllib.request.Request(url, headers={"User-Agent": "Solve/5.5"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(300000).decode("utf-8", errors="replace"))


def _probe(engine):
    url = f"http://127.0.0.1:{engine['port']}{engine['probe']}"
    res = dict(engine)
    res["online"] = False
    res["models"] = []
    try:
        d = _get_json(url)
        if engine["kind"] == "ollama":
            res["models"] = [m.get("name", "") for m in d.get("models", []) if m.get("name")]
        else:
            res["models"] = [m.get("id", "") for m in d.get("data", []) if m.get("id")]
        res["online"] = True
    except Exception:
        pass
    return res


def discover():
    """并发探测本机所有零 Key 推理服务。"""
    with ThreadPoolExecutor(max_workers=len(ENGINES)) as ex:
        return list(ex.map(_probe, ENGINES))


def hf_files(repo, mirror="hf-mirror"):
    """零 Key 列出指定 GGUF 仓库中的文件。"""
    if not re.fullmatch(r"[A-Za-z0-9_.\-/]+", repo or ""):
        return {"error": "非法仓库名"}
    base = MIRRORS.get(mirror, MIRRORS["hf-mirror"])
    try:
        d = _get_json(f"{base}/api/models/{repo}", timeout=12)
        files = [s["rfilename"] for s in d.get("siblings", []) if s.get("rfilename", "").endswith(".gguf")]
        return {"ok": True, "repo": repo, "mirror": base, "files": files}
    except Exception as e:
        return {"error": f"查询模型仓库失败：{e}"}


def _chunk(url, start, end, path, state, lock):
    """单个分段下载，失败自动重试并只统计真实写入字节。"""
    last = None
    for attempt in range(5):
        written = 0
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}",
                                                       "User-Agent": "Solve/5.5"})
            with urllib.request.urlopen(req, timeout=90) as r, open(path, "r+b") as f:
                f.seek(start)
                while True:
                    buf = r.read(262144)
                    if not buf:
                        break
                    f.write(buf)
                    written += len(buf)
                    with lock:
                        state["downloaded"] += len(buf)
                        state["pct"] = round(state["downloaded"] * 100.0 / max(1, state["total"]), 1)
            if written == end - start + 1:
                return
            last = RuntimeError(f"分段 {start}-{end} 长度不完整 ({written})")
        except Exception as e:
            last = e
        time.sleep(min(1.5 * (attempt + 1), 6))
    raise last or RuntimeError("分段下载失败")


def download_gguf(repo, filename, dest_dir, mirror="hf-mirror", state=None):
    """多线程分段零 Key 下载 GGUF 到本地目录。"""
    st = state if state is not None else MODEL_STATE
    st.update({"running": True, "kind": "hf", "repo": repo, "file": filename,
               "total": 0, "downloaded": 0, "pct": 0.0, "speed_bps": 0, "error": "", "log": ""})
    lock = threading.Lock()
    out = None
    try:
        if not re.fullmatch(r"[A-Za-z0-9_.\-/]+", repo or "") or "/" in (filename or "") or ".." in (filename or ""):
            raise ValueError("非法仓库或文件名")
        dest = Path(dest_dir).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        out = dest / filename
        base = MIRRORS.get(mirror, MIRRORS["hf-mirror"])
        url = f"{base}/{repo}/resolve/main/{urllib.parse.quote(filename)}"
        total, accept = 0, ""
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Solve/5.5"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    total = int(r.headers.get("Content-Length") or "0")
                    accept = r.headers.get("Accept-Ranges", "")
                if total:
                    break
            except Exception as e:
                if attempt == 3:
                    raise e
            time.sleep(1.5 * (attempt + 1))
        st["total"] = total
        if not total:
            raise RuntimeError("无法获取文件大小（HEAD 未返回 Content-Length）")
        def _valid_existing():
            if not (out.exists() and out.stat().st_size == total):
                return False
            # 校验 GGUF 文件头与随机段，避免把上次失败的稀疏文件当成已完成
            with out.open("rb") as f:
                if f.read(4) != b"GGUF":
                    return False
                for off in (total // 3, total * 2 // 3, total - 4096):
                    f.seek(off)
                    if not any(f.read(256)):
                        return False
            return True

        if _valid_existing():
            st.update({"downloaded": total, "pct": 100.0, "log": "文件已存在且校验通过，跳过下载"})
            return {"ok": True, "path": str(out), "size": total}
        with open(out, "wb") as f:
            f.truncate(total)
        t0 = time.time()
        chunks = 12 if total > 40 * 1024 * 1024 else 6
        if "bytes" in accept.lower() and total > 8 * 1024 * 1024:
            step = total // chunks
            ranges = [(i * step, (i + 1) * step - 1 if i < chunks - 1 else total - 1) for i in range(chunks)]
            with ThreadPoolExecutor(max_workers=chunks) as ex:
                futs = [ex.submit(_chunk, url, a, b, out, st, lock) for a, b in ranges]
                for fu in as_completed(futs):
                    fu.result()
            if not _valid_existing():
                raise RuntimeError("下载文件完整性校验未通过，已清理，请重试")
        else:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Solve/5.5"}), timeout=120) as r, open(out, "wb") as f:
                while True:
                    buf = r.read(262144)
                    if not buf:
                        break
                    f.write(buf)
                    with lock:
                        st["downloaded"] += len(buf)
                        st["pct"] = round(st["downloaded"] * 100.0 / max(1, total), 1)
        dt = max(0.1, time.time() - t0)
        st.update({"downloaded": total, "pct": 100.0, "speed_bps": int(total / dt),
                   "log": f"下载完成：{filename}（{total / 1e6:.1f} MB，{total / dt / 1e6:.2f} MB/s）"})
        return {"ok": True, "path": str(out), "size": total}
    except Exception as e:
        if out and out.exists():
            try:
                out.unlink()
            except Exception:
                pass
        st["error"] = str(e)
        st["log"] = f"下载失败：{e}"
        return {"ok": False, "error": str(e)}
    finally:
        st["running"] = False


def ollama_exe(base_dir):
    base = Path(base_dir).resolve()
    for cand in (base / "ollama" / "ollama.exe", base.parent / "ollama" / "ollama.exe",
                 base / "ollama.exe", base.parent / "ollama.exe"):
        if cand.is_file():
            return str(cand)
    return shutil.which("ollama") or "ollama"


def import_gguf(gguf_path, name, base_dir, ollama_models):
    """将本地 GGUF 通过 Modelfile 导入 Ollama。"""
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", name or ""):
        return {"ok": False, "error": "模型名仅允许字母、数字、点、下划线、冒号与连字符"}
    p = Path(gguf_path).resolve()
    if not p.is_file() or p.suffix.lower() != ".gguf":
        return {"ok": False, "error": "GGUF 文件不存在"}
    mf_dir = p.parent / ".modelfiles"
    mf_dir.mkdir(parents=True, exist_ok=True)
    mf = mf_dir / (name.replace(":", "_") + ".Modelfile")
    # 不写入 Modelfile SYSTEM，避免覆盖 /api/chat 传入的动态系统提示词与工具约束
    mf.write_text(f"FROM {p}\nPARAMETER temperature 0.3\n", encoding="utf-8")
    env = os.environ.copy()
    env["OLLAMA_MODELS"] = ollama_models
    try:
        proc = subprocess.run([ollama_exe(base_dir), "create", name, "-f", str(mf)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=600, env=env)
        ok = proc.returncode == 0
        return {"ok": ok, "name": name, "log": (proc.stdout + proc.stderr)[-2000:]}
    except Exception as e:
        return {"ok": False, "error": str(e)}

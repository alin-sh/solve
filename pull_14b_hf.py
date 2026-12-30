"""从 hf-mirror 多路并发拉取 DeepSeek-R1-Distill-Qwen-14B-Q4_K_M（8.99GB）并导入 Ollama。
registry.ollama.ai 当前单连接仅 0.2MB/s，镜像 6 路实测 4MB+/s。
"""
import concurrent.futures
import os
import subprocess
import time
import urllib.request
from pathlib import Path

URL = ("https://hf-mirror.com/bartowski/DeepSeek-R1-Distill-Qwen-14B-GGUF/"
       "resolve/main/DeepSeek-R1-Distill-Qwen-14B-Q4_K_M.gguf")
DEST = Path(r"D:\Users\test\Desktop\code\ollama\models\deepseek-r1-14b-q4km.gguf")
OLLAMA = r"D:\Users\test\Desktop\code\ollama\ollama.exe"
MODEL_NAME = "deepseek-r1:14b-local"
N_PARTS = 6
UA = {"User-Agent": "Solve/5.5"}


def total_size():
    req = urllib.request.Request(URL, headers={**UA, "Range": "bytes=0-1023"})
    with urllib.request.urlopen(req, timeout=30) as r:
        cr = r.headers.get("Content-Range", "")
        if "/" in cr:
            return int(cr.rsplit("/", 1)[1])
    raise RuntimeError("无法获取总大小")


def fetch_part(i, start, end):
    part = DEST.with_name(DEST.name + f".p{i}")
    for attempt in range(20):
        pos = start + (part.stat().st_size if part.exists() else 0)
        if pos > end + 1:
            part.unlink(missing_ok=True)
            pos = start
        try:
            req = urllib.request.Request(URL, headers={**UA, "Range": f"bytes={pos}-{end}"})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab") as f:
                while pos <= end:
                    buf = r.read(262144)
                    if not buf:
                        break
                    f.write(buf)
                    pos += len(buf)
            if pos > end:
                print(f"[PART {i}] OK {(end - start + 1)/1e9:.2f} GB", flush=True)
                return
        except Exception as e:
            if attempt == 19:
                raise
            time.sleep(min(1.2 * (attempt + 1), 6))


def main():
    size = total_size()
    print(f"[14B Q4_K_M] total {size/1e9:.2f} GB, {N_PARTS} streams", flush=True)
    step = (size + N_PARTS - 1) // N_PARTS
    spans = [(i * step, min(size - 1, (i + 1) * step - 1)) for i in range(N_PARTS)]
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=N_PARTS) as ex:
        futs = [ex.submit(fetch_part, i, s, e) for i, (s, e) in enumerate(spans)]
        for f in futs:
            f.result()
    with open(DEST, "wb") as out:
        for i in range(N_PARTS):
            part = DEST.with_name(DEST.name + f".p{i}")
            with open(part, "rb") as f:
                while True:
                    b = f.read(8 * 1024 * 1024)
                    if not b:
                        break
                    out.write(b)
    if DEST.stat().st_size != size or DEST.open("rb").read(4) != b"GGUF":
        raise RuntimeError("合并后大小或 GGUF 头校验失败")
    for i in range(N_PARTS):
        DEST.with_name(DEST.name + f".p{i}").unlink(missing_ok=True)
    print(f"[14B] downloaded in {time.time()-t0:.0f}s, importing ...", flush=True)
    mf = DEST.with_name("Modelfile.14b-q4km")
    mf.write_text(f'FROM "{DEST}"\nPARAMETER num_ctx 2048\n', encoding="utf-8")
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434",
               OLLAMA_MODELS=r"D:\Users\test\Desktop\code\ollama\models")
    r = subprocess.run([OLLAMA, "create", MODEL_NAME, "-f", str(mf)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, timeout=900)
    print("[IMPORT]", r.returncode, (r.stdout or r.stderr)[-500:], flush=True)
    print("[ALL DONE]", MODEL_NAME, flush=True)


if __name__ == "__main__":
    main()

"""多模态附件内核：图片压缩、视频抽帧联系表、视觉模型消息构造。

与 WorkBuddy 输入栏一致的附件逻辑：
1. 图片/视频以附件形式随消息上传，落盘到工作区 .attachments；
2. 图片经方向校正与等比缩放后作为 image_url 送入视觉模型；
3. 视频用内置 ffmpeg 读取元信息并均匀抽帧拼成带时间戳的联系表，
   让纯视觉模型也能真实「看懂」视频内容，而不是只读文件名。
"""
import base64
import io
import json
import mimetypes
import os
import re
import subprocess
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

MAX_UPLOAD = 300 * 1024 * 1024
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".m4v", ".wmv", ".ts", ".3gp"}

# 按优先级排序的本地视觉模型特征
VISUAL_PRIORITY = (
    ("qwen3-vl", 100),
    ("qwen2.5vl", 90),
    ("gemma3", 70),
    ("llava", 60),
    ("llama3.2-vision", 55),
    ("qwen-vl", 50),
    ("bakllava", 40),
    ("moondream", 35),
)


def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def kind_of(name, mime=""):
    ext = Path(name or "").suffix.lower()
    if ext in IMAGE_EXT or (mime or "").startswith("image/"):
        return "image"
    if ext in VIDEO_EXT or (mime or "").startswith("video/"):
        return "video"
    return "file"


def safe_name(name):
    s = re.sub(r"[\\/:*?\"<>|\r\n\t]", "_", str(name or "attachment")).strip()
    return (s or "attachment")[:120]


class AttachmentStore:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.index = self.dir / "index.json"

    def _load(self):
        try:
            return json.loads(self.index.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(self, data):
        try:
            self.index.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def add(self, name, raw, mime=""):
        name = safe_name(name)
        kind = kind_of(name, mime)
        mime = mime or mimetypes.guess_type(name)[0] or "application/octet-stream"
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError(f"文件过大或为空（上限 {MAX_UPLOAD // 1048576}MB）")
        aid = uuid.uuid4().hex[:14]
        stored = self.dir / f"{aid}_{name}"
        stored.write_bytes(raw)
        meta = {
            "id": aid, "name": name, "kind": kind, "mime": mime,
            "size": len(raw), "file": stored.name,
            "url": f"/api/attachments/{aid}",
        }
        if kind == "image":
            try:
                with Image.open(io.BytesIO(raw)) as im:
                    meta["width"], meta["height"] = im.size
                self._thumb(aid, raw)
            except Exception:
                pass
        elif kind == "video":
            info = self._video_meta(stored)
            meta.update(info)
            frame = self._first_frame(stored)
            if frame:
                self._thumb(aid, frame)
        idx = self._load()
        idx[aid] = meta
        self._save(idx)
        return meta

    def get(self, aid):
        return self._load().get(str(aid))

    def _thumb(self, aid, raw):
        try:
            with Image.open(io.BytesIO(raw)) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((360, 240))
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=78)
                (self.dir / f"{aid}_thumb.jpg").write_bytes(buf.getvalue())
        except Exception:
            pass

    @staticmethod
    def _video_meta(path):
        ff = _ffmpeg()
        if not ff:
            return {}
        try:
            p = subprocess.run([ff, "-i", str(path)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=20)
            txt = p.stderr or ""
            dur = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", txt)
            size = re.search(r"(\d{2,5})x(\d{2,5})[\s,]+", txt)
            out = {}
            if dur:
                out["duration"] = round(int(dur[1]) * 3600 + int(dur[2]) * 60 + float(dur[3]), 1)
            if size:
                out["width"], out["height"] = int(size[1]), int(size[2])
            return out
        except Exception:
            return {}

    @staticmethod
    def _frame(path, sec):
        ff = _ffmpeg()
        if not ff:
            return None
        try:
            cmd = [ff, "-loglevel", "error", "-ss", str(max(0, sec)), "-i", str(path),
                   "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
            p = subprocess.run(cmd, capture_output=True, timeout=30)
            if p.returncode == 0 and p.stdout:
                with Image.open(io.BytesIO(p.stdout)) as im:
                    return im.convert("RGB")
        except Exception:
            pass
        return None

    def _first_frame(self, path):
        im = self._frame(path, 0.1)
        if im is None:
            return None
        buf = io.BytesIO()
        im.thumbnail((360, 240))
        im.save(buf, format="JPEG", quality=78)
        return buf.getvalue()

    def prepare(self, ids):
        """返回 (可读描述, [data_url, ...])。"""
        descs, images = [], []
        for aid in ids or []:
            meta = self.get(aid)
            if not meta:
                continue
            path = self.dir / meta["file"]
            if not path.exists():
                continue
            try:
                if meta["kind"] == "image":
                    data_url, sizeinfo = self._encode_image(path)
                    if data_url:
                        images.append(data_url)
                        descs.append(f"[图片：{meta['name']} {sizeinfo}]")
                elif meta["kind"] == "video":
                    sheet, frames = self._video_sheet(path, meta)
                    if sheet:
                        images.append(sheet)
                        info = f"{meta.get('duration', '?')}秒" if meta.get("duration") else ""
                        wh = f"{meta['width']}x{meta['height']}" if meta.get("width") else ""
                        descs.append(f"[视频：{meta['name']} {info} {wh}，已均匀抽取 {frames} 帧拼图供分析]")
                else:
                    size = path.stat().st_size
                    text_injected = False
                    if size <= 2 * 1024 * 1024:
                        try:
                            raw = path.read_bytes()
                            text = raw.decode("utf-8")
                            if "\x00" not in text:
                                lang = _lang_of(meta["name"])
                                body = text[:40000] + ("\n…（内容过长，已截断）" if len(text) > 40000 else "")
                                descs.append(f"[代码/文本附件：{meta['name']}]\n```{lang}\n{body}\n```")
                                text_injected = True
                        except Exception:
                            pass
                    if not text_injected:
                        descs.append(f"[附件：{meta['name']} ({size} 字节)]")
            except Exception as e:
                descs.append(f"[附件 {meta['name']} 解析失败：{str(e)[:80]}]")
        return "\n".join(descs), images


def _lang_of(name):
    ext = (name or "").rsplit(".", 1)[-1].lower() if "." in (name or "") else ""
    return {
        "vue": "vue", "html": "html", "htm": "html", "js": "javascript",
        "ts": "typescript", "tsx": "tsx", "jsx": "jsx", "py": "python",
        "json": "json", "css": "css", "scss": "scss", "less": "less",
        "sql": "sql", "sh": "bash", "ps1": "powershell", "bat": "bat",
        "md": "markdown", "yaml": "yaml", "yml": "yaml", "xml": "xml",
        "java": "java", "go": "go", "rs": "rust", "c": "c", "cpp": "cpp",
        "cs": "csharp", "php": "php", "txt": "text",
    }.get(ext, "text")

    @staticmethod
    def _encode_image(path, max_side=1280):
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            if getattr(im, "is_animated", False):
                im.seek(0)
            im = im.convert("RGB")
            im.thumbnail((max_side, max_side))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=82, optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return "data:image/jpeg;base64," + b64, f"{w}x{h}"

    @classmethod
    def _video_sheet(cls, path, meta):
        dur = float(meta.get("duration") or 0)
        count = 6 if dur >= 8 else 4
        if dur > 0:
            times = [dur * (i + 0.5) / count for i in range(count)]
        else:
            times = [0.1 * (i + 1) for i in range(count)]
        frames = []
        for t in times:
            im = cls._frame(path, t)
            if im is not None:
                frames.append((t, im))
        if not frames:
            return None, 0
        cols, cw, ch = 3, 480, 300
        rows = (len(frames) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * cw, rows * ch), (18, 20, 26))
        draw = ImageDraw.Draw(sheet)
        for i, (t, im) in enumerate(frames):
            im.thumbnail((cw - 12, ch - 34))
            x, y = (i % cols) * cw + 6, (i // cols) * ch + 26
            sheet.paste(im, (x, y))
            draw.text((x + 2, (i // cols) * ch + 6), f"t={t:.1f}s  [{meta['name']}]", fill=(235, 240, 250))
        buf = io.BytesIO()
        sheet.save(buf, format="JPEG", quality=82)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), len(frames)


VISUAL_KEYWORDS = ("qwen3-vl", "qwen2.5vl", "qwen-vl", "gemma3", "llava",
                   "llama3.2-vision", "bakllava", "moondream", "internvl",
                   "pixtral", "vision")


def model_is_visual(model):
    """判断所选模型本身是否具备多模态视觉输入能力。"""
    m = (model or "").lower()
    return any(k in m for k in VISUAL_KEYWORDS)


def pick_visual_model(installed):
    """从已安装 Ollama 模型中挑出最合适的视觉模型。"""
    best, score = None, -1
    for name in installed or []:
        low = name.lower()
        for key, sc in VISUAL_PRIORITY:
            if key in low and sc > score:
                best, score = name, sc
                break
    return best


def visual_candidates(installed):
    m = pick_visual_model(installed)
    if not m:
        return []
    return [{"provider": "ollama", "model": m, "base_url": "http://127.0.0.1:11434/v1",
             "api_key": "", "protocol": "openai", "label": "Ollama 本地视觉"}]

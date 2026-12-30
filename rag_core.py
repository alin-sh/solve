# -*- coding: utf-8 -*-
"""Solve · 零依赖混合检索（BM25 词法 + 本地字符 n-gram 语义 + 重排）

不调用任何外部 Embedding API：用稳定的哈希 n-gram 向量做语义近邻召回，
再用 BM25 词法打分与精确短语加权共同重排。所有索引在内存中按文件指纹增量缓存。
"""
import math
import re
import time
from collections import Counter
from pathlib import Path

DIM = 256
CHUNK_SIZE = 640
CHUNK_OVERLAP = 96
MAX_CHUNKS = 1200
SUPPORTED = {".md", ".txt", ".py", ".js", ".ts", ".tsx", ".vue", ".html", ".css",
             ".json", ".yaml", ".yml", ".csv", ".log", ".ini", ".toml", ".xml"}

_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:+@-]*|[\u4e00-\u9fff]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def tokenize(text: str):
    """中英混合分词：英文词 + 中文单字与二元组，保证部分匹配与召回率。"""
    out = []
    for m in _TOKEN_RE.finditer(text.lower()):
        s = m.group(0)
        if "\u4e00" <= s[0] <= "\u9fff":
            out.append(s)
            if len(s) > 1:
                out.extend(s[i:i + 2] for i in range(len(s) - 1))
        else:
            out.append(s)
    return out


def _ngrams(text: str, n=3):
    s = re.sub(r"\s+", "", text.lower())
    if len(s) < n:
        return [s] if s else []
    return [s[i:i + n] for i in range(len(s) - n + 1)]


def embed(text: str):
    """哈希字符三元组向量（带符号哈希降低碰撞偏差），L2 归一化。"""
    vec = [0.0] * DIM
    for g in _ngrams(text, 3):
        h = 0
        for ch in g:
            h = (h * 131 + ord(ch)) & 0xFFFFFFFF
        idx = h % DIM
        vec[idx] += 1.0 if (h >> 8) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def chunk_text(text: str, max_len=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """按行与段落切分，保留原始行号，滑动重叠避免语义截断。"""
    lines = text.splitlines()
    chunks, start, cur, cur_len = [], 1, [], 0
    for i, line in enumerate(lines, 1):
        llen = len(line) + 1
        if cur and cur_len + llen > max_len:
            chunks.append({"line": start, "text": "\n".join(cur)})
            tail, tail_len = [], 0
            for prev in reversed(cur):
                if tail_len + len(prev) + 1 > overlap:
                    break
                tail.insert(0, prev)
                tail_len += len(prev) + 1
            cur, cur_len = tail, tail_len
            start = max(1, i - len(tail))
        cur.append(line)
        cur_len += llen
    if cur:
        body = "\n".join(cur).strip()
        if body:
            chunks.append({"line": start, "text": body})
    return chunks


class HybridIndex:
    def __init__(self, root: Path, skip_dirs=None):
        self.root = Path(root)
        self.skip_dirs = set(skip_dirs or ())
        self._docs = {}       # rel -> (mtime_ns, size, chunks)
        self._built_at = 0.0
        self._df = Counter()
        self._avg_len = 1.0
        self._total = 0

    def _scan(self):
        if not self.root.exists():
            return []
        files = []
        for p in self.root.rglob("*"):
            if not p.is_file() or p.name.startswith("."):
                continue
            if any(part in self.skip_dirs for part in p.relative_to(self.root).parts[:-1]):
                continue
            if p.suffix.lower() not in SUPPORTED or p.stat().st_size > 400 * 1024:
                continue
            files.append(p)
        return sorted(files, key=lambda x: str(x))[:400]

    def _chunks_for(self, p: Path):
        rel = str(p.relative_to(self.root)).replace("\\", "/")
        st = p.stat()
        sig = (st.st_mtime_ns, st.st_size)
        cached = self._docs.get(rel)
        if cached and cached[0] == sig:
            return cached[1]
        try:
            text = p.read_bytes()[:400 * 1024].decode("utf-8", errors="replace")
        except Exception:
            return []
        chunks = []
        for c in chunk_text(text):
            toks = tokenize(c["text"])
            if not toks:
                continue
            chunks.append({
                "path": rel,
                "line": c["line"],
                "text": c["text"],
                "tokens": toks,
                "tf": Counter(toks),
                "vec": embed(rel + " " + c["text"][:400]),
            })
        self._docs[rel] = (sig, chunks)
        return chunks

    def refresh(self, force=False):
        """增量扫描文件指纹；仅在文件集合或内容变化时重算全局 IDF。"""
        files = self._scan()
        current = {str(p.relative_to(self.root)).replace("\\", "/") for p in files}
        removed = set(self._docs) - current
        for rel in removed:
            self._docs.pop(rel, None)
        dirty = force or bool(removed) or any(
            rel not in self._docs or self._docs[rel][0] != (p.stat().st_mtime_ns, p.stat().st_size)
            for rel, p in ((str(p.relative_to(self.root)).replace("\\", "/"), p) for p in files))
        all_chunks = []
        for p in files:
            all_chunks.extend(self._chunks_for(p))
        if dirty or not self._built_at:
            self._df = Counter()
            for c in all_chunks:
                for t in c["tf"]:
                    self._df[t] += 1
            self._total = len(all_chunks)
            self._avg_len = max(1.0, sum(len(c["tokens"]) for c in all_chunks) / max(1, self._total))
            self._built_at = time.time()
        return self._total, len(self._docs)

    def stats(self):
        n, docs = self.refresh()
        return {"documents": docs, "chunks": n, "vocabulary": len(self._df),
                "avg_chunk_tokens": round(self._avg_len, 1),
                "engine": "BM25 + hashed char-3gram cosine + rerank",
                "built_at": self._built_at}

    def _bm25(self, qtoks, c):
        n = max(1, self._total)
        score = 0.0
        for t in set(qtoks):
            tf = c["tf"].get(t, 0)
            if not tf:
                continue
            df = self._df.get(t, 0)
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            score += idf * (tf * 2.5) / (tf + 1.5 * (0.25 + 0.75 * len(c["tokens"]) / self._avg_len))
        return score

    def query(self, q: str, limit=8):
        t0 = time.time()
        q = (q or "").strip()
        if not q:
            return {"query": q, "mode": "hybrid", "hits": [], "elapsed_ms": 0, **self.stats()}
        self.refresh()
        qtoks = tokenize(q)
        qvec = embed(q)
        qlow = q.lower()
        qwords = [w for w in re.findall(r"[a-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", qlow)]
        raw = []
        for chunks in self._docs.values():
            for c in chunks[1]:
                lex = self._bm25(qtoks, c)
                sem = sum(a * b for a, b in zip(qvec, c["vec"]))
                phrase = 0.0
                if qlow in c["text"].lower():
                    phrase = 1.0
                elif qwords:
                    body = c["text"].lower()
                    phrase = sum(0.25 for w in qwords if w in body) / len(qwords)
                name_bonus = 0.15 if any(w in c["path"].lower() for w in qwords) else 0.0
                if lex <= 0 and sem < 0.12 and phrase <= 0:
                    continue
                score = 0.58 * min(1.0, lex / 6.0) + 0.32 * max(0.0, sem) + 0.10 * phrase + name_bonus
                raw.append((score, lex, sem, phrase, c))
        raw.sort(key=lambda x: -x[0])
        hits, per_file = [], Counter()
        for score, lex, sem, phrase, c in raw:
            if per_file[c["path"]] >= 3:
                continue
            per_file[c["path"]] += 1
            if score < 0.025 and not phrase:
                continue
            hits.append({
                "path": c["path"], "line": c["line"], "score": round(score, 4),
                "lexical": round(lex, 3), "semantic": round(sem, 3),
                "snippet": c["text"][:360], "terms": qwords[:8],
            })
            if len(hits) >= limit:
                break
        return {"query": q, "mode": "hybrid", "hits": hits,
                "elapsed_ms": round((time.time() - t0) * 1000, 1), **self.stats()}

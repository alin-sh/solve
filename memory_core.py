"""Solve 长期记忆与事实召回内核（本地持久化、零 Key）。

设计目标：
1. 记忆真正落盘，刷新/重启后不丢；
2. 自动沉淀已验证的本机事实与用户偏好，而不是只靠手动「记住：」；
3. 跨会话召回相关记忆与历史结论，同一个问题不再从零推理；
4. 确定性本机事实（IP / 主机名 / 时间）直接由系统读取，杜绝小模型编造。
"""

import json
import os
import re
import hashlib
from datetime import datetime
from pathlib import Path

TS_FMT = "%Y-%m-%d %H:%M:%S"

# 纯本机环境查询（只读），可直接由系统给出权威答案
SYSINFO_QUERY = re.compile(
    r"(本机|本地|这台|当前电脑|电脑|主机|计算机|设备).{0,14}"
    r"(ip|ipv4|ip地址|ip 地址|地址|主机名|系统|操作系统|配置|cpu|内存|硬件|环境|信息)"
    r"|(ipconfig|ifconfig|hostname|ip\s*是多少|ip\s*多少|ip地址是什么|ip 地址是什么|"
    r"本机ip|本地ip|我的ip|电脑ip|主机ip|ip是多少|ip多少)",
    re.I,
)
SYSINFO_EXCLUDE = re.compile(
    r"(修改|设置|配置一下|更改|重启|关闭|禁用|开启|ping|tracert|netstat|"
    r"防火墙|代理|dns|静态ip|网关|端口|连接|远程| subnet|掩码|怎么|如何|教程|脚本|命令是|"
    # 主观评价 / 性能判断 / 建议类问题不是「客观取值查询」，必须交给模型结合真实环境作答
    r"是不是|是否|好不好|好不好用|够不够|够用|能不能|行不行|怎么样|怎样|垃圾|厉害|拉胯|差劲|"
    r"太差|不行|一般|强不强|快不快|慢不慢|卡不卡|跑得动|带得动|值不值|要不要|该不该|"
    r"评价|对比|比较|适合|推荐|建议|优化|升级|提速|性能|瓶颈|提升|改善|解决|"
    r"原因|为什么|怎么办|排查|诊断|分析|需要加|换什么|买什么|配什么|有何|有啥|缺点|优点|吐槽)",
    re.I,
)
# 主观评价 / 诊断 / 建议类：不能复用旧答案、也不能把旧模板答复当作「已确认结论」召回
OPINION_QUERY = re.compile(
    r"(是不是|是否|好不好|够不够|够用|能不能|行不行|怎么样|怎样|垃圾|厉害|拉胯|差劲|"
    r"太差|不行|一般|强不强|快不快|慢不慢|卡不卡|跑得动|带得动|值不值|要不要|该不该|"
    r"评价|对比|比较|适合|推荐|建议|优化|升级|提速|性能|瓶颈|原因|为什么|怎么办|"
    r"排查|诊断|分析|缺点|优点|吐槽)",
    re.I,
)
# 涉及本机硬件/系统评价的问题：虽然不直答，但应把真实 system_info 作为权威证据注入模型上下文
LOCAL_CONTEXT_RE = re.compile(
    r"(本机|本地|这台|当前电脑|电脑|主机|计算机|设备|我(的)?电脑).{0,20}"
    r"(系统|配置|cpu|内存|显卡|硬盘|硬件|性能|环境|运行|速度|卡|慢|垃圾|怎么样|够不够|升级|优化)"
    r"|(系统|配置|cpu|内存|显卡|硬盘|硬件|性能).{0,12}(是不是|好不好|怎么样|够不够|能不能|垃圾|慢|卡|升级|优化)",
    re.I,
)
TIME_QUERY = re.compile(
    r"^(现在几点|几点了|当前时间|今天几号|现在的时间|获取当前时间|现在是什么时间|"
    r"今天日期|当前日期|几月几号|now|time)\s*[？?！!。.]*$",
    re.I,
)
EXPLICIT_MEMORY = re.compile(r"^\s*(记住|请记住|记一下|备忘)[:：]\s*(.+)$", re.S)
REPEAT_EXCLUDE = re.compile(
    r"(写|创建|修改|删除|安装|卸载|运行|执行|提交|编译|构建|生成|翻译|总结|分析|优化|修复|"
    r"帮我做|给我写|保存|下载|拉取|启动|停止|重启|重新|再试|换一个)", re.I,
)
IPV4_RE = re.compile(r"\b(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}\b")
PREF_RE = re.compile(
    r"(我(喜欢|习惯|偏好|用|使用|想要|要求|默认)|以后|今后|每次都|请始终|不要再用|别再)"
    r".{2,60}", re.S,
)
STOPWORDS = set("的是我了有在和与及或吗呢吧啊呀请问帮我一下这个那个怎么什么多少哪里谁是给我".split())


def _atomically_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).lower()


def bigrams(text: str):
    s = normalize(text)
    s = "".join(ch for ch in s if ch not in "，。、！？；：""''（）()[]【】")
    return {s[i:i + 2] for i in range(max(0, len(s) - 1))}


def similarity(a: str, b: str) -> float:
    ba, bb = bigrams(a), bigrams(b)
    if not ba or not bb:
        return 0.0
    inter = len(ba & bb)
    return inter / min(len(ba), len(bb))


def classify_query(text: str) -> str:
    """返回 'time' / 'sysinfo' / ''，用于确定性事实直答。"""
    q = str(text or "").strip()
    if not q or len(q) > 60:
        return ""
    if TIME_QUERY.match(q):
        return "time"
    if SYSINFO_QUERY.search(q) and not SYSINFO_EXCLUDE.search(q):
        return "sysinfo"
    return ""


class MemoryStore:
    def __init__(self, data_dir):
        self.dir = Path(data_dir) / "memory"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.file = self.dir / "memories.json"
        self.md_file = self.dir / "MEMORY.md"
        self.items = self._load()

    def _load(self):
        try:
            if self.file.exists():
                data = json.loads(self.file.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
                if isinstance(data, dict) and isinstance(data.get("items"), list):
                    return data["items"]
        except Exception:
            pass
        # 兼容旧版纯文本 MEMORY.md
        if self.md_file.exists():
            lines = [x.lstrip("- ").strip() for x in self.md_file.read_text(encoding="utf-8", errors="replace").splitlines()
                     if x.strip() and x.strip() != "-"]
            if lines:
                return [self._make(x, "legacy", "MEMORY.md") for x in lines]
        return []

    @staticmethod
    def _make(text, kind="fact", source="", pinned=False):
        return {
            "id": hashlib.sha1((normalize(text) + "|" + kind).encode("utf-8")).hexdigest()[:12],
            "text": str(text).strip(),
            "kind": kind,
            "source": str(source or "")[:80],
            "pinned": bool(pinned),
            "ts": datetime.now().strftime(TS_FMT),
            "hits": 0,
        }

    def _save(self):
        _atomically_write(self.file, json.dumps(self.items, ensure_ascii=False, indent=2))
        self.sync_md()

    def sync_md(self):
        lines = ["# Solve 长期记忆", ""]
        for it in self.items[:200]:
            lines.append("- " + it["text"])
        _atomically_write(self.md_file, "\n".join(lines).rstrip() + "\n")

    def remember(self, text, kind="fact", source="", pinned=False):
        text = str(text or "").strip()
        if not text or len(text) > 800:
            return None
        norm = normalize(text)
        for it in self.items:
            old = normalize(it["text"])
            # 完全包含或高度相似均视为同一条，避免重复刷屏
            if norm == old or (len(norm) >= 8 and (norm in old or old in norm and len(old) >= 8)) or similarity(text, it["text"]) > 0.88:
                if pinned and not it.get("pinned"):
                    it["pinned"] = True
                    it["ts"] = datetime.now().strftime(TS_FMT)
                    self._save()
                return it
        it = self._make(text, kind, source, pinned)
        self.items.append(it)
        if len(self.items) > 500:
            # 保留置顶与最近 400 条
            pinned_items = [x for x in self.items if x.get("pinned")]
            recent = [x for x in self.items if not x.get("pinned")][-400:]
            self.items = pinned_items + recent
        self._save()
        return it

    def forget(self, mid):
        before = len(self.items)
        self.items = [x for x in self.items if x["id"] != mid]
        if len(self.items) != before:
            self._save()
            return True
        return False

    def clear(self):
        self.items = []
        self._save()

    def all(self):
        return list(self.items)

    def context_text(self):
        """注入系统提示词的长期记忆（置顶优先，其次最近）。"""
        if not self.items:
            return ""
        ordered = sorted(self.items, key=lambda x: (not x.get("pinned"), x.get("ts", "")), reverse=False)
        ordered = [x for x in self.items if x.get("pinned")] + [x for x in self.items if not x.get("pinned")]
        lines = [f"- [{x['kind']}] {x['text']}" for x in ordered[:60]]
        return "\n".join(lines)

    def recall(self, query, limit=6, sessions=None):
        """跨会话召回相关记忆与历史结论，带打分排序。"""
        q = str(query or "")
        scored = []
        for it in self.items:
            sim = similarity(q, it["text"])
            boost = 0.0
            if it.get("pinned"):
                boost += 0.12
            if it.get("kind") == "system" and classify_query(q) == "sysinfo":
                boost += 0.35
            if sim > 0.06 or boost >= 0.35:
                scored.append((sim + boost, "memory", it["text"], it.get("ts", "")))
        # 从历史会话中召回「用户问 → 已确认答复」对（跳过测试会话）
        if sessions and not OPINION_QUERY.search(q):
            for sid, msgs in sessions.items():
                if str(sid).startswith("__") or str(sid).startswith("_perm"):
                    continue
                if not isinstance(msgs, list):
                    continue
                for i, m in enumerate(msgs):
                    if not isinstance(m, dict) or m.get("role") != "user":
                        continue
                    uq = str(m.get("content", ""))
                    sim = similarity(q, uq)
                    if sim < 0.35:
                        continue
                    ans = ""
                    for nxt in msgs[i + 1:i + 4]:
                        if isinstance(nxt, dict) and nxt.get("role") == "assistant" and nxt.get("content"):
                            ans = str(nxt["content"]).strip()
                            break
                    if ans and not ans.startswith("本机环境如下：") and not self._conflicts_fact(ans):
                        scored.append((sim * 0.9, "history", f"问：{uq[:160]}\n答：{ans[:400]}", m.get("ts", "")))
        scored.sort(key=lambda x: -x[0])
        out, seen = [], set()
        for score, src, text, ts in scored:
            key = normalize(text)[:80]
            if key in seen:
                continue
            seen.add(key)
            out.append({"score": round(score, 3), "source": src, "text": text, "ts": ts})
            if len(out) >= limit:
                break
        return out

    def _conflicts_fact(self, ans):
        """历史答复中的 IPv4 若与已验证的本机事实冲突，则不作为可信结论复用。"""
        ips = [x for x in IPV4_RE.findall(str(ans or "")) if not x.startswith("127.")]
        if not ips:
            return False
        known = set()
        for it in self.items:
            if it.get("kind") == "system":
                known.update(IPV4_RE.findall(it["text"]))
        return bool(known) and any(ip not in known for ip in ips)

    def find_repeat_answer(self, query, sessions, threshold=0.92):
        """同一事实/状态问题再次提出时，直接复用已确认答复，不再从头思考。"""
        q = normalize(query)
        if not q or len(q) < 2 or REPEAT_EXCLUDE.search(str(query or "")) or OPINION_QUERY.search(str(query or "")):
            return None
        cands = []
        for sid, msgs in (sessions or {}).items():
            if str(sid).startswith("__") or str(sid).startswith("_perm") or not isinstance(msgs, list):
                continue
            for i, m in enumerate(msgs):
                if not isinstance(m, dict) or m.get("role") != "user":
                    continue
                u = str(m.get("content", ""))
                sim = 1.0 if normalize(u) == q else similarity(query, u)
                if sim < threshold:
                    continue
                ans = next((str(n.get("content", "")).strip() for n in msgs[i + 1:i + 3]
                            if isinstance(n, dict) and n.get("role") == "assistant" and n.get("content")), "")
                if (not ans or len(ans) > 1200 or self._conflicts_fact(ans)
                        or any(x in ans for x in ("已由用户停止", "工具执行失败", "权限不足"))):
                    continue
                cands.append((sim, str(m.get("ts", "")), ans, sid))
        if not cands:
            return None
        cands.sort(key=lambda x: (-x[0], x[1]))
        return {"answer": cands[0][2], "score": cands[0][0], "session": cands[0][3]}

    def capture_explicit(self, user_msg):
        m = EXPLICIT_MEMORY.match(str(user_msg or ""))
        if m and m.group(2).strip():
            return self.remember(m.group(2).strip(), "explicit", "用户明确要求", pinned=True)
        return None

    def capture_tool(self, tool_name, out, session=""):
        """自动沉淀工具返回的可信本机事实。"""
        text = str(out or "")
        if tool_name == "system_info":
            host = re.search(r"主机名：(.+)", text)
            ipv4 = re.search(r"本机 IPv4：(.+)", text)
            os_ = re.search(r"操作系统：(.+)", text)
            if ipv4:
                self.remember(f"本机 IPv4：{ipv4.group(1).strip()}", "system", session or "system_info", pinned=True)
            if host:
                self.remember(f"主机名：{host.group(1).strip()}", "system", session or "system_info")
            if os_:
                self.remember(f"操作系统：{os_.group(1).strip()}", "system", session or "system_info")

    def capture_dialogue(self, user_msg, assistant_text, session="", tool_names=()):
        """从对话中自动提取偏好与已验证事实。"""
        u = str(user_msg or "").strip()
        a = str(assistant_text or "").strip()
        if not u or not a:
            return 0
        added = 0
        if self.capture_explicit(u):
            added += 1
        for m in PREF_RE.finditer(u):
            seg = m.group(0).strip()
            if 6 <= len(seg) <= 80 and self.remember(seg, "preference", session):
                added += 1
        # 本机 IP 出现在回答且本轮确实调用过 system_info，作为可信事实沉淀
        if "system_info" in tool_names:
            ips = IPV4_RE.findall(a)
            real = [ip for ip in ips if not ip.startswith("127.")]
            if real and self.remember(f"本机 IPv4：{real[0]}", "system", session, pinned=True):
                added += 1
        return added


def format_sysinfo_answer(info_text: str, question: str) -> str:
    """将 system_info_text() 提炼成直接、可读、不啰嗦的中文答复。"""
    def grab(prefix):
        m = re.search(re.escape(prefix) + r"([^\r\n]+)", info_text)
        return m.group(1).strip() if m else ""

    ips = grab("本机 IPv4：")
    host = grab("主机名：")
    os_ = grab("操作系统：")
    cpu = grab("CPU 核数：")
    mem = grab("内存：")
    q = str(question or "")
    # 只问 IP 时回答简短；问整体配置时补齐关键项
    if re.search(r"(配置|硬件|系统|cpu|内存|主机名|环境|信息)", q, re.I) and not re.search(r"ip", q, re.I):
        lines = ["本机环境如下：", f"- 主机名：{host}" if host else "", f"- 操作系统：{os_}" if os_ else "",
                 f"- CPU：{cpu} 核" if cpu else "", f"- 内存：{mem}" if mem else "", f"- 本机 IPv4：{ips}" if ips else ""]
        return "\n".join(x for x in lines if x)
    parts = [f"本机 IPv4 地址为：{ips or '未检测到非回环 IPv4'}。"]
    if re.search(r"(配置|主机名|系统|cpu|内存)", q, re.I):
        extra = [x for x in [f"主机名：{host}" if host else "", f"操作系统：{os_}" if os_ else "",
                             f"CPU：{cpu} 核" if cpu else "", f"内存：{mem}" if mem else ""] if x]
        if extra:
            parts.append("其他系统信息：\n" + "\n".join("• " + x for x in extra))
    return "\n".join(parts)

# -*- coding: utf-8 -*-
"""Solve v5.5 全量回归测试（仅使用 Python 标准库）"""
import argparse
import gzip
import json
import os
import shutil
import sys
import time
import threading
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PASS = []
FAIL = []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append((name, detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (("  → " + str(detail)[:180]) if detail and not cond else ""))


class Client:
    def __init__(self, url, token=""):
        self.url = url.rstrip("/")
        self.token = token

    def req(self, method, path, body=None, raw=False, headers=None):
        hdr = {"Accept-Encoding": "gzip"}
        if self.token:
            hdr["Authorization"] = "Bearer " + self.token
        if headers:
            hdr.update(headers)
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdr["Content-Type"] = "application/json"
        r = urllib.request.Request(self.url + path, data=data, headers=hdr, method=method)
        try:
            with urllib.request.urlopen(r, timeout=90) as resp:
                blob = resp.read()
                hdrs = dict(resp.headers)
                code = resp.status
        except urllib.error.HTTPError as e:
            blob = e.read()
            hdrs = dict(e.headers)
            code = e.code
        if hdrs.get("Content-Encoding") == "gzip":
            blob = gzip.decompress(blob)
        out = blob if raw else json.loads(blob.decode("utf-8"))
        if not raw and code >= 400:
            out = {**(out if isinstance(out, dict) else {}), "__http_status": code}
        return out, hdrs

    def get(self, path, raw=False):
        return self.req("GET", path, raw=raw)

    def post(self, path, body=None):
        return self.req("POST", path, body)[0]

    def stream(self, path, body):
        """流式读取任意 SSE 接口，并在收到 approval 时立即异步放行。"""
        events = []
        hdr = {"Content-Type": "application/json"}
        if self.token:
            hdr["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.url + path,
                                     data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     headers=hdr, method="POST")
        with urllib.request.urlopen(req, timeout=240) as resp:
            ev = ""
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if line.startswith("event: "):
                    ev = line[7:].strip()
                elif line.startswith("data: "):
                    try:
                        d = json.loads(line[6:])
                    except Exception:
                        continue
                    events.append((ev, d))
                    if ev == "approval":
                        threading.Thread(target=lambda aid=d["id"]: self.post(
                            "/api/approval", {"id": aid, "decision": "allow"}), daemon=True).start()
                    elif ev == "permission_request":
                        threading.Thread(target=lambda aid=d["id"]: self.post(
                            "/api/permissions/decision", {"id": aid, "level": "always"}), daemon=True).start()
        return events

    def chat(self, message, session="__smoke__"):
        return self.stream("/api/chat", {"message": message, "session": session})


def run_main(c):
    # 固定测试模型为工具调用最稳的默认模型，避免用户手动切换影响回归断言
    c.post("/api/config", {"provider": "ollama", "active": "ollama", "model": "qwen3:1.7b"})
    # 模拟用户首次授权最高本地访问权限，否则工具会被权限闸门拦截
    c.post("/api/permissions/grant", {"level": "always"})
    print("\n=== 1. 服务健康与生产化响应 ===")
    h, hdr = c.get("/api/health")
    check("健康检查 status=ok", h.get("status") == "ok")
    check("版本信息", h.get("version") == "5.5.0", h.get("version"))
    check("工具数 >= 22", h.get("tools", 0) >= 22, h.get("tools"))
    check("安全响应头 nosniff", hdr.get("X-Content-Type-Options") == "nosniff")
    check("安全响应头 DENY", hdr.get("X-Frame-Options") == "DENY")
    index, ih = c.get("/", raw=True)
    check("首页 HTML 200", b"<title>Solve" in index and len(index) > 20000)
    check("首页 gzip 压缩", ih.get("Content-Encoding") == "gzip", ih.get("Content-Encoding"))
    fav, _ = c.get("/favicon.svg", raw=True)
    check("定制 favicon", fav.startswith(b"<svg"))
    cap = c.get("/api/capabilities")[0]
    check("能力清单 14 模块", len(cap.get("modules", [])) == 14, len(cap.get("modules", [])))
    check("能力清单 23 工具", len(cap.get("tools", [])) == 23, len(cap.get("tools", [])))

    print("\n=== 2. 模型与密钥安全 ===")
    prov = c.get("/api/providers")[0]
    check("接入 11 家厂商", len(prov["providers"]) == 11, len(prov["providers"]))
    check("响应不泄露明文 Key", all("api_key" not in v and "api_key_masked" in v for v in prov["providers"].values()))
    check("Ollama 在线", prov.get("ollama_online") is True)
    check("配置保存", c.post("/api/config", {"session": "__smoke__"}).get("ok") is True)
    c.post("/api/config", {"provider": "deepseek", "api_key": "sk-smoketest-1234567890abcdef"})
    prov2 = c.get("/api/providers")[0]
    check("Key 脱敏显示", prov2["providers"]["deepseek"]["api_key_masked"] == "sk-••••cdef",
          prov2["providers"]["deepseek"]["api_key_masked"])
    c.post("/api/config", {"provider": "deepseek", "api_key": "__KEEP__", "base_url": "https://api.deepseek.com/v1"})
    check("留空保留已有 Key", c.get("/api/providers")[0]["providers"]["deepseek"]["has_key"] is True)
    c.post("/api/config", {"provider": "deepseek", "clear_key": True})
    check("清除 Key 生效", c.get("/api/providers")[0]["providers"]["deepseek"]["has_key"] is False)
    check("连通性测试 Ollama", c.post("/api/test", {"provider": "ollama"}).get("ok") is True)
    bad = c.post("/api/config", {"provider": "__bad__"})
    check("非法厂商拒绝", bad.get("error") == "未知厂商" and bad.get("__http_status") == 400)

    print("\n=== 3. 技能库 ===")
    before = len(c.get("/api/skills")[0]["skills"])
    s = c.post("/api/skill/save", {"path": "custom/__smoke__/SKILL.md", "name": "smoke",
                                   "description": "回归测试技能", "content": "# Smoke\n\n执行测试步骤"})
    check("新建技能", s.get("ok"), s)
    skills = c.get("/api/skills")[0]["skills"]
    check("技能列表增加", len(skills) == before + 1)
    detail = c.get("/api/skill?path=custom/__smoke__/SKILL.md")[0]
    check("YAML frontmatter 解析", detail.get("name") == "smoke" and "Smoke" in detail.get("body", ""))
    check("删除技能", c.post("/api/skill/delete", {"path": "custom/__smoke__/SKILL.md"}).get("ok"))

    print("\n=== 4. 知识库 ===")
    c.post("/api/knowledge/save", {"path": "notes/__smoke__.md", "content": "SMOKE_TOKEN Solve 知识库回归验证\n第二行内容"})
    check("知识库检索命中", any("SMOKE_TOKEN" in h for h in c.get("/api/knowledge/search?q=SMOKE_TOKEN")[0]["hits"]))
    kf = c.get("/api/knowledge/file?path=notes/__smoke__.md")[0]
    check("读取知识文档", "第二行内容" in kf.get("content", ""))
    check("知识库路径越界拦截", "error" in c.get("/api/knowledge/file?path=../../server.py")[0])
    check("删除知识文档", c.post("/api/knowledge/delete", {"path": "notes/__smoke__.md"}).get("ok"))

    print("\n=== 5. 记忆库与会话 ===")
    old_mem = c.get("/api/memory")[0]["content"]
    c.post("/api/memory", {"content": "- 回归测试临时记忆\n"})
    check("记忆写入", "回归测试临时记忆" in c.get("/api/memory")[0]["content"])
    c.post("/api/memory", {"content": old_mem})
    check("记忆还原", c.get("/api/memory")[0]["content"] == old_mem)
    ex = c.get("/api/session/export?session=__smoke__")[0]
    check("会话导出 Markdown", "Solve" in ex.get("markdown", ""))
    check("会话重命名", c.post("/api/session/rename", {"session": "__smoke__", "name": "__smoke2__"}).get("ok"))
    check("重命名后查询", c.get("/api/session/export?session=__smoke2__")[0]["session"] == "__smoke2__")
    c.post("/api/session/delete", {"session": "__smoke2__"})
    c.post("/api/config", {"session": "__smoke__"})

    print("\n=== 6. 调度器 ===")
    j = c.post("/api/automations/save", {"job": {"name": "smoke-job", "prompt": "hi",
              "enabled": False, "schedule": {"type": "once", "at": "2099-01-01T09:00"}}})
    check("创建定时任务", j.get("ok"), j)
    jid = j["job"]["id"]
    check("任务列表", any(x["id"] == jid for x in c.get("/api/automations")[0]["jobs"]))
    check("立即运行触发", c.post("/api/automations/run", {"id": jid}).get("ok"))
    check("切换启用状态", c.post("/api/automations/toggle", {"id": jid}).get("ok"))
    check("删除定时任务", c.post("/api/automations/delete", {"id": jid}).get("ok"))
    check("运行记录接口", isinstance(c.get("/api/automations/runs")[0]["runs"], list))

    print("\n=== 7. 终端、工作区与撤销 ===")
    r = c.post("/api/run", {"command": "python --version"})
    check("终端真实执行", r.get("ok") and "Python" in r.get("output", ""), r)
    blocked_cmd = "for" + "mat Z:"
    r2 = c.post("/api/run", {"command": blocked_cmd})
    check("高危命令拦截", r2.get("ok") is False and "拦截" in r2.get("error", ""), r2)
    ws = c.get("/api/workspace")[0]
    check("工作区文件树", len(ws["tree"]) > 10 and ws["root"])
    check("工作区路径越界拦截", "error" in c.get("/api/file?path=../../server.py")[0])
    f = c.get("/api/file?path=wb-agent/favicon.svg")[0]
    check("文件预览", "<svg" in f.get("content", ""))

    print("\n=== 8. 审计与用量 ===")
    check("工具演示 5 项", len(c.post("/api/demo")["tools"]) == 5)
    u = c.get("/api/usage")[0]
    check("用量统计", u["sessions"] >= 1 and u["tool_calls"] > 0 and u["version"] == "5.5.0", u)
    check("审计记录", len(c.get("/api/audit?limit=20")[0]["items"]) > 0)
    check("审计 limit 限幅", len(c.get("/api/audit?limit=999999")[0]["items"]) <= 1000)

    print("\n=== 9. SSE 对话与审批链 ===")
    e1 = c.chat("用一句话介绍你自己", "__chat1__")
    a1 = "".join(d.get("text", "") for ev, d in e1 if ev == "token")
    check("纯文本流式输出", len(a1) > 5, a1[:80])
    check("无错误事件", not [d for ev, d in e1 if ev == "error"])
    orig_mode = c.get("/api/providers")[0].get("permission_mode", "ask")
    # 工具链断言需要 ask 权限闸门 + 3B 以上稳定工具调用模型；测完恢复最高权限与原模型
    c.post("/api/permissions/reset", {})
    c.post("/api/config", {"permission_mode": "ask", "model": "qwen3:1.7b"})
    e2 = c.chat("只调用 run_command 工具，在 wb-agent 目录执行 python --version，然后报告版本号。不要调用其他工具。", "__chat2__")
    tools = [d["name"] for ev, d in e2 if ev == "tool"]
    check("触发工具调用", len(tools) >= 1, tools)
    check("审批事件出现", any(ev in ("approval", "permission_request") for ev, d in e2))
    check("命令工具真实执行", any(d["name"] == "run_command" and "Python" in d["result"] for ev, d in e2 if ev == "tool"))
    a2 = "".join(d.get("text", "") for ev, d in e2 if ev == "token")
    check("工具链后给出中文总结", len(a2) > 5, a2[:120])
    check("done 事件收尾", any(ev == "done" for ev, d in e2))
    c.post("/api/config", {"permission_mode": orig_mode, "model": "qwen3:1.7b"})
    c.post("/api/permissions/grant", {"level": "always"})
    e3 = c.chat("用 todo_write 列出两步计划：探查工作区、验证测试结果", "__chat3__")
    check("任务清单工具可调用", any(d["name"] == "todo_write" for ev, d in e3 if ev == "tool"))

    c.post("/api/session/delete", {"session": "__chat1__"})
    c.post("/api/session/delete", {"session": "__chat2__"})
    c.post("/api/session/delete", {"session": "__chat3__"})
    c.post("/api/todos/clear", {})


def run_v5(c):
    print("\n=== 10. V5 协作与工程化能力 ===")
    h, _ = c.get("/api/health")
    check("V5 版本号", h.get("version") == "5.5.0", h.get("version"))
    check("工具数 ≥ 22", h.get("tools", 0) >= 22, h.get("tools"))

    ix = c.get("/api/index")[0]
    check("代码索引已建立", ix.get("stats", {}).get("symbols", 0) > 20, ix.get("stats"))
    hits = c.get("/api/index/search?q=CodeIndex")[0].get("hits", [])
    check("符号检索命中", any("CodeIndex" in x for x in hits), hits[:2])
    check("重建索引成功", c.post("/api/index/rebuild", {}).get("stats", {}).get("files", 0) > 0)

    v = c.post("/api/verify", {"path": "wb-agent/server.py"})
    check("质量门禁-合法 Python", v.get("ok") is True, v)
    probe = BASE / "__verify_probe__.py"
    probe.write_text("def broken(:\n    pass\n", encoding="utf-8")
    try:
        v2 = c.post("/api/verify", {"path": "wb-agent/__verify_probe__.py"})
        check("质量门禁-语法错误识别", v2.get("ok") is False and "语法" in v2.get("message", ""), v2)
    finally:
        probe.unlink(missing_ok=True)

    cp = c.post("/api/checkpoint", {"name": "__smoke_cp__"})
    check("检查点创建", cp.get("ok") is True and cp.get("files", 0) > 0, cp)
    cps = c.get("/api/checkpoints")[0].get("checkpoints", [])
    check("检查点列表", any(x["id"] == cp["id"] for x in cps))
    rst = c.post("/api/checkpoint/restore", {"id": cp["id"]})
    check("检查点恢复", rst.get("ok") is True and rst.get("restored_files", 0) > 0, rst)
    check("检查点删除", c.post("/api/checkpoint/delete", {"id": cp["id"]}).get("ok") is True)

    ctx = c.get("/api/context?session=default")[0]
    check("上下文预算接口", "used" in ctx and ctx.get("total", 0) > 0 and "effective_window" in ctx, ctx)
    roles = c.get("/api/crew/roles")[0].get("roles", [])
    check("协作角色 4 个", len(roles) == 4, [r["name"] for r in roles])

    plan = c.post("/api/plan/create", {"message": "列出 wb-agent 目录的文件并总结结构"})
    check("结构化计划生成", plan.get("ok") is True and len(plan.get("steps", [])) >= 2, plan.get("steps"))
    evs = c.stream("/api/plan/execute", {"plan": plan, "message": "执行已批准计划"})
    check("计划执行 SSE 收尾", any(e == "done" for e, _ in evs) and any(e == "plan" for e, _ in evs))

    evs2 = c.stream("/api/crew/run", {"message": "只做只读审查：指出 server.py 中一处潜在安全风险，不修改任何文件"})
    kinds = {e for e, _ in evs2}
    check("多角色协作流水线", {"crew_role", "crew_output", "crew_done"}.issubset(kinds), sorted(kinds))
    check("协作无异常", not any(e == "error" for e, _ in evs2), [d for e, d in evs2 if e == "error"])

    # MCP 协议总线：临时挂载 echo 测试服务并验证工具注册与调用
    mcp_cfg = BASE / "mcp.json"
    original = mcp_cfg.read_text(encoding="utf-8") if mcp_cfg.exists() else '{"mcpServers":{}}'
    try:
        mcp_cfg.write_text(json.dumps({"mcpServers": {
            "echo": {"command": sys.executable, "args": [str(BASE / "tests" / "mcp_echo.py")]}}}, ensure_ascii=False),
            encoding="utf-8")
        reloaded = c.post("/api/mcp/reload", {})
        check("MCP 服务连接", reloaded.get("servers", {}).get("echo", {}).get("ok") is True, reloaded.get("servers"))
        check("MCP 工具注册", "mcp__echo__add" in reloaded.get("tools", []), reloaded.get("tools"))

        sys.path.insert(0, str(BASE))
        import v5_core
        mgr = v5_core.MCPManager(mcp_cfg, BASE)
        mgr.start()
        try:
            r = mgr.call("mcp__echo__add", {"a": 7, "b": 8})
            check("MCP 工具真实调用", r.strip() == "15.0", r)
        finally:
            mgr.stop()
    finally:
        mcp_cfg.write_text(original, encoding="utf-8")
        c.post("/api/mcp/reload", {})


def run_v51(c):
    print("\n=== 12. V5.1 混合检索 / 故障转移 / 运行轨迹 ===")
    h, _ = c.get("/api/health")
    check("V5.1 健康指标齐全", all(k in h for k in ("router_enabled", "fallback_count", "runs_recorded", "rag_chunks")), h)
    cap = c.get("/api/capabilities")[0]
    check("V5.1 能力清单", set(cap.get("v5_1", {})) == {"rag", "router", "ledger"}, cap.get("v5_1"))
    check("模块数仍为 14", len(cap["modules"]) == 14)
    check("原生工具仍为 23", len(cap["tools"]) == 23)

    # 混合语义检索：用同义描述命中，而非仅精确关键词
    c.post("/api/knowledge/save", {"path": "notes/__rag_a__.md",
        "content": "# 部署运维手册\n\n生产环境上线前需要执行灰度发布、健康检查与回滚预案。\n"})
    c.post("/api/knowledge/save", {"path": "notes/__rag_b__.md",
        "content": "# 财务报销规范\n\n差旅票据需在月底前提交，按部门审批流完成核销。\n"})
    try:
        st = c.get("/api/knowledge/stats")[0]
        check("RAG 索引统计", st.get("documents", 0) >= 2 and st.get("chunks", 0) >= 2, st)
        q = c.get("/api/knowledge/query?q=" + urllib.parse.quote("灰度上线回滚预案") + "&limit=5")[0]
        check("混合检索模式", q.get("mode") == "hybrid" and isinstance(q.get("elapsed_ms"), (int, float)))
        check("语义+词法命中正确文档", bool(q.get("hits")) and q["hits"][0]["path"] == "notes/__rag_a__.md",
              [x["path"] for x in q.get("hits", [])[:3]])
        check("结果包含相关度与出处", all("score" in x and "line" in x and "snippet" in x for x in q["hits"]))
        q2 = c.get("/api/knowledge/query?q=" + urllib.parse.quote("上线流程 健康检查"))[0]
        check("多词组合检索", any("__rag_a__" in x["path"] for x in q2.get("hits", [])))
        legacy = c.get("/api/knowledge/search?q=" + urllib.parse.quote("灰度发布"))[0]
        check("旧检索接口向后兼容", bool(legacy.get("hits")) and bool(legacy.get("ranked")))
        check("空查询不报错", c.get("/api/knowledge/query?q=")[0]["hits"] == [])
        rb = c.post("/api/knowledge/reindex", {})
        check("强制重建语义索引", rb.get("ok") is True and rb.get("chunks", 0) >= 2, rb)
    finally:
        c.post("/api/knowledge/delete", {"path": "notes/__rag_a__.md"})
        c.post("/api/knowledge/delete", {"path": "notes/__rag_b__.md"})

    # 模型路由：保存原状态，测试主备链路与真实故障转移
    orig_router = c.get("/api/router")[0]["settings"]
    orig_prov = c.get("/api/providers")[0]
    orig_custom = orig_prov["providers"]["custom"]
    try:
        bad = c.post("/api/router", {"enabled": True, "fallbacks": [
            {"provider": "ollama", "model": "qwen3:1.7b"}, {"provider": "__invalid__", "model": "x"}]})
        check("路由配置过滤非法厂商", bad.get("ok") is True and len(bad["settings"]["fallbacks"]) == 1, bad)
        c.post("/api/config", {"provider": "custom", "active": "custom",
                               "api_key": "sk-smoke-unreachable",
                               "base_url": "http://127.0.0.1:9/v1"})
        check("候选链去重后含主备两级", len(c.get("/api/router")[0]["chain"]) >= 2, c.get("/api/router")[0])
        probe = c.post("/api/router/probe", {})
        check("链路连通探测", probe.get("ok") is True and len(probe.get("results", [])) >= 2
              and any(x["ok"] for x in probe["results"]), probe)
        evs = c.stream("/api/chat", {"provider": "custom", "model": "unreachable-model",
                                     "message": "只回答两个字：可用", "session": "__failover__"})
        routes = [d for e, d in evs if e == "route"]
        check("主模型不可达时自动故障转移", len(routes) >= 1 and "qwen3:1.7b" in routes[0]["to"], routes)
        check("故障转移原因可读", bool(routes and routes[0].get("reason")), routes[:1])
        check("降级后由备选模型产出答案", any(e == "token" for e, _ in evs) and not any(e == "error" for e, _ in evs))
        # 运行轨迹账本
        meta = next((d for e, d in evs if e == "meta"), {})
        rid = meta.get("run_id", "")
        check("SSE meta 包含 run_id 与链长", bool(rid) and meta.get("failover_chain", 0) >= 2, meta)
        rec = c.get("/api/runs/detail?id=" + rid)[0]
        check("运行轨迹详情记录降级", rec.get("status") == "ok" and len(rec.get("failovers", [])) >= 1, rec)
        runs = c.get("/api/runs?limit=20")[0]["runs"]
        check("运行轨迹列表", any(x["id"] == rid for x in runs), len(runs))
        m = c.get("/api/runs/metrics")[0]
        check("运行指标聚合", m.get("total", 0) >= 1 and m.get("failovers", 0) >= 1 and "p95_ms" in m, m)
        check("运行记录不存在返回 404", c.get("/api/runs/detail?id=__nope__")[0].get("error") == "运行记录不存在")
    finally:
        c.post("/api/config", {"provider": "custom",
                               "clear_key": not orig_custom.get("has_key"),
                               "base_url": orig_custom.get("base_url", "http://localhost:8000/v1"),
                               "active": orig_prov.get("active", "ollama"), "model": orig_prov.get("model", "qwen3:1.7b")})
        c.post("/api/router", orig_router)
        c.post("/api/session/delete", {"session": "__failover__"})
        c.post("/api/runs/clear", {})
    check("轨迹清空生效", c.get("/api/runs/metrics")[0]["total"] == 0)


def run_v52(c):
    print("\n=== 13. V5.2 IDE 编译运行 / 零 Key 本地模型中心 ===")
    h, _ = c.get("/api/health")
    check("V5.2 健康指标", h.get("version") == "5.5.0" and h.get("ide") is True
          and isinstance(h.get("local_engines"), list), h)
    cap = c.get("/api/capabilities")[0]
    check("V5.2 能力清单", set(cap.get("v5_2", {})) == {"ide", "local"}, cap.get("v5_2"))
    check("V5.3 能力清单", set(cap.get("v5_3", {})) == {"search", "autofix"}, cap.get("v5_3"))

    tc = c.get("/api/ide/toolchains")[0]
    check("编译器探测含 Python/Node/Javac", all(k in tc["toolchains"] for k in ("python", "node", "javac"))
          and tc["toolchains"]["python"]["available"], list(tc["toolchains"]))
    py_cap = c.get("/api/ide/capabilities?path=" + urllib.parse.quote("wb-agent/server.py"))[0]
    check("Python 能力识别", py_cap["language"] == "Python" and "check" in py_cap["actions"]
          and "run" in py_cap["actions"] and py_cap["ready"], py_cap)
    json_cap = c.get("/api/ide/capabilities?path=" + urllib.parse.quote("wb-agent/config.json"))[0]
    check("JSON 内置校验识别", json_cap["language"] == "JSON" and json_cap["ready"], json_cap)
    srch = c.get("/api/ide/search?q=" + urllib.parse.quote("VERSION ="))[0]
    check("IDE 全局逐行检索", len(srch.get("hits", [])) >= 1
          and any(h["path"].endswith("server.py") and h["line"] > 0 for h in srch["hits"]), srch)
    check("IDE 空查询安全返回", c.get("/api/ide/search?q=")[0].get("hits") == [])

    # 真实保存 → 编译运行 → 错误诊断 → 越界拦截
    good, bad = BASE / "_smoke_ide_ok.py", BASE / "_smoke_ide_bad.py"
    bad_json = BASE / "_smoke_ide_bad.json"
    try:
        check("IDE 保存文件", c.post("/api/ide/save", {"path": "_smoke_ide_ok.py",
              "content": 'print("IDE_OK", 6 * 7)\n'}).get("ok") is True)
        c.post("/api/ide/save", {"path": "_smoke_ide_bad.py", "content": "def broken(:\n    pass\n"})
        c.post("/api/ide/save", {"path": "_smoke_ide_bad.json", "content": '{"a": 1,\n "b": }\n'})
        r1 = c.post("/api/ide/run", {"path": "_smoke_ide_ok.py", "action": "run"})
        check("Python 编译并运行成功", r1.get("ok") is True and "IDE_OK 42" in r1.get("output", ""), r1)
        check("运行耗时与命令记录", r1.get("duration_ms", 0) >= 0 and bool(r1.get("command")))
        r2 = c.post("/api/ide/run", {"path": "_smoke_ide_bad.py", "action": "check"})
        check("Python 语法错误被捕获", r2.get("ok") is False and len(r2.get("diagnostics", [])) >= 1)
        check("诊断定位到正确行号", any(d["line"] == 1 for d in r2.get("diagnostics", [])),
              r2.get("diagnostics"))
        r3 = c.post("/api/ide/run", {"path": "_smoke_ide_bad.json", "action": "check"})
        check("JSON 内置校验给出行列", r3.get("ok") is False
              and any(d["line"] == 2 and d["col"] == 7 for d in r3.get("diagnostics", [])),
              r3.get("diagnostics"))
        r4 = c.post("/api/ide/run", {"path": "../../../server.py", "action": "check"})
        check("IDE 路径越界被拒绝", "越界" in str(r4.get("error", "")) or r4.get("ok") is False, r4)
        r5 = c.post("/api/ide/save", {"path": "../outside_smoke.txt", "content": "x"})
        check("IDE 保存路径越界被拒绝", bool(r5.get("error")), r5)
    finally:
        for p in (good, bad, bad_json):
            if p.exists():
                p.unlink()

    engines = c.get("/api/local/engines")[0]
    check("探测 8 类零 Key 本地运行时", len(engines["engines"]) == 8
          and engines["engines"][0]["online"] is True, [e["id"] for e in engines["engines"]])
    cat = c.get("/api/local/catalog")[0]
    check("本地模型目录与预设", len(cat["catalog"]) >= 6 and len(cat["presets"]) >= 5
          and "hf-mirror" in cat["mirrors"])
    scan = c.post("/api/local/scan", {})
    check("本机运行时重扫", len(scan["engines"]) == 8 and any(e["online"] for e in scan["engines"]))
    gguf = c.get("/api/local/gguf/list")[0]
    check("本地 GGUF 目录可读", isinstance(gguf.get("files"), list) and bool(gguf.get("dir")))
    try:
        hf = {}
        for _ in range(3):
            hf = c.get("/api/local/hf/files?repo=" + urllib.parse.quote("Qwen/Qwen2.5-3B-Instruct-GGUF"))[0]
            if hf.get("ok"):
                break
            time.sleep(1)
        if "429" in str(hf.get("error") or ""):
            print("  [WARN] HF 限流 429，跳过仓库查询断言")
        else:
            check("Hugging Face 零 Key 列出 GGUF", hf.get("ok") is True
                  and "qwen2.5-3b-instruct-q4_k_m.gguf" in hf.get("files", []),
                  hf.get("error") or len(hf.get("files", [])))
    except Exception as e:
        print("  [WARN] HF 网络不可达，跳过零 Key 仓库查询断言:", str(e)[:100])
    html = (BASE / "index.html").read_text(encoding="utf-8")
    check("输入栏多余预设按钮已移除", all(x not in html for x in ("探查工作区", "代码搜索", "技能库</button>", "工具演示</button>")))
    check("前端 IDE 与本地模型中心存在", all(x in html for x in ("ideView", "ideRunBtn", "openLocalCenter", "lmDownload")))


def run_v54(c):
    print("\n=== 14. V5.4 全深度文件树 / IDE 编辑工具 / 本机环境查询 ===")
    h, _ = c.get("/api/health")
    check("V5.4 版本号与工具数", h.get("version") == "5.5.0" and h.get("tools", 0) >= 23, h)
    cap = c.get("/api/capabilities")[0]
    check("V5.4 能力清单", set(cap.get("v5_4", {})) == {"tree", "editor", "sysinfo"}, cap.get("v5_4"))
    names = [t["function"]["name"] for t in c.get("/api/tools")[0]["tools"]] if "/api/tools" in str(cap) else []
    if not names:
        # 通过 /api/capabilities 的 tools 列表确认 system_info
        names = cap.get("tools", [])
    check("system_info 工具已注册", "system_info" in names, names[:5])

    si = c.get("/api/system/info")[0]
    check("本机环境含真实 IPv4", "本机 IPv4：" in si.get("info", "")
          and "127.0.0.1" not in si["info"].split("本机 IPv4：")[1].split("\n")[0], si.get("info", "")[:120])

    kids = c.get("/api/workspace/children?path=" + urllib.parse.quote("acchrom-cims-web/src/utils"))[0]
    check("深层目录按需加载", any(k["name"].endswith(".ts") for k in kids.get("children", [])),
          [k["name"] for k in kids.get("children", [])][:5])
    files = c.get("/api/workspace/files?q=" + urllib.parse.quote("publicWorker"))[0]
    check("完整文件索引模糊匹配", files.get("total", 0) > 500
          and "acchrom-cims-web/public/worker.js" in files.get("files", []), files)
    check("目录列表越界被拒绝", bool(c.get("/api/workspace/children?path=../../../")[0].get("error")))

    tmp = BASE / "_smoke_edit.txt"
    batch = BASE / "_smoke_batch"
    try:
        tmp.write_text("alpha beta\nalpha gamma\n", encoding="utf-8")
        r1 = c.post("/api/ide/replace", {"path": "wb-agent/_smoke_edit.txt", "find": "alpha", "replace": "OMEGA"})
        check("IDE 单处替换与 diff", r1.get("ok") and r1.get("count") == 1
              and "OMEGA beta" in tmp.read_text(encoding="utf-8") and "--- a/" in r1.get("diff", ""), r1)
        r2 = c.post("/api/ide/replace", {"path": "wb-agent/_smoke_edit.txt", "find": "alpha", "replace": "DELTA", "all": True})
        check("IDE 全部替换", r2.get("ok") and r2.get("count") == 1 and "DELTA gamma" in tmp.read_text(encoding="utf-8"), r2)
        r3 = c.post("/api/ide/apply-edit", {"path": "wb-agent/_smoke_edit.txt", "old_text": "a", "new_text": "X"})
        check("非唯一 old_text 被拒绝", bool(r3.get("error")), r3)
        r4 = c.post("/api/ide/apply-edit", {"path": "wb-agent/_smoke_edit.txt",
                                           "old_text": "OMEGA beta", "new_text": "FIRST beta"})
        check("精确补丁应用", r4.get("ok") and "FIRST beta" in tmp.read_text(encoding="utf-8"), r4)

        jf = BASE / "_smoke_fmt.json"
        jf.write_text('{"a":1,"b":2}', encoding="utf-8")
        rf = c.post("/api/ide/format", {"path": "wb-agent/_smoke_fmt.json"})
        check("JSON 精确格式化", rf.get("ok") and rf.get("mode") == "json"
              and '\n  "a": 1' in rf.get("content", ""), rf)
        jf.unlink()

        batch.mkdir(exist_ok=True)
        (batch / "a.txt").write_text("TOKEN one\n", encoding="utf-8")
        (batch / "b.txt").write_text("TOKEN two\n", encoding="utf-8")
        rb = c.post("/api/ide/batch-replace", {"path": "wb-agent/_smoke_batch", "find": "TOKEN", "replace": "REPLACED"})
        check("工作区批量替换", rb.get("ok") and rb.get("total") == 2
              and "REPLACED one" in (batch / "a.txt").read_text(encoding="utf-8"), rb)
    finally:
        if tmp.exists():
            tmp.unlink()
        if batch.exists():
            shutil.rmtree(batch)

    html = (BASE / "index.html").read_text(encoding="utf-8")
    check("前端懒加载树与 Ctrl+P", all(k in html for k in ("treeLoad(", "qoSearch(", "Ctrl+P", "ideCloseTab(")), True)
    check("前端编辑工具齐全", all(k in html for k in ("ideFormat(", "ideComment(", "ideUndo(", "ideBatchReplace(")), True)


def run_v55(c):
    """V5.5：本地访问授权闸门 + 推理思考链。"""
    import threading
    import time
    import reasoning_core

    print("\n=== 8. V5.5 本地访问授权与思考链 ===")
    p0, _ = c.get("/api/permissions")
    check("权限状态接口可用", p0.get("level") in ("unset", "always", "session", "once", "denied"), p0)
    check("授权范围包含 5 类本机能力",
          set(p0.get("scopes", {})) == {"system_info", "workspace_read", "workspace_write", "terminal", "network"},
          list(p0.get("scopes", {})))
    check("每个范围含名称与风险等级",
          all(v.get("name") and v.get("risk") and v.get("desc") for v in p0["scopes"].values()), p0["scopes"])

    cap, _ = c.get("/api/capabilities")
    check("V5.5 能力清单", set(cap.get("v5_5", {})) == {"permission", "reasoning"}, cap.get("v5_5"))

    # 思考链拆分单元测试
    th, ans = reasoning_core.split_thinking("<think>先取证</think>最终答案")
    check("think 标签拆分为推理与正文", th == "先取证" and ans == "最终答案", (th, ans))
    sp = reasoning_core.ThinkSplitter()
    for ch in ["答<thi", "nk>推", "理</thi", "nk>结", "论"]:
        sp.feed(ch)
    th2, ans2 = sp.finalize()
    check("跨 chunk 标签流式拆分", th2 == "推理" and ans2 == "答结论", (th2, ans2))
    check("原生思考模型识别", reasoning_core.is_native_thinking("qwen3-4b-reason-local")
          and not reasoning_core.is_native_thinking("qwen2.5:3b"))

    c.post("/api/config", {"deep_think": True})
    h, _ = c.get("/api/health")
    check("深度思考开关持久化", h.get("deep_think") is True, h.get("deep_think"))

    try:
        c.post("/api/permissions/reset", {})
        st = c.post("/api/permissions/grant", {"level": "always"})
        check("授予最高权限", st["permissions"]["level"] == "always" and st["permissions"]["granted"], st)
        c.post("/api/permissions/revoke", {})
        st = c.get("/api/permissions")[0]
        check("撤销本地访问", st["level"] == "denied" and not st["granted"], st)

        # 端到端：未授权触发 permission_request → 用户批准 → 工具真实执行（最多 3 次以消除小模型抽样波动）
        events, kinds = [], set()
        hdr = {"Content-Type": "application/json"}
        if c.token:
            hdr["Authorization"] = "Bearer " + c.token
        for attempt in range(3):
            c.post("/api/permissions/reset", {})
            decided = []
            events = []
            body = json.dumps({
                "message": "必须调用 list_files 工具列出 wb-agent 目录文件，只调用这一个工具，不要凭空回答。",
                "session": "__smoke_perm_" + str(int(time.time() * 1000)) + "_" + str(attempt),
                "provider": "ollama", "model": "qwen3:1.7b",
                "deep_think": True}).encode()
            req = urllib.request.Request(c.url + "/api/chat", data=body, headers=hdr, method="POST")

            def decide():
                for _ in range(750):
                    for e, d in list(events):
                        if e == "permission_request" and not decided:
                            decided.append(True)
                            c.post("/api/permissions/decision", {"id": d["id"], "level": "always"})
                            return
                    time.sleep(0.2)

            th = threading.Thread(target=decide, daemon=True)
            th.start()
            ev = ""
            with urllib.request.urlopen(req, timeout=150) as r:
                for line in r:
                    s = line.decode("utf-8", errors="replace").strip()
                    if s.startswith("event:"):
                        ev = s[6:].strip()
                    elif s.startswith("data:"):
                        try:
                            events.append((ev, json.loads(s[5:].strip())))
                        except Exception:
                            pass
            kinds = {e for e, _ in events}
            if "permission_request" in kinds:
                break
        check("触发本地访问授权请求", "permission_request" in kinds, sorted(kinds))
        check("授权后出现思考链事件", "reasoning" in kinds, sorted(kinds))
        tools = [d for e, d in events if e == "tool" and d.get("name") == "list_files"]
        check("授权后 list_files 真实执行",
              bool(tools) and "wb-agent" in str(tools[0].get("args", ""))
              and "server.py" in str(tools[0].get("result", "")), tools[:1])
        check("思考链文本不混入正文 token",
              "关键事实：" not in "".join(str(d.get("text", "")) for e, d in events if e == "token"))
        # 事实类问题走确定性直答，不经模型猜测，也不应编造 IPv4
        fact_events = c.stream("/api/chat", {"message": "本机ip是多少", "session": "__smoke_fact__",
                                             "provider": "ollama", "model": "qwen3:1.7b", "deep_think": True})
        fact_tools = [d for e, d in fact_events if e == "tool" and d.get("name") == "system_info"]
        check("本机 IP 事实直答真实取证", bool(fact_tools) and "IPv4" in str(fact_tools[0].get("result", "")), fact_tools[:1])
        c.post("/api/permissions/reset", {})
    finally:
        c.post("/api/config", {"deep_think": True})
        c.post("/api/permissions/grant", {"level": "always"})
        for s in (c.get("/api/providers")[0].get("sessions") or []):
            if s.startswith("__smoke_perm_") or s == "__smoke_fact__":
                c.post("/api/session/delete", {"session": s})


def run_auth_test(url, token):
    print("\n=== 11. 访问令牌鉴权（独立实例） ===")
    env = os.environ.copy()
    env.update({"WB_PORT": "8099", "WB_HOST": "127.0.0.1", "WB_ACCESS_TOKEN": token,
                "WB_DATA_DIR": str(BASE / "_auth_test_data")})
    p = subprocess.Popen([sys.executable, str(BASE / "server.py")], cwd=str(BASE), env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        c = Client(url.replace(":8090", ":8099"))
        for _ in range(20):
            try:
                c.get("/api/health")
                break
            except Exception:
                time.sleep(0.3)
        denied, _ = c.get("/api/providers")
        check("无令牌访问被拒", denied.get("__http_status") == 401, denied)
        ok, _ = c.req("GET", "/api/providers", headers={"X-Access-Token": token})
        check("正确令牌放行", "providers" in ok, ok)
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8090")
    ap.add_argument("--token", default=os.environ.get("WB_ACCESS_TOKEN", ""))
    ap.add_argument("--auth-test", action="store_true")
    args = ap.parse_args()
    cli = Client(args.url, args.token)
    prov0 = cli.get("/api/providers")[0]
    orig_active, orig_model = prov0.get("active"), prov0.get("model")
    orig_deep = cli.get("/api/health")[0].get("deep_think", True)
    for fn in (run_main, run_v5, run_v51, run_v52, run_v54, run_v55):
        # 每个测试段前锁定轻量稳定模型并关闭前置推理，避免用户手动切换或思考耗时拖慢回归；
        # V5.5 段会自行开启深度思考做专项验证
        cli.post("/api/config", {"provider": "ollama", "active": "ollama",
                                 "model": "qwen3:1.7b", "deep_think": False})
        fn(cli)
    if orig_active and orig_model:
        cli.post("/api/config", {"provider": orig_active, "active": orig_active,
                                 "model": orig_model, "deep_think": orig_deep})
    if args.auth_test:
        run_auth_test(args.url, "smoke-secret-token-987654")
    print(f"\n===== RESULT: {len(PASS)} PASS / {len(FAIL)} FAIL =====")
    if FAIL:
        for n, d in FAIL:
            print("  FAILED:", n, d)
        sys.exit(1)

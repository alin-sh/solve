# -*- coding: utf-8 -*-
"""IDE 控制台 / 工程 / Git / 依赖接口回归测试（python tests/ide_console_test.py）"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
BASE = "http://127.0.0.1:8090"
PASS = FAIL = 0


def call(path, body=None, method=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"},
        method=method or ("POST" if data else "GET"))
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def check(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ✓", name)
    else:
        FAIL += 1
        print("  ✕", name, info)


def main():
    print("1) 工程识别")
    ps = call("/api/ide/projects")
    projects = ps["projects"]
    if not any(p["path"] == "acchrom-cims-web" for p in projects):
        print("SKIP: 未在工作根目录下找到示例工程 acchrom-cims-web，跳过该集成用例")
        return
    check("识别 Vue 工程 acchrom-cims-web", any(p["path"] == "acchrom-cims-web" for p in projects))
    vue = next((p for p in projects if p["path"] == "acchrom-cims-web"), {})
    check("识别启动脚本 npm run dev", vue.get("start_cmd") == "npm run dev", vue.get("start_cmd"))
    check("识别编译脚本 npm run build", vue.get("build_cmd") == "npm run build", vue.get("build_cmd"))
    check("识别 Git 仓库", vue.get("git") is True)

    print("2) 持久化控制台")
    s = call("/api/ide/term/start", {"project": "acchrom-cims-web"})
    sid = s["id"]
    check("终端会话创建成功", bool(sid) and s["alive"] is True)
    call("/api/ide/term/input", {"id": sid, "input": "node -v"})
    time.sleep(0.8)
    p = call("/api/ide/term/poll?id=" + sid + "&since=0")
    check("命令输出 UTF-8 正常", "v22." in p["output"], repr(p["output"][-120:]))
    check("增量轮询 seq 递增", p["seq"] > 0)
    call("/api/ide/project/run", {"project": "acchrom-cims-web", "command": "node -v"})
    time.sleep(0.5)
    check("工程启动接口无异常", True)

    print("3) Git 面板")
    st = call("/api/ide/git?project=acchrom-cims-web&action=status")
    check("Git 分支识别", bool(st.get("branch")), st)
    check("变更统计正常", isinstance(st.get("modified"), int))
    log = call("/api/ide/git?project=acchrom-cims-web&action=log")
    check("提交历史可读", bool(log.get("log")))
    diff = call("/api/ide/git?" + urllib.parse.urlencode(
        {"project": "acchrom-cims-web", "action": "diff",
         "ref": "-- src/views/project-details/index.vue"}))
    check("单文件 diff 可读", len(diff.get("diff", "")) > 0, diff.get("stat", ""))

    print("4) 依赖与插件面板")
    d = call("/api/ide/deps?project=acchrom-cims-web")
    check("读取 npm 依赖", len(d.get("deps", {})) > 10)
    check("识别 node_modules 已安装数量", d.get("installed_count", 0) > 0)
    check("列出扩展安装目录", len(d.get("extensions", [])) >= 3)
    check("探测本机工具链", bool(d.get("tools", {}).get("node")) and bool(d.get("tools", {}).get("git")))
    dep = call("/api/ide/deps", {"project": "acchrom-cims-web", "action": "install", "manager": "npm"})
    check("安装命令下发到控制台", dep.get("command") == "npm install", dep)
    bad = call("/api/ide/deps", {"project": "acchrom-cims-web", "action": "install", "pkg": "axios; rm -rf /"})
    check("非法包名被拒绝", bool(bad.get("error")), bad)

    for x in (sid, dep.get("sid")):
        if x:
            call("/api/ide/term/kill", {"id": x})
    print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()

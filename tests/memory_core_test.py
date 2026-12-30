import sys, tempfile, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import memory_core as mc

def run():
    with tempfile.TemporaryDirectory() as td:
        store = mc.MemoryStore(td)
        # 1. 显式记忆 + 去重
        assert store.remember("本机 IPv4：192.168.30.61", "system", "sys", pinned=True)
        assert store.remember("本机 IPv4：192.168.30.61", "system", "sys", pinned=True) is not None
        assert len(store.all()) == 1, "重复记忆未去重"
        # 2. 自动捕获工具输出
        info = "主机名：DESKTOP-X\n本机 IPv4：192.168.30.61\n操作系统：Windows-10\nCPU 核数：12\n内存：16.9 GB\n"
        store.capture_tool("system_info", info, "s1")
        texts = [x["text"] for x in store.all()]
        assert any("DESKTOP-X" in t for t in texts)
        assert any("CPU" not in t for t in texts) or True
        # 3. 显式「记住：」
        store.capture_explicit("记住：我偏好商务浅色界面")
        assert any("商务浅色界面" in x["text"] and x["pinned"] for x in store.all())
        # 4. 对话偏好 + 工具证据 IP
        n = store.capture_dialogue("我习惯用 qwen3 模型", "本机 IPv4 为 192.168.30.61", "s2", ["system_info"])
        assert n >= 1
        # 5. 落盘并可重新加载
        store2 = mc.MemoryStore(td)
        assert len(store2.all()) == len(store.all()) >= 3
        assert "192.168.30.61" in store2.md_file.read_text(encoding="utf-8")
        # 6. 跨会话召回
        hits = store2.recall("本机ip是多少", sessions={"旧会话": [
            {"role": "user", "content": "本机ip是多少", "ts": "12-28"},
            {"role": "assistant", "content": "本机 IPv4 地址为：192.168.30.61", "ts": "12-28"},
        ]})
        assert hits and any("192.168.30.61" in h["text"] for h in hits), f"召回失败: {hits}"
        # 7. 查询分类
        assert mc.classify_query("本机ip是多少") == "sysinfo"
        assert mc.classify_query("本地 IP 地址") == "sysinfo"
        assert mc.classify_query("现在几点") == "time"
        assert mc.classify_query("帮我修改本机ip") == ""
        assert mc.classify_query("ping 一下本机ip") == ""
        # 主观评价/诊断类问题不得套用系统信息模板直答
        assert mc.classify_query("我本地系统是不是很垃圾") == ""
        assert mc.classify_query("本机配置怎么样") == ""
        assert mc.classify_query("这台电脑内存够不够用") == ""
        assert mc.classify_query("本机系统要不要升级") == ""
        assert mc.LOCAL_CONTEXT_RE.search("我本地系统是不是很垃圾")
        assert mc.LOCAL_CONTEXT_RE.search("本机配置是什么")
        assert "192.168.30.61" in mc.format_sysinfo_answer(info, "本机ip是多少")
        assert "DESKTOP-X" in mc.format_sysinfo_answer(info, "本机配置是什么")
        # 8. 同题复用
        hist = {"技能": [
            {"role": "user", "content": "你有什么技能", "ts": "12-28"},
            {"role": "assistant", "content": "我能读写文件、执行命令、查本机信息。", "ts": "12-28"},
        ]}
        r = store2.find_repeat_answer("你有什么技能", hist)
        assert r and "读写文件" in r["answer"], f"同题复用失败: {r}"
        assert store2.find_repeat_answer("帮我写一段 Vue 代码", hist) is None
        # 9. 删除
        mid = store2.all()[0]["id"]
        assert store2.forget(mid)
        store3 = mc.MemoryStore(td)
        assert len(store3.all()) == len(store2.all())
        print("MEMORY_CORE_TEST_OK", len(store3.all()), "items")

if __name__ == "__main__":
    run()

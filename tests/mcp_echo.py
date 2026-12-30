# -*- coding: utf-8 -*-
"""最小化 MCP stdio 测试服务：提供 echo 与 add 两个工具。"""
import json
import sys

def reply(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()

for line in sys.stdin:
    try:
        msg = json.loads(line)
    except Exception:
        continue
    mid = msg.get("id")
    method = msg.get("method")
    if method == "initialize":
        reply({"jsonrpc": "2.0", "id": mid,
               "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                          "serverInfo": {"name": "echo-server", "version": "1.0.0"}}})
    elif method == "tools/list":
        reply({"jsonrpc": "2.0", "id": mid, "result": {"tools": [
            {"name": "echo", "description": "回显输入文本",
             "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
            {"name": "add", "description": "两数相加",
             "inputSchema": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}}}
        ]}})
    elif method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "echo":
            text = str(args.get("text", ""))
        elif name == "add":
            try:
                text = str(float(args.get("a", 0)) + float(args.get("b", 0)))
            except Exception:
                text = "invalid numbers"
        else:
            text = "unknown tool"
        reply({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}})

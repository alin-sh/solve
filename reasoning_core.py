"""推理与思考链引擎：原生 <think> / reasoning_content 解析 + 显式深度思考前置。"""
from __future__ import annotations

import re

THINK_MODELS = (
    "qwen3", "qwen4", "qwq", "deepseek-r1", "deepseek-v3.1", "deepseek-v4",
    "gpt-oss", "o1", "o3", "o4", "gpt-5", "thinking", "reasoning",
    "phi4-reasoning", "smallthinker", "cogito", "magistral", "openthinker",
    "deepscaler", "nemotron", "granite3.2", "granite3.3", "glm-",
    "kimi-k", "minimax-m", "r1-1776",
)


def is_native_thinking(model: str) -> bool:
    m = (model or "").lower()
    return any(k in m for k in THINK_MODELS)


def effort_for(deep_think: bool, effort: str = "") -> str:
    """映射工作台推理档位到 Ollama/OpenAI 兼容的 reasoning_effort。"""
    e = (effort or "").lower()
    if e in ("low", "medium", "high"):
        return e
    if e in ("fast", "quick", "off"):
        return "low"
    if e in ("max", "deep", "ultra"):
        return "high"
    return "medium" if deep_think else "low"


class ThinkSplitter:
    """把模型输出流拆成 <think> 推理与正文回答，兼容跨 chunk 的标签。"""

    def __init__(self, on_reasoning=None, on_token=None):
        self.on_reasoning = on_reasoning
        self.on_token = on_token
        self.state = "answer"          # answer | in_open | thinking | in_close
        self.buf = ""
        self.thinking = []
        self.answer = []

    def feed(self, chunk: str):
        if not chunk:
            return
        self.buf += chunk
        while self.buf:
            if self.state == "answer":
                idx = self.buf.find("<think>")
                if idx < 0:
                    # 保留末尾可能是不完整 <think> 的前缀
                    keep = self._tail_prefix(self.buf, "<think>")
                    emit = self.buf[:-keep] if keep else self.buf
                    self.buf = self.buf[len(emit):]
                    if emit:
                        self.answer.append(emit)
                        if self.on_token:
                            self.on_token(emit)
                    return
                emit = self.buf[:idx]
                if emit:
                    self.answer.append(emit)
                    if self.on_token:
                        self.on_token(emit)
                self.buf = self.buf[idx + len("<think>"):]
                self.state = "thinking"
            elif self.state == "thinking":
                idx = self.buf.find("</think>")
                if idx < 0:
                    keep = self._tail_prefix(self.buf, "</think>")
                    emit = self.buf[:-keep] if keep else self.buf
                    self.buf = self.buf[len(emit):]
                    if emit:
                        self.thinking.append(emit)
                        if self.on_reasoning:
                            self.on_reasoning(emit)
                    return
                emit = self.buf[:idx]
                if emit:
                    self.thinking.append(emit)
                    if self.on_reasoning:
                        self.on_reasoning(emit)
                self.buf = self.buf[idx + len("</think>"):]
                self.state = "answer"

    @staticmethod
    def _tail_prefix(text: str, marker: str) -> int:
        """返回末尾与 marker 前缀重合的最大长度，防止标签被 chunk 截断。"""
        max_k = min(len(text), len(marker) - 1)
        for k in range(max_k, 0, -1):
            if text.endswith(marker[:k]):
                return k
        return 0

    def finalize(self):
        rest = self.buf
        self.buf = ""
        if self.state == "thinking" and rest:
            # 未闭合 <think>：剩余内容整体视为推理，绝不把标签泄漏给用户
            self.thinking.append(rest)
            if self.on_reasoning:
                self.on_reasoning(rest)
        elif rest:
            self.answer.append(rest)
            if self.on_token:
                self.on_token(rest)
        return "".join(self.thinking), "".join(self.answer)


def split_thinking(text: str):
    sp = ThinkSplitter()
    sp.feed(text or "")
    return sp.finalize()


def clean_answer(text: str) -> str:
    """去掉残留 think 标签，返回纯正文。"""
    _, answer = split_thinking(text)
    return answer.strip()


def directive(deep_think: bool, native: bool = False) -> str:
    """附加到系统提示词的推理约束：原生思考模型保持极简，避免拉长 prefill 与思考链。"""
    base = (
        "\n12. 取证准则：涉及本机、代码或配置的事实时先调用工具取证，"
        "禁止猜测或拒绝正常的本机查询与编码任务；回答用精炼中文。"
    )
    if native:
        return base
    if not deep_think:
        return base + "\n13. 直接作答，不输出推理过程。"
    return base + (
        "\n13. 深度思考：内部完成「事实 → 推导 → 校验」，"
        "在 <think> 中用 <=120 字给出关键步骤，再输出精炼结论。"
    )


PRETHINK_SYSTEM = (
    "你是资深问题分析员。用不超过 4 条短句（总计 <=120 字）列出解决用户问题所需的"
    "关键事实、推理步骤与验证方式。只输出分析要点，禁止回答最终结论，禁止 Markdown 标题。"
)


def build_prethink_prompt(question: str, context: str = "") -> str:
    ctx = ("\n项目背景（仅供参考，禁止复述或据此猜测数值）：\n" + context[-300:]) if context else ""
    return (f"用户问题：{question}{ctx}\n\n"
            "只围绕该问题输出不超过 3 条简明分析要点与执行路径，"
            "禁止复述背景数据、禁止编造数值、禁止输出最终答案：")

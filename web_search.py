#!/usr/bin/env python3
"""
web_search.py — 联网搜索 / 抓网页，包装成 agent 工具。

跟 git_tools.py 是兄弟关系：同样是"能力 → 工具"的包装层。

**依赖内核的 `deepseek_search.py`**（DeepSeek 官方 Search/Fetch API 封装，
用 urllib + 标准库，零新依赖）。内核目录从 KERNEL_DIR 环境变量取。

**跟 deepseek 聊天一样的开关语义**：
- 用户在输入框旁边勾上「联网搜索」→ 本次请求把 web_search / web_fetch
  两个工具加进工具表
- 没勾 → 工具表里**根本没有**这两个（不是注册了再拦，是压根不发），
  模型看不到就不会乱调，省 token 也省延迟

工具实现复用 deepseek_search 的 search_tool / fetch —— 不重复实现搜索逻辑
（Q1 单一来源）。
"""

from __future__ import annotations

import json
import os
import sys

# 本仓
GIT_DIR = os.path.dirname(os.path.abspath(__file__))
if GIT_DIR not in sys.path:
    sys.path.insert(0, GIT_DIR)

# 内核（minimal-agent-v2 的 checkout）—— 提供 register_external + deepseek_search
KERNEL_DIR = os.environ.get("KERNEL_DIR", "/path/to/minimal-agent-v2")
if KERNEL_DIR not in sys.path:
    sys.path.insert(0, KERNEL_DIR)

from tool_runner import register_external  # noqa: E402

import deepseek_search as ds             # noqa: E402


# ---------- 工具实现 ----------

def t_web_search(query: str, count: int = 5, need_content: bool = False) -> str:
    """搜索互联网。用 DeepSeek 官方 Search API。

    Args:
        query: 搜索关键词，1-128 字符。支持 site:example.com / lang:zh /
               after:2026-01-01 等算子
        count: 返回条数（1-50，默认 5）
        need_content: 是否抓取每个结果的网页全文（慢且贵，默认 false）
    """
    if not (query or "").strip():
        return json.dumps({"error": "query 不能为空"}, ensure_ascii=False)
    try:
        results = ds.search_tool(query=query, count=int(count),
                                 need_content=bool(need_content))
    except Exception as e:
        return json.dumps({"error": f"搜索失败: {e}"}, ensure_ascii=False)
    return json.dumps(results, ensure_ascii=False)


def t_web_fetch(url: str) -> str:
    """抓取指定网页的正文内容（返回 Markdown）。

    Args:
        url: 要抓取的 http/https URL
    """
    if not (url or "").strip():
        return json.dumps({"error": "url 不能为空"}, ensure_ascii=False)
    try:
        page = ds.fetch(url)
    except Exception as e:
        return json.dumps({"error": f"抓取失败: {e}"}, ensure_ascii=False)
    return json.dumps({
        "title": page.get("title"),
        "url": page.get("url"),
        "content": (page.get("content") or "")[:8000],
    }, ensure_ascii=False)


# ---------- 注册进内核工具表 ----------

WEB_SEARCH_DESC = (
    "搜索互联网。用 DeepSeek 官方 Search API（自研搜索引擎），"
    "返回标题/URL/摘要/日期/权威度。支持 site: -site: lang: after: before: 等算子。"
    "需要网页全文时设 need_content=true。"
)

WEB_FETCH_DESC = "抓取指定网页的正文内容（返回 Markdown）。"

WEB_SEARCH_PARAMS = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "description": "搜索关键词，1-128 字符。支持 site:example.com / lang:zh / after:2026-01-01 等算子",
        },
        "count": {
            "type": "integer",
            "description": "返回条数，1-50，默认 5",
            "default": 5,
        },
        "need_content": {
            "type": "boolean",
            "description": "是否抓取每个结果的网页全文（慢且贵，默认 false）",
            "default": False,
        },
    },
    "required": ["query"],
}

WEB_FETCH_PARAMS = {
    "type": "object",
    "properties": {
        "url": {"type": "string", "description": "要抓取的 http/https URL"},
    },
    "required": ["url"],
}

register_external("web_search", WEB_SEARCH_DESC, WEB_SEARCH_PARAMS, t_web_search)
register_external("web_fetch", WEB_FETCH_DESC, WEB_FETCH_PARAMS, t_web_fetch)

WEB_TOOL_NAMES = ["web_search", "web_fetch"]

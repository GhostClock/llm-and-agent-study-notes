from __future__ import annotations

import html
import re
from datetime import datetime

import httpx

# Bing 搜索无需 API Key，且在国内网络可达（Wikipedia 在国内被屏蔽，故不用它）。
_BING_URL = "https://www.bing.com/search"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def _parse_bing_results(html_text: str, limit: int) -> list[str]:
    """从 Bing 搜索结果页提取标题与摘要，返回「- 标题：摘要」列表。"""
    lines: list[str] = []
    for block in re.findall(r'<li class="b_algo".*?</li>', html_text, re.S)[:limit]:
        anchor = re.search(r'<h2[^>]*>\s*<a[^>]*>(.*?)</a>', block, re.S)
        snippet = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
        if not anchor:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", anchor.group(1))).strip()
        body = html.unescape(re.sub(r"<[^>]+>", "", snippet.group(1))).strip() if snippet else ""
        if title:
            lines.append(f"- {title}：{body}" if body else f"- {title}")
    return lines


def web_search(query: str, *, limit: int = 3, timeout: float = 8.0) -> str:
    """联网搜索一个主题，返回相关网页的标题与摘要列表。

    使用 Bing 网页搜索，无需 API Key，国内网络可用。查询用自然语言描述
    主题即可，例如「LangGraph 是什么」。返回纯文本摘要，供模型组织回答。
    """
    try:
        with httpx.Client(headers=_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(_BING_URL, params={"q": query, "setlang": "zh-hans"})
            resp.raise_for_status()
            results = _parse_bing_results(resp.text, limit)
    except Exception as error:
        return f"（网络暂不可用，无法搜索「{query}」：{type(error).__name__}）"

    if not results:
        return f"没有找到与「{query}」相关的搜索结果。"
    return "\n".join(results)


def get_current_time() -> str:
    """返回当前的本地日期与时间。

    当用户询问「今天几号」「现在几点」「今天是星期几」时使用，格式为
    YYYY-MM-DD HH:MM:SS。
    """
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

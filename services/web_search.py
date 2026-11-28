"""R18: 联网搜索服务（ddgs 元搜索 → top3 正文抽取 → 编号来源上下文）。

选型与许可证（详见交付说明）：
- 搜索后端 ``ddgs``（duckduckgo-search 后继包，MIT，免密钥）；懒加载，未安装/
  网络不可达时收敛为 error 结果，由路由层发 ``search_error`` 事件继续无来源回答，
  严禁空列表假成功。
- 正文抽取：BeautifulSoup4（MIT）+ lxml（BSD-3-Clause），轻量主路径；
  不引入 GPL 系抽取库。trafilatura ≥1.8.0 为 Apache-2.0 属可选升级路径，
  旧版（<1.8.0）GPLv3+ 不得进入依赖。

对外契约：
- :func:`search_web` 返回 :class:`SearchResult`；``status == "ok"`` 时
  ``sources`` 为 ``[{title, url, snippet}]``，URL 必须是 http/https 且可点开。
- :func:`build_sources_context` 把来源编号注入 system 上下文，要求模型用 ``[n]`` 引用。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)

#: 最多返回来源条数（推荐路径：top3 正文）
MAX_RESULTS = 3
#: 实际抓取正文补充摘要的条数（≤ MAX_RESULTS）
FETCH_TOP = 3
#: 单页正文抓取超时（秒）
HTTP_TIMEOUT = 6.0
#: 摘要截断长度（字符）
SNIPPET_LEN = 240
_USER_AGENT = "ChallengeDaily/1.0 (+local client)"

#: 阶段回调签名：phase -> None；phase ∈ searching/reading/done
PhaseCallback = Callable[[str], None]


@dataclass
class SearchResult:
    """搜索结果归一化结构。

    ``status`` 为 ``"ok"`` 时 ``sources`` 非空；``"error"`` 时 ``error`` 带原因，
    ``sources`` 必为空列表（不允许用空列表伪装成功）。
    """

    status: str
    sources: list[dict[str, str]] = field(default_factory=list)
    error: str | None = None


def _clean_html_text(html: str) -> str:
    """用 BeautifulSoup 抽取正文纯文本，剔除脚本/导航等噪声节点。"""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "aside"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    return text.strip()


def _fetch_excerpt(url: str) -> str:
    """抓取单页正文摘要；任何失败向上抛由调用方降级（保留引擎摘要）。"""
    import httpx

    with httpx.Client(
        timeout=HTTP_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        resp = client.get(url)
        resp.raise_for_status()
        content_type = resp.headers.get("content-type", "")
        if "html" not in content_type and "text" not in content_type:
            return ""
        return _clean_html_text(resp.text)[:SNIPPET_LEN]


def search_web(
    query: str,
    max_results: int = MAX_RESULTS,
    report_phase: PhaseCallback | None = None,
) -> SearchResult:
    """执行一次联网检索。

    Args:
        query: 检索词（用户问题）。
        max_results: 最多返回条数。
        report_phase: 阶段回调，用于路由层补发 ``search_status`` 事件
            （searching / reading / done）。

    Returns:
        :class:`SearchResult`；永不抛异常给调用方，所有异常收敛到 ``error``。
    """
    query = (query or "").strip()
    if not query:
        return SearchResult(status="error", error="查询词为空")

    def _phase(phase: str) -> None:
        if report_phase is not None:
            try:
                report_phase(phase)
            except Exception:  # 事件发送失败不阻断搜索主流程
                logger.debug("search_status 阶段回调失败: %s", phase)

    try:
        from ddgs import DDGS
    except Exception as exc:  # 未安装 / 导入失败
        return SearchResult(
            status="error",
            error=f"搜索组件未安装（ddgs）：{type(exc).__name__}: {str(exc)[:80]}",
        )

    _phase("searching")
    raw: list[dict[str, Any]] = []
    try:
        with DDGS(timeout=8.0) as ddgs:
            raw = list(ddgs.text(query, max_results=max_results))
    except Exception as exc:
        return SearchResult(
            status="error",
            error=f"搜索引擎超时或不可用：{type(exc).__name__}: {str(exc)[:120]}",
        )

    _phase("reading")
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        url = (item.get("href") or item.get("url") or "").strip()
        title = (item.get("title") or "").strip()
        if not url or not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        snippet = (item.get("body") or "").strip()
        # 最佳努力：对前 N 条抓正文补充摘要；抓取失败保留引擎摘要，不影响整体结果
        if len(sources) < FETCH_TOP:
            try:
                excerpt = _fetch_excerpt(url)
                if excerpt:
                    snippet = excerpt
            except Exception as fetch_exc:
                logger.debug("正文抓取失败 %s: %s", url, fetch_exc)
        sources.append(
            {"title": title, "url": url, "snippet": snippet[:SNIPPET_LEN]}
        )
        if len(sources) >= max_results:
            break

    if not sources:
        return SearchResult(status="error", error="搜索未返回可用结果")

    _phase("done")
    return SearchResult(status="ok", sources=sources)


def build_sources_context(sources: list[dict[str, str]]) -> str:
    """把来源编号拼进 system 上下文；无来源时返回空串。"""
    if not sources:
        return ""
    lines = [
        "【联网检索到的参考来源】回答时按 [n] 编号引用下列来源；"
        "不得编造来源之外的事实，来源未覆盖的内容要明确说明。"
    ]
    for idx, src in enumerate(sources, 1):
        lines.append(
            f"[{idx}] {src.get('title', '')}\n"
            f"    URL: {src.get('url', '')}\n"
            f"    摘要: {src.get('snippet', '')}"
        )
    return "\n".join(lines)

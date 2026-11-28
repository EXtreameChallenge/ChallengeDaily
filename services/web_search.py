"""R18/be3b: 联网搜索服务（ddgs 多后端 → cn.bing.com 直连回退 → 编号来源上下文）。

选型与许可证（详见交付说明）：
- 首选 ``ddgs``（duckduckgo-search 后继包，MIT，免密钥）多后端轮换；懒加载，
  未安装/网络不可达时不阻断对话。
- 中国大陆可达回退：ddgs 全部失败后，直连 ``https://cn.bing.com/search``
  （桌面 UA、超时 8s），BS4 解析 ``li.b_algo`` 结果项，取前 6 条。
- 正文抽取：BeautifulSoup4（MIT）+ lxml（BSD-3-Clause），轻量主路径；
  不引入 GPL 系抽取库。trafilatura ≥1.8.0 为 Apache-2.0 属可选升级路径，
  旧版（<1.8.0）GPLv3+ 不得进入依赖。

对外契约：
- :func:`search_web` 返回 :class:`SearchResult`；``status == "ok"`` 时
  ``sources`` 为 ``[{title, url, snippet}]``，URL 必须是 http/https 且可点开。
- 任何超时/异常都收敛为 ``error``，由路由层发 ``search_error`` 事件继续无来源
  回答；严禁空列表伪造成功，严禁编造标题/URL/摘要。
- :func:`build_sources_context` 把来源编号注入 system 上下文，要求模型用 ``[n]`` 引用。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

#: 最多返回来源条数（ddgs 路径）
MAX_RESULTS = 3
#: Bing 回退路径最多返回条数
BING_MAX_RESULTS = 6
#: 实际抓取正文补充摘要的条数（≤ MAX_RESULTS）
FETCH_TOP = 3
#: 单页正文抓取超时（秒）
HTTP_TIMEOUT = 6.0
#: Bing 搜索请求超时（秒）
BING_TIMEOUT = 8.0
#: 摘要截断长度（字符）
SNIPPET_LEN = 240
_USER_AGENT = "ChallengeDaily/1.0 (+local client)"
_BING_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_BING_SEARCH_URL = "https://cn.bing.com/search"
#: ddgs 轮换后端（bing 引擎在 ddgs 9.x 已 disabled，不列入）
_DDGS_BACKENDS = "duckduckgo,brave,google,yahoo,mojeek"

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


def _parse_bing_html(html: str, max_results: int = BING_MAX_RESULTS) -> list[dict[str, str]]:
    """解析 Bing 结果页 ``li.b_algo`` 结构。

    - 标题/URL：``h2 > a`` 的文本与 href；
    - 摘要：``.b_caption p``，缺省取条目内首个 ``p``。
    仅保留 http/https 链接，按 URL 去重；解析不出结果返回空列表（不伪造）。
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    records: list[dict[str, str]] = []
    seen: set[str] = set()
    for li in soup.select("li.b_algo"):
        anchor = li.select_one("h2 a")
        if anchor is None:
            continue
        url = (anchor.get("href") or "").strip()
        title = anchor.get_text(" ", strip=True)
        if not url or not url.startswith(("http://", "https://")) or url in seen:
            continue
        caption = li.select_one(".b_caption p") or li.select_one("p")
        snippet = caption.get_text(" ", strip=True) if caption else ""
        seen.add(url)
        records.append(
            {"title": title, "url": url, "snippet": snippet[:SNIPPET_LEN]}
        )
        if len(records) >= max_results:
            break
    return records


def _bing_search(query: str, max_results: int = BING_MAX_RESULTS) -> list[dict[str, str]]:
    """直连 cn.bing.com 检索并解析结果；失败向上抛由 :func:`search_web` 收敛。"""
    import httpx

    url = f"{_BING_SEARCH_URL}?{urlencode({'q': query, 'setlang': 'zh-CN'})}"
    resp = httpx.get(
        url,
        timeout=BING_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": _BING_UA, "Accept-Language": "zh-CN,zh;q=0.9"},
    )
    resp.raise_for_status()
    return _parse_bing_html(resp.text, max_results=max_results)


def _dedupe(records: list[dict[str, str]]) -> list[dict[str, str]]:
    """按 URL 去重，保留首次出现顺序。"""
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for record in records:
        url = record.get("url", "")
        if not url or url in seen:
            continue
        seen.add(url)
        out.append(record)
    return out


def _enrich(records: list[dict[str, str]]) -> list[dict[str, str]]:
    """对前 FETCH_TOP 条抓正文补充摘要；抓取失败保留引擎原始摘要。"""
    sources: list[dict[str, str]] = []
    for record in records:
        snippet = record.get("snippet", "")
        if len(sources) < FETCH_TOP:
            try:
                excerpt = _fetch_excerpt(record["url"])
                if excerpt:
                    snippet = excerpt
            except Exception as fetch_exc:
                logger.debug("正文抓取失败 %s: %s", record["url"], fetch_exc)
        sources.append(
            {"title": record.get("title", ""), "url": record["url"],
             "snippet": snippet[:SNIPPET_LEN]}
        )
    return sources


def search_web(
    query: str,
    max_results: int = MAX_RESULTS,
    report_phase: PhaseCallback | None = None,
) -> SearchResult:
    """执行一次联网检索。

    引擎链：ddgs 多后端轮换 → 失败/无结果时直连 cn.bing.com 回退 → 仍失败才 error。

    Args:
        query: 检索词（用户问题）。
        max_results: ddgs 路径最多返回条数；Bing 回退固定取前
            :data:`BING_MAX_RESULTS` 条。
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

    records: list[dict[str, str]] = []
    ddgs_exc: Exception | None = None

    _phase("searching")
    # ── 首选：ddgs 多后端轮换 ──
    try:
        from ddgs import DDGS

        with DDGS(timeout=8.0) as ddgs:
            raw = list(
                ddgs.text(query, max_results=max_results, backend=_DDGS_BACKENDS)
            )
        for item in raw:
            url = (item.get("href") or item.get("url") or "").strip()
            title = (item.get("title") or "").strip()
            if not url or not url.startswith(("http://", "https://")):
                continue
            records.append(
                {"title": title, "url": url,
                 "snippet": (item.get("body") or "").strip()}
            )
    except Exception as exc:
        ddgs_exc = exc
        logger.info("ddgs 检索失败，准备回退 Bing：%s", exc)

    # ── 回退：中国大陆可达的 cn.bing.com 直连 ──
    if not records:
        bing_exc: Exception | None = None
        try:
            records = _bing_search(query)
        except Exception as exc:
            bing_exc = exc
            logger.info("Bing 回退失败：%s", exc)
        if not records:
            reason_parts = []
            if ddgs_exc is not None:
                reason_parts.append(f"ddgs: {type(ddgs_exc).__name__}")
            if bing_exc is not None:
                reason_parts.append(f"bing: {type(bing_exc).__name__}")
            reason = "；".join(reason_parts) or "搜索未返回可用结果"
            return SearchResult(status="error", error=f"搜索引擎均不可用：{reason}")

    _phase("reading")
    sources = _enrich(_dedupe(records))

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

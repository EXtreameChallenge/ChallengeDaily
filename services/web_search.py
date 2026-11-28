"""R18/be3d: 联网搜索服务（ddgs → Bing(cookie 预热) → 百度 → 搜狗 多级回退）。

选型与许可证（详见交付说明）：
- 首选 ``ddgs``（duckduckgo-search 后继包，MIT，免密钥）多后端轮换；懒加载。
- 中国大陆回退链：``cn.bing.com``（先预热取 cookie + 完整浏览器头）→
  ``www.baidu.com``（跳转链保留原样）→ ``www.sogou.com``。
- 正文抽取：BeautifulSoup4（MIT）+ lxml（BSD-3-Clause），轻量主路径；
  不引入 GPL 系抽取库。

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
#: 中文回退引擎最多返回条数
FALLBACK_MAX_RESULTS = 6
#: 实际抓取正文补充摘要的条数（≤ MAX_RESULTS）
FETCH_TOP = 3
#: 单页正文抓取超时（秒）
HTTP_TIMEOUT = 6.0
#: 搜索请求超时（秒）
SEARCH_TIMEOUT = 8.0
#: 摘要截断长度（字符）
SNIPPET_LEN = 240
_USER_AGENT = "ChallengeDaily/1.0 (+local client)"
_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_BING_SEARCH_URL = "https://cn.bing.com/search"
_BING_HOME_URL = "https://cn.bing.com/"
_BAIDU_SEARCH_URL = "https://www.baidu.com/s"
_SOUGOU_SEARCH_URL = "https://www.sogou.com/web"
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


def _extract_boxes(
    html: str,
    box_select: str,
    anchor_select: str,
    snippet_selects: list[str],
    base_url: str,
    max_results: int,
) -> list[dict[str, str]]:
    """通用结果页解析：按条目选择器取标题/URL/摘要，相对链接补全域名。

    解析不出结果返回空列表（不伪造）；跳转链（如 ``/link?url=``）保留原样。
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    records: list[dict[str, str]] = []
    seen: set[str] = set()
    for box in soup.select(box_select):
        anchor = box.select_one(anchor_select)
        if anchor is None:
            continue
        url = (anchor.get("href") or "").strip()
        title = anchor.get_text(" ", strip=True)
        if not title:
            continue
        if url.startswith("/"):
            url = base_url.rstrip("/") + url
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        snippet = ""
        for snippet_sel in snippet_selects:
            el = box.select_one(snippet_sel)
            if el:
                snippet = el.get_text(" ", strip=True)
                break
        seen.add(url)
        records.append(
            {"title": title, "url": url, "snippet": snippet[:SNIPPET_LEN]}
        )
        if len(records) >= max_results:
            break
    return records


def _parse_bing_html(html: str, max_results: int = FALLBACK_MAX_RESULTS) -> list[dict[str, str]]:
    """解析 Bing 结果页 ``li.b_algo``：``h2>a`` 标题/URL，``.b_caption p`` 摘要。"""
    return _extract_boxes(
        html, "li.b_algo", "h2 a", [".b_caption p", "p"],
        "https://cn.bing.com", max_results,
    )


def _parse_baidu_html(html: str, max_results: int = FALLBACK_MAX_RESULTS) -> list[dict[str, str]]:
    """解析百度结果页 ``div.result / div.c-container``：``h3>a``，跳转链保留原样。"""
    return _extract_boxes(
        html, "div.result, div.c-container", "h3 a",
        [".c-abstract", ".content-right_8Zs40", "div"],
        "https://www.baidu.com", max_results,
    )


def _parse_sogou_html(html: str, max_results: int = FALLBACK_MAX_RESULTS) -> list[dict[str, str]]:
    """解析搜狗结果页 ``div.vrwrap``：``h3>a``，相对跳转链补全 sogou 域名。"""
    return _extract_boxes(
        html, "div.vrwrap", "h3 a", [".str_info", ".vrDesc", "p"],
        "https://www.sogou.com", max_results,
    )


def _ddgs_search(query: str, max_results: int) -> list[dict[str, str]]:
    """ddgs 多后端轮换；失败向上抛由 :func:`search_web` 收敛。"""
    from ddgs import DDGS

    records: list[dict[str, str]] = []
    with DDGS(timeout=8.0) as ddgs:
        raw = list(ddgs.text(query, max_results=max_results, backend=_DDGS_BACKENDS))
    for item in raw:
        url = (item.get("href") or item.get("url") or "").strip()
        title = (item.get("title") or "").strip()
        if not url or not url.startswith(("http://", "https://")):
            continue
        records.append(
            {"title": title, "url": url, "snippet": (item.get("body") or "").strip()}
        )
    return records


def _bing_search(query: str, max_results: int = FALLBACK_MAX_RESULTS) -> list[dict[str, str]]:
    """Bing 直连：先预热首页取 cookie，再带完整浏览器头检索。"""
    import httpx

    headers = {
        "User-Agent": _BROWSER_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": _BING_HOME_URL,
    }
    with httpx.Client(
        timeout=SEARCH_TIMEOUT, follow_redirects=True, headers=headers
    ) as client:
        client.get(_BING_HOME_URL)  # 预热取 cookie
        resp = client.get(
            f"{_BING_SEARCH_URL}?{urlencode({'q': query, 'setlang': 'zh-CN'})}"
        )
        resp.raise_for_status()
        return _parse_bing_html(resp.text, max_results)


def _baidu_search(query: str, max_results: int = FALLBACK_MAX_RESULTS) -> list[dict[str, str]]:
    """百度直连检索并解析；反爬挑战页 0 条目时返回空列表进入下一级。"""
    import httpx

    headers = {
        "User-Agent": _BROWSER_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.baidu.com/",
    }
    resp = httpx.get(
        f"{_BAIDU_SEARCH_URL}?{urlencode({'wd': query})}",
        timeout=SEARCH_TIMEOUT, follow_redirects=True, headers=headers,
    )
    resp.raise_for_status()
    return _parse_baidu_html(resp.text, max_results)


def _sogou_search(query: str, max_results: int = FALLBACK_MAX_RESULTS) -> list[dict[str, str]]:
    """搜狗直连检索并解析。"""
    import httpx

    headers = {
        "User-Agent": _BROWSER_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.sogou.com/",
    }
    resp = httpx.get(
        f"{_SOUGOU_SEARCH_URL}?{urlencode({'query': query})}",
        timeout=SEARCH_TIMEOUT, follow_redirects=True, headers=headers,
    )
    resp.raise_for_status()
    return _parse_sogou_html(resp.text, max_results)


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

    引擎链：ddgs 多后端轮换 → Bing(带 cookie 预热) → 百度 → 搜狗；全败才 error。

    Args:
        query: 检索词（用户问题）。
        max_results: ddgs 路径最多返回条数；中文回退引擎取前
            :data:`FALLBACK_MAX_RESULTS` 条。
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
    failures: list[str] = []

    _phase("searching")

    # ① ddgs 多后端
    try:
        records = _ddgs_search(query, max_results)
    except Exception as exc:
        failures.append(f"ddgs: {type(exc).__name__}")
        logger.info("ddgs 检索失败：%s", exc)

    # ② Bing（cookie 预热 + 完整浏览器头）
    if not records:
        try:
            records = _bing_search(query)
        except Exception as exc:
            failures.append(f"bing: {type(exc).__name__}")
            logger.info("Bing 回退失败：%s", exc)

    # ③ 百度
    if not records:
        try:
            records = _baidu_search(query)
        except Exception as exc:
            failures.append(f"baidu: {type(exc).__name__}")
            logger.info("百度回退失败：%s", exc)

    # ④ 搜狗
    if not records:
        try:
            records = _sogou_search(query)
        except Exception as exc:
            failures.append(f"sogou: {type(exc).__name__}")
            logger.info("搜狗回退失败：%s", exc)

    if not records:
        reason = "；".join(failures) or "搜索未返回可用结果"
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

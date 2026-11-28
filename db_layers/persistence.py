"""ChallengeDaily db layer — 通知历史 / 搜索建议持久化（V41 迁移）。

背景（R17）：
- ``services/cross_platform.py`` 的 SystemNotifier 原先只在进程内
  ``deque(maxlen=500)`` 缓存，重启即丢；
- ``services/smart_search.py`` 的 SearchSuggester 原先只在内存 dict
  计数，重启即丢。

本层负责两张 V41 表的写入、分页读取与状态更新；进程内结构仅作热缓存。
约定与 ``db_layers/clipboard.py`` 一致：读写走 ``db.get_conn()``，
写入后 ``commit()``；本模块不做 DDL（DDL 在 core/db_migrations.py V41 块）。
"""
import logging
from datetime import datetime

from db import get_conn

logger = logging.getLogger(__name__)


# ─── 通知历史 ─────────────────────────────────────────────

def insert_notification(title: str, body: str = "", priority: str = "normal",
                        category: str = "default", timestamp: str | None = None) -> int:
    """写入一条通知历史，返回自增主键 id。"""
    ts = timestamp or datetime.now().isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO notification_history (title, body, priority, category, timestamp, read) "
            "VALUES (?, ?, ?, ?, ?, 0)",
            (str(title)[:500], str(body)[:2000], priority, category, ts),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_notifications_paged(limit: int = 50, offset: int = 0,
                             unread_only: bool = False) -> list[dict]:
    """按时间倒序分页读取通知历史。

    :param limit: 单页条数（夹取 1..200）
    :param offset: 偏移量（>= 0）
    :param unread_only: 仅返回未读通知
    """
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    sql = "SELECT id, title, body, priority, category, timestamp, read AS read_flag FROM notification_history"
    params: list = []
    if unread_only:
        sql += " WHERE read = 0"
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def mark_notification_read(notif_id: int) -> bool:
    """把指定通知标记为已读，返回是否命中记录。"""
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE notification_history SET read = 1 WHERE id = ?", (int(notif_id),)
        )
        conn.commit()
        return cur.rowcount > 0


def count_notifications(unread_only: bool = False) -> int:
    sql = "SELECT COUNT(*) AS n FROM notification_history"
    params: list = []
    if unread_only:
        sql += " WHERE read = 0"
    with get_conn() as conn:
        row = conn.execute(sql, params).fetchone()
        return int(row["n"]) if row is not None else 0


def clear_notifications() -> int:
    """清空通知历史，返回删除条数。"""
    with get_conn() as conn:
        n = conn.execute("DELETE FROM notification_history").rowcount
        conn.commit()
        return int(n)


# ─── 搜索建议 ─────────────────────────────────────────────

def record_suggestion(query: str) -> None:
    """记录一次搜索词：存在则频次 +1，不存在则插入。"""
    query = (query or "").strip().lower()
    if not query:
        return
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO search_suggestions (query, frequency, updated_at) VALUES (?, 1, datetime('now','localtime')) "
            "ON CONFLICT(query) DO UPDATE SET frequency = frequency + 1, "
            "updated_at = datetime('now','localtime')",
            (query,),
        )
        conn.commit()


def list_suggestions(prefix: str | None = None, limit: int = 10) -> list[dict]:
    """按前缀匹配搜索建议，按频次倒序返回。"""
    limit = max(1, min(int(limit), 100))
    sql = "SELECT query, frequency FROM search_suggestions"
    params: list = []
    if prefix:
        sql += " WHERE query LIKE ?"
        params.append(f"{prefix.strip().lower()}%")
    sql += " ORDER BY frequency DESC, updated_at DESC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [{"query": r["query"], "frequency": int(r["frequency"])} for r in rows]


def popular_suggestions(limit: int = 10) -> list[dict]:
    """返回频次最高的搜索建议。"""
    return list_suggestions(prefix=None, limit=limit)

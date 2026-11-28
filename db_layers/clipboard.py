"""ChallengeDaily db layer — 剪贴板历史持久化（V40 迁移）。

背景（R16-P0）：旧实现把剪贴板历史只放在进程内 ``deque(maxlen=100)``，
进程重启后历史全部丢失。本层负责 ``clipboard_history`` 表的写入、分页读取、
计数与清空；进程内 deque 仅作为热缓存使用。

约定：
- 所有读写走 ``db.get_conn()`` 线程局部连接；写入后 ``commit()``。
- 迁移在 ``core/db_migrations.py`` V40 块幂等建表，本模块不做 DDL。
"""
import logging
from datetime import datetime

from db import get_conn

logger = logging.getLogger(__name__)


def insert_clipboard_item(content: str, kind: str = "text",
                          length: int = 0, timestamp: str | None = None) -> int:
    """写入一条剪贴板历史，返回自增主键 id。

    相同 content 已存在时不重复插入，返回既有记录 id（与旧内存去重语义对齐）。
    """
    ts = timestamp or datetime.now().isoformat()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM clipboard_history WHERE content = ? ORDER BY id DESC LIMIT 1",
            (content,),
        ).fetchone()
        if existing is not None:
            return int(existing["id"])
        cur = conn.execute(
            "INSERT INTO clipboard_history (content, kind, length, timestamp) "
            "VALUES (?, ?, ?, ?)",
            (content, kind, length, ts),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_clipboard_history_paged(limit: int = 20, offset: int = 0) -> list[dict]:
    """按时间倒序分页读取剪贴板历史。

    :param limit: 单页条数（夹取 1..200）
    :param offset: 偏移量（>= 0）
    """
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, content, kind, length, timestamp "
            "FROM clipboard_history ORDER BY id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [dict(r) for r in rows]


def count_clipboard_history() -> int:
    """返回落盘剪贴板历史总条数。"""
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS n FROM clipboard_history").fetchone()
        return int(row["n"]) if row is not None else 0


def clear_clipboard_history() -> int:
    """清空落盘历史，返回删除条数。"""
    with get_conn() as conn:
        n = conn.execute("DELETE FROM clipboard_history").rowcount
        conn.commit()
        return int(n)

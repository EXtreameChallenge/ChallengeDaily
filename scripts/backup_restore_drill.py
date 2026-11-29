#!/usr/bin/env python3
"""R19-T3 备份/恢复演练（离线副本，不触碰生产库）。

流程：
1. 把源库（默认 ``config.DB_PATH``；不存在则在临时目录初始化一个全新库演练）
   连同 WAL/SHM 副本复制到临时演练目录；
2. 用 SQLite 官方 Online Backup API（``Connection.backup``）做一致性备份；
3. 把备份恢复到一个新库文件并打开；
4. 对比备份前后：表集合、各表行数、关键表内容哈希、schema 版本；
5. 落证据 JSON（默认 ``evidence/r19/backup_restore_drill.json``）。

安全纪律：
- 全程只操作临时副本与备份产物，**不 VACUUM、不写回生产库**；
- 源库缺失时不臆造结果，证据里如实标注 ``source=fresh_temp_db``。

用法：
    python3 scripts/backup_restore_drill.py
    python3 scripts/backup_restore_drill.py --db /path/to/challengedaily.db \
        --out evidence/r19/backup_restore_drill.json

退出码：0 = 备份/恢复后计数与内容一致；1 = 不一致或演练失败。

参考实现：SQLite Online Backup API（https://www.sqlite.org/backup.html，
SQLite 公有域/ blessing 许可）；Python 标准库 ``sqlite3.Connection.backup``。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from legacy_aliases import install  # noqa: E402

install()

import config  # noqa: E402

#: FTS5 影子表 / 内部表只比计数，不做内容哈希（内容随主表派生）
_SKIP_CONTENT_HASH_SUFFIX = ("_fts_config", "_fts_data", "_fts_docsize", "_fts_idx")
_INTERNAL_TABLES = {"sqlite_sequence"}


def _connect(db_path: Path, read_only: bool = False) -> sqlite3.Connection:
    """打开连接并按需加载 sqlite_vec 扩展（复用 memory_engine 现成加载逻辑）。

    真实库含 vec0 虚表；未加载扩展时对虚表 SELECT 报
    ``no such module: vec0``。扩展不可用时返回普通连接（非向量库不受影响），
    不阻断演练。扩展只影响当前连接的 SQL 解析，Online Backup API 拷贝的是
    原始数据库页，加载扩展不破坏备份一致性。
    """
    if read_only:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    else:
        conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        from services.memory_engine import _load_sqlite_vec

        _load_sqlite_vec(conn)
    except Exception:
        pass
    return conn


def _list_tables(conn: sqlite3.Connection) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    ]


def _table_count(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]


def _table_content_hash(conn: sqlite3.Connection, table: str) -> str:
    """对整表有序行做 sha256；空表返回固定值。"""
    rows = conn.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
    if not rows:
        return "empty"
    digest = hashlib.sha256()
    for row in rows:
        digest.update(repr(tuple(row)).encode("utf-8"))
    return digest.hexdigest()


def _snapshot(db_path: Path) -> dict:
    """打开库文件，采集表集合 / 行数 / 内容哈希 / schema 版本。"""
    conn = _connect(db_path)
    try:
        tables = _list_tables(conn)
        counts: dict[str, int] = {}
        content_hash: dict[str, str] = {}
        for table in tables:
            counts[table] = _table_count(conn, table)
            if (
                table not in _INTERNAL_TABLES
                and not table.endswith(_SKIP_CONTENT_HASH_SUFFIX)
            ):
                content_hash[table] = _table_content_hash(conn, table)
        version_row = conn.execute(
            "SELECT value FROM schema_version WHERE key='version'"
        ).fetchone()
        return {
            "db_path": str(db_path),
            "size_bytes": db_path.stat().st_size if db_path.exists() else 0,
            "table_count": len(tables),
            "tables": tables,
            "counts": counts,
            "content_hash": content_hash,
            "schema_version": int(version_row[0]) if version_row else None,
        }
    finally:
        conn.close()


def _copy_source_to_drill(src: Path, drill_dir: Path) -> tuple[Path, str]:
    """把源库（含 WAL/SHM）复制到演练目录；源缺失则初始化全新库。"""
    drill_src = drill_dir / "source.db"
    if src.exists():
        shutil.copy2(src, drill_src)
        for suffix in ("-wal", "-shm"):
            side = Path(str(src) + suffix)
            if side.exists():
                shutil.copy2(side, Path(str(drill_src) + suffix))
        return drill_src, "production_copy"
    # 源库不存在：临时初始化一个全新库演练，证据如实标注
    from db import init_db, close_thread_conn

    close_thread_conn()
    import db as db_module

    db_module.DB_PATH = drill_src
    db_module._wal_initialized = False
    init_db()
    close_thread_conn()
    return drill_src, "fresh_temp_db"


def run_drill(db_path: Path, out_path: Path) -> dict:
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    drill_dir = Path(tempfile.mkdtemp(prefix="cd_r19_drill_"))
    evidence: dict = {
        "started_at": started,
        "source_db": str(db_path),
        "sqlite_version": sqlite3.sqlite_version,
        "platform": sys.platform,
        "drill_dir": str(drill_dir),
    }

    try:
        source_path, source_kind = _copy_source_to_drill(db_path, drill_dir)
        evidence["source_kind"] = source_kind

        before = _snapshot(source_path)
        evidence["backup_source"] = {
            "size_bytes": before["size_bytes"],
            "table_count": before["table_count"],
            "schema_version": before["schema_version"],
            "counts": before["counts"],
        }

        # ② Online Backup API 一致性备份
        backup_path = drill_dir / "backup.db"
        src_conn = _connect(source_path)
        try:
            dst_conn = sqlite3.connect(str(backup_path), timeout=30)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()
        evidence["backup_file"] = {
            "size_bytes": backup_path.stat().st_size,
        }

        # ③ 恢复到新库并打开
        restored_path = drill_dir / "restored.db"
        shutil.copy2(backup_path, restored_path)
        after = _snapshot(restored_path)

        evidence["restored"] = {
            "size_bytes": after["size_bytes"],
            "table_count": after["table_count"],
            "schema_version": after["schema_version"],
            "counts": after["counts"],
        }

        # ④ 对比
        table_match = before["tables"] == after["tables"]
        counts_match = before["counts"] == after["counts"]
        content_match = before["content_hash"] == after["content_hash"]
        version_match = before["schema_version"] == after["schema_version"]

        evidence["comparison"] = {
            "tables_match": table_match,
            "counts_match": counts_match,
            "content_hash_match": content_match,
            "schema_version_match": version_match,
        }
        evidence["passed"] = bool(
            table_match and counts_match and content_match and version_match
        )

        if not evidence["passed"]:
            evidence["mismatch_detail"] = _diff_detail(before, after)
    except Exception as exc:  # 演练失败如实记录，不伪装成功
        evidence["passed"] = False
        evidence["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        # 演练产物保留在临时目录；证据 JSON 落 out_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    return evidence


def _diff_detail(before: dict, after: dict) -> dict:
    detail: dict = {}
    if before["tables"] != after["tables"]:
        detail["missing_in_restored"] = sorted(set(before["tables"]) - set(after["tables"]))
        detail["extra_in_restored"] = sorted(set(after["tables"]) - set(before["tables"]))
    count_diff = {
        t: {"source": before["counts"].get(t), "restored": after["counts"].get(t)}
        for t in set(before["counts"]) | set(after["counts"])
        if before["counts"].get(t) != after["counts"].get(t)
    }
    if count_diff:
        detail["count_diff"] = count_diff
    hash_diff = {
        t: {"source": before["content_hash"].get(t), "restored": after["content_hash"].get(t)}
        for t in set(before["content_hash"]) | set(after["content_hash"])
        if before["content_hash"].get(t) != after["content_hash"].get(t)
    }
    if hash_diff:
        detail["content_hash_diff"] = hash_diff
    return detail


def main() -> int:
    parser = argparse.ArgumentParser(description="R19-T3 备份/恢复演练")
    parser.add_argument("--db", type=Path, default=config.DB_PATH, help="源库路径（默认配置库）")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "evidence" / "r19" / "backup_restore_drill.json",
        help="证据 JSON 输出路径",
    )
    args = parser.parse_args()

    evidence = run_drill(args.db, args.out)
    print(json.dumps(
        {"passed": evidence.get("passed"), "out": str(args.out),
         "error": evidence.get("error")},
        ensure_ascii=False,
    ))
    return 0 if evidence.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())

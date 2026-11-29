#!/usr/bin/env python3
"""R19-T3 性能基线：可复测的 DB 体积 / 表行数 / 关键查询延迟快照。

设计原则：
- **只读**：以 `mode=ro` 打开数据库，不写库、不 VACUUM、不产生 WAL 写入；
- **可复测**：同样的数据与机器上重复运行，查询延迟口径固定（重复 N 轮取
  min / p50 / avg / p95 / max）；
- **无外部依赖**：不发网络请求、不调 AI；psutil 缺失时进程指标标注 unavailable。

Windows 专属指标（冷启动耗时、工作集峰值等）由验收队在本机 Windows 执行；
本脚本在 Linux 上只记录可测部分，并在 ``windows_only_metrics`` 中标注待补项。

用法：
    python3 scripts/perf_baseline.py
    python3 scripts/perf_baseline.py --out evidence/r19/perf_baseline.json --rounds 20

退出码：0 = 基线采集完成（数据库缺失也算完成，证据如实标注）；1 = 脚本异常。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sqlite3
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from legacy_aliases import install  # noqa: E402

install()

import config  # noqa: E402


def _connect_read_only(db_path: Path) -> sqlite3.Connection:
    """只读打开连接并按需加载 sqlite_vec 扩展（复用 memory_engine 现成加载逻辑）。

    表行数遍历会命中 vec0 虚表；未加载扩展时报 ``no such module: vec0``。
    扩展不可用时返回普通只读连接（非向量库不受影响）。
    """
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    try:
        from services.memory_engine import _load_sqlite_vec

        _load_sqlite_vec(conn)
    except Exception:
        pass
    return conn


#: 关键只读查询（名称 → SQL）；口径固定，便于跨版本对比
QUERIES: dict[str, str] = {
    "activity_latest_ts": "SELECT MAX(timestamp) FROM activities",
    "activity_count_all": "SELECT COUNT(*) FROM activities",
    "activity_count_today": (
        "SELECT COUNT(*) FROM activities "
        "WHERE date(timestamp) = date('now','localtime')"
    ),
    "category_duration_agg": (
        "SELECT category, COUNT(*), SUM(COALESCE(interval_sec, 60)) "
        "FROM activities GROUP BY category"
    ),
    "recent_20_activities": (
        "SELECT id, timestamp, app_name, category "
        "FROM activities ORDER BY timestamp DESC LIMIT 20"
    ),
    "habits_count": "SELECT COUNT(*) FROM habits",
    "chat_history_count": "SELECT COUNT(*) FROM chat_history",
}


def _latency_samples(conn: sqlite3.Connection, sql: str, rounds: int) -> list[float]:
    """重复执行只读查询，返回每轮耗时（毫秒）。"""
    samples: list[float] = []
    for _ in range(rounds):
        start = time.perf_counter()
        conn.execute(sql).fetchall()
        samples.append((time.perf_counter() - start) * 1000.0)
    return samples


def _stats(samples: list[float]) -> dict:
    if not samples:
        return {"rounds": 0}
    ordered = sorted(samples)
    n = len(ordered)
    # 真 p95：ceil(0.95*n)-1 为上排名索引；n=20 时取第 19 位（index 18），
    # 不再退化为最大值（旧 int(round(0.95*n)) 在 n=20 落到 index 19=max）。
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    return {
        "rounds": n,
        "min_ms": round(min(ordered), 4),
        "p50_ms": round(statistics.median(ordered), 4),
        "avg_ms": round(statistics.fmean(ordered), 4),
        "p95_ms": round(ordered[p95_idx], 4),
        "max_ms": round(max(ordered), 4),
    }


def _db_file_sizes(db_path: Path) -> dict[str, int]:
    sizes: dict[str, int] = {}
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db_path) + suffix)
        sizes[p.name] = p.stat().st_size if p.exists() else 0
    sizes["total_bytes"] = sum(v for k, v in sizes.items() if k != "total_bytes")
    return sizes


def _process_metrics() -> dict:
    """跨平台可测的进程指标；psutil 缺失时标注 unavailable。"""
    try:
        import psutil  # type: ignore

        proc = psutil.Process()
        mem = proc.memory_info()
        return {
            "available": True,
            "rss_bytes": mem.rss,
            "num_threads": proc.num_threads(),
            "cpu_percent": proc.cpu_percent(interval=0.1),
        }
    except Exception as exc:  # psutil 未安装或平台不支持
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}


def collect(rounds: int, db_path: Path) -> dict:
    evidence: dict = {
        "collected_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
            "sqlite_version": sqlite3.sqlite_version,
            "cpu_count": os.cpu_count(),
            "db_path": str(db_path),
        },
        "process": _process_metrics(),
        "windows_only_metrics": {
            "status": "available_on_windows" if sys.platform == "win32" else "skipped_on_non_windows",
            "platform": sys.platform,
            "note": "冷启动耗时（进程拉起→主循环就绪）、工作集峰值/私有内存峰值、"
                    "句柄数等 Windows 专属指标；非 Windows 平台不臆造数值，"
                    "Windows 本机运行时由验收队复测对应项。",
            "to_measure_on_windows": [
                "进程冷启动到 /api/health 返回 200 的耗时（ms）",
                "稳定运行后工作集（Working Set）与私有字节（Private Bytes）",
                "句柄数 / 线程数峰值",
            ],
        },
    }

    if not db_path.exists():
        evidence["db_exists"] = False
        evidence["note"] = "配置库不存在（全新环境）；表行数与查询延迟跳过，不臆造。"
        return evidence

    evidence["db_exists"] = True
    evidence["db_files"] = _db_file_sizes(db_path)

    conn = _connect_read_only(db_path)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
        ]
        evidence["table_count"] = len(tables)
        evidence["table_row_counts"] = {
            t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables
        }

        evidence["query_latency_ms"] = {
            name: _stats(_latency_samples(conn, sql, rounds))
            for name, sql in QUERIES.items()
        }
    finally:
        conn.close()

    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description="R19-T3 性能基线快照")
    parser.add_argument("--db", type=Path, default=config.DB_PATH)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "evidence" / "r19" / "perf_baseline.json",
    )
    parser.add_argument("--rounds", type=int, default=20, help="每轮查询重复次数")
    args = parser.parse_args()

    try:
        evidence = collect(args.rounds, args.db)
    except Exception as exc:
        print(json.dumps({"passed": False, "error": f"{type(exc).__name__}: {exc}"},
                          ensure_ascii=False))
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(
        {"db_exists": evidence.get("db_exists"), "out": str(args.out),
         "table_count": evidence.get("table_count")},
        ensure_ascii=False,
    ))
    return 0


if __name__ == "__main__":
    sys.exit(main())

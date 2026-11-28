"""R18: 为 FTS-only（缺向量）的 doc_chunks 块重新嵌入并回灌 doc_chunks_vec；
顺带清理 memories_vec 孤儿。

复用项目现有管线：
  - 嵌入：services.memory_engine.get_embeddings_batch（本地 bge-small-zh-v1.5，512 维，归一化）
  - 向量加载：memory_engine._load_sqlite_vec
  - 写入格式：与 memory_engine._insert_vec_row 一致（json.dumps 数组）

不改动 schema、不动 FTS、不 VACUUM。
证据输出到 evidence-r18/：before/after JSON、成功/失败 CSV。
"""
import csv
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

REPO = r"D:\Project\OpenSourcePlan\ChallengeDaily20260703\ChallengeDaily"
PROD_DATA = r"C:\Users\Challenge\AppData\Roaming\challenge-daily\backend-data"
DB = os.path.join(PROD_DATA, "challengedaily.db")
EVID = Path(r"D:\Project\OpenSourcePlan\ChallengeDaily20260703\ChallengeDaily\data\backups\evidence-r18")
EVID.mkdir(parents=True, exist_ok=True)

os.environ["CHALLENGE_DAILY_DATA_DIR"] = PROD_DATA
sys.path.insert(0, REPO)

from services import memory_engine as me  # noqa: E402

BATCH = 16
EXPECT_DIM = me.EMBED_DIM


def main() -> int:
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    vec_ok = me._load_sqlite_vec(conn)
    print(f"sqlite-vec loaded: {vec_ok}")

    # ── before 快照 ──
    def count(table: str) -> int:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    missing = conn.execute(
        "SELECT id, content FROM doc_chunks WHERE NOT EXISTS "
        "(SELECT 1 FROM doc_chunks_vec v WHERE v.rowid = doc_chunks.id) "
        "ORDER BY id"
    ).fetchall()
    missing_ids = [r["id"] for r in missing]

    mem_orphans_before = [
        r[0]
        for r in conn.execute(
            "SELECT v.rowid FROM memories_vec v "
            "WHERE NOT EXISTS (SELECT 1 FROM memories m WHERE m.rowid = v.rowid) "
            "ORDER BY v.rowid"
        )
    ]

    before = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "doc_chunks": count("doc_chunks"),
        "doc_chunks_vec": count("doc_chunks_vec"),
        "memories_vec": count("memories_vec"),
        "missing_vec_count": len(missing_ids),
        "missing_vec_ids": missing_ids,
        "memories_vec_orphans_before": mem_orphans_before,
        "embed_dim": EXPECT_DIM,
    }
    (EVID / "before-r18.json").write_text(
        json.dumps(before, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"before: chunks={before['doc_chunks']} vec={before['doc_chunks_vec']} "
          f"missing={len(missing_ids)} mem_orphans={mem_orphans_before}")

    # ── 批量重嵌入 ──
    success: list[int] = []
    failed: list[dict] = []

    for i in range(0, len(missing), BATCH):
        batch = missing[i : i + BATCH]
        ids = [r["id"] for r in batch]
        texts = [(r["content"] or "").strip() for r in batch]
        vecs = me.get_embeddings_batch(texts, batch_size=BATCH)

        for rid, text, vec in zip(ids, texts, vecs):
            if not text:
                failed.append({"id": rid, "reason": "empty_content", "content_len": 0})
                continue
            if vec is None:
                failed.append({"id": rid, "reason": "embedding_none", "content_len": len(text)})
                continue
            if len(vec) != EXPECT_DIM:
                failed.append({"id": rid, "reason": f"dim_{len(vec)}", "content_len": len(text)})
                continue
            try:
                conn.execute(
                    "INSERT INTO doc_chunks_vec(rowid, embedding) VALUES (?, ?)",
                    (rid, json.dumps(vec)),
                )
                success.append(rid)
            except Exception as e:
                failed.append({"id": rid, "reason": f"insert:{type(e).__name__}: {e}",
                               "content_len": len(text)})
        conn.commit()
        print(f"  batch {i // BATCH + 1}/{(len(missing) + BATCH - 1) // BATCH}: "
              f"success={len(success)} failed={len(failed)}")

    # ── 清理 memories_vec 孤儿（删前再次确认无父记录）──
    mem_orphans_after_check = [
        r[0]
        for r in conn.execute(
            "SELECT v.rowid FROM memories_vec v "
            "WHERE NOT EXISTS (SELECT 1 FROM memories m WHERE m.rowid = v.rowid) "
            "ORDER BY v.rowid"
        )
    ]
    deleted_mem_orphans: list[int] = []
    for rid in mem_orphans_after_check:
        conn.execute("DELETE FROM memories_vec WHERE rowid = ?", (rid,))
        deleted_mem_orphans.append(rid)
    conn.commit()

    # ── after 快照 ──
    still_missing = [
        r[0]
        for r in conn.execute(
            "SELECT c.id FROM doc_chunks c WHERE NOT EXISTS "
            "(SELECT 1 FROM doc_chunks_vec v WHERE v.rowid = c.id) ORDER BY c.id"
        )
    ]
    mem_orphans_after = [
        r[0]
        for r in conn.execute(
            "SELECT v.rowid FROM memories_vec v "
            "WHERE NOT EXISTS (SELECT 1 FROM memories m WHERE m.rowid = v.rowid)"
        )
    ]

    after = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "doc_chunks": count("doc_chunks"),
        "doc_chunks_vec": count("doc_chunks_vec"),
        "memories_vec": count("memories_vec"),
        "still_missing_vec_count": len(still_missing),
        "still_missing_vec_ids": still_missing,
        "reembedded_success": len(success),
        "reembedded_failed": len(failed),
        "memories_vec_orphans_deleted": deleted_mem_orphans,
        "memories_vec_orphans_after": mem_orphans_after,
        "vec_write_failures_observable": me.get_vec_write_failure_count(),
    }
    (EVID / "after-r18.json").write_text(
        json.dumps(after, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    with (EVID / "success-vec-rowids.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rowid"])
        w.writerows((x,) for x in success)
    with (EVID / "failed-vec.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rowid", "reason", "content_len"])
        for r in failed:
            w.writerow([r["id"], r["reason"], r["content_len"]])

    print("\n=== R18 result ===")
    print(f"reembedded success: {len(success)}")
    print(f"failed: {len(failed)}")
    print(f"still missing vec: {len(still_missing)}")
    print(f"memories orphans deleted: {deleted_mem_orphans}; after: {mem_orphans_after}")
    if failed:
        print("failure reasons:")
        for r in failed[:20]:
            print(" ", r)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

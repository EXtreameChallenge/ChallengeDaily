"""B54 回归：sqlite-vec 扩展按连接身份去重的缓存必须使用弱引用方案。

覆盖：
1. 同一连接重复进入只加载一次；
2. 连接被 GC 后缓存条目自动消失（不做强引用泄漏）；
3. 旧连接回收、id() 被新连接复用时，不得误判“扩展已加载”；
4. 向量写入失败计数可观测（失败不再被静默吞掉）。
"""
import gc
import sqlite3
import weakref

import db
import services.memory_engine as me


class _FakeVecModule:
    """替身 sqlite_vec，记录 load 调用次数，不持有连接引用。"""

    def __init__(self):
        self.load_calls = 0

    def load(self, conn):
        self.load_calls += 1


def _reset_cache():
    me._sqlite_vec_loaded_conns = weakref.WeakKeyDictionary()
    me._legacy_loaded_conns.clear()
    me._sqlite_vec_module = None
    me._vec_write_failures = 0


def _make_conn():
    return sqlite3.connect(":memory:", factory=db._WeakRefableConnection)


def test_b54_same_connection_loads_once():
    _reset_cache()
    fake = _FakeVecModule()
    me._sqlite_vec_module = fake

    conn = _make_conn()
    try:
        assert me._load_sqlite_vec(conn) is True
        assert me._load_sqlite_vec(conn) is True
        assert fake.load_calls == 1
        assert conn in me._sqlite_vec_loaded_conns
    finally:
        conn.close()
        _reset_cache()


def test_b54_entry_auto_removed_after_conn_gc():
    _reset_cache()
    fake = _FakeVecModule()
    me._sqlite_vec_module = fake

    conn = _make_conn()
    me._load_sqlite_vec(conn)
    assert conn in me._sqlite_vec_loaded_conns

    ref = weakref.ref(conn)
    conn.close()
    del conn
    gc.collect()

    assert ref() is None
    assert len(me._sqlite_vec_loaded_conns) == 0
    _reset_cache()


def test_b54_id_reuse_is_not_misjudged():
    """旧实现按 id(conn) 整数做键：连接回收后 id 复用，新连接会被误判已加载。

    弱引用方案按对象身份做键，新连接必须重新走加载流程。
    """
    _reset_cache()
    fake = _FakeVecModule()
    me._sqlite_vec_module = fake

    conn_a = _make_conn()
    me._load_sqlite_vec(conn_a)
    id_a = id(conn_a)
    assert fake.load_calls == 1

    conn_a.close()
    del conn_a
    gc.collect()

    conn_b = _make_conn()
    try:
        # 无论 id 是否被复用，新连接都不应在缓存中
        assert conn_b not in me._sqlite_vec_loaded_conns
        # 若 id 恰好复用，旧的 id 键也不能命中新连接
        assert me._legacy_loaded_conns.get(id(conn_b)) is not conn_b

        assert me._load_sqlite_vec(conn_b) is True
        # 新连接触发了一次真实加载，而不是沿用旧连接的缓存标记
        assert fake.load_calls == 2
        assert conn_b in me._sqlite_vec_loaded_conns
        # id 复用时断言更直观：两次 id 相同也不会误判
        if id(conn_b) == id_a:
            assert conn_b in me._sqlite_vec_loaded_conns
    finally:
        conn_b.close()
        _reset_cache()


def test_b54_vec_write_failure_is_counted():
    _reset_cache()

    class _BoomConn:
        def execute(self, *_args, **_kwargs):
            raise RuntimeError("boom: 向量写入失败")

    before = me.get_vec_write_failure_count()
    me._insert_vec_row(_BoomConn(), "doc_chunks_vec", 1, [0.0] * 8)
    after = me.get_vec_write_failure_count()

    assert after == before + 1
    _reset_cache()

#!/usr/bin/env python3
"""
git_cache.py — git 分析结果缓存

**为什么需要**：hermes-agent-plus 有 16397 commits，
hotspots（git log --numstat 全量）实测 22.8s，authors 25s。
右栏每次打开都重算 = 每刷新等 48 秒，用户没法用。

**缓存键**：repo_id + HEAD sha + 数据类型。
  - HEAD 变了（拉了新代码）→ 键变 → 自动失效重算
  - HEAD 没变 → 直接命中，毫秒级

**存哪**：sqlite（data/git_cache.db），跟会话库分开。
  进程重启后缓存还在 —— 这是关键，右栏刷新不该重算。

**存什么**：只存**聚合统计**（hotspots / authors / overview），
不存 git_log / code_grep 的结果 —— 那些本来就快（0.06s~1.3s），
缓存反而要处理失效逻辑。
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading

from git_data import is_shallow

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
CACHE_PATH = os.path.join(CACHE_DIR, "git_cache.db")

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        os.makedirs(CACHE_DIR, exist_ok=True)
        _conn = sqlite3.connect(CACHE_PATH, timeout=10)
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("""CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            created_at REAL NOT NULL
        )""")
        _conn.commit()
    return _conn


def _head_sha(repo_path: str) -> str:
    """HEAD 的 sha —— 缓存键的核心部分。取不到就退化成空串（缓存不命中）。"""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", repo_path, "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=15)
        return r.stdout.strip()
    except Exception:
        return ""


def _key(repo_id: str, repo_path: str, kind: str) -> str:
    sha = _head_sha(repo_path)
    raw = f"{repo_id}|{sha}|{kind}"
    return hashlib.sha256(raw.encode()).hexdigest()


def get(repo_id: str, repo_path: str, kind: str) -> dict | None:
    """读缓存。没有返回 None。"""
    try:
        row = _db().execute("SELECT value FROM cache WHERE key=?",
                            (_key(repo_id, repo_path, kind),)).fetchone()
        if not row:
            return None
        return json.loads(row[0])
    except Exception:
        return None


def put(repo_id: str, repo_path: str, kind: str, value: dict) -> None:
    """写缓存。失败不影响主流程（缓存是加速器，不是必需品）。"""
    try:
        with _lock:
            db = _db()
            db.execute("INSERT OR REPLACE INTO cache(key, value, created_at) VALUES(?,?,?)",
                       (_key(repo_id, repo_path, kind),
                        json.dumps(value, ensure_ascii=False),
                        __import__("time").time()))
            db.commit()
    except Exception:
        pass


def cached_aggregate(repo_id: str, repo_path: str, kind: str, compute_fn) -> dict:
    """聚合统计的统一入口：先查缓存，miss 就算再存。

    compute_fn 是一个无参可调用，返回要缓存的 dict。
    """
    hit = get(repo_id, repo_path, kind)
    if hit is not None:
        hit = dict(hit)
        hit["cached"] = True
        return hit
    value = compute_fn()
    put(repo_id, repo_path, kind, value)
    out = dict(value)
    out["cached"] = False
    return out


def clear() -> int:
    """清空缓存（HEAD 变了但想强制重算时用）。"""
    try:
        db = _db()
        n = db.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
        db.execute("DELETE FROM cache")
        db.commit()
        return n
    except Exception:
        return 0

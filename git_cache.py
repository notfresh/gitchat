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

# **连接必须是 thread-local**（2026-12-29 修）。
# sqlite3.connect() 建出来的连接绑定创建它的线程 —— 别的线程用它会抛
#   ProgrammingError: SQLite objects created in a thread can only be used
#   in that same thread
# Flask 是 threaded=True，请求全在 worker 线程里跑 → 主线程建的那条连接
# 在 worker 里**每条 SQL 都抛异常**。
# 之前 get() 把异常吞掉返回 None → 缓存永远不命中 → 每次请求都重算 25 秒。
# 表现：命令行/新进程 5 毫秒命中，线上服务 25 秒 —— 差别就在"常驻进程 + 多线程"。
_local = threading.local()


def _db() -> sqlite3.Connection:
    """本线程的 sqlite 连接（每个 worker 线程各一条）。"""
    conn = getattr(_local, "conn", None)
    if conn is None:
        os.makedirs(CACHE_DIR, exist_ok=True)
        conn = sqlite3.connect(CACHE_PATH, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            created_at REAL NOT NULL
        )""")
        # repo_id / ref 单独存两列 —— 键是 sha256，认不出仓库，
        # 想「只清某个仓库的缓存」时得靠这两列（手动刷新用）。
        for col, ddl in (("repo_id", "TEXT"),
                         ("ref", "TEXT DEFAULT ''")):
            try:
                conn.execute(f"ALTER TABLE cache ADD COLUMN {col} {ddl}")
            except sqlite3.OperationalError:
                pass   # 列已存在
        conn.commit()
        _local.conn = conn
    return conn


def _head_sha(repo_path: str) -> str:
    """HEAD 的 sha —— 缓存键的核心部分。取不到就退化成空串（缓存不命中）。"""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", repo_path, "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=15)
        return r.stdout.strip()
    except Exception:
        return ""


def _key(repo_id: str, repo_path: str, kind: str, ref: str = "") -> str:
    """缓存键 = repo_id + ref + HEAD sha + kind。

    **ref 进键的理由**（2026-12-29）：右栏要能切分支看不同分支的统计。
    原来键里只有 HEAD sha —— 一旦切分支，sha 变了 → 缓存全失效 →
    右栏又等 48 秒。加上 ref 之后，**每个分支各有一份稳定的缓存**。

    sha 仍然留在键里：同一个分支上拉了新代码 → sha 变 → 自动失效重算。

    ref 传空串 = 跟 HEAD 走（老行为）。
    """
    sha = _head_sha(repo_path)
    raw = f"{repo_id}|{ref}|{sha}|{kind}"
    return hashlib.sha256(raw.encode()).hexdigest()


def get(repo_id: str, repo_path: str, kind: str, ref: str = "") -> dict | None:
    """读缓存。没有返回 None。

    **异常不吞** —— 之前 `except Exception: return None` 把 sqlite 的
    "objects created in a thread can only be used in that same thread"
    悄悄吃掉了，缓存永远不命中，日志里一个字都没有，
    线上表现为"每次都慢 25 秒"，排查花了好几小时。
    缓存读失败要看得见 —— 打印一次（同一错误只打一次，别刷屏）。
    """
    try:
        row = _db().execute("SELECT value FROM cache WHERE key=?",
                            (_key(repo_id, repo_path, kind, ref),)).fetchone()
        if not row:
            return None
        return json.loads(row[0])
    except Exception as e:
        _warn_once(f"缓存读取失败（{type(e).__name__}: {e}）")
        return None


_WARNED: set[str] = set()


def _warn_once(msg: str) -> None:
    """同一条错误只打印一次 —— 别把日志刷爆。"""
    if msg in _WARNED:
        return
    _WARNED.add(msg)
    print(f"[git_cache] {msg}", flush=True)


def put(repo_id: str, repo_path: str, kind: str, value: dict,
        ref: str = "") -> None:
    """写缓存。失败不影响主流程（缓存是加速器，不是必需品），但要看得见。"""
    try:
        with _lock:
            db = _db()
            db.execute(
                "INSERT OR REPLACE INTO cache(key, value, created_at, repo_id, ref) "
                "VALUES(?,?,?,?,?)",
                (_key(repo_id, repo_path, kind, ref),
                 json.dumps(value, ensure_ascii=False),
                 __import__("time").time(),
                 repo_id, ref))
            db.commit()
    except Exception as e:
        _warn_once(f"缓存写入失败（{type(e).__name__}: {e}）")


def cached_aggregate(repo_id: str, repo_path: str, kind: str, compute_fn,
                     ref: str = "") -> dict:
    """聚合统计的统一入口：先查缓存，miss 就算再存。

    compute_fn 是一个无参可调用，返回要缓存的 dict。
    ref：统计对应的分支/commit，进缓存键。
    """
    hit = get(repo_id, repo_path, kind, ref)
    if hit is not None:
        hit = dict(hit)
        hit["cached"] = True
        return hit
    value = compute_fn()
    put(repo_id, repo_path, kind, value, ref)
    out = dict(value)
    out["cached"] = False
    return out


def clear(repo_id: str = "", repo_path: str = "", kind: str = "",
          ref: str = "") -> int:
    """清缓存（手动刷新用）。

    repo_id 给了 → 只清那个仓库的（其他仓库的缓存不受影响）。
    全空 → 清空全部。

    缓存表存了 repo_id / ref 两列，就是为了能按仓库精确删 ——
    键是 sha256，认不出 repo_id。

    **ref 支持前缀匹配**（2026-12-30）：时间窗的缓存 ref 存成
    "<分支>|<时间窗>"（server.py 里拼的）。清某个分支时要能把它下面
    所有时间窗的条目一起清掉 —— 所以 ref="main" 得连 "main|1 year ago"
    一起删，否则换了时间窗还拿着旧数据。
    """
    try:
        db = _db()
        if repo_id:
            # 前缀匹配：ref="main" 命中 "main" 和 "main|1 year ago"；
            # ref="main|1 year ago" 只命中那一条。
            pat = ref + "%" if ref else ""
            n = db.execute(
                "SELECT COUNT(*) FROM cache WHERE repo_id=? AND ref LIKE ?",
                (repo_id, pat)).fetchone()[0]
            db.execute(
                "DELETE FROM cache WHERE repo_id=? AND ref LIKE ?",
                (repo_id, pat))
        else:
            n = db.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
            db.execute("DELETE FROM cache")
        db.commit()
        return n
    except Exception:
        return 0

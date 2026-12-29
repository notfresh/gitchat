"""分支选择 + 项目级缓存的回归测试（2026-12-29）。

重点覆盖两个真实踩过的坑：
1. **sqlite 连接跨线程** —— 连接绑死在创建它的线程，Flask worker 里每条
   SQL 都抛 ProgrammingError；被 except Exception 吞掉后缓存永远不命中，
   线上表现为"每次请求都慢 25 秒"。本测试用多线程复现这个场景。
2. **缓存键要带 ref** —— 不同分支各有一份缓存；拉了新代码（sha 变）自动失效。
"""
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import git_cache  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'} | {name}" + (f"  ({detail})" if detail else ""))


def _tmp_cache(tmpdir):
    """把缓存指到临时目录（不碰生产缓存库）。"""
    git_cache.CACHE_DIR = tmpdir
    git_cache.CACHE_PATH = os.path.join(tmpdir, "t.db")
    git_cache._local = threading.local()


def test_cross_thread_cache(tmpdir):
    """跨线程读缓存 —— 曾经的 25 秒元凶。"""
    _tmp_cache(tmpdir)
    repo_path = "/tmp/fake-repo"
    git_cache.put("repo1", repo_path, "overview", {"n": 42}, "main")

    results = []
    errors = []

    def worker():
        try:
            hit = git_cache.get("repo1", repo_path, "overview", "main")
            results.append(hit)
        except Exception as e:      # pragma: no cover
            errors.append(e)

    # 起几个线程 —— Flask threaded=True 就是这么干的
    ts = [threading.Thread(target=worker) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    check("跨线程读缓存不报错", not errors, str(errors[:1]))
    check("跨线程能命中缓存", all(r == {"n": 42} for r in results) and len(results) == 4,
          f"results={results}")


def test_ref_isolation(tmpdir):
    """不同分支各有一份缓存。"""
    _tmp_cache(tmpdir)
    repo_path = "/tmp/fake-repo"
    git_cache.put("repo1", repo_path, "overview", {"n": 1}, "main")
    git_cache.put("repo1", repo_path, "overview", {"n": 2}, "dev")

    check("main 的缓存独立",
          git_cache.get("repo1", repo_path, "overview", "main") == {"n": 1})
    check("dev 的缓存独立",
          git_cache.get("repo1", repo_path, "overview", "dev") == {"n": 2})
    check("不存在的 ref 不命中",
          git_cache.get("repo1", repo_path, "overview", "nope") is None)


def test_clear_by_repo_and_ref(tmpdir):
    """手动刷新：只清指定仓库（+ref），别的仓库不受影响。"""
    _tmp_cache(tmpdir)
    repo_path = "/tmp/fake-repo"
    git_cache.put("repoA", repo_path, "overview", {"n": 1}, "main")
    git_cache.put("repoA", repo_path, "overview", {"n": 2}, "dev")
    git_cache.put("repoB", repo_path, "overview", {"n": 3}, "main")

    n = git_cache.clear("repoA", repo_path, ref="main")
    check("清掉 repoA/main 一条", n == 1, f"cleared={n}")
    check("repoA/main 没了",
          git_cache.get("repoA", repo_path, "overview", "main") is None)
    check("repoA/dev 还在",
          git_cache.get("repoA", repo_path, "overview", "dev") == {"n": 2})
    check("repoB 不受影响",
          git_cache.get("repoB", repo_path, "overview", "main") == {"n": 3})


def test_key_changes_with_sha(tmpdir):
    """HEAD sha 变了 → key 变 → 缓存自动失效。"""
    _tmp_cache(tmpdir)
    calls = []

    def fake_sha(_path):
        calls.append(1)
        return "shaA" if len(calls) == 1 else "shaB"

    orig = git_cache._head_sha
    git_cache._head_sha = fake_sha
    try:
        k1 = git_cache._key("r", "/tmp/x", "overview", "main")
        k2 = git_cache._key("r", "/tmp/x", "overview", "main")
        check("sha 变了 key 就变", k1 != k2)
        k3 = git_cache._key("r", "/tmp/x", "overview", "dev")
        check("ref 不同 key 也不同", k1 != k3)
    finally:
        git_cache._head_sha = orig


def test_branch_names_excludes_upstream(tmpdir):
    """分支列表默认排除 upstream/*（3616 个噪音）。"""
    import git_data
    repo = "/root/projects/hermes-agent-plus"
    if not os.path.isdir(repo):
        print("  SKIP | 分支列表（目标仓库不在本机）")
        return
    names = git_data.list_branch_names(repo)
    check("默认不含 upstream/*", not any(n.startswith("upstream/") for n in names),
          f"共 {len(names)} 个")
    check("含本地 main", "main" in names)
    up = git_data.list_branch_names(repo, include_upstream=True, limit=50)
    check("显式要才有 upstream（且限量）", len(up) <= 50, f"共 {len(up)} 个")
    hit = git_data.list_branch_names(repo, query="tui-alias")
    check("搜索能命中子串", len(hit) > 0, f"{hit[:3]}")


def main():
    print("=== 分支选择 + 缓存 回归测试 ===")
    with tempfile.TemporaryDirectory() as tmp:
        test_cross_thread_cache(tmp)
        test_ref_isolation(tmp)
        test_clear_by_repo_and_ref(tmp)
        test_key_changes_with_sha(tmp)
    test_branch_names_excludes_upstream(None)

    print(f"\n通过 {len(PASS)}  失败 {len(FAIL)}")
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

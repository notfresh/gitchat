#!/usr/bin/env python3
"""worktree / checkout / ref 切换的测试。

重点验证三件事：
1. **不碰被分析的仓库** —— checkout 前后主仓的分支和脏文件数不变
2. **真的能切分支** —— 切到 main 后，读到的内容是 main 的（不是当前分支的）
3. **幂等** —— 反复调 checkout 同一个分支不会重复建 worktree

用临时仓当被分析对象，不碰真实的 hermes-agent-plus。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import git_data  # noqa: E402


def _git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", repo] + list(args),
                       capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def _make_repo(base):
    """造一个有两分支的仓：only_on_main.txt 只在 main 上，only_on_dev.txt 只在 dev 上。

    注意：**必须先在 main 上提交一次**，否则 `main` 分支根本不会被创建
    （git 2.34 的 `init -b main` 只是给 unborn HEAD 起名，第一次提交落在
    哪个分支上，哪个分支才真正存在 —— 实测踩过这个坑）。
    """
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t.io")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "core.autocrlf", "false")

    # 先在 main 上提交（让 main 分支真正存在）
    with open(os.path.join(repo, "seed.txt"), "w") as f:
        f.write("seed\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")

    # 再切出 dev，只往 dev 加文件
    _git(repo, "checkout", "-q", "-b", "dev")
    with open(os.path.join(repo, "only_on_dev.txt"), "w") as f:
        f.write("dev marker\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "dev only")
    _git(repo, "checkout", "-q", "main")

    # 只往 main 加文件
    with open(os.path.join(repo, "only_on_main.txt"), "w") as f:
        f.write("main marker\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "main only")
    return repo


def test_list_branches_and_worktrees():
    base = tempfile.mkdtemp()
    try:
        repo = _make_repo(base)
        branches = git_data.list_branches(repo, limit=50)
        names = {b["name"] for b in branches}
        assert "main" in names, f"分支列表里没有 main: {names}"
        assert "dev" in names, f"分支列表里没有 dev: {names}"
        main_b = next(b for b in branches if b["name"] == "main")
        assert main_b["current"] is True, "main 应该是当前分支"
        assert main_b["remote"] is False, "本地分支不该标 remote"
        assert len(main_b["sha"]) >= 7, f"sha 太短: {main_b['sha']}"

        wts = git_data.list_worktrees(repo)
        assert len(wts) == 1, f"应该只有 1 个 worktree: {wts}"
        assert wts[0]["branch"] == "main"
        assert wts[0]["detached"] is False
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_checkout_does_not_touch_source_repo():
    """核心保证：checkout 之后，主仓的分支和脏文件数完全不变。"""
    base = tempfile.mkdtemp()
    try:
        repo = _make_repo(base)
        # 主仓故意停在 dev，且工作区有未提交改动
        _git(repo, "checkout", "-q", "dev")
        with open(os.path.join(repo, "dirty.txt"), "w") as f:
            f.write("uncommitted\n")

        before_branch = _git(repo, "branch", "--show-current")
        before_dirty = _git(repo, "status", "--short")
        before_wt_count = len(git_data.list_worktrees(repo))

        wt_path = os.path.join(base, "analysis")
        r = git_data.ensure_analysis_worktree(repo, wt_path, branch="main")
        assert r["branch"] == "main", f"worktree 应该停在 main: {r}"
        assert r["sha"], "应该有 sha"

        after_branch = _git(repo, "branch", "--show-current")
        after_dirty = _git(repo, "status", "--short")
        after_wt_count = len(git_data.list_worktrees(repo))

        assert before_branch == after_branch == "dev", \
            f"主仓分支被改了: {before_branch} -> {after_branch}"
        assert before_dirty == after_dirty, "主仓的未提交改动被动了"
        assert after_wt_count == before_wt_count + 1, \
            f"应该只多 1 个 worktree: {before_wt_count} -> {after_wt_count}"
        assert os.path.isdir(wt_path), "worktree 目录应该存在"
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_checkout_is_idempotent():
    """反复切同一个分支，不该重复建 worktree。"""
    base = tempfile.mkdtemp()
    try:
        repo = _make_repo(base)
        wt_path = os.path.join(base, "analysis")
        for _ in range(3):
            git_data.ensure_analysis_worktree(repo, wt_path, branch="main")
        assert len(git_data.list_worktrees(repo)) == 2, \
            f"3 次调用后应该只有 2 个 worktree: {git_data.list_worktrees(repo)}"
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_checkout_switches_branch_and_ref_reads_follow():
    """切到 main 后，git show / git grep 读到的必须是 main 的内容。"""
    base = tempfile.mkdtemp()
    try:
        repo = _make_repo(base)
        wt_path = os.path.join(base, "analysis")
        git_data.ensure_analysis_worktree(repo, wt_path, branch="main")

        # 主仓停在 dev，dev 上没有 only_on_main.txt
        _git(repo, "checkout", "-q", "dev")

        # 不带 ref → 读当前 HEAD（dev）→ 看不到 main 独有的文件
        content = _git(repo, "show", "HEAD:only_on_main.txt", check=False)
        assert content == "", f"dev 上不该有这个文件: {content!r}"

        # 带 ref=main → 读 main → 能看到
        content = _git(repo, "show", "main:only_on_main.txt", check=False)
        assert content == "main marker", f"ref=main 读错了: {content!r}"

        # worktree 里的 HEAD 也确实是 main
        head = _git(wt_path, "rev-parse", "--abbrev-ref", "HEAD")
        assert head == "main", f"worktree HEAD 不是 main: {head}"
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_code_grep_with_glob_and_ref():
    """glob 用 pathspec 形式（--glob= 在 git 2.34 上不支持），
    ref 必须放在 -- 之前。"""
    base = tempfile.mkdtemp()
    try:
        repo = _make_repo(base)
        with open(os.path.join(repo, "a.py"), "w") as f:
            f.write("def target():\n    pass\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "add py")

        rows = git_data.code_grep(repo, "def target", glob="*.py")
        assert len(rows) == 1, f"glob 过滤失效: {rows}"
        assert rows[0]["path"] == "a.py"
        assert rows[0]["line"] == "1"

        # 带 ref（当前 HEAD 就是最新提交，也含这个文件）
        rows = git_data.code_grep(repo, "def target", glob="*.py", ref="main")
        assert len(rows) == 1, f"ref 模式下 glob 失效: {rows}"
        assert rows[0]["path"] == "a.py", f"ref 模式路径错了: {rows[0]}"
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_code_grep_without_glob_still_works():
    """不带 glob 的普通搜索不能被改坏。"""
    base = tempfile.mkdtemp()
    try:
        repo = _make_repo(base)
        with open(os.path.join(repo, "b.py"), "w") as f:
            f.write("def other():\n    pass\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "add b")

        rows = git_data.code_grep(repo, "def other")
        assert len(rows) == 1, f"不带 glob 搜不到: {rows}"
        assert rows[0]["path"] == "b.py"
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_git_log_with_ref():
    """git log 带 ref 应该只看那个分支的历史。"""
    base = tempfile.mkdtemp()
    try:
        repo = _make_repo(base)
        _git(repo, "checkout", "-q", "-b", "feature")
        with open(os.path.join(repo, "c.txt"), "w") as f:
            f.write("feature\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "feature commit")
        _git(repo, "checkout", "-q", "main")

        main_log = git_data.git_log(repo, limit=50, ref="main")
        feat_log = git_data.git_log(repo, limit=50, ref="feature")
        main_subjects = {r["subject"] for r in main_log}
        feat_subjects = {r["subject"] for r in feat_log}
        assert "feature commit" not in main_subjects, "main 不该有 feature 的提交"
        assert "feature commit" in feat_subjects, "feature 分支看不到自己的提交"
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = failed = 0
    for fn in fns:
        try:
            fn()
            print(f"  ✓ {fn.__name__}")
            passed += 1
        except Exception as e:
            print(f"  ✗ {fn.__name__}: {e}")
            failed += 1
    print(f"\n通过 {passed}  失败 {failed}")
    sys.exit(1 if failed else 0)

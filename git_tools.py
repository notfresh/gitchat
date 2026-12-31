#!/usr/bin/env python3
"""
git_tools.py — git 分析能力包装成 agent 工具集

数据源 = 一个 git 仓库。switch_repo 切换后，所有工具都打向那个仓库。

工具清单：
  list_repos      列出可分析仓库
  switch_repo     切换当前数据源（仓库）
  repo_overview   仓库概况（提交数/时间跨度/贡献者/浅克隆标记）
  git_log         提交历史（作者/关键字/路径/时间过滤）
  commit_detail   单个提交的详情（改动文件 + 增删行）
  file_history    某文件的演化史（含改名追踪）
  code_grep       代码关键词检索（走 git 索引）
  code_read       读文件片段
  file_symbols    列文件里的符号
  git_authors     贡献者统计
  hotspots        热点文件（churn）

复用约定：git 命令只有 git_data.py 一处执行（Q1 单一来源），
本模块只做参数校验 + 观测格式化，不自己跑 subprocess。
"""

from __future__ import annotations

import json
import os
import sys
import threading

# 本仓
GIT_DIR = os.path.dirname(os.path.abspath(__file__))
if GIT_DIR not in sys.path:
    sys.path.insert(0, GIT_DIR)

# 内核（minimal-agent-v2 的 checkout）—— 提供 register_external
KERNEL_DIR = os.environ.get("KERNEL_DIR", "/path/to/minimal-agent-v2")
if KERNEL_DIR not in sys.path:
    sys.path.insert(0, KERNEL_DIR)

from tool_runner import register_external  # noqa: E402  (V2 内核)

import git_data                       # noqa: E402
import repos as repos_mod             # noqa: E402

# ---------- 当前数据源（仓库/分支）状态 ----------

# **thread-local，不是全局变量** —— Flask 是 threaded=True，两个用户同时提问
# 会各跑各的请求线程。全局 dict 会互相覆盖仓库和分支：
#   线程A set_current_repo("repoA") → 线程B set_current_repo("repoB")
#   → 线程A 的工具读到了 repoB
# 每个请求线程各有一份 → 天然隔离。
# （2026-12-29 加分支选择时发现的竞态）
_state = threading.local()


def _current() -> dict:
    """本线程的当前状态（repo / branch）。"""
    st = getattr(_state, "d", None)
    if st is None:
        st = {"repo": None, "branch": ""}
        _state.d = st
    return st


def set_current_repo(repo_id: str | None) -> None:
    """宿主（server）在每次 /api/ask 时按请求设置当前仓库。

    switch_repo 工具在会话中途切换时也走这里 —— 单一改口点。
    切仓库时清掉当前分支（分支是跟着仓库走的）。
    """
    if repo_id is not None:
        repos_mod.get_repo(repo_id)      # 校验在白名单里
        st = _current()
        if repo_id != st["repo"]:
            st["branch"] = ""       # 换仓 → 分支重置
    _current()["repo"] = repo_id


def set_current_branch(branch: str) -> None:
    """设当前线程的分析分支（宿主在 /api/ask 时按会话设置）。

    空串 = 跟仓库 HEAD 走。
    """
    _current()["branch"] = branch or ""


def get_current_branch() -> str:
    """当前线程的分析分支。"""
    return _current().get("branch", "")


def _require_repo() -> str:
    st = _current()
    if not st["repo"]:
        raise RuntimeError("当前没有选定的仓库 —— 先调 switch_repo")
    return st["repo"]


def _path(repo_id: str) -> str:
    return repos_mod.repo_path(repo_id)


def _ref(repo_id: str, explicit: str = "") -> str:
    """决定这次读操作该看哪个 ref。

    优先级：显式传入的 ref > checkout 工具切出来的当前分支 > 空（= 当前 HEAD）。
    """
    if explicit:
        return explicit
    st = _current()
    return st.get("branch", "") if repo_id == st["repo"] else ""


def _fmt(obj, max_items: int = 20) -> str:
    """把结构化结果压成给模型看的紧凑观测（JSON 字符串）。"""
    if isinstance(obj, list):
        obj = obj[:max_items]
    return json.dumps(obj, ensure_ascii=False, indent=None)


# ---------- 工具实现 ----------

def t_list_repos() -> str:
    """列出所有可分析的 git 仓库。

    Returns:
        JSON: [{id, display, description, available}]
    """
    repos = repos_mod.list_repos()
    return _fmt([{
        "id": r["id"],
        "display": r.get("display", r["id"]),
        "description": r.get("description", ""),
        "available": r.get("available", False),
    } for r in repos])


def t_switch_repo(repo: str) -> str:
    """切换当前分析的仓库。

    Args:
        repo: 仓库 id（先用 list_repos 看有哪些）
    """
    m = repos_mod.get_repo(repo)          # 不在白名单 → RepoNotFound
    set_current_repo(repo)
    return _fmt({
        "switched": repo,
        "display": m.get("display", repo),
        "path": m["path"],
        "description": m.get("description", ""),
    })


def t_repo_overview(repo: str = "") -> str:
    """看仓库概况：提交数、时间跨度、贡献者数、当前分支、是否浅克隆。

    Args:
        repo: 仓库 id（留空 = 当前仓库）
    """
    rid = repo or _require_repo()
    return _fmt(git_data.repo_overview(_path(rid)))


def t_git_log(limit: int = 30, author: str = "", keyword: str = "",
              path: str = "", since: str = "", repo: str = "",
              ref: str = "") -> str:
    """查提交历史。可按作者 / 关键字 / 文件路径 / 时间过滤。

    Args:
        limit: 返回条数（1~200，默认 30）
        author: 作者名过滤（git --author）
        keyword: 提交信息关键字过滤（git --grep）
        path: 只看某个文件的提交（自动追踪改名）
        since: 时间下界，如 "6 months ago" / "2026-01-01"
        repo: 仓库 id（留空 = 当前仓库）
        ref: 分支/commit（留空 = 当前分支；不切分支就能看别的分支）
    """
    rid = repo or _require_repo()
    rows = git_data.git_log(_path(rid), limit=limit, author=author,
                            keyword=keyword, path=path, since=since,
                            ref=_ref(rid, ref))
    return _fmt([{
        "sha": r["short"], "author": r["author"], "date": r["date"],
        "subject": r["subject"],
    } for r in rows])


def t_commit_detail(sha: str, repo: str = "") -> str:
    """看单个提交的详情：改了哪些文件、各增删多少行、完整提交信息。

    Args:
        sha: commit sha（短 sha 也行）
        repo: 仓库 id（留空 = 当前仓库）
    """
    rid = repo or _require_repo()
    d = git_data.commit_detail(_path(rid), sha)
    return _fmt(d)


def t_file_history(path: str, limit: int = 30, repo: str = "") -> str:
    """看某个文件的演化史（含改名追踪）。

    Args:
        path: 文件路径（仓库相对路径）
        limit: 返回条数（默认 30）
        repo: 仓库 id（留空 = 当前仓库）
    """
    rid = repo or _require_repo()
    rows = git_data.file_history(_path(rid), path, limit=limit)
    return _fmt([{
        "sha": r["short"], "author": r["author"], "date": r["date"],
        "subject": r["subject"],
    } for r in rows])


def t_code_grep(pattern: str, glob: str = "", limit: int = 40, repo: str = "",
                ref: str = "") -> str:
    """在代码里按关键词/正则搜索（走 git 索引，只搜已跟踪文件）。

    **用标识符搜，不要用自然语言描述。** 例如搜 "class ConversationLoop"
    或 "def build_initial_messages", 比搜 "会话循环怎么构建" 命中率高得多。

    Args:
        pattern: 正则表达式（git grep 语法）
        glob: 文件类型过滤，如 "*.py" / "*.ts"
        limit: 命中行数上限（默认 40）
        repo: 仓库 id（留空 = 当前仓库）
        ref: 分支/commit（留空 = 当前分支；不切分支就能搜别的分支）
    """
    rid = repo or _require_repo()
    rows = git_data.code_grep(_path(rid), pattern, glob=glob, limit=limit,
                              ref=_ref(rid, ref))
    return _fmt([{"path": r["path"], "line": r["line"], "text": r["text"]} for r in rows])


def t_code_read(path: str, start: int = 1, end: int = 0, repo: str = "",
                ref: str = "") -> str:
    """读文件的一段内容（默认当前分支 HEAD 版本）。

    Args:
        path: 文件路径（仓库相对路径）
        start: 起始行（1-based）
        end: 结束行（0 = 到文件尾）
        repo: 仓库 id（留空 = 当前仓库）
        ref: 分支/commit（留空 = 当前分支的 HEAD）
    """
    rid = repo or _require_repo()
    return _fmt(git_data.code_read(_path(rid), path, start=start, end=end,
                                   ref=_ref(rid, ref) or "HEAD"))


def t_file_symbols(path: str, repo: str = "") -> str:
    """列一个文件里的符号（def / class / function / struct / interface 等）。

    Args:
        path: 文件路径（仓库相对路径）
        repo: 仓库 id（留空 = 当前仓库）
    """
    rid = repo or _require_repo()
    rows = git_data.file_symbols(_path(rid), path)
    return _fmt([{"line": s["line"], "kind": s["kind"], "text": s["text"]} for s in rows])


def t_git_authors(limit: int = 20, repo: str = "") -> str:
    """贡献者统计：每人提交数 + 增删行数。

    Args:
        limit: 返回人数（默认 20）
        repo: 仓库 id（留空 = 当前仓库）
    """
    rid = repo or _require_repo()
    return _fmt(git_data.git_authors(_path(rid), limit=limit))


def t_hotspots(limit: int = 20, since: str = "", repo: str = "") -> str:
    """热点文件：改动最频繁的文件（按**改动次数**排行）。

    排序键是 changes（被改了几次），不是 churn（累计增删行）。
    churn 只作为辅助信息返回 —— 它衡量"被翻来覆去改了多少行"，
    一次性生成的大文件 churn 巨大但只改 2 次，按 churn 排会误导。

    Args:
        limit: 返回文件数（默认 20）
        since: 时间下界（如 "1 year ago"、"6 months ago"）。
            **建议总是给** —— 不给就只扫最近 20000 个提交，
            在大仓库里可能只覆盖几个月；在小仓库里可能覆盖好几年。
            注意：即使给了 since，仍受 20000 提交的扫描上限约束
            （超了会截断，输出里 changes 之和会小于窗口内实际次数）。
        repo: 仓库 id（留空 = 当前仓库）
    """
    rid = repo or _require_repo()
    rows = git_data.hotspots(_path(rid), limit=limit, since=since)
    return _fmt([{
        "path": r["path"], "changes": r["changes"],
        "add": r["add"], "del": r["del"], "churn": r["add"] + r["del"],
    } for r in rows])


def t_worktree(repo: str = "", limit: int = 40) -> str:
    """看这个仓库的分支和 worktree 全貌。

    返回两部分：
    - branches：所有分支（本地 + 远程），带 tip sha / 最后提交日期 /
      是否当前分支 / 领先落后多少 / 是否已被别的 worktree 占用
    - worktrees：现有 worktree（路径 / 分支 / HEAD sha）

    要分析别的分支不用先 checkout —— 直接在别的工具里带 ref 参数即可。

    Args:
        repo: 仓库 id（留空 = 当前仓库）
        limit: 分支返回条数（默认 40）
    """
    rid = repo or _require_repo()
    path = _path(rid)
    return _fmt({
        "branches": git_data.list_branches(path, limit=limit),
        "worktrees": git_data.list_worktrees(path),
        "analysis_worktree": repos_mod.analysis_worktree_path(rid),
    })


def t_checkout(branch: str, repo: str = "") -> str:
    """切换当前分析的分支。

    **用 worktree 模拟 —— 不碰被分析的仓库**：在 gitchat 自己的
    data/worktrees/<仓库>/analysis 建一个隔离 worktree，把它的 HEAD 指向目标分支。
    主仓库当前 checkout 在哪个分支、哪些文件有改动，都完全不受影响。

    切换后，后续的 git_log / code_grep / code_read / file_history
    不带 ref 参数时就以这个分支为准（也可以每次显式传 ref）。

    Args:
        branch: 分支名（先用 worktree 工具看有哪些）
        repo: 仓库 id（留空 = 当前仓库）
    """
    rid = repo or _require_repo()
    path = _path(rid)
    wt_path = repos_mod.analysis_worktree_path(rid)

    # 分支必须存在 —— 不存在就报错，别建出垃圾 worktree
    branches = {b["name"] for b in git_data.list_branches(path, limit=500)}
    if branch not in branches:
        raise ValueError(
            f"分支不存在: {branch}\n"
            f"可用分支（部分）: {', '.join(sorted(branches)[:20])}"
        )

    result = git_data.ensure_analysis_worktree(path, wt_path, branch=branch)
    # 记下当前分支 —— 后续 git_log / code_grep / code_read 不带 ref 时以它为准
    set_current_branch(branch)
    result["repo"] = rid
    result["note"] = ("worktree 隔离模式：被分析的仓库未被修改，"
                       "主仓库的分支和文件改动不受影响。")
    return _fmt(result)


# ---------- 注册进内核工具表 ----------

_TOOL_SPECS = [
    ("list_repos", "列出所有可分析的 git 仓库。",
     {"type": "object", "properties": {}, "required": []}, t_list_repos),
    ("switch_repo", "切换当前分析的仓库。",
     {"type": "object", "properties": {"repo": {"type": "string", "description": "仓库 id"}},
      "required": ["repo"]}, t_switch_repo),
    ("repo_overview", "看仓库概况：提交数、时间跨度、贡献者数、当前分支、是否浅克隆。",
     {"type": "object", "properties": {"repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": []}, t_repo_overview),
    ("git_log", "查提交历史。可按作者 / 关键字 / 文件路径 / 时间过滤。",
     {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "返回条数（1~200，默认 30）"},
         "author": {"type": "string", "description": "作者名过滤"},
         "keyword": {"type": "string", "description": "提交信息关键字过滤"},
         "path": {"type": "string", "description": "只看某文件的提交（追踪改名）"},
         "since": {"type": "string", "description": "时间下界，如 '6 months ago'"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": []}, t_git_log),
    ("commit_detail", "看单个提交的详情：改了哪些文件、各增删多少行。",
     {"type": "object", "properties": {
         "sha": {"type": "string", "description": "commit sha"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": ["sha"]}, t_commit_detail),
    ("file_history", "看某个文件的演化史（含改名追踪）。",
     {"type": "object", "properties": {
         "path": {"type": "string", "description": "文件路径（仓库相对）"},
         "limit": {"type": "integer", "description": "返回条数"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": ["path"]}, t_file_history),
    ("code_grep", "在代码里按关键词/正则搜索（走 git 索引）。用标识符搜，不要用自然语言。",
     {"type": "object", "properties": {
         "pattern": {"type": "string", "description": "正则表达式"},
         "glob": {"type": "string", "description": "文件类型过滤，如 '*.py'"},
         "limit": {"type": "integer", "description": "命中行数上限"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": ["pattern"]}, t_code_grep),
    ("code_read", "读文件的一段内容（默认 HEAD 版本）。",
     {"type": "object", "properties": {
         "path": {"type": "string", "description": "文件路径（仓库相对）"},
         "start": {"type": "integer", "description": "起始行（1-based）"},
         "end": {"type": "integer", "description": "结束行（0=到文件尾）"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": ["path"]}, t_code_read),
    ("file_symbols", "列一个文件里的符号（def / class / function / struct 等）。",
     {"type": "object", "properties": {
         "path": {"type": "string", "description": "文件路径"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": ["path"]}, t_file_symbols),
    ("git_authors", "贡献者统计：每人提交数 + 增删行数。",
     {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "返回人数"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": []}, t_git_authors),
    ("hotspots", "热点文件：改动最频繁的文件（按改动次数排行，附 churn 辅助）。",
     {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "返回文件数"},
         "since": {"type": "string", "description": "时间下界（如 '1 year ago'）"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": []}, t_hotspots),
    ("worktree", "看仓库的分支和 worktree 全貌（分支 tip/日期/是否被占用 + 现有 worktree）。",
     {"type": "object", "properties": {
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"},
         "limit": {"type": "integer", "description": "分支返回条数（默认 40）"}},
      "required": []}, t_worktree),
    ("checkout", "切换当前分析的分支（用隔离 worktree 模拟，不修改被分析的仓库）。",
     {"type": "object", "properties": {
         "branch": {"type": "string", "description": "分支名（先用 worktree 工具看有哪些）"},
         "repo": {"type": "string", "description": "仓库 id（留空=当前）"}},
      "required": ["branch"]}, t_checkout),
]

for _name, _desc, _params, _fn in _TOOL_SPECS:
    register_external(_name, _desc, _params, _fn)

GIT_TOOL_NAMES = [s[0] for s in _TOOL_SPECS]

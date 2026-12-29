#!/usr/bin/env python3
"""
repos.py — 仓库白名单（gitchat 唯一的数据源目录）

**安全边界**：git 工具只接受本文件登记的 repo_id，模型不能传任意路径。
新增仓库 = 在 repos/<id>/repo.json 里加一个文件，不用改代码。

repo.json 字段：
  id           目录名（同目录名）
  path         仓库路径。支持三种写法：
                 1. 绝对路径（/data/repos/foo）
                 2. 以 ~ 开头的路径（~/code/foo）
                 3. 环境变量（${REPOS_ROOT}/foo）—— 多机部署时用这个：
                    仓库根目录由部署方决定，被分析的仓库本身不用进版本库
  display      展示名
  description  一句话说明（会出现在前端下拉里）

**path 指向的仓库不进版本库** —— 它是别人的代码。
本仓只登记"我要分析哪个仓库"，不登记那个仓库的内容。
"""

from __future__ import annotations

import json
import os

REPOS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "repos")


class RepoNotFound(Exception):
    """仓库 id 不在白名单里。"""


def list_repo_ids() -> list[str]:
    if not os.path.isdir(REPOS_DIR):
        return []
    return sorted(
        d for d in os.listdir(REPOS_DIR)
        if os.path.isfile(os.path.join(REPOS_DIR, d, "repo.json"))
    )


def _resolve_path(raw: str) -> str:
    """把 repo.json 里的 path 展开成实际路径。

    支持 ${VAR} 引用环境变量（多机部署时仓库根目录不同）。
    """
    if not raw:
        return raw
    expanded = os.path.expandvars(os.path.expanduser(raw))
    return os.path.abspath(expanded)


def get_repo(repo_id: str) -> dict:
    """取一个仓库的登记信息。id 不在白名单 → RepoNotFound。"""
    if not repo_id or "/" in repo_id or ".." in repo_id:
        raise RepoNotFound(f"非法仓库 id: {repo_id}")
    path = os.path.join(REPOS_DIR, repo_id, "repo.json")
    if not os.path.isfile(path):
        raise RepoNotFound(f"仓库不在白名单里: {repo_id}")
    with open(path, encoding="utf-8") as f:
        m = json.load(f)
    m["id"] = repo_id
    m["path"] = _resolve_path(m.get("path", ""))
    return m


def list_repos() -> list[dict]:
    """所有可用仓库（给前端下拉 + list_repos 工具）。"""
    out = []
    for rid in list_repo_ids():
        try:
            m = get_repo(rid)
        except Exception:
            continue
        m["available"] = os.path.isdir(m.get("path", ""))
        out.append(m)
    return out


def repo_path(repo_id: str) -> str:
    """仓库绝对路径（已过白名单校验）。"""
    return get_repo(repo_id)["path"]


def worktrees_root() -> str:
    """gitchat **专用** worktree 的根目录。

    checkout 工具在这里给每个仓库建一个隔离 worktree —— 不碰被分析的仓库，
    主仓库 checkout 在哪个分支都不受影响。

    默认 = 本仓的 data/worktrees（data/ 已在 .gitignore 里）。
    环境变量 GITCHAT_WORKTREES_ROOT 可覆盖（多机部署时用）。
    """
    env = os.environ.get("GITCHAT_WORKTREES_ROOT")
    if env:
        return os.path.abspath(os.path.expanduser(os.path.expandvars(env)))
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "data", "worktrees")


def analysis_worktree_path(repo_id: str) -> str:
    """某个仓库的专用分析 worktree 路径。"""
    return os.path.join(worktrees_root(), repo_id, "analysis")

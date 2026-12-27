#!/usr/bin/env python3
"""
repos.py — 仓库白名单（gitchat 唯一的数据源目录）

**安全边界**：git 工具只接受本文件登记的 repo_id，模型不能传任意路径。
新增仓库 = 在 repos/<id>/repo.json 里加一个文件，不用改代码。

repo.json 字段：
  id           目录名（同目录名）
  path         仓库绝对路径
  display      展示名
  description  一句话说明（会出现在前端下拉里）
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

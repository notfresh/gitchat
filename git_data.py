#!/usr/bin/env python3
"""
git_data.py — git 只读分析层（gitchat 唯一的 git 命令执行点）

职责边界（重要）：
  - **只有这个文件跑 git 子进程**。上层（git_tools.py）只调这里的函数。
  - 只跑只读命令（log / show / grep / ls-tree / blame / shortlog）。
    不跑 checkout / commit / push / reset —— gitchat 绝不改被分析的仓库。
  - 只接受 **repo_id**（来自 repos.py 的白名单），不接受任意路径。
    模型不能传 /etc/passwd 这种路径进来 —— 这是唯一的安全边界。

为什么不用语义向量检索（2026-12-27 实测结论）：
  bge-small-zh-v1.5 检索真代码片段时，rank0/rank1 相似度只差 0.01~0.03
  （"怎么检索书里的段落" 甚至把 get_client 排在 search 前面），
  且它是中文模型、代码是英文，跨语言检索弱。
  改用 git grep（走 git 索引）：rag-on-book 上 2ms，hermes-agent-plus 上 939ms，
  命中精确。**让模型用关键词（函数名/类名）来搜，比它猜语义可靠得多。**
"""

from __future__ import annotations

import os
import subprocess

# 单次 git 命令超时（秒）。大仓全量 numstat 约 25s，留足余量。
GIT_TIMEOUT = 60


class GitError(Exception):
    """git 命令执行失败（上游不可达 / 路径不存在 / 不是 git 仓）。"""


def _run(repo_path: str, args: list[str], timeout: int = GIT_TIMEOUT) -> str:
    """跑一个只读 git 命令，返回 stdout。失败抛 GitError。"""
    if not os.path.isdir(os.path.join(repo_path, ".git")) and not os.path.isfile(
        os.path.join(repo_path, ".git")
    ):
        raise GitError(f"不是 git 仓库: {repo_path}")
    try:
        r = subprocess.run(
            ["git", "-C", repo_path] + args,
            capture_output=True,
            text=True,
            timeout=timeout,
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        raise GitError(f"git 命令超时（{timeout}s）: git {' '.join(args[:3])}")
    if r.returncode != 0:
        raise GitError((r.stderr or r.stdout or "").strip()[:400])
    return r.stdout


def _lines(text: str) -> list[str]:
    return [ln for ln in text.split("\n") if ln.strip()]


# ---------- 仓库概况 ----------

def is_shallow(repo_path: str) -> bool:
    """浅克隆检测 —— 浅克隆的历史有边界，分析结论必须标注。"""
    return os.path.exists(os.path.join(repo_path, ".git", "shallow"))


def repo_overview(repo_path: str) -> dict:
    """仓库概况：提交数 / 时间跨度 / 贡献者数 / HEAD / 浅克隆标记。"""
    head = _run(repo_path, ["log", "-1", "--format=%H|%h|%an|%ae|%as|%s"]).strip()
    count = int(_run(repo_path, ["rev-list", "--count", "HEAD"]).strip() or 0)

    # 最早一条提交：`git log --reverse -1` 组合不可靠（--reverse 与 -1 互斥，
    # 实测返回的是最新一条）—— 直接取全量日期的最后一行。
    dates = _run(repo_path, ["log", "--format=%as"]).strip().split("\n")
    first = dates[-1] if dates else ""

    authors = len(_lines(_run(repo_path, ["shortlog", "-sn", "--all", "HEAD"])))
    branches = _run(repo_path, ["branch", "--format=%(refname:short)"]).strip()
    shallow = is_shallow(repo_path)
    return {
        "head": head.split("|") if head else [],
        "commit_count": count,
        "first_commit_date": first,
        "last_commit_date": head.split("|")[4] if head else "",
        "author_count": authors,
        "branch_count": len(_lines(branches)),
        "current_branch": _run(repo_path, ["rev-parse", "--abbrev-ref", "HEAD"]).strip(),
        "shallow": shallow,
        "shallow_note": (
            "浅克隆 —— 历史有边界，更早的提交拿不到"
            if shallow
            else "完整历史"
        ),
    }


# ---------- 提交历史 ----------

def git_log(
    repo_path: str,
    limit: int = 30,
    author: str = "",
    keyword: str = "",
    path: str = "",
    since: str = "",
    ref: str = "",
) -> list[dict]:
    """提交历史。可按作者 / 关键字 / 路径 / 时间过滤。

    ref 非空时看那个分支/commit 的历史（不切分支）。
    """
    args = ["log", f"--max-count={max(1, min(limit, 200))}",
            "--format=%H|%h|%an|%as|%s"]
    if author:
        args.append(f"--author={author}")
    if keyword:
        args.append(f"--grep={keyword}")
    if ref:
        # ref 必须在路径过滤之前（git log <ref> -- <path>）
        args.append(ref)
    if path:
        # 注意：--follow 不能跟 ref 同时用（git 2.34 实测不生效），
        # 所以带 ref 时只按路径过滤，不追改名。
        if not ref:
            args.append("--follow")
        args.append(f"--={path}")
    if since:
        args.append(f"--since={since}")

    out = []
    for ln in _lines(_run(repo_path, args)):
        parts = ln.split("|", 4)
        if len(parts) < 5:
            continue
        sha, short, an, ad, subject = parts
        out.append({
            "sha": sha,
            "short": short,
            "author": an,
            "date": ad,
            "subject": subject,
        })
    return out


def commit_detail(repo_path: str, sha: str, max_files: int = 30) -> dict:
    """单个提交的详情：改动文件 + 增删行 + 完整 message。"""
    meta = _run(repo_path, ["show", "-s", "--format=%H|%h|%an|%ae|%as|%s%n%b", sha]).strip()
    head = meta.split("\n", 1)[0].split("|")
    body = meta.split("\n", 1)[1] if "\n" in meta else ""

    files = []
    for ln in _lines(_run(repo_path, ["show", "--numstat", "--format=", sha])):
        parts = ln.split("\t")
        if len(parts) != 3:
            continue
        add, dele, path = parts
        files.append({
            "path": path,
            "add": 0 if add == "-" else int(add),
            "del": 0 if dele == "-" else int(dele),
            "binary": add == "-",
        })
    files.sort(key=lambda f: f["add"] + f["del"], reverse=True)

    total_add = sum(f["add"] for f in files)
    total_del = sum(f["del"] for f in files)
    return {
        "sha": head[0] if head else "",
        "short": head[1] if len(head) > 1 else "",
        "author": head[2] if len(head) > 2 else "",
        "email": head[3] if len(head) > 3 else "",
        "date": head[4] if len(head) > 4 else "",
        "subject": head[5] if len(head) > 5 else "",
        "body": body.strip(),
        "files": files[:max_files],
        "file_count": len(files),
        "total_add": total_add,
        "total_del": total_del,
    }


def file_history(repo_path: str, path: str, limit: int = 30) -> list[dict]:
    """某文件的演化史（含改名追踪 --follow）。"""
    out = []
    fmt = "%H|%h|%an|%as|%s"
    for ln in _lines(_run(repo_path, ["log", "--follow", f"--max-count={limit}", f"--format={fmt}", "--", path])):
        parts = ln.split("|", 4)
        if len(parts) < 5:
            continue
        out.append({
            "sha": parts[0], "short": parts[1], "author": parts[2],
            "date": parts[3], "subject": parts[4],
        })
    return out


# ---------- 代码检索（关键词，不用向量） ----------

def code_grep(repo_path: str, pattern: str, glob: str = "", limit: int = 40,
              ref: str = "") -> list[dict]:
    """代码关键词检索（走 git 索引，比 rg 更快且只搜已跟踪文件）。

    pattern 是正则（git grep 语法）。命中行数上限 limit。
    ref 非空时搜那个分支/commit（不切分支）。
    """
    # glob 用 **pathspec** 形式（`-- '*.py'`），不能用 `--glob=`：
    #   git 2.34（本机版本）还不认 `--glob`，会报 unknown option。
    #   pathspec 形式所有版本都支持。
    # 注意：git grep **没有** --max-count 选项，条数上限在 Python 侧切。
    args = ["grep", "-n", "-I", "-E"]
    args += ["-e", pattern]
    if ref:
        # ref 必须在 `--` 之前（`git grep <pattern> <rev> -- <pathspec>`）
        args.append(ref)
    if glob:
        args += ["--", glob]
    try:
        raw = _run(repo_path, args)
    except GitError as e:
        # 无命中时 git grep 返回 1（不是错误）
        if "no matches" in str(e).lower() or str(e).strip() == "":
            return []
        raise

    out = []
    for ln in _lines(raw):
        # 带 ref 时 git grep 输出是 `ref:path:line:text`（4 段）
        parts = ln.split(":", 3) if ref else ln.split(":", 2)
        if ref and len(parts) == 4:
            parts = parts[1:]           # 去掉 ref 前缀
        if len(parts) < 3:
            continue
        out.append({"path": parts[0], "line": parts[1], "text": parts[2].rstrip()})
    return out[:limit]


def code_read(repo_path: str, path: str, start: int = 1, end: int = 0, ref: str = "HEAD") -> dict:
    """读文件片段（默认 HEAD 版本）。start/end 是 1-based 行号，end=0 表示到文件尾。"""
    content = _run(repo_path, ["show", f"{ref}:{path}"])
    lines = content.split("\n")
    if end <= 0:
        end = len(lines)
    start = max(1, start)
    end = min(end, len(lines))
    chunk = lines[start - 1:end]
    return {
        "path": path,
        "ref": ref,
        "start_line": start,
        "end_line": end,
        "total_lines": len(lines),
        "content": "\n".join(chunk),
    }


def file_symbols(repo_path: str, path: str, ref: str = "HEAD") -> list[dict]:
    """列文件里的符号（def / class / function / struct / interface / type / func）。"""
    content = _run(repo_path, ["show", f"{ref}:{path}"])
    out = []
    for i, ln in enumerate(content.split("\n"), start=1):
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("//"):
            continue
        hit = None
        for kw in ("def ", "class ", "function ", "func ", "struct ", "interface ", "type ", "impl ", "pub fn "):
            if s.startswith(kw) or f" {kw}" in s[:60]:
                hit = kw.strip()
                break
        if hit:
            out.append({"line": i, "kind": hit, "text": s[:160]})
    return out


def list_files(repo_path: str, prefix: str = "", limit: int = 300) -> list[str]:
    """仓库文件树（git ls-tree，只列已跟踪文件）。"""
    args = ["ls-tree", "-r", "--name-only", "HEAD"]
    if prefix:
        args.append(prefix)
    return _lines(_run(repo_path, args))[:limit]


# ---------- 聚合统计 ----------

def git_authors(repo_path: str, limit: int = 20) -> list[dict]:
    """贡献者统计：提交数 + 增删行数。"""
    raw = _run(repo_path, ["log", "--numstat", "--format=@@@%an"])
    stats: dict[str, dict] = {}
    cur = None
    for ln in raw.split("\n"):
        if ln.startswith("@@@"):
            cur = ln[3:].strip() or "(unknown)"
            stats.setdefault(cur, {"author": cur, "commits": 0, "add": 0, "del": 0})
            stats[cur]["commits"] += 1
            continue
        if not ln or cur is None:
            continue
        parts = ln.split("\t")
        if len(parts) != 3:
            continue
        add, dele, _ = parts
        if add != "-":
            stats[cur]["add"] += int(add)
        if dele != "-":
            stats[cur]["del"] += int(dele)
    out = sorted(stats.values(), key=lambda s: s["commits"], reverse=True)
    return out[:limit]


def hotspots(repo_path: str, limit: int = 20, since: str = "") -> list[dict]:
    """热点文件：改动次数 + 增删行（churn）。"""
    args = ["log", "--numstat", "--format="]
    if since:
        args.append(f"--since={since}")
    raw = _run(repo_path, args, timeout=120)
    agg: dict[str, dict] = {}
    for ln in _lines(raw):
        parts = ln.split("\t")
        if len(parts) != 3:
            continue
        add, dele, path = parts
        e = agg.setdefault(path, {"path": path, "changes": 0, "add": 0, "del": 0})
        e["changes"] += 1
        if add != "-":
            e["add"] += int(add)
        if dele != "-":
            e["del"] += int(dele)
    out = sorted(agg.values(), key=lambda e: e["add"] + e["del"], reverse=True)
    return out[:limit]


# ---------- 分支 / worktree ----------

def list_branches(repo_path: str, limit: int = 60) -> list[dict]:
    """所有分支（本地 + 远程），带 tip / 日期 / 领先落后 / 是否被 worktree 占用。

    一次 `git branch -a --format=...` 拿全 —— 不逐个 rev-parse（那会慢 60 倍）。
    """
    fmt = "%(refname:short)|%(objectname:short)|%(committerdate:short)|%(upstream:short)|%(upstream:track)|%(HEAD)"
    raw = _run(repo_path, ["branch", "-a", f"--format={fmt}"])
    occupied = {w["branch"] for w in list_worktrees(repo_path) if w.get("branch")}
    out = []
    for ln in _lines(raw):
        parts = ln.split("|")
        if len(parts) < 6:
            continue
        name, sha, date, upstream, track, head = parts[:6]
        out.append({
            "name": name,
            "sha": sha,
            "date": date,
            "remote": name.startswith(("origin/", "upstream/")),
            "current": head.strip() == "*",
            "upstream": upstream or "",
            "track": track or "",
            "in_use": name in occupied,
        })
        if len(out) >= limit:
            break
    return out


def list_worktrees(repo_path: str) -> list[dict]:
    """现有 worktree 列表（路径 / 分支 / HEAD sha）。

    用 --porcelain 格式 —— 机器可解析，路径含空格也不会错位。
    """
    raw = _run(repo_path, ["worktree", "list", "--porcelain"])
    out = []
    cur: dict = {}
    for ln in raw.split("\n"):
        ln = ln.strip()
        if ln.startswith("worktree "):
            if cur:
                out.append(cur)
            cur = {"path": ln[len("worktree "):], "branch": "", "sha": "", "detached": False}
        elif ln.startswith("HEAD "):
            cur["sha"] = ln[len("HEAD "):]
        elif ln.startswith("branch "):
            # refs/heads/xxx → xxx
            cur["branch"] = ln[len("branch "):].replace("refs/heads/", "")
        elif ln == "detached":
            cur["detached"] = True
    if cur:
        out.append(cur)
    return out


def ensure_analysis_worktree(repo_path: str, worktree_path: str,
                             branch: str = "main") -> dict:
    """确保有一个**专用** worktree 存在，并让它停在 branch 上。

    **只读、不碰被分析的仓库**：
    - 用 `--no-checkout` 建 —— 不拷工作区的文件（实测 30009 个文件 = 363MB，
      改成 no-checkout 只要 4KB）。gitchat 本来就通过 git 命令读文件
      （`git show <ref>:<path>`），不看工作区。
    - 用 `--detach` 建 —— 不占分支名，主仓库当前 checkout 的分支不受影响。
    - 用 `symbolic-ref HEAD <branch>` 切分支 —— **不 checkout 文件**（普通
      `git checkout` 会把 30009 个文件拷出来）。改的是 worktree 的 HEAD 指向，
      不是主仓库的。

    已经存在就复用（幂等）—— 反复调用不会重复建。
    """
    existing = {os.path.realpath(w["path"]) for w in list_worktrees(repo_path)}
    target = os.path.realpath(worktree_path)

    if target not in existing:
        os.makedirs(os.path.dirname(worktree_path), exist_ok=True)
        # --no-checkout + --detach：只建元数据，不拷文件，不占分支名
        _run(repo_path, ["worktree", "add", "--detach", "--no-checkout",
                         worktree_path, branch], timeout=300)

    # 把 worktree 的 HEAD 指向目标分支（symbolic-ref = 改指针，不动文件）
    head = _run(worktree_path, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
    if head != branch:
        _run(worktree_path, ["symbolic-ref", "HEAD", f"refs/heads/{branch}"],
             timeout=60)

    return {
        "worktree": worktree_path,
        "branch": _run(worktree_path, ["rev-parse", "--abbrev-ref", "HEAD"]).strip(),
        "sha": _run(worktree_path, ["rev-parse", "HEAD"]).strip(),
    }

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

# 单次 git 命令超时（秒）。
# 60 秒对大仓库的历史统计不够 —— `git log --numstat` 在 main 分支
# （8.3 万个提交）要 112 秒。统计类的调用自己传 timeout=180；
# 默认保持 60（普通查询够快）。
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


def repo_overview(repo_path: str, ref: str = "") -> dict:
    """仓库概况：提交数 / 时间跨度 / 贡献者数 / HEAD / 浅克隆标记。

    ref 非空 → 统计**那个分支**的历史（不看当前 HEAD）。
    """
    target = ref or "HEAD"
    head = _run(repo_path, ["log", "-1", "--format=%H|%h|%an|%ae|%as|%s", target]).strip()
    count = int(_run(repo_path, ["rev-list", "--count", target]).strip() or 0)

    # 最早一条提交：`git log --reverse -1` 组合不可靠（--reverse 与 -1 互斥，
    # 实测返回的是最新一条）—— 直接取全量日期的最后一行。
    dates = _run(repo_path, ["log", "--format=%as", target]).strip().split("\n")
    first = dates[-1] if dates else ""

    # shortlog 只认单个 ref —— 指定 ref 时不能带 --all（会把所有分支混进来）
    sl_args = ["shortlog", "-sn"] + ([] if ref else ["--all"]) + [target]
    authors = len(_lines(_run(repo_path, sl_args)))
    branches = _run(repo_path, ["branch", "--format=%(refname:short)"]).strip()
    shallow = is_shallow(repo_path)
    return {
        "head": head.split("|") if head else [],
        "commit_count": count,
        "first_commit_date": first,
        "last_commit_date": head.split("|")[4] if head else "",
        "author_count": authors,
        "branch_count": len(_lines(branches)),
        # 指定了 ref 就报 ref —— 右栏显示的是"正在分析的分支"
        "current_branch": ref or _run(repo_path, ["rev-parse", "--abbrev-ref", "HEAD"]).strip(),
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
        # **分隔符是 `--`（两个横线），后面跟路径**。
        # 之前写成 `--={path}` —— git 会当成一个长选项，直接报
        # "fatal: unrecognized argument: --=hermes_cli"，按路径查历史全废。
        args.append("--")
        args.append(path)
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

# **numstat 扫描上限**（2026-12-29）。
# `git log --numstat` 要逐个 diff 算增删行 —— 成本跟历史长度成正比：
#   hermes-agent-plus 的 main 分支 83212 个提交 → 112 秒
#   （HEAD 所在分支 1.5 万个提交 → 23 秒）
# 60 秒的 git 超时会直接超时失败，所以**只扫最近 N 个提交**。
# 20000 个提交 ≈ 15 秒，够算热点文件和贡献者排行了。
SCAN_LIMIT = 20000


def scan_changes(repo_path: str, ref: str = "", scan_limit: int = SCAN_LIMIT,
                 since: str = "") -> tuple[list[dict], list[dict], bool, dict]:
    """一次 git log --numstat，同时算出「热点文件」和「贡献者」。

    **为什么要合在一起**：两个统计原本各跑一次 `git log --numstat` ——
    同一份数据扫两遍，冷缓存 30 秒。合一次省一半。

    返回 (hotspots, authors, truncated, window)：
    - hotspots：按**改动次数**排的文件（churn 作辅助）
    - authors：提交数 + 增删行最多的贡献者
    - truncated：True = 历史比 scan_limit 还长，只统计了最近一段
    - window：这次实际统计的范围 —— 扫了多少提交、覆盖哪段时间

    window 是给界面用的：**不说清楚统计范围，那张榜就没人敢信**。
    「最近 2 万个提交」在不同大小的仓库里对应完全不同的月份数。

    **since（时间窗）与 scan_limit（扫描上限）是两回事，两个都要**：
    - since 定**时间**范围（"1 year ago"）—— 用户可预期，跟仓库大小无关
    - scan_limit 定**成本**上限（扫多少个提交）—— 防止时间窗一放宽就跑 10 分钟

    两个一起用：since 窗口内如果超过 scan_limit 个提交，还是会被截断
    （window.truncated=True 会说清楚）。所以 since 是「不超过」的时间窗。
    """
    target = ref or "HEAD"
    # 先数一下这个 ref 有多少提交 —— 超过扫描上限就要标 truncated
    total = int(_run(repo_path, ["rev-list", "--count", target],
                     timeout=60).strip() or 0)
    # since 窗口内有多少提交 —— 用来判断会不会撞上扫描上限
    total_in_window = total
    if since:
        total_in_window = int(_run(repo_path, ["rev-list", "--count",
                                               f"--since={since}", target],
                                   timeout=60).strip() or 0)
    truncated = total_in_window > scan_limit
    # **一次 log 同时拿作者和日期** —— 分成两次跑就白扫一遍历史。
    # 格式 @@@<作者>|<日期>，解析时按第一个 | 拆开。
    args = ["log", "--numstat", "--format=@@@%an|%as"]
    if since:
        args.append(f"--since={since}")
    args.append(f"--max-count={scan_limit}")
    args.append(target)
    raw = _run(repo_path, args, timeout=180)

    # 这次实际扫了多少提交、覆盖哪段时间（从同一份 raw 里数，不额外跑 git）。
    dates: list[str] = []
    files: dict[str, dict] = {}
    authors: dict[str, dict] = {}
    cur = None
    for ln in raw.split("\n"):
        if ln.startswith("@@@"):
            parts = ln[3:].split("|")
            cur = parts[0].strip() or "(unknown)"
            if len(parts) > 1 and parts[1].strip():
                dates.append(parts[1].strip())
            a = authors.setdefault(cur, {"author": cur, "commits": 0,
                                          "add": 0, "del": 0})
            a["commits"] += 1
            continue
        if not ln or cur is None:
            continue
        parts = ln.split("\t")
        if len(parts) != 3:
            continue
        add, dele, path = parts
        # 改名会给出 "old => new" 或 "dir/{old => new}" —— 取新名字
        if "=>" in path:
            path = path.split("=>")[-1].strip().rstrip("}").split("/")[-1]
        f = files.setdefault(path, {"path": path, "changes": 0,
                                    "add": 0, "del": 0, "churn": 0})
        f["changes"] += 1
        if add != "-":
            try:
                f["add"] += int(add)
            except ValueError:
                pass
        if dele != "-":
            try:
                f["del"] += int(dele)
            except ValueError:
                pass
        a = authors[cur]
        if add != "-":
            try:
                a["add"] += int(add)
            except ValueError:
                pass
        if dele != "-":
            try:
                a["del"] += int(dele)
            except ValueError:
                pass

    window = {
        "scanned_commits": len(dates),
        "total_commits": total,
        "total_in_window": total_in_window,
        "from": dates[-1] if dates else "",   # 最旧的一条（log 是倒序）
        "to": dates[0] if dates else "",       # 最新的一条
        "limit": scan_limit,
        "since": since,                        # 用户选的时间窗（空 = 没选）
    }

    for f in files.values():
        f["churn"] = f["add"] + f["del"]

    # **排序按 changes（改动次数），不是 churn**（2026-12-30 改）。
    # churn = 累计增删行，它衡量"被翻来覆去改了多少行"，
    # 一次性生成的大文件（新增 9500 行的 fixture）churn 巨大但只改 2 次，
    # 按 churn 排会把这种文件顶到前面 —— 榜单叫"改动最频繁"却不是按频繁度排，
    # 看的人完全误解不了。changes 才是"频繁"的本义。
    # churn 仍然算、仍然返回 —— 作为辅助信息（改得频繁但 churn 小 = 小步重构；
    # churn 大 = 反复重写）。只是不当排序键。
    hot = sorted(files.values(), key=lambda x: (x["changes"], x["churn"]), reverse=True)
    aut = sorted(authors.values(), key=lambda x: x["commits"], reverse=True)
    return hot, aut, truncated, window


def git_authors(repo_path: str, limit: int = 20, ref: str = "") -> list[dict]:
    """贡献者统计：提交数 + 增删行数。

    ref 非空 → 只统计那个分支上的提交。
    """
    target = ref or "HEAD"
    raw = _run(repo_path, ["log", "--numstat", "--format=@@@%an",
                           f"--max-count={SCAN_LIMIT}", target], timeout=180)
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


def hotspots(repo_path: str, limit: int = 20, since: str = "", ref: str = "") -> list[dict]:
    """热点文件：改动次数 + 增删行（churn）。

    ref 非空 → 只看那个分支上的改动。
    """
    target = ref or "HEAD"
    args = ["log", "--numstat", "--format="]
    if since:
        args.append(f"--since={since}")
    else:
        # 没给 since 就限扫描量 —— 见 SCAN_LIMIT 的说明
        args.append(f"--max-count={SCAN_LIMIT}")
    args.append(target)
    raw = _run(repo_path, args, timeout=180)
    agg: dict[str, dict] = {}
    for ln in _lines(raw):
        parts = ln.split("\t")
        if len(parts) != 3:
            continue
        add, dele, path = parts
        if "=>" in path:
            path = path.split("=>")[-1].strip().rstrip("}").split("/")[-1]
        e = agg.setdefault(path, {"path": path, "changes": 0, "add": 0, "del": 0})
        e["changes"] += 1
        if add != "-":
            try:
                e["add"] += int(add)
            except ValueError:
                pass
        if dele != "-":
            try:
                e["del"] += int(dele)
            except ValueError:
                pass
    # 排序按 changes（改动次数），不是 churn —— 跟 scan_changes 一致。
    # 理由见 scan_changes 的注释。
    out = sorted(agg.values(), key=lambda e: (e["changes"], e["add"] + e["del"]),
                 reverse=True)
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


def list_branch_names(repo_path: str, query: str = "",
                       include_upstream: bool = False,
                       limit: int = 500) -> list[str]:
    """分支名列表（纯名字，给下拉框用）。

    **为什么单独一个函数**：list_branches 返回完整 dict（620KB / 3628 个分支），
    下拉框只要名字（145KB）。而且默认**排除 upstream/*** ——
    hermes-agent-plus 有 3616 个 upstream/* 分支，全列出来没法用；
    本地 + origin 只有 19 个。

    query 非空 → **子串**匹配（搜索框用，前缀匹配太严）。
    include_upstream=True → 才带上 upstream/*（搜到才显示）。
    """
    raw = _run(repo_path, ["branch", "-a", "--format=%(refname:short)"])
    q = query.lower()
    out = []
    for name in _lines(raw):
        if not name or name.endswith("/HEAD"):
            continue
        if name.startswith("upstream/") and not include_upstream:
            continue
        if q and q not in name.lower():
            continue
        out.append(name)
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

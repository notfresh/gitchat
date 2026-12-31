#!/usr/bin/env python3
"""
server.py — gitchat 后端（端口 84）

用 git 历史当证据回答「这个项目是怎么演化成今天这样的」。

依赖方向（2026-12-27 定）：
  gitchat → rag-on-book（会话层：sessions/messages CRUD）
  gitchat → minimal-agent-v2 内核（ConversationLoop / ToolRunner）
  rag-on-book 与 gitchat 互不依赖。

**本进程只注册 git 工具**（git_tools.py）—— 不 import ragbook_tools，
所以发给模型的 tools 数组里天然只有 git 工具，不需要按会话切工具集。

**token 鉴权**：所有 /api/* 都要带 token。token 由环境变量 `GITCHAT_TOKEN`
提供，**代码里没有默认值** —— 服务跑在公网，源码进公开仓后写死的 token
等于把钥匙挂在门口。
方式二选一：HTTP header `X-GitChat-Token` 或 query `?token=`。
前端首次访问 /gitchat/?token=xxx 后存进 localStorage，之后走 header。
"""

from __future__ import annotations

import json
import os
import sys
import time

# ---------- 路径 ----------
GIT_DIR = os.path.dirname(os.path.abspath(__file__))
RAGBOOK_DIR = os.environ.get("RAGBOOK_DIR", "/path/to/rag-on-book")
KERNEL_DIR = os.environ.get("KERNEL_DIR", "/path/to/minimal-agent-v2")

# 会话库独立 —— 不跟 rag-on-book 抢同一个 sqlite 文件。
# 必须在 import web 之前设好（web.py 读这个环境变量决定 DB_PATH）。
os.environ.setdefault("RAGBOOK_DB_PATH", os.path.join(GIT_DIR, "data", "sessions.db"))
# 分享快照库同样独立 —— 同理，不能跟 rag-on-book 抢 shares.db。
os.environ.setdefault("RAGBOOK_SHARES_DB_PATH", os.path.join(GIT_DIR, "data", "shares.db"))
# **用户库共享** —— 两个应用共用一份 users.db（同一套账号、同一份 users 表）。
# 不设就默认 rag-on-book 那份（用户表是共用的，拆开没有意义）。
if not os.environ.get("RAGBOOK_USERS_DB_PATH"):
    _rb_users_db = os.path.join(RAGBOOK_DIR, "data", "users.db")
    os.environ["RAGBOOK_USERS_DB_PATH"] = _rb_users_db
os.makedirs(os.path.join(GIT_DIR, "data"), exist_ok=True)

# 插入顺序：内核先、本仓最后 → 本仓模块优先（同名模块不遮蔽）
for p in (KERNEL_DIR, RAGBOOK_DIR, GIT_DIR):
    if p and p not in sys.path:
        sys.path.insert(0, p)

from flask import Flask, jsonify, request, Response  # noqa: E402

import tool_runner                    # noqa: E402
import git_data                       # noqa: E402
import git_cache                      # noqa: E402
import git_tools                      # noqa: E402  # import 即注册 11 个 git 工具
import web_search                     # noqa: E402  # import 即注册 2 个联网搜索工具
import repos as repos_mod            # noqa: E402
import web as session_mod             # noqa: E402  # rag-on-book 的会话层（复用）
import users as users_mod             # noqa: E402  # rag-on-book 的用户层（复用，同一份 users.db）
import git_page                       # noqa: E402
import git_share                      # noqa: E402  # git 证据的分享页渲染
import share_page                     # noqa: E402  # rag-on-book 的分享页骨架（复用）
import shares as shares_mod           # noqa: E402  # rag-on-book 的分享快照层（复用）

from llm_client import LLMClient          # noqa: E402
from conversation_loop import ConversationLoop  # noqa: E402
from tool_runner import ToolRunner        # noqa: E402
from loop_controller import LoopController  # noqa: E402
from stop_signal import STOP_REASON        # noqa: E402
from task_registry import TaskRegistry    # noqa: E402  # 在跑任务登记表（停止/进度）

# ---------- 配置 ----------

MODEL = os.environ.get("GITCHAT_MODEL", "deepseek-chat")
BASE_URL = os.environ.get("GITCHAT_BASE_URL", "https://api.deepseek.com/v1")
MAX_TURNS = int(os.environ.get("GITCHAT_MAX_TURNS", "14"))
# 超过几秒开始向用户汇报进度（内核 ProgressReporter 的阈值）
PROGRESS_THRESHOLD_S = float(os.environ.get("GITCHAT_PROGRESS_THRESHOLD_S", "5"))
HISTORY_CAP = 40
PORT = int(os.environ.get("GITCHAT_PORT", "84"))
TOKEN = os.environ.get("GITCHAT_TOKEN", "")

app = Flask(__name__)
# 登录态：secret_key + cookie 加固。**必须调** —— 没配的话 flask.session
# 不可用，登录接口直接 500。走 users.configure_app() 是为了跟 ragbook-agent
# 的 app 用同一份 secret_key（A 系统登录了 B 系统也认）。
users_mod.configure_app(app)
if users_mod.secret_is_ephemeral():
    print("[gitchat] 警告：没设 SECRET_KEY，登录态重启即失效（多人用请务必设）")

# 在跑任务登记表（内核提供的单例逻辑，这里建一个进程内实例）
TASKS = TaskRegistry()


def _load_env_keys() -> None:
    """把 ~/.hermes/.env 的 KEY=VALUE 读进环境（不覆盖已有）。不打印任何值。"""
    env_path = os.path.expanduser("~/.hermes/.env")
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())


_load_env_keys()
_api_key = os.environ.get("DEEPSEEK_API_KEY", "")


def _llm() -> LLMClient:
    return LLMClient(model=MODEL, base_url=BASE_URL, api_key=_api_key)


# ---------- 鉴权 ----------

def _check_token() -> bool:
    """校验 token：header X-GitChat-Token 或 query ?token=。"""
    supplied = (request.headers.get("X-GitChat-Token")
                or request.args.get("token")
                or "").strip()
    return bool(supplied) and supplied == TOKEN


# 注册给 users 层 —— 带对 token 的请求一律当 admin。
users_mod.set_token_checker(_check_token)


@app.before_request
def _guard():
    """除静态页与健康检查外，全部要 token 或登录态。

    **例外：/s/<token> 分享页免 token** —— 链接本身就是凭证，
    要求对方再带 token 就没法分享了。
    """
    path = request.path
    if path in ("/healthz", "/favicon.ico"):
        return None
    if path.startswith("/s/"):
        return None
    # 登录相关的接口本身要免鉴权 —— 不然没登录怎么登录
    if path in ("/api/login", "/api/logout", "/api/me", "/api/users"):
        return None
    # **HTML 壳免鉴权** —— 前端要拿到页面才能显示登录框。
    # 页面本身没有数据（数据全在 /api/*，那些照样要登录）。
    # 判断方式：路径不是 /api/* 开头 → 当成页面/静态资源，放行。
    # （不能用 Accept 判断 —— 反代不一定透传那个头。）
    if not path.startswith("/api/"):
        return None
    # **主 token 直通** —— admin 的免登录通道。带对 token 就当 admin，
    # 能看到/删所有会话，也能延续无归属的存量会话。
    if _check_token():
        return None
    # 登录态直通 —— 普通用户用 cookie 进。
    if users_mod.effective_user():
        return None
    return jsonify({"error": "需要登录（POST /api/login）或 token"}), 401


# ---------- 页面 ----------

@app.route("/")
def index():
    """gitchat 前端（独立页面，不复用 rag-on-book 的 INDEX_HTML）。"""
    return Response(git_page.INDEX_HTML, mimetype="text/html")


@app.route("/healthz")
def healthz():
    return jsonify({
        "ok": True,
        "kernel": "minimal-agent-v2",
        "model": MODEL,
        "tools": list(git_tools.GIT_TOOL_NAMES) + list(web_search.WEB_TOOL_NAMES),
        "git_tools": list(git_tools.GIT_TOOL_NAMES),
        "web_tools": list(web_search.WEB_TOOL_NAMES),
        "repos": [r["id"] for r in repos_mod.list_repos()],
        "db": session_mod.DB_PATH,
    })


# ---------- API ----------

@app.route("/api/repos")
def api_repos():
    """可用仓库列表（前端下拉）。"""
    return jsonify(repos_mod.list_repos())


@app.route("/api/repo-info")
def api_repo_info():
    """仓库速览（右栏）：概况 + 热点 + 贡献者。

    聚合统计走缓存 —— 实测无缓存时 hermes-agent-plus 要 48s
    （hotspots 22.8s + authors 25s），缓存后毫秒级。
    缓存键含 **HEAD sha + ref** —— 拉了新代码自动失效；
    切到别的分支时，别的分支有自己的一份缓存（不用重算 48 秒）。

    ?repo=<id>   要看哪个仓库
    ?ref=<分支>  看哪个分支的历史（留空 = 跟 HEAD 走）
    ?refresh=1   强制重算（清掉这个仓库这份 ref 的缓存）
    """
    repo_id = request.args.get("repo") or ""
    ref = (request.args.get("ref") or "").strip()
    refresh = request.args.get("refresh") in ("1", "true", "yes")
    # 时间窗（用户选）。空 = 不限时间（但仍受扫描上限约束）。
    # **必须进缓存键** —— 同一个分支不同时间窗是两份不同的数据。
    since = (request.args.get("since") or "").strip()
    try:
        path = repos_mod.repo_path(repo_id)
    except repos_mod.RepoNotFound:
        return jsonify({"error": f"仓库不在白名单里: {repo_id}"}), 400

    # 手动刷新 → 先把这份 ref 的缓存清掉，再重算
    if refresh:
        git_cache.clear(repo_id, path, kind="changes-v3", ref=ref)

    ov = git_cache.cached_aggregate(repo_id, path, "overview",
                                     lambda: git_data.repo_overview(path, ref=ref),
                                     ref=ref)
    # 热点 + 贡献者**合一次 git log --numstat**算出来 —— 原本各扫一遍，
    # 同一份数据扫两次（main 分支要 112 秒，合一次省一半）。
    def _compute_changes():
        hot, aut, trunc, win = git_data.scan_changes(path, ref=ref, since=since)
        return {"items": hot[:12], "authors": aut[:12],
                "truncated": trunc, "window": win}
    # kind 带版本号 v3 —— v2 是「排序按 changes」，v3 加了时间窗（2026-12-30）。
    # **时间窗进缓存键**：同一分支不同时间窗是两份不同的数据，不能共用。
    # 没选时间窗时不加后缀 —— 这样「按 ref 清缓存」能同时清掉 overview 和 changes。
    chg_ref = (ref + "|" + since) if since else ref
    chg = git_cache.cached_aggregate(repo_id, path, "changes-v3", _compute_changes,
                                     ref=chg_ref)

    head_parts = ov.get("head") or []
    return jsonify({
        "id": repo_id,
        "ref": ref,
        "head_short": head_parts[1] if len(head_parts) > 1 else "",
        "commit_count": ov.get("commit_count", 0),
        "first_commit_date": ov.get("first_commit_date", ""),
        "last_commit_date": ov.get("last_commit_date", ""),
        "author_count": ov.get("author_count", 0),
        "current_branch": ov.get("current_branch", ""),
        "shallow": ov.get("shallow", False),
        "shallow_note": ov.get("shallow_note", ""),
        "hotspots": chg.get("items", []),
        "authors": chg.get("authors", []),
        # 历史太长，热点/贡献者只统计了最近一段
        "truncated": bool(chg.get("truncated")),
        # 这次统计的实际范围（扫了多少提交、覆盖哪段时间）——
        # 界面要显示它，否则那张榜没人知道覆盖了哪几个月
        "scan_window": chg.get("window") or {},
        "cached": bool(ov.get("cached")),
    })


@app.route("/api/branches")
def api_branches():
    """分支名列表（右栏下拉框用）。

    ?repo=<id>   仓库（留空 = 第一个）
    ?q=<关键词>  搜索（子串匹配）
    ?all=1       连 upstream/* 一起列（默认不列 —— hermes-agent-plus
                  有 3616 个 upstream 分支，全列出来没法用；
                  本地 + origin 只有 19 个）

    结果走缓存（缓存键含 HEAD sha —— 拉了新代码分支列表会更新）。
    """
    repo_id = request.args.get("repo") or ""
    q = (request.args.get("q") or "").strip()
    include_up = request.args.get("all") in ("1", "true", "yes")
    try:
        path = repos_mod.repo_path(repo_id)
    except repos_mod.RepoNotFound:
        return jsonify({"error": f"仓库不在白名单里: {repo_id}"}), 400

    # 搜索结果不缓存（每次 query 都不同，缓存没意义）
    if q:
        names = git_data.list_branch_names(path, query=q, include_upstream=include_up)
        return jsonify({"repo": repo_id, "query": q, "branches": names, "count": len(names)})

    def _compute():
        return {"branches": git_data.list_branch_names(path, include_upstream=include_up)}

    cached = git_cache.cached_aggregate(repo_id, path, "branchlist", _compute)
    names = cached.get("branches", [])
    return jsonify({"repo": repo_id, "query": "", "branches": names,
                    "count": len(names), "cached": bool(cached.get("cached"))})


@app.route("/api/cache", methods=["POST", "DELETE"])
def api_cache_clear():
    """清缓存（手动刷新用）。

    body: {"repo": "<id>", "ref": "<分支>", "since": "<时间窗>"}
    - ref 留空 = 清这个仓库所有 ref
    - since 留空 = 清这个 ref 的所有时间窗
    - since 给了 = 只清那个时间窗的统计
    body 全空 → 清全部缓存。
    """
    data = request.get_json(silent=True) or {}
    repo_id = (data.get("repo") or "").strip()
    ref = (data.get("ref") or "").strip()
    since = (data.get("since") or "").strip()
    if repo_id:
        try:
            path = repos_mod.repo_path(repo_id)
        except repos_mod.RepoNotFound:
            return jsonify({"error": f"仓库不在白名单里: {repo_id}"}), 400
        if since:
            # 时间窗的缓存 ref 存的是 "<ref>|<since>"（server.py 里拼的）
            n = git_cache.clear(repo_id, path, ref=(ref + "|" + since) if ref else since)
        else:
            n = git_cache.clear(repo_id, path, ref=ref)
    else:
        n = git_cache.clear()
    return jsonify({"cleared": n, "repo": repo_id, "ref": ref, "since": since})


@app.route("/api/sessions")
def api_sessions_list():
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    return jsonify({"sessions": session_mod.list_sessions(limit=50, user=user), "user": user})


@app.route("/api/sessions", methods=["POST"])
def api_sessions_create():
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    data = session_mod._parse_json_body()
    # gitchat 的会话绑定的是仓库 —— 复用 rag-on-book 会话层的 book 列存 repo id
    sid = session_mod.get_or_create_session(
        None, book=data.get("repo") or None, user_id=user["id"])
    return jsonify({"session_id": sid})


@app.route("/api/session/<sid>", methods=["GET", "DELETE"])
def api_session(sid):
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    owner = session_mod.get_session_owner(sid)
    if owner is None:
        return jsonify({"error": "会话不存在"}), 404
    if request.method == "DELETE":
        if not users_mod.can_delete_session(user, owner):
            return jsonify({"error": "没有权限删这个会话"}), 403
        session_mod.delete_session(sid)
        return jsonify({"ok": True})
    if not users_mod.can_see_session(user, owner):
        return jsonify({"error": "没有权限看这个会话"}), 403
    msgs = session_mod.get_messages(sid)
    with session_mod._db() as c:
        row = c.execute("SELECT title FROM sessions WHERE id=?", (sid,)).fetchone()
    # 收藏过的消息 id —— 前端渲染 ☆/★ 要用。
    # **按当前用户查**，不是按会话主人查 —— admin 看别人的会话时，
    # 标出来的是 admin 自己收藏的，不是原作者的。
    fav_ids = sorted(session_mod.list_favorite_message_ids(int(user["id"])))
    return jsonify({
        "session_id": sid,
        "title": (row["title"] if row else "新对话"),
        "messages": msgs,
        "favorite_ids": fav_ids,
        "user_id": owner,
        "owner_label": users_mod.owner_label(owner, users_mod.list_users()),
        "branch": session_mod.get_session_branch(sid),
    })


def _session_repo(sid: str | None) -> str:
    """会话绑着的仓库 id（gitchat 复用 book 字段存 repo_id）。"""
    if not sid:
        return ""
    try:
        return session_mod.get_session_book(sid) or ""
    except Exception:
        return ""


def _branch_exists(repo_id: str, branch: str) -> bool:
    """分支在不在这个仓库里（含 upstream/*）。"""
    if not branch:
        return True
    try:
        path = repos_mod.repo_path(repo_id)
    except repos_mod.RepoNotFound:
        return False
    names = git_data.list_branch_names(path, query=branch,
                                       include_upstream=True, limit=2000)
    return branch in set(names)


def _default_branch(repo_id: str) -> str:
    """仓库的默认分支（origin/HEAD 指向的那个）。

    没有 origin/HEAD 时退回磁盘 HEAD —— 那也不改硬盘，只是读一下状态。
    """
    try:
        path = repos_mod.repo_path(repo_id)
    except repos_mod.RepoNotFound:
        return ""
    try:
        out = git_data._run(path, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"])
        name = (out or "").strip()
        if name:
            return name
    except Exception:
        pass
    try:
        return git_data._run(path, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
    except Exception:
        return ""


def _resolve_branch(repo_id: str, user_id: int, sid: str | None,
                    explicit: str = "") -> tuple[str, str]:
    """决定这次用哪个分支。返回 (branch, 来源)。

    优先级（高 → 低）：
      1. explicit  —— 请求里显式传的（URL 参数 / 前端这次的选择）
      2. 会话分支  —— sessions.branch（同一会话内记住的）
      3. 用户偏好  —— user_prefs（上次在这个仓库选的，跨会话带出来）
      4. 仓库默认  —— origin/HEAD

    **全程不碰硬盘上的分支** —— 分支只是读操作的目标（git show <ref>:<path>），
    被分析的仓库始终停在它自己的 HEAD 上。
    """
    explicit = (explicit or "").strip()
    if explicit:
        return explicit, "explicit"

    if sid:
        sess_branch = (session_mod.get_session_branch(sid) or "").strip()
        if sess_branch:
            return sess_branch, "session"

    pref = session_mod.get_user_pref_branch(user_id, repo_id)
    if pref:
        return pref, "user_pref"

    return _default_branch(repo_id), "default"


@app.route("/api/user-prefs/branch", methods=["GET", "POST"])
def api_user_pref_branch():
    """用户级分支偏好（跨会话带出分支）。

    GET  ?repo=<id>          → {"branch": "<上次选的分支>"}
    POST {"repo":"<id>","branch":"<分支>"}  → 记下（空串 = 清掉偏好）

    跟会话分支分开存：会话分支是「这次会话分析哪个分支」，
    用户偏好是「我上次在这个仓库选了哪个」—— 新会话默认带出后者。
    """
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401

    if request.method == "GET":
        repo_id = (request.args.get("repo") or "").strip()
        return jsonify({"repo": repo_id,
                        "branch": session_mod.get_user_pref_branch(user["id"], repo_id)})

    data = session_mod._parse_json_body()
    repo_id = (data.get("repo") or "").strip()
    branch = (data.get("branch") or "").strip()
    if not repo_id:
        return jsonify({"error": "缺少 repo 参数"}), 400
    try:
        repos_mod.get_repo(repo_id)
    except repos_mod.RepoNotFound:
        return jsonify({"error": f"仓库不在白名单里: {repo_id}"}), 400
    if branch and not _branch_exists(repo_id, branch):
        return jsonify({"error": f"分支不存在: {branch}"}), 400
    session_mod.set_user_pref_branch(user["id"], repo_id, branch)
    return jsonify({"ok": True, "repo": repo_id, "branch": branch})


@app.route("/api/sessions/<sid>/branch", methods=["GET", "POST"])
def api_session_branch(sid):
    """会话当前分析的分支。

    GET  → 返回 {"branch": "<分支>"}
    POST → {"branch": "<分支>", "repo": "<仓库>"} 设成新的（空串 = 跟 HEAD 走）

    权限跟其他会话操作一致：本人或 admin。
    """
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    owner = session_mod.get_session_owner(sid)
    if owner is None:
        return jsonify({"error": "会话不存在"}), 404
    if not users_mod.can_see_session(user, owner):
        return jsonify({"error": "没有权限改这个会话"}), 403

    if request.method == "GET":
        return jsonify({"session_id": sid,
                        "branch": session_mod.get_session_branch(sid)})

    data = session_mod._parse_json_body()
    branch = (data.get("branch") or "").strip()
    # 分支必须真的存在 —— 别存个查不到的名字进来
    if branch:
        repo_id = (data.get("repo") or "").strip()
        if not repo_id:
            # 会话本身绑着仓库（gitchat 用 book 字段存 repo_id）
            repo_id = _session_repo(sid) or ""
        if not repo_id:
            return jsonify({"error": "缺少 repo 参数"}), 400
        try:
            repos_mod.get_repo(repo_id)
        except repos_mod.RepoNotFound:
            return jsonify({"error": f"仓库不在白名单里: {repo_id}"}), 400
        if not _branch_exists(repo_id, branch):
            return jsonify({"error": f"分支不存在: {branch}"}), 400
    if not session_mod.set_session_branch(sid, branch):
        return jsonify({"error": "会话不存在"}), 404
    # 用户级偏好一起更新 —— 下次开新会话还能带出来（用户拍板：1.做）
    repo_id = (data.get("repo") or "").strip() or _session_repo(sid) or ""
    if repo_id:
        session_mod.set_user_pref_branch(user["id"], repo_id, branch)
    return jsonify({"ok": True, "session_id": sid, "branch": branch})


@app.route("/api/sessions/<sid>/rename", methods=["POST"])
def api_sessions_rename(sid):
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    owner = session_mod.get_session_owner(sid)
    if owner is None:
        return jsonify({"error": "会话不存在"}), 404
    if not users_mod.can_see_session(user, owner):
        return jsonify({"error": "没有权限改这个会话"}), 403
    data = session_mod._parse_json_body()
    session_mod.rename_session(sid, data.get("title") or "")
    return jsonify({"ok": True})


# ---- 登录 / 用户（逻辑全在 rag-on-book 的 users.py + web.py，这里只挂路由）----

@app.route("/api/login", methods=["POST"])
def api_login():
    return session_mod.api_login()


@app.route("/api/logout", methods=["POST"])
def api_logout():
    return session_mod.api_logout()


@app.route("/api/me")
def api_me():
    return session_mod.api_me()


@app.route("/api/users", methods=["GET"])
def api_users_list():
    return session_mod.api_users_list()


@app.route("/api/users", methods=["POST"])
def api_users_create():
    return session_mod.api_users_create()


@app.route("/api/users/<int:uid>", methods=["DELETE"])
def api_users_delete(uid):
    return session_mod.api_users_delete(uid)


# ---------- 分享快照（只读副本，独立于原会话） ----------
# 逻辑复用 rag-on-book 的会话层（session_mod.collect_share_snapshot）和
# 快照层（shares_mod）—— 挑轮次 + 组 payload 的规则两边必须一致。
# 只有两处随应用不同：仓库显示名、证据卡片形状。

def _repo_label(repo_id: str) -> str:
    """仓库 id → 仓库显示名。分享页要给人看，不是给程序看。"""
    if not repo_id:
        return ""
    try:
        return repos_mod.get_repo(repo_id).get("display") or repo_id
    except Exception:
        return repo_id


@app.route("/api/share", methods=["POST"])
def api_share_create():
    """POST /api/share {session_id, message_ids:[...]} → {token, url}

    快照在**创建时**就把内容和证据整段拷进快照库，
    之后原会话删了、改了都不影响分享页。
    """
    data = session_mod._parse_json_body()
    sid = (data.get("session_id") or "").strip()
    ids = data.get("message_ids") or []
    if not sid or not ids:
        return jsonify({"error": "session_id 和 message_ids 必填"}), 400

    # 分享别人的会话 = 泄露。校验归属。
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    owner = session_mod.get_session_owner(sid)
    if owner is None:
        return jsonify({"error": "会话不存在"}), 404
    if not users_mod.can_see_session(user, owner):
        return jsonify({"error": "没有权限分享这个会话"}), 403

    try:
        meta, payload = session_mod.collect_share_snapshot(
            sid, ids, label_resolver=_repo_label, default_title="代码考古")
    except session_mod.ShareError as e:
        return jsonify({"error": e.message}), e.status

    token, created = shares_mod.create_or_revive(
        sid, meta["ids"], meta["title"], payload, meta["label"],
        user_id=int(user["id"]))
    return jsonify({"ok": True, "token": token, "url": "/s/" + token, "created": created})


@app.route("/s/<token>")
def api_share_view(token):
    """GET /s/<token> → 只读 HTML 页面。

    **免 token**（见 _guard）—— 链接本身就是凭证。
    """
    sh = shares_mod.get(token)
    if not sh:
        return Response(
            "<!doctype html><meta charset=utf-8><meta name=robots content=noindex>"
            "<body style='background:#0b0d10;color:#9aa4b2;font:15px/1.7 sans-serif;"
            "text-align:center;padding:80px 20px'>这份分享不存在，或已被作者撤销。</body>",
            status=404, mimetype="text/html")
    return Response(
        share_page.render_page(
            sh,
            label=sh.get("book") or "",
            hits_html_fn=git_share.hits_html,
            page_title="代码考古分享",
            extra_css=git_share.EV_CSS,
            default_title="代码考古",
        ),
        mimetype="text/html")


@app.route("/api/share/<token>", methods=["DELETE"])
def api_share_delete(token):
    """DELETE /api/share/<token> → 撤销（快照数据保留，只有权限位翻转）。

    归属校验：只有分享的会话主人和 admin 能撤销。
    """
    sh = shares_mod.get(token)
    if not sh:
        return jsonify({"error": "分享不存在或已撤销"}), 404
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    owner = session_mod.get_session_owner(sh["session_id"])
    if owner is not None and not users_mod.can_delete_session(user, owner):
        return jsonify({"error": "没有权限撤销这个分享"}), 403
    ok = shares_mod.revoke(token)
    return jsonify({"ok": True}) if ok else (jsonify({"error": "分享不存在或已撤销"}), 404)


@app.route("/api/shares/mine")
def api_shares_mine():
    """GET /api/shares/mine → 我创建的分享列表。

    要登录。返回每条的 token / 标题 / 仓库 / 时间 / 撤销状态。
    """
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    include_revoked = request.args.get("all") in ("1", "true", "yes")
    rows = shares_mod.list_by_user(int(user["id"]), limit=200,
                                   include_revoked=include_revoked)
    users = users_mod.list_users()
    out = []
    for r in rows:
        r["url"] = "/s/" + r["token"]
        r["author_label"] = users_mod.owner_label(r.get("user_id", 0), users)
        r["label"] = _repo_label(r.get("book") or "")
        out.append(r)
    return jsonify({"shares": out, "count": len(out)})


@app.route("/api/shares/explore")
def api_shares_explore():
    """GET /api/shares/explore → 广场：别人分享的好内容。

    **要登录**（跟其他 /api/* 一致）—— 广场会把所有分享列出来，
    等于公开了这些对话的存在。分享页本身仍然免登录（链接就是凭证）。
    只列未撤销的，按时间倒序。不含正文，点进去才加载。
    """
    limit = min(int(request.args.get("limit") or 60), 200)
    offset = max(int(request.args.get("offset") or 0), 0)
    rows = shares_mod.list_public(limit=limit, offset=offset)
    users = users_mod.list_users()
    out = []
    for r in rows:
        r["url"] = "/s/" + r["token"]
        r["author_label"] = users_mod.owner_label(r.get("user_id", 0), users)
        r["label"] = _repo_label(r.get("book") or "")
        out.append(r)
    return jsonify({"shares": out, "count": len(out),
                    "total": shares_mod.count_public()})


# ===== 收藏（2026-12-30）=====
# 收藏的是"一条消息"（工具栏里 点分享 旁边的 ☆ 按钮，一键收藏/取消）。
# 存储在共享的 web_mod.favorites 表里，跟 sessions/messages 同库。
# 权限规则跟分享一致：**只能收藏自己有权看的会话里的消息**。

@app.route("/api/favorite", methods=["POST"])
def api_favorite():
    """POST /api/favorite {message_id, action?} → 收藏/取消收藏一条消息。

    action 省略 = toggle（已收藏就取消，没收藏就加上）。
    action="add" / action="remove" = 显式收藏 / 显式取消。

    **不用 DELETE 带 body** —— 公网走 task101-portal 的代理，
    那边的 WSGI 转发只对 POST/PUT/PATCH 读 body（proxied-gitchat.py 第 56 行），
    DELETE 的 body 会被丢掉 → 请求体空 → 400。
    （取消分享那个 DELETE 不带 body，所以没踩到。）
    """
    data = session_mod._parse_json_body()
    mid = data.get("message_id")
    try:
        mid = int(mid)
    except (TypeError, ValueError):
        return jsonify({"error": "message_id 必须是整数"}), 400
    action = (data.get("action") or "").strip().lower()

    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401

    # 这条消息在哪个会话里 → 会话归属是谁
    with session_mod._db() as c:
        row = c.execute("SELECT session_id FROM messages WHERE id=?",
                        (mid,)).fetchone()
    if not row:
        return jsonify({"error": "消息不存在"}), 404
    owner = session_mod.get_session_owner(row["session_id"])
    if owner is None:
        return jsonify({"error": "消息不存在"}), 404
    # 收藏别人的会话 = 越权（哪怕消息本身能看到）
    if not users_mod.can_see_session(user, owner):
        return jsonify({"error": "没有权限收藏这条消息"}), 403

    uid = int(user["id"])
    if action == "add":
        if not session_mod.is_favorite(uid, mid):
            session_mod.toggle_favorite(uid, mid)
        on = True
    elif action == "remove":
        session_mod.unfavorite(uid, mid)
        on = False
    else:
        on = session_mod.toggle_favorite(uid, mid)
    return jsonify({"ok": True, "favorited": on, "message_id": mid})


@app.route("/api/favorites")
def api_favorites():
    """GET /api/favorites → 我的收藏列表。

    要登录。返回每条的 message_id / 摘要 / 所属会话 / 收藏时间。
    """
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    rows = session_mod.list_favorites(int(user["id"]), limit=200)
    for r in rows:
        r["label"] = _repo_label(r.get("book") or "")
    return jsonify({"favorites": rows, "count": len(rows)})


def _system_prompt(repo_id: str, web_enabled: bool = False,
                   branch: str = "") -> str:
    try:
        m = repos_mod.get_repo(repo_id)
        display = m.get("display", repo_id)
        desc = m.get("description", "")
    except Exception:
        display, desc = repo_id, ""
    web_tools = ""
    if web_enabled:
        web_tools = """
- web_search：搜索互联网（DeepSeek Search API）
- web_fetch：抓取某个网页的正文（配合 web_search 的 url 用）
"""
    web_rules = ""
    if web_enabled:
        web_rules = """
7. **联网信息要标来源** —— web_search 返回的每条结果都有 url，引用时写出来。
   联网搜到的内容跟仓库里的 git 证据是**两种来源**，要分开说清楚。
   仓库里能查到的优先用 git 工具查 —— git 证据比网页二手信息可靠。
"""
    # 当前分析分支 —— 右栏下拉框选的。告诉模型"你现在看的是哪个分支"，
    # 免得它按 ref=""（HEAD）理解，跑偏到别的分支上。
    branch_note = ""
    if branch:
        branch_note = f"\n当前分析分支：**{branch}**（用户选定的 —— 不带 ref 的查询以它为准；要看别的分支才传 ref 参数）"
    return f"""你是「{display}」的代码考古搭子，用 git 历史回答「这个项目是怎么变成今天这样的」。

当前分析的仓库：{display}{('（' + desc + '）') if desc else ''}{branch_note}

可用工具：
- repo_overview：仓库概况（提交数 / 时间跨度 / 贡献者数 / 是否浅克隆）
- git_log：提交历史（可按作者 / 关键字 / 文件路径 / 时间过滤）
- commit_detail：单个提交改了哪些文件、增删多少行
- file_history：某文件的演化史（含改名追踪）
- code_grep：代码关键词搜索（**用标识符搜**，如 "class ConversationLoop"，不要用自然语言）
- code_read：读文件片段
- file_symbols：列文件里的符号
- git_authors：贡献者统计
- hotspots：热点文件（改动最频繁 = 核心或设计不稳）
- list_repos / switch_repo：查看或切换仓库
- worktree：看分支全貌（分支名 / tip / 日期 / 是否被别的 worktree 占用）
- checkout：切换当前分析的分支（用隔离 worktree 模拟，**不会改被分析的仓库**）{web_tools}

回答规则：
1. **先查后答**。每个结论都要有工具返回的证据（sha / 文件路径 / 行号），引用时写出来。
2. 回答「为什么这么设计」时，走 git_log → commit_detail 的路径：先找到那次改动，再看它改了什么。
3. 说清楚这是**推断**还是**事实**。commit message 里的意图是作者的说法，不是事实。
4. 仓库可能是**浅克隆**（历史有边界）—— 如果 repo_overview 报了 shallow，要在回答里说明「更早的提交看不到」。
5. 用户问「这个功能在哪实现」时，先 code_grep 定位符号，再 code_read 看实现。
6. **控制工具调用次数**：最多 6 次工具调用就够回答一个问题了。
   一次调用拿回的信息往往够用，不要为"更全面"反复调同一个工具。
   工具调用到一半就该开始写答案 —— 先给结论，再补证据。
7. 回答用中文，结构清晰。长度与问题匹配，不要为了显得全而堆砌。
8. **看别的分支**有两种方式，选一种就行：
   - 单次查询：在 git_log / code_grep / code_read 里传 ref 参数（如 ref="main"）—— 不改任何状态
   - 连续查询：先 checkout 切分支，后续调用不带 ref 就以该分支为准
   **默认只看当前分支** —— 用户明确问到某个分支时才切。{web_rules}"""


def _build_tools(web_enabled: bool, stop_signal=None) -> ToolRunner:
    """本次请求的工具执行器 —— **按需**加不加联网搜索工具。

    这是"联网搜索开关"的唯一实现点（Q2 命名单元）：
    - web_enabled=False → 工具表里**没有** web_search / web_fetch
      （不是注册了再拦，是压根不发 schema 给 LLM —— 模型看不到就不会乱调，
       省 token 也省一次往返）
    - web_enabled=True  → 两个联网工具加进来

    白名单是 per-instance 的（内核 ToolRunner.allowed_tools），
    并发请求各用各的，互不影响。
    """
    allowed = list(git_tools.GIT_TOOL_NAMES)
    if web_enabled:
        allowed += list(web_search.WEB_TOOL_NAMES)
    return ToolRunner(verbose=False, stop_signal=stop_signal,
                      allowed_tools=allowed)


def _finalize_without_tools(llm, messages: list[dict], system_prompt: str) -> str:
    """强制总结轮：内核撞了 max_turns 时，拿已有上下文再问一次模型 —— 但**不给工具**。

    为什么需要（2026-12-27 实测）：git 分析是多跳的（log → detail → read → grep），
    模型很容易一路查下去不出结论 —— 实测 14 轮 28 次工具调用后撞上限，
    内核只返回「(达到上限：max_turns_reached，未获得最终回复)」，用户什么都拿不到。
    这里补一次"只总结、不再查"的调用，模型把已经查到的证据组织成答案。

    **不动内核**（minimal-agent-v2 worktree 一行不碰）—— 宿主侧兜底。
    """
    try:
        from llm_client import normalize_assistant_message
    except Exception:
        normalize_assistant_message = None

    # 总结轮**不重建 tool 消息** —— DeepSeek 的 API 校验 tool 消息必须配对
    # 前一条 assistant.tool_calls[id]（缺 tool_call_id 直接 422，配对错也 422）。
    # 重建这套协议太脆 —— 改成把工具观测压成**纯文本**塞进一条 user 消息。
    convo = [{"role": "system", "content": system_prompt}]

    obs: list[str] = []
    for m in messages:
        role = m.get("role")
        content = m.get("content") or ""
        if not isinstance(content, str) or not content.strip():
            continue
        if role == "tool":
            obs.append(content[:2000])
        elif role in ("user", "assistant"):
            convo.append({"role": role, "content": content})

    if obs:
        convo.append({
            "role": "user",
            "content": "以下是你刚才通过工具查到的 git 证据（原始观测）：\n\n"
                        + "\n\n".join(f"[{i+1}] {o}" for i, o in enumerate(obs))
                        + "\n\n不要再调用任何工具了。基于上面已经查到的 git 证据，直接写出答案。"
                          "如果证据不足，就明确说「现有证据只能确认到 X，Y 需要再查」，"
                          "但不要空手而归 —— 把你已经确认的部分完整写出来。",
        })
    else:
        convo.append({
            "role": "user",
            "content": "不要再调用任何工具了。请直接写出答案。"
                        "如果确实没有查到证据，就明确说明「没有查到相关证据」，"
                        "并指出应该先查什么。",
        })

    try:
        resp = llm.complete(convo)          # 不传 tools → 模型没有工具可调
        msg = resp.choices[0].message
        text = (getattr(msg, "content", None) or "").strip()
        if not text and normalize_assistant_message:
            text = (normalize_assistant_message(msg).get("content") or "").strip()
        return text
    except Exception as e:
        return f"（内核撞了轮数上限，且总结轮失败：{e}）"


@app.route("/api/ask", methods=["POST"])
def api_ask():
    data = session_mod._parse_json_body()
    query = (data.get("query") or "").strip()
    if not query:
        return jsonify({"error": "query 不能为空"}), 400

    # 登录 + 会话归属校验（2026-12-28 加用户模块）
    user = users_mod.effective_user()
    if not user:
        return jsonify({"error": "请先登录"}), 401
    sid_in = data.get("session_id")
    if sid_in:
        owner = session_mod.get_session_owner(sid_in)
        if owner is None:
            return jsonify({"error": "会话不存在"}), 404
        if not users_mod.can_continue_session(user, owner):
            return jsonify({"error": "没有权限继续这个会话"}), 403

    repo_id = data.get("repo") or None
    if repo_id:
        try:
            repos_mod.get_repo(repo_id)
        except repos_mod.RepoNotFound:
            return jsonify({"error": f"仓库不在白名单里: {repo_id}"}), 400
    else:
        repo_id = (repos_mod.list_repo_ids() or [None])[0]
        if repo_id is None:
            return jsonify({"error": "没有可用仓库"}), 503

    sid = session_mod.get_or_create_session(sid_in, book=repo_id, user_id=user["id"])
    git_tools.set_current_repo(repo_id)

    # 当前分析的分支 —— 分三层（用户拍板：URL > 会话 > 用户偏好 > 仓库默认）。
    # **分支只是读操作的目标**（git show <ref>:<path>），不是硬盘上的 current branch。
    explicit_branch = (data.get("branch") or "").strip()
    branch, branch_source = _resolve_branch(repo_id, user["id"], sid, explicit_branch)
    if explicit_branch:
        # 显式指定的分支 —— 存进会话和用户偏好（用户拍板：2.存）
        session_mod.set_session_branch(sid, explicit_branch)
        session_mod.set_user_pref_branch(user["id"], repo_id, explicit_branch)
    git_tools.set_current_branch(branch)

    # 联网搜索开关 —— 前端勾选框传 web_search:true/false。
    # **本次请求生效**，不影响别的会话、别的用户。
    web_enabled = bool(data.get("web_search"))

    history = [
        {"role": m["role"], "content": m["content"]}
        for m in session_mod.get_messages(sid)
        if m["role"] in ("user", "assistant")
    ][-HISTORY_CAP:]

    t0 = time.time()

    # ── 登记这次运行（停止 + 进度的前提）────────────────────────────
    # task_id 由前端生成并带过来 —— /api/ask 是阻塞的，响应回来之前
    # 前端拿不到任何 id，就没法拉进度、也没法喊停。前端在发请求那一刻
    # 就知道 task_id，进度和停止都能在任务跑的过程中用上。
    task = TASKS.create(session_id=sid, meta={"repo": repo_id},
                        task_id=data.get("task_id") or None)

    def on_progress(event: dict) -> None:
        """内核的进度回调（后台 ticker 线程调用）。只存快照，不做别的。"""
        task.set_progress(event)

    try:
        loop = ConversationLoop(
            llm=_llm(),
            tools=_build_tools(web_enabled, stop_signal=task.stop_signal),
            controller=LoopController(max_turns=MAX_TURNS, verbose=False,
                                      stop_signal=task.stop_signal),
            max_context_tokens=100000,
            on_progress=on_progress,
            progress_threshold_s=PROGRESS_THRESHOLD_S,
            stop_signal=task.stop_signal,
        )
        result = loop.run(
            query,
            system_prompt=_system_prompt(repo_id, web_enabled=web_enabled,
                                         branch=branch),
            initial_messages=history,
        )
    except Exception as e:
        return jsonify({"error": f"内核执行失败: {e}"}), 500
    finally:
        TASKS.finish(task.task_id)
    llm_ms = int((time.time() - t0) * 1000)

    answer = (result.get("final_response") or "").strip() or "（内核未返回正文）"

    # 撞了轮数上限 → 补一次"只总结、不再查"的调用（不动内核，宿主侧兜底）。
    if result.get("exit_reason") in ("max_turns_reached", "budget_exhausted"):
        sys_prompt = _system_prompt(repo_id, web_enabled=web_enabled,
                                    branch=branch)
        forced = _finalize_without_tools(_llm(), result.get("messages") or [], sys_prompt)
        if forced and not forced.startswith("（内核撞了"):
            answer = forced

    evidence = _extract_evidence(result.get("messages") or [])

    # 模型自己调了 checkout → 把分支记下来。
    # 不回写的话，下一句问话又回到旧分支（模型看到的上下文和用户以为的不一致）。
    final_branch = git_tools.get_current_branch()
    if final_branch and final_branch != branch:
        session_mod.set_session_branch(sid, final_branch)
        session_mod.set_user_pref_branch(user["id"], repo_id, final_branch)
        branch = final_branch

    session_mod.add_message(sid, "user", query)
    answer_msg_id = session_mod.add_message(sid, "assistant", answer, hits=evidence, llm_ms=llm_ms)
    session_mod.auto_title_if_new(sid, query)

    return jsonify({
        "session_id": sid,
        "answer": answer,
        "answer_message_id": answer_msg_id,   # 收藏要用的 id
        "evidence": evidence,
        "repo": repo_id,
        "branch": branch,
        "branch_source": branch_source,
        "llm_ms": llm_ms,
        "agent_stats": {
            "api_calls": result.get("api_calls", 0),
            "tool_calls": result.get("tool_calls", 0),
            "exit_reason": result.get("exit_reason", ""),
        },
    })


@app.route("/api/progress", methods=["GET"])
def api_progress():
    """拉取在跑任务的进度。

    前端轮询这个接口（每 1.5 秒一次）。返回**所有**在跑的 run ——
    前端自己按 task_id 挑。

    任务结束后 run 会从登记表里摘掉 → 前端拿到 active=[] 就知道该收进度条了。
    """
    return jsonify({
        "tasks": TASKS.snapshot(),
        "threshold_s": PROGRESS_THRESHOLD_S,
    })


@app.route("/api/stop", methods=["POST"])
def api_stop():
    """喊停一次运行。

    协作式停止：内核会在下一个检查点停下（下一轮 / 下一个工具 / 退避等待）。
    已经发出去的网络请求收不回来 —— 但不会再发起新的。

    Args:
        task_id: 要停哪次运行（前端生成，ask 时带过来的）
        session_id: 可选 —— 不给 task_id 时，停该会话最近一次运行
    """
    data = session_mod._parse_json_body()
    task_id = data.get("task_id") or request.args.get("task_id")
    session_id = data.get("session_id") or request.args.get("session_id")

    entry = None
    if task_id:
        entry = TASKS.get(task_id)
    elif session_id:
        entry = TASKS.latest_for_session(session_id)

    if entry is None:
        return jsonify({
            "ok": False,
            "error": "找不到这次运行（可能已经结束了）",
            "active": TASKS.active_count(),
        }), 404

    entry.stop(STOP_REASON)
    return jsonify({
        "ok": True,
        "task_id": entry.task_id,
        "stopped": True,
        "elapsed_s": entry.elapsed_s(),
    })


def _extract_evidence(messages: list[dict]) -> list[dict]:
    """从工具观测里抽出「证据卡片」：commit / 文件 / 代码行。

    git 工具的观测是 JSON 字符串，但形状各不相同 —— 按工具名分派，
    每种形状映射成统一的卡片结构，前端只认一种形状。
    """
    cards: list[dict] = []
    for msg in messages:
        if msg.get("role") != "tool":
            continue
        try:
            data = json.loads(msg.get("content") or "")
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(data, (list, dict)):
            continue

        # git_log / file_history → commit 卡片
        if isinstance(data, list) and data and isinstance(data[0], dict) and "sha" in data[0] and "subject" in data[0]:
            for r in data[:10]:
                cards.append({
                    "kind": "commit",
                    "title": f"{r.get('short','')} {r.get('subject','')}",
                    "meta": f"{r.get('author','')} · {r.get('date','')}",
                    "detail": r.get("sha", ""),
                })
        # commit_detail → 文件卡片
        elif isinstance(data, dict) and "files" in data:
            for f in data["files"][:10]:
                cards.append({
                    "kind": "file",
                    "title": f.get("path", ""),
                    "meta": f"+{f.get('add',0)} -{f.get('del',0)}",
                    "detail": data.get("short", ""),
                })
        # code_grep → 代码行卡片
        elif isinstance(data, list) and data and isinstance(data[0], dict) and "text" in data[0]:
            # 优先代码文件（.py/.ts/.js/.go/...），markdown 文档排后面 ——
            # 用户问的是"代码怎么实现"，文档里的引用不如源码本身有说服力。
            CODE_EXT = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java",
                        ".kt", ".c", ".cpp", ".h", ".hpp", ".rb", ".php", ".swift")
            code_rows = [r for r in data if (r.get("path") or "").endswith(CODE_EXT)]
            other_rows = [r for r in data if not (r.get("path") or "").endswith(CODE_EXT)]
            for r in (code_rows + other_rows)[:12]:
                cards.append({
                    "kind": "code",
                    "title": f"{r.get('path','')}:{r.get('line','')}",
                    "meta": "",
                    "detail": (r.get("text", "") or "")[:200],
                })
    return cards


if __name__ == "__main__":
    session_mod.init_db()
    # 分享库也要在启动时建表 —— 不然第一次访问分享相关接口才建，
    # 而「user_id」列的迁移（2026-12-29 加「我的分享」时加的）就漏掉了。
    shares_mod.init_db()
    print(f"gitchat: port={PORT} model={MODEL} "
          f"tools={len(git_tools.GIT_TOOL_NAMES)}+{len(web_search.WEB_TOOL_NAMES)}"
          f"（git {len(git_tools.GIT_TOOL_NAMES)} / 联网 {len(web_search.WEB_TOOL_NAMES)}）")
    app.run(host="127.0.0.1", port=PORT, threaded=True)

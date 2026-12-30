"""分支持久化 + URL 跳转 的回归测试（2026-12-30）。

用户需求：「右侧切换了分支就要存起来，下次还能带出来」
+「网址上带着 repo 和 branch 参数可以直接跳转」。

覆盖：
1. user_prefs 表存在，主键 (user_id, repo_id)
2. get/set_user_pref_branch 读写正确
3. 按仓库分别记（不同仓库的分支互不干扰）
4. 按用户隔离（用户 A 的偏好用户 B 读不到）
5. 空串 = 清掉偏好
6. 后端 _resolve_branch 的四级优先级：
   explicit > session > user_pref > default
7. URL 参数：repo/branch 都能解析
8. 模型 checkout 后回写会话 + 偏好
9. 全程不改硬盘上仓库的分支
"""

import os
import sys
import tempfile

sys.path.insert(0, "/root/projects/rag-on-book")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {extra}")


def section(t):
    print(f"\n── {t} ──")


# ---------- 1. 用临时库，不碰生产数据 ----------
TMP = tempfile.mkdtemp(prefix="gitchat_pref_")
DB = os.path.join(TMP, "sessions.db")
os.environ["RAGBOOK_DB_PATH"] = DB
os.environ["RAGBOOK_SHARES_DB_PATH"] = os.path.join(TMP, "shares.db")

import web as session_mod  # noqa: E402

section("user_prefs 表")
session_mod.init_db()
session_mod._ensure_user_prefs_table()
with session_mod._db() as c:
    tabs = [r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")]
check("user_prefs 表建了", "user_prefs" in tabs, f"表={tabs}")
with session_mod._db() as c:
    cols = [r[1] for r in c.execute("PRAGMA table_info(user_prefs)")]
check("列齐全", set(cols) >= {"user_id", "repo_id", "branch"}, f"列={cols}")

section("读写偏好")
check("初始为空", session_mod.get_user_pref_branch(1, "repo-a") == "")
check("写入后能读回",
      session_mod.set_user_pref_branch(1, "repo-a", "main") is True
      and session_mod.get_user_pref_branch(1, "repo-a") == "main")
check("按仓库分别记",
      session_mod.get_user_pref_branch(1, "repo-b") == "")
session_mod.set_user_pref_branch(1, "repo-b", "dev")
check("仓库 B 的偏好独立",
      session_mod.get_user_pref_branch(1, "repo-a") == "main"
      and session_mod.get_user_pref_branch(1, "repo-b") == "dev")
check("按用户隔离",
      session_mod.get_user_pref_branch(2, "repo-a") == "")
session_mod.set_user_pref_branch(2, "repo-a", "other")
check("用户 2 写自己的不污染用户 1",
      session_mod.get_user_pref_branch(1, "repo-a") == "main"
      and session_mod.get_user_pref_branch(2, "repo-a") == "other")
session_mod.set_user_pref_branch(1, "repo-a", "")
check("空串清掉偏好", session_mod.get_user_pref_branch(1, "repo-a") == "")
check("空 repo_id 不报错", session_mod.get_user_pref_branch(1, "") == "")

section("会话分支（已有能力）")
sid = session_mod.get_or_create_session(None, book="repo-a", user_id=1)
check("新会话分支为空", session_mod.get_session_branch(sid) == "")
session_mod.set_session_branch(sid, "feat/x")
check("会话分支能存能读", session_mod.get_session_branch(sid) == "feat/x")
check("get_session_book 返回仓库", session_mod.get_session_book(sid) == "repo-a")
check("不存在的会话 → 空串",
      session_mod.get_session_branch("no-such-sid") == ""
      and session_mod.get_session_book("no-such-sid") == "")

# ---------- 后端 _resolve_branch 的四级优先级 ----------
# 注意：要 import gitchat 的 server，不是 rag-on-book 的 —— 路径顺序有讲究。
# gitchat 的 server.py 在本目录，rag-on-book 的在 RAGBOOK_DIR。
sys.path.insert(0, "/root/projects/ragbook-kernel-live")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # gitchat 先
import server as gserver  # noqa: E402

# 确认拿到的是 gitchat 的 server（不是 rag-on-book 的）
assert hasattr(gserver, "_resolve_branch"), \
    f"import 到的是 {gserver.__file__} —— 不是 gitchat 的 server"

section("_resolve_branch 四级优先级")
# 造一个假的 repo（_default_branch 和 _branch_exists 都要 repo 存在）
FAKE_REPO = "test-resolve-repo"
# 打桩：分支存在性一律 True，默认分支 = 'default-branch'
_orig_exists = gserver._branch_exists
_orig_default = gserver._default_branch
gserver._branch_exists = lambda repo_id, branch: True
gserver._default_branch = lambda repo_id: "default-branch"

session_mod.set_user_pref_branch(1, FAKE_REPO, "pref-branch")
b, src = gserver._resolve_branch(FAKE_REPO, 1, None, "explicit-branch")
check("1. explicit 最高", b == "explicit-branch" and src == "explicit")

sid2 = session_mod.get_or_create_session(None, book=FAKE_REPO, user_id=1)
session_mod.set_session_branch(sid2, "session-branch")
b, src = gserver._resolve_branch(FAKE_REPO, 1, sid2, "")
check("2. 会话分支次之（压过用户偏好）",
      b == "session-branch" and src == "session")

b, src = gserver._resolve_branch(FAKE_REPO, 1, None, "")
check("3. 用户偏好兜底", b == "pref-branch" and src == "user_pref")

session_mod.set_user_pref_branch(1, FAKE_REPO, "")
b, src = gserver._resolve_branch(FAKE_REPO, 1, None, "")
check("4. 仓库默认兜底", b == "default-branch" and src == "default")

gserver._branch_exists = _orig_exists
gserver._default_branch = _orig_default

section("URL 参数解析")
import re  # noqa: E402

page = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "git_page.py"), encoding="utf-8").read()
check("读 ?repo= 参数", "params.get('repo')" in page
      or "searchParams.get('repo')" in page)
check("读 ?branch= 参数", "params.get('branch')" in page
      or "searchParams.get('branch')" in page)
check("URL 分支会存进偏好",
      "api/user-prefs/branch" in page)
check("send() 带上 branch", re.search(r"branch:\s*CUR_BRANCH", page) is not None)

section("模型 checkout 回写")
check("回写会话分支",
      re.search(r"set_session_branch\(sid,\s*final_branch\)", open(
          os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "server.py"), encoding="utf-8").read()) is not None)
check("回写用户偏好",
      re.search(r"set_user_pref_branch\(user\[.id.\],\s*repo_id,\s*final_branch\)",
                open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "server.py"), encoding="utf-8").read()) is not None)

section("硬盘上的分支不受影响")
check("分析用 git show <ref>:<path>（不是读工作区）",
      'git show' in open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "git_data.py"), encoding="utf-8").read()
      or '"show"' in open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "git_data.py"), encoding="utf-8").read())

print(f"\n{'='*46}")
print(f"通过 {PASS}  失败 {FAIL}")
print("=" * 46)
sys.exit(1 if FAIL else 0)

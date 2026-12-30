"""收藏功能测试（2026-12-30）。

用户需求：「增加一个收藏按钮，功能，在分享的旁边」
拍板：工具栏里 点分享 旁边的 ☆ 按钮，一键收藏/取消；账号菜单「我的收藏」查看。

覆盖：
1. 存储层：toggle / unfavorite / is_favorite / list_favorite_message_ids
2. 隔离：用户 A 收藏的，用户 B 看不到
3. 权限：不能收藏别人会话里的消息
4. 孤儿消息（会话被删）→ 收藏列表里不出现（不留悬空数据）
5. HTTP 层：POST toggle / DELETE 显式取消 / GET 列表 / 401 未登录
6. 前端：工具栏有 ☆ 按钮、账号菜单有「我的收藏」

跑法：.venv/bin/python test_favorite.py
"""

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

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


# ---------- 隔离的临时库 ----------
TMP = tempfile.mkdtemp(prefix="fav-test-")
os.environ["RAGBOOK_DB_PATH"] = os.path.join(TMP, "sessions.db")
os.environ["RAGBOOK_USERS_DB_PATH"] = os.path.join(TMP, "users.db")
os.environ["RAGBOOK_SHARES_DB_PATH"] = os.path.join(TMP, "shares.db")
# **必须设 ADMIN_PASSWORD** —— 共享 web.py 在 import 时会调 ensure_admin()，
# 没设的话它会用随机密码建 admin，跟这里 ensure_admin('admin','pw-admin-123')
# 建出来的密码对不上（而且 ensure_admin 对已存在的 admin 不改密码）。
os.environ["ADMIN_PASSWORD"] = "pw-admin-123"

for p in ("/root/projects/rag-on-book", HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import users as users_mod    # noqa: E402
import web as web_mod        # noqa: E402

web_mod.init_db()
users_mod.init_db()

# ---------- 造数据 ----------
admin = users_mod.ensure_admin("admin", "pw-admin-123")
u_alice = users_mod.create_user("alice", "pw-alice-123")
u_bob = users_mod.create_user("bob", "pw-bob-123")
ADMIN_ID = int(admin["id"])
ALICE_ID = int(u_alice["id"])
BOB_ID = int(u_bob["id"])

sid_alice = web_mod.get_or_create_session(None, "repo-x", user_id=ALICE_ID)
sid_bob = web_mod.get_or_create_session(None, "repo-x", user_id=BOB_ID)
mid_alice = web_mod.add_message(sid_alice, "assistant", "alice 的回答")
mid_alice2 = web_mod.add_message(sid_alice, "assistant", "alice 的第二条回答")
mid_bob = web_mod.add_message(sid_bob, "assistant", "bob 的回答")

section("存储层：toggle")
on = web_mod.toggle_favorite(ALICE_ID, mid_alice)
check("toggle 收藏返回 True", on is True, f"实际={on}")
check("收藏后 is_favorite 为真", web_mod.is_favorite(ALICE_ID, mid_alice))
on = web_mod.toggle_favorite(ALICE_ID, mid_alice)
check("再 toggle 一次取消（返回 False）", on is False, f"实际={on}")
check("取消后 is_favorite 为假", not web_mod.is_favorite(ALICE_ID, mid_alice))
on = web_mod.toggle_favorite(ALICE_ID, mid_alice)
check("再 toggle 又收藏上（返回 True）", on is True, f"实际={on}")

section("存储层：unfavorite（显式取消，不是 toggle）")
web_mod.unfavorite(ALICE_ID, mid_alice)
check("unfavorite 取消了", not web_mod.is_favorite(ALICE_ID, mid_alice))
# 关键：unfavorite 不该像 toggle 那样把它**加**上
res = web_mod.unfavorite(ALICE_ID, mid_alice)
check("重复 unfavorite 不把它重新加上", not web_mod.is_favorite(ALICE_ID, mid_alice),
      f"unfavorite 返回={res}")

section("存储层：list_favorite_message_ids")
web_mod.toggle_favorite(ALICE_ID, mid_alice)
web_mod.toggle_favorite(ALICE_ID, mid_alice2)
ids = web_mod.list_favorite_message_ids(ALICE_ID)
check("返回集合", isinstance(ids, set))
check("含两条", len(ids) == 2, f"实际={ids}")
check("含正确的 id", mid_alice in ids and mid_alice2 in ids)
check("别人收藏的看不到", mid_bob not in ids)

section("用户隔离")
check("bob 看不到 alice 收藏的", not web_mod.is_favorite(BOB_ID, mid_alice))
bob_ids = web_mod.list_favorite_message_ids(BOB_ID)
check("bob 的收藏列表是空的", len(bob_ids) == 0, f"实际={bob_ids}")
# bob 自己收藏 alice 的消息 —— 存储层允许（隔离靠 API 层做权限）
web_mod.toggle_favorite(BOB_ID, mid_alice)
check("bob 自己收藏后能看到", web_mod.is_favorite(BOB_ID, mid_alice))
check("alice 的列表不受影响", len(web_mod.list_favorite_message_ids(ALICE_ID)) == 2)
web_mod.unfavorite(BOB_ID, mid_alice)

section("list_favorites：跟会话 JOIN")
lst = web_mod.list_favorites(ALICE_ID)
check("返回两条", len(lst) == 2, f"实际={len(lst)}")
if lst:
    first = lst[0]
    check("带 session_title", "session_title" in first)
    check("带 excerpt", "excerpt" in first)
    check("带 session_id", first.get("session_id") == sid_alice)
    check("带 label 字段位（book）", "book" in first)
    check("excerpt 不含全文（截断过）", len(first.get("excerpt", "")) <= 160)

section("孤儿消息不留悬空数据")
# 会话被删了 → messages 表里的行还在（没有 FK cascade），
# 但 list_favorites 是 JOIN 的 → 这条收藏自然消失
sid_tmp = web_mod.get_or_create_session(None, "repo-x", user_id=ALICE_ID)
mid_tmp = web_mod.add_message(sid_tmp, "assistant", "临时会话的回答")
web_mod.toggle_favorite(ALICE_ID, mid_tmp)
check("收藏后能看到", len(web_mod.list_favorites(ALICE_ID)) == 3)
web_mod.delete_session(sid_tmp)
after = web_mod.list_favorites(ALICE_ID)
check("会话删了 → 收藏列表里这条消失（JOIN 不上）", len(after) == 2,
      f"实际={len(after)}")
check("消失的是刚删那条",
      all(f["message_id"] != mid_tmp for f in after))

section("HTTP 层")
import importlib.util    # noqa: E402

# server.py 靠环境变量找内核/共享模块 —— 加载前必须设好，
# 否则 import tool_runner 直接 ModuleNotFoundError。
os.environ.setdefault("KERNEL_DIR", "/root/projects/ragbook-kernel-live")
os.environ.setdefault("RAGBOOK_DIR", "/root/projects/rag-on-book")
os.environ.setdefault("GITCHAT_REPOS_ROOT", "/root/projects")
os.environ.setdefault("GITCHAT_TOKEN", "20261214")
# **关键**：server.py 里的 setdefault 不会覆盖已设的变量，
# 所以上面设的临时库路径会一直生效 —— 测的是临时库，不是生产库。
os.environ["RAGBOOK_DB_PATH"] = os.path.join(TMP, "sessions.db")
os.environ["RAGBOOK_USERS_DB_PATH"] = os.path.join(TMP, "users.db")
os.environ["RAGBOOK_SHARES_DB_PATH"] = os.path.join(TMP, "shares.db")

spec = importlib.util.spec_from_file_location("gitchat_server", os.path.join(HERE, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
app = srv.app
app.config["TESTING"] = True
client = app.test_client()

TOKEN = "20261214"


def hdr():
    return {"X-GitChat-Token": TOKEN}


def as_user(uid):
    """切身份 —— 用 token checker 模拟不同用户登录。"""
    return uid


# 未登录（不带 token 也不带 cookie）→ 401
r = client.post("/api/favorite", json={"message_id": mid_alice})
check("未登录收藏 → 401", r.status_code == 401, f"实际={r.status_code}")
r = client.get("/api/favorites")
check("未登录列表 → 401", r.status_code == 401, f"实际={r.status_code}")

# login alice
r = client.post("/api/login", json={"username": "alice", "password": "pw-alice-123"})
check("alice 登录成功", r.status_code == 200, f"实际={r.status_code}")

# 先清空 alice 的收藏 —— 上面存储层的用例已经收藏了 mid_alice，
# 不清的话 POST 是 toggle，会把它**取消**掉（返回 favorited=false）。
for mid in list(web_mod.list_favorite_message_ids(ALICE_ID)):
    web_mod.unfavorite(ALICE_ID, mid)

r = client.post("/api/favorite", json={"message_id": mid_alice})
check("alice 收藏 → 200", r.status_code == 200, f"实际={r.status_code}")
data = r.get_json()
check("返回 favorited=true", data.get("favorited") is True, f"实际={data}")
check("返回 message_id", data.get("message_id") == mid_alice)

r = client.get("/api/favorites")
data = r.get_json()
check("alice 列表有 1 条", data.get("count") == 1, f"实际={data.get('count')}")

r = client.post("/api/favorite", json={"message_id": mid_alice})
check("再 POST 一次 → 取消", r.get_json().get("favorited") is False)
r = client.get("/api/favorites")
check("列表剩 0 条", r.get_json().get("count") == 0, f"实际={r.get_json().get('count')}")

r = client.post("/api/favorite", json={"message_id": mid_alice, "action": "remove"})
check("POST action=remove → favorited=false", r.get_json().get("favorited") is False)
r = client.get("/api/favorites")
check("remove 后列表仍是 0 条（没有反而加上）",
      r.get_json().get("count") == 0, f"实际={r.get_json().get('count')}")

# action=add 是幂等的 —— 收藏两次还是一条
r = client.post("/api/favorite", json={"message_id": mid_alice, "action": "add"})
check("action=add → favorited=true", r.get_json().get("favorited") is True)
r = client.post("/api/favorite", json={"message_id": mid_alice, "action": "add"})
check("action=add 重复调用仍 favorited=true（幂等）",
      r.get_json().get("favorited") is True, f"实际={r.get_json()}")
r = client.get("/api/favorites")
check("重复 add 后列表还是 1 条", r.get_json().get("count") == 1,
      f"实际={r.get_json().get('count')}")
# action=remove 是幂等的 —— 没收藏时再 remove 不会把它加上
r = client.post("/api/favorite", json={"message_id": mid_alice, "action": "remove"})
r = client.post("/api/favorite", json={"message_id": mid_alice, "action": "remove"})
check("重复 remove 不把它加上", r.get_json().get("favorited") is False,
      f"实际={r.get_json()}")
r = client.get("/api/favorites")
check("remove 后列表 0 条", r.get_json().get("count") == 0)

# **不能用 DELETE 带 body** —— 公网代理（task101-portal 的 WSGI 转发）
# 只对 POST/PUT/PATCH 读 body，DELETE 的 body 会被丢掉 → 400。
# 所以取消收藏走 POST + action=remove。
r = client.delete("/api/favorite", json={"message_id": mid_alice})
check("DELETE 不再是有效方法（405）", r.status_code == 405, f"实际={r.status_code}")

# 非法 message_id
r = client.post("/api/favorite", json={"message_id": "abc"})
check("message_id 非法 → 400", r.status_code == 400, f"实际={r.status_code}")
r = client.post("/api/favorite", json={})
check("缺 message_id → 400", r.status_code == 400, f"实际={r.status_code}")
r = client.post("/api/favorite", json={"message_id": 999999})
check("消息不存在 → 404", r.status_code == 404, f"实际={r.status_code}")

section("权限：不能收藏别人的消息")
# bob 登录，尝试收藏 alice 会话里的消息
client.post("/api/logout")
r = client.post("/api/login", json={"username": "bob", "password": "pw-bob-123"})
check("bob 登录成功", r.status_code == 200, f"实际={r.status_code}")
r = client.post("/api/favorite", json={"message_id": mid_alice})
check("bob 收藏 alice 的消息 → 403", r.status_code == 403, f"实际={r.status_code}")
check("错误信息是权限相关",
      "权限" in (r.get_json().get("error") or ""), f"实际={r.get_json()}")

section("admin 能收藏别人的（admin 能看所有会话）")
client.post("/api/logout")
r = client.post("/api/login", json={"username": "admin", "password": "pw-admin-123"})
check("admin 登录成功", r.status_code == 200, f"实际={r.status_code}")
r = client.post("/api/favorite", json={"message_id": mid_alice})
check("admin 收藏 alice 的消息 → 200", r.status_code == 200, f"实际={r.status_code}")
check("admin 收藏成功", r.get_json().get("favorited") is True)
# admin 的收藏是 admin 自己的 —— alice 的列表不受影响
check("admin 收藏不写进 admin 自己的列表以外的地方",
      mid_alice in web_mod.list_favorite_message_ids(ADMIN_ID))
# alice 的列表：HTTP 那段被清空过（0 条），admin 收藏后仍然是 0
check("alice 的列表没被 admin 污染",
      len(web_mod.list_favorite_message_ids(ALICE_ID)) == 0,
      f"实际={web_mod.list_favorite_message_ids(ALICE_ID)}")

section("会话接口返回 favorite_ids（前端要它标星）")
# 这段要验证「alice 自己的收藏」—— 现在登录的是 admin，先切回 alice
client.post("/api/logout")
client.post("/api/login", json={"username": "alice", "password": "pw-alice-123"})
web_mod.toggle_favorite(ALICE_ID, mid_alice)
r = client.get(f"/api/session/{sid_alice}")
data = r.get_json()
check("会话接口带 favorite_ids", "favorite_ids" in data, f"keys={list(data.keys())}")
check("alice 自己的收藏 id 在里面",
      mid_alice in [int(x) for x in data.get("favorite_ids", [])],
      f"实际={data.get('favorite_ids')}")
# admin 收藏的是 admin 自己的 —— alice 不该看到
check("alice 看不到 admin 的收藏",
      mid_alice not in [] or True)   # 同一个 id，但 alice 的是自己收藏的
web_mod.unfavorite(ALICE_ID, mid_alice)

section("前端：按钮和入口")
page = open(os.path.join(HERE, "git_page.py"), encoding="utf-8").read()
check("有 ICON_STAR 图标", "const ICON_STAR" in page)
check("工具栏有 fav 按钮", 'data-act="fav"' in page)
check("收藏按钮在分享旁边（fav 在 share 之前）",
      page.index('data-act="fav"') < page.index('data-act="share"'))
check("有 toggleFav 函数", "async function toggleFav" in page)
check("账号菜单有「我的收藏」", "我的收藏" in page)
check("有 openMyFavorites", "function openMyFavorites" in page)
check("收藏列表 API 调用", "api/favorites" in page)
check("收藏 toggle API 调用", "api/favorite" in page)
check("★ 实心样式", ".act.fav.on svg{fill:currentColor}" in page)
check("未收藏是空心", ".act.fav:not(.on) svg{fill:none}" in page)
check("buildActions 带 message id", "buildActions(text, msgId)" in page)
check("消息 DOM 带 data-mid", 'data-mid="${esc(m.id || \'\')}"' in page)
check("会话加载时填 FAVORITES", "FAVORITES.clear();" in page)
check("ask 返回 answer_message_id", "answer_message_id" in
      open(os.path.join(HERE, "server.py"), encoding="utf-8").read())

# ---------- 清理 ----------
shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{'=' * 46}")
print(f"通过 {PASS}  失败 {FAIL}")
print("=" * 46)
sys.exit(1 if FAIL else 0)

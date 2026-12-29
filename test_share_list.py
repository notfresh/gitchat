"""「我的分享」+「广场」的回归测试（2026-12-29）。

覆盖：
1. 快照表有 user_id 列，create_or_revive 记下创建者
2. 复活分享**不换主人**（否则 admin 分享别人的会话会过户）
3. list_by_user 只返回自己的
4. list_public 只返回未撤销的（广场不显示已取消的）
5. list_public 不含 payload（列表页不需要正文）
6. 撤销后从广场消失，但还在「我的分享」里（标记 revoked）
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'} | {name}" + (f"  ({detail})" if detail else ""))


def _fresh_shares(tmpdir):
    """加载 shares 模块，指向临时库。"""
    import importlib
    sys.path.insert(0, "/root/projects/rag-on-book")
    import shares
    importlib.reload(shares)
    shares._DB = os.path.join(tmpdir, "shares.db")
    shares.init_db()
    return shares


def test_user_id_recorded(sh):
    """创建分享时记下创建者。"""
    tok, created = sh.create_or_revive(
        "sess1", [1, 2], "标题A",
        [{"role": "user", "content": "问"}, {"role": "assistant", "content": "答"}],
        "bookX", user_id=7)
    check("新建分享 created=True", created is True)
    row = sh.get(tok)
    check("快照记下 user_id=7", row and row["user_id"] == 7,
          f"user_id={row.get('user_id') if row else None}")
    check("快照记下标题", row and row["title"] == "标题A")


def test_revive_keeps_owner(sh):
    """复活分享不换主人。"""
    tok, _ = sh.create_or_revive("sess2", [1], "B", [{"role": "user", "content": "x"}],
                                  "bookY", user_id=3)
    sh.revoke(tok)
    tok2, created = sh.create_or_revive("sess2", [1], "B",
                                        [{"role": "user", "content": "x"}],
                                        "bookY", user_id=99)
    check("复活返回同一个 token", tok2 == tok)
    check("复活时 created=False", created is False)
    row = sh.get(tok2)
    check("复活不换主人（还是 3）", row and row["user_id"] == 3,
          f"user_id={row.get('user_id') if row else None}")


def test_list_by_user(sh):
    """我的分享只返回自己的。"""
    sh.create_or_revive("s3", [1], "C", [{"role": "user", "content": "x"}], "b", user_id=1)
    sh.create_or_revive("s4", [1], "D", [{"role": "user", "content": "x"}], "b", user_id=2)
    mine = sh.list_by_user(1)
    check("只拿到自己的 1 条", len(mine) == 1, f"n={len(mine)}")
    check("内容对", mine and mine[0]["title"] == "C")
    check("别人的不在里面", all(m["title"] != "D" for m in mine))


def test_public_excludes_revoked(sh):
    """广场只显示未撤销的。"""
    tok_ok, _ = sh.create_or_revive("s5", [1], "公开", [{"role": "user", "content": "x"}],
                                    "b", user_id=5)
    tok_rv, _ = sh.create_or_revive("s6", [1], "已取消", [{"role": "user", "content": "x"}],
                                    "b", user_id=5)
    sh.revoke(tok_rv)
    pub = sh.list_public()
    titles = [p["title"] for p in pub]
    check("广场里有未撤销的", "公开" in titles, str(titles))
    check("广场里没有已取消的", "已取消" not in titles, str(titles))
    check("广场总数只算未撤销", sh.count_public() == len(pub),
          f"count={sh.count_public()} len={len(pub)}")


def test_public_has_no_payload(sh):
    """广场列表不含正文（省带宽，点进去才加载）。"""
    pub = sh.list_public()
    check("列表项没有 payload 字段", all("payload" not in p for p in pub))
    check("列表项有 token", all(p.get("token") for p in pub))


def test_revoked_still_in_mine(sh):
    """撤销后仍在「我的分享」里（默认过滤，改 all=1 才显示）。"""
    tok, _ = sh.create_or_revive("s7", [1], "撤我自己", [{"role": "user", "content": "x"}],
                                  "b", user_id=8)
    sh.revoke(tok)
    default = sh.list_by_user(8)
    check("默认不含已撤销", all(m["title"] != "撤我自己" for m in default))
    withall = sh.list_by_user(8, include_revoked=True)
    check("include_revoked=True 能看到", any(m["title"] == "撤我自己" for m in withall))
    check("带 revoked 标记", any(m.get("revoked") == 1 for m in withall))


def main():
    print("=== 我的分享 / 广场 回归测试 ===")
    with tempfile.TemporaryDirectory() as tmp:
        sh = _fresh_shares(tmp)
        test_user_id_recorded(sh)
        test_revive_keeps_owner(sh)
        test_list_by_user(sh)
        test_public_excludes_revoked(sh)
        test_public_has_no_payload(sh)
        test_revoked_still_in_mine(sh)

    print(f"\n通过 {len(PASS)}  失败 {len(FAIL)}")
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

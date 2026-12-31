"""热点文件统计口径测试（2026-12-30）。

用户反馈：「有些文件修改了两次就成为最高频的，这明显不对」
拍板：A（排序按改动次数）+ C（口径写在脸上）。

**原来的三个毛病**：
1. 排序键是 churn（累计增删行），但界面小字显示 changes 次 —— 一张榜两套口径
2. 副标题写「改动最频繁」，但排序不是按频繁度
3. 没说统计范围 —— 「最近 2 万个提交」在不同仓库对应完全不同的月份数

覆盖：
1. 排序键是 changes 不是 churn（用假仓库造数据验证）
2. 一次性大文件（churn 巨大但只改 1 次）不该排第一
3. scan_changes 返回 window（扫了多少提交、覆盖哪段时间）
4. 前端：标题说明按什么排 + 显示统计范围 + 横条长度跟排序键一致
5. 缓存 kind 换版本号（改了排序逻辑，旧缓存不能当命中）
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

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


import git_data  # noqa: E402

# ---------- 造一个假仓库 ----------
TMP = tempfile.mkdtemp(prefix="hotspot-test-")
REPO = os.path.join(TMP, "repo")
os.makedirs(REPO)


def g(*args):
    subprocess.run(["git", "-C", REPO] + list(args), check=True,
                   capture_output=True)


g("init", "-q")
g("config", "user.email", "t@t.t")
g("config", "user.name", "T")

# 文件 A：改 5 次，每次小改 → changes 高、churn 低（真·频繁）
for i in range(5):
    with open(os.path.join(REPO, "hot.py"), "w") as f:
        f.write("x = %d\n" % i)
    g("add", "-A")
    g("commit", "-qm", f"hot {i}")

# 文件 B：只改 1 次，但一次写 5000 行 → changes 低、churn 巨大（一次性大文件）
with open(os.path.join(REPO, "big.json"), "w") as f:
    f.write("\n".join('{"i": %d}' % i for i in range(5000)))
g("add", "-A")
g("commit", "-qm", "big fixture")

# 文件 C：改 3 次
for i in range(3):
    with open(os.path.join(REPO, "mid.txt"), "w") as f:
        f.write("mid %d\n" % i)
    g("add", "-A")
    g("commit", "-qm", f"mid {i}")

section("排序：按 changes 不是 churn")
hot, aut, trunc, win = git_data.scan_changes(REPO)
paths = [f["path"] for f in hot]
changes = [f["changes"] for f in hot]
check("返回 4 元组（含 window）", isinstance(win, dict) and "scanned_commits" in win,
      f"实际={type(win)}")
check("changes 是降序", changes == sorted(changes, reverse=True), f"实际={changes}")
check("hot.py（改5次）排第一", paths[0] == "hot.py", f"实际={paths}")
check("一次性大文件不在第一", "big.json" != paths[0], f"实际={paths}")
check("big.json 的 churn 确实最大（对照组）",
      max(f["churn"] for f in hot) ==
      next(f["churn"] for f in hot if f["path"] == "big.json"),
      f"churn={[(f['path'], f['churn']) for f in hot]}")
check("big.json 的 changes 确实最小（对照组）",
      min(f["changes"] for f in hot) ==
      next(f["changes"] for f in hot if f["path"] == "big.json"))

section("hotspots()（工具层那个）排序一致")
rows = git_data.hotspots(REPO, limit=10)
check("hotspots 也按 changes 降序",
      [r["changes"] for r in rows] == sorted([r["changes"] for r in rows], reverse=True),
      f"实际={[r['changes'] for r in rows]}")
check("hotspots 第一也是 hot.py", rows[0]["path"] == "hot.py",
      f"实际={[r['path'] for r in rows]}")

section("window：统计范围")
check("有 scanned_commits", win.get("scanned_commits") == 9,
      f"实际={win.get('scanned_commits')}")
check("有 total_commits", win.get("total_commits") == 9,
      f"实际={win.get('total_commits')}")
check("有 from/to 日期", bool(win.get("from")) and bool(win.get("to")),
      f"实际={win.get('from')}/{win.get('to')}")
check("未超上限时 truncated=False", trunc is False)
check("window 里有 limit", win.get("limit") == git_data.SCAN_LIMIT)

section("一次 log 同时拿作者和日期（别扫两遍）")
src = open(os.path.join(HERE, "git_data.py"), encoding="utf-8").read()
check("log 格式带作者和日期（%an|%as）", '"--format=@@@%an|%as"' in src)
# scan_changes 内部不能另外再跑一次拿日期（白扫一遍历史）。
# repo_overview 里的 --format=%as 是**另一个函数**，不管。
scan_body = src[src.index("def scan_changes"):src.index("def git_authors")]
check("scan_changes 里没单独再跑 --format=%as", '"--format=%as"' not in scan_body,
      "分成两次跑就白扫一遍历史")

section("前端：口径写在脸上")
page = open(os.path.join(HERE, "git_page.py"), encoding="utf-8").read()
check("标题写「按改动次数排」", "按改动次数排" in page)
# 「改动最频繁」不能出现在**卡片标题**里 —— 但它作为示例问题 chip 是合理的
# （用户就是会这么问），所以只查卡片那行。
card_line = [l for l in page.split("\n") if "热点文件" in l and "<h4>" in l]
check("卡片标题不再写「改动最频繁」",
      card_line and "改动最频繁" not in card_line[0],
      f"实际={card_line}")
check("有统计范围说明块", "scope-note" in page and "统计范围" in page)
check("显示扫描提交数", "scanned_commits" in page)
check("显示总提交数", "total_commits" in page)
check("横条按 changes 算（不是 churn）",
      "(f.changes || 0) / mx * 100" in page and
      "(f.churn || 0) / mx * 100" not in page)
check("churn 仍作为辅助显示", "f.churn}行" in page or "f.churn} 行" in page
      or "${f.churn}" in page)
check("churn 用 span.c 弱化", 'class="c"' in page)

section("缓存：改了排序逻辑，旧缓存不能当命中")
srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
check("kind 带版本号（v2 排序改 changes，v3 加时间窗）",
      '"changes-v3"' in srv, f"实际={[l for l in srv.split(chr(10)) if 'changes-v' in l]}")
check("不再用旧的 changes kind", '"changes"' not in srv)

section("工具描述口径一致")
tools = open(os.path.join(HERE, "git_tools.py"), encoding="utf-8").read()
check("工具描述不再说 churn 排行", "churn 排行" not in tools)
check("工具描述提到改动次数", "按改动次数排行" in tools)

import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{'=' * 46}")
print(f"通过 {PASS}  失败 {FAIL}")
print("=" * 46)
sys.exit(1 if FAIL else 0)

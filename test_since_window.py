"""统计时间窗（--since）+ 移动端顶栏重叠 测试（2026-12-30）。

用户拍板：
1. 「移动端『仓库』按钮压住用户按钮 11px，修改」
2. 「SCAN_LIMIT 仍是按提交数截 —— 现在界面上说清楚了，
    但要真正做到『按时间』还需要加 --since 参数，加！」

**为什么 --since 和扫描上限要分开**：
- since 定**时间**范围（"1 year ago"）—— 用户可预期，跟仓库大小无关
- scan_limit 定**成本**上限（扫多少个提交）—— 防止时间窗一放宽就跑 10 分钟

两个一起用：since 窗口内如果超过 scan_limit，还是会被截断
（window.truncated=True 会说清楚）。所以 since 是「不超过」的时间窗。

实测这仓库提交极不均匀：83212 个提交里 83152 个在近 1 年内
（2026-12 才密集），所以「近 1 年」照样撞上限 —— 必须说清楚。
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {extra}")


def section(t):
    print(f"\n--- {t} ---")


def mkrepo(commits):
    """commits = [(文件名, 日期字符串), ...] —— 日期用来造不同时间点的提交。"""
    d = tempfile.mkdtemp(prefix="since_test_")
    subprocess.run(["git", "init", "-q"], cwd=d, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=d, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=d, check=True)
    subprocess.run(["git", "checkout", "-q", "-b", "main"], cwd=d, check=True)
    for i, (fn, date) in enumerate(commits):
        with open(os.path.join(d, fn), "w") as f:
            f.write("x" * 10)
        subprocess.run(["git", "add", "-A"], cwd=d, check=True)
        env = dict(os.environ,
                   GIT_AUTHOR_DATE=date + " 12:00:00",
                   GIT_COMMITTER_DATE=date + " 12:00:00")
        subprocess.run(["git", "commit", "-q", "-m", f"c{i}"],
                       cwd=d, check=True, env=env)
    return d


# ---------------------------------------------------------------- 后端
import git_data  # noqa: E402

section("scan_changes 支持 since")
repo = mkrepo([(f"old{i}.txt", "2023-0%d-01" % (i + 1)) for i in range(3)]
              + [("new0.txt", "2026-12-30"), ("new1.txt", "2026-12-31")])

hot, aut, trunc, win = git_data.scan_changes(repo, ref="main")
check("无 since → 全量 5 个提交", win["scanned_commits"] == 5, f"={win['scanned_commits']}")
check("无 since → total_in_window = 总数", win["total_in_window"] == 5)
check("无 since → since 字段为空", win["since"] == "")
check("无 since → 不截断", trunc is False)
check("窗口日期区间完整", win["from"] and win["to"], f"{win['from']}→{win['to']}")

hot, aut, trunc, win = git_data.scan_changes(repo, ref="main", since="1 year ago")
check("since 过滤掉老提交（只剩 2 个）", win["scanned_commits"] == 2,
      f"={win['scanned_commits']}")
check("since 生效后不截断", trunc is False)
check("window 回显 since", win["since"] == "1 year ago")
check("total_commits 仍是仓库总数（不是窗口内）", win["total_commits"] == 5,
      f"={win['total_commits']}")
check("total_in_window = 窗口内提交数", win["total_in_window"] == 2)

hot, aut, trunc, win = git_data.scan_changes(repo, ref="main", since="2024-01-01")
check("绝对日期 since 也生效", win["scanned_commits"] == 2,
      f"={win['scanned_commits']}")

section("since + 扫描上限：两个都要")
hot, aut, trunc, win = git_data.scan_changes(repo, ref="main", scan_limit=3)
check("窗口内超上限 → truncated=True", trunc is True)
check("只扫了上限那么多个", win["scanned_commits"] == 3)

hot, aut, trunc, win = git_data.scan_changes(repo, ref="main",
                                              since="1 year ago", scan_limit=1)
check("since 窗口内也受上限约束", trunc is True and win["scanned_commits"] == 1,
      f"trunc={trunc} n={win['scanned_commits']}")
check("窗口内总数仍单独报出来", win["total_in_window"] == 2,
      f"={win['total_in_window']}")

section("hotspots() 也支持 since")
rows = git_data.hotspots(repo, limit=10, since="1 year ago")
check("since 过滤后只剩新文件", len(rows) == 2, f"={len(rows)}")
rows = git_data.hotspots(repo, limit=10)
check("无 since 全都返回", len(rows) == 5, f"={len(rows)}")

# ---------------------------------------------------------------- 缓存
import git_cache  # noqa: E402

section("缓存：时间窗进键 + 前缀清除")
git_cache.clear()
git_cache.put("R1", repo, "changes-v3", {"v": "all"}, ref="main")
git_cache.put("R1", repo, "changes-v3", {"v": "y1"}, ref="main|1 year ago")
git_cache.put("R1", repo, "changes-v3", {"v": "m1"}, ref="main|1 month ago")

check("不同时间窗是不同条目",
      git_cache.get("R1", repo, "changes-v3", ref="main")["v"] == "all" and
      git_cache.get("R1", repo, "changes-v3", ref="main|1 year ago")["v"] == "y1")

n = git_cache.clear("R1", repo, ref="main")
check("按 ref 清 → 连时间窗条目一起清", n == 3, f"={n}")
check("清完拿不到了", git_cache.get("R1", repo, "changes-v3", ref="main") is None)

git_cache.put("R1", repo, "changes-v3", {"v": "all"}, ref="main")
git_cache.put("R1", repo, "changes-v3", {"v": "y1"}, ref="main|1 year ago")
n = git_cache.clear("R1", repo, ref="main|1 year ago")
check("按完整时间窗清 → 只清那一条", n == 1, f"={n}")
check("另一个时间窗还在",
      git_cache.get("R1", repo, "changes-v3", ref="main") is not None)

section("缓存 kind 带版本号")
server_src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
check("kind 是 changes-v3（带版本号）", '"changes-v3"' in server_src)
check("没选时间窗时 ref 不加后缀（好按 ref 清）",
      '(ref + "|" + since) if since else ref' in server_src)

# ---------------------------------------------------------------- 接口
section("接口层")
check("repo-info 收 since 参数", 'request.args.get("since")' in server_src)
check("缓存清理接口收 since", 'data.get("since")' in server_src)
check("since 拼进 API 查询串", "&since=" in
      open(os.path.join(HERE, "git_page.py"), encoding="utf-8").read())

# ---------------------------------------------------------------- 前端
page = open(os.path.join(HERE, "git_page.py"), encoding="utf-8").read()

section("前端：时间窗选择器")
check("有时间窗下拉", 'id="sinceSel"' in page)
check("有 SINCE_OPTIONS", "SINCE_OPTIONS" in page)
check("选项含全量/近1年/近6月/近3月/近1月",
      all(x in page for x in ["'1 year ago'", "'6 months ago'",
                              "'3 months ago'", "'1 month ago'"]))
check("切换时重新拉统计", "async function setSince" in page)
check("每个仓库各存一个窗口", "SINCE_BY_REPO" in page)
check("切仓库换回自己的窗口", "SINCE = SINCE_BY_REPO[id] || ''" in page)

section("前端：口径文案")
check("概况卡标明是全量", "全量 · 不受统计范围影响" in page)
check("热点标题说明按什么排", "按改动次数排" in page)
check("贡献者标题说明按什么排", "按提交数" in page)
check("范围说明里带窗口内提交数", "total_in_window" in page)
check("范围说明里标出选了哪个窗", "SINCE_OPTIONS.find" in page)

section("移动端顶栏：仓库按钮不压用户按钮")
check("账号按钮不缩", ".user-menu{flex-shrink:0}" in page)
check("用户按钮不缩 + 限宽", ".user-btn{flex-shrink:0;max-width:76px}" in page)
check("移动端隐藏下拉箭头（省宽度）", ".user-btn .caret{display:none}" in page)

print(f"\n通过 {PASS}  失败 {FAIL}")
sys.exit(1 if FAIL else 0)

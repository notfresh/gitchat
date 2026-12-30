"""布局 grid 的行/列定义检查（2026-12-30）。

用户截图报：「加载的时候，为什么半截子是这样的」——
顶栏在顶部，然后一大片空白，下面才是左栏/主区/右栏。

**根因**：`.app` 的 grid 只写了 grid-template-columns，没写 grid-template-rows。
两行都隐式取 auto → grid 的 align-content:stretch 把剩余空间**平分**给两行 →
加载时内容少（"加载中…"、"选择一个仓库"），顶栏那行被撑到 200px+，
顶栏自己只画 48px，剩下的全是空白，下面整块内容被推到半屏以下。

修法：`grid-template-rows:auto minmax(0,1fr)`。

这个 bug 只在**加载中**出现（内容加载完就正常），所以靠肉眼看不出来 ——
必须断言 CSS 里有显式的行定义。

覆盖：
1. 桌面端 .app 显式写了 grid-template-rows
2. 行定义是 auto + 1fr（第二行吃掉剩余空间）
3. 列定义用 minmax(0,1fr)（防止横向溢出）
4. 820 以下的媒体查询也写了行定义
5. 1180 以下的媒体查询不能把行定义弄丢
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "git_page.py")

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


page = open(PAGE, encoding="utf-8").read()

section(".app 的 grid 定义")
# 基础 .app 规则（不是媒体查询里的）
m = re.search(r"\.app\{(.*?)\n\}", page, re.S)
check("有 .app 规则", m is not None)
app_block = m.group(1) if m else ""

rows = re.search(r"grid-template-rows:\s*([^;]+);", app_block)
check("桌面端显式写了 grid-template-rows", rows is not None,
      "缺 → 加载时 align-content:stretch 会把顶栏行撑高")
if rows:
    val = rows.group(1).strip()
    check(f"行定义是 auto + 1fr（实际: {val}）",
          val.startswith("auto") and "1fr" in val, f"实际={val}")

cols = re.search(r"grid-template-columns:\s*([^;]+);", app_block)
check("桌面端写了 grid-template-columns", cols is not None)
if cols:
    val = cols.group(1).strip()
    check(f"列用 minmax(0,1fr)（实际: {val}）", "minmax(0,1fr)" in val,
          "1fr 的轨道最小尺寸是 auto=min-content，会撑出横向溢出")

section("媒体查询里的行定义")
# 820 以下：单列 + 两行
# 页面里有 **4 个** @media(max-width:820px) —— 要找的是带 .app 规则的那个。
# 匹配整个块的正则会被嵌套 {} 截断，所以逐个块找第一个含 ".app{" 的。
blk = ""
for m in re.finditer(r"@media\(max-width:820px\)", page):
    seg = page[m.start():m.start() + 3000]
    if ".app{" in seg and "grid-template-rows" in seg:
        blk = seg
        break
check("找到带 .app 的 820 媒体查询", blk != "")
if blk:
    m_app820 = re.search(r"\.app\{([^}]*)\}", blk)
    check("820 媒体查询里有 .app 规则", m_app820 is not None)
    if m_app820:
        inner = m_app820.group(1)
        # 结尾可能是 ; 或 } —— CSS 里最后一条声明常常不写分号
        r820 = re.search(r"grid-template-rows:\s*([^;}]+)", inner)
        check("820 以下写了 grid-template-rows", r820 is not None)
        if r820:
            val = r820.group(1).strip()
            check(f"820 以下的行定义含 1fr（实际: {val}）", "1fr" in val)
    # 顶栏/主区要显式指定行 —— 否则 .side-left 变 fixed 后脱离 grid 流，
    # grid 少算一行，主区被挤到第 2 行
    check("820 以下显式指定 .topbar 的行",
          re.search(r"\.topbar\{[^}]*grid-row:1", blk) is not None)
    check("820 以下显式指定 .main 的行",
          re.search(r"\.main\{[^}]*grid-row:2", blk) is not None)

# 1180 以下：只改列数，不该把行定义弄丢
m1180 = re.search(r"@media\(max-width:1180px\)\{(.*?)\n\}", page, re.S)
check("有 1180 媒体查询", m1180 is not None)
if m1180:
    blk = m1180.group(1)
    # 媒体查询不重置其他属性 → 行定义从基础规则继承
    check("1180 以下没有把 grid-template-rows 清掉",
          "grid-template-rows:auto 1fr" not in blk,
          "清掉会让行定义退回隐式 auto")

section("grid 各元素定位")
# 顶栏横跨三列
check("顶栏横跨所有列", "grid-column:1/-1" in page)
# 三块面板都在第二行（桌面端不用显式写，靠 grid-auto-flow）
for sel in [".side-left", ".main", ".side-right"]:
    check(f"{sel} 存在", sel in page)

section("不让内容溢出（老坑别复发）")
check("聊天区宽度上限加在容器上（不是每条消息）",
      ".chat-inner{max-width:820px" in page.replace(" ", ""),
      "加在 .msg 上会导致用户消息和助手消息左边缘错开")
check("窄屏 grid 用 minmax(0,1fr)",
      "grid-template-columns:minmax(0,1fr)" in page.replace(" ", ""))

print(f"\n{'=' * 46}")
print(f"通过 {PASS}  失败 {FAIL}")
print("=" * 46)
sys.exit(1 if FAIL else 0)

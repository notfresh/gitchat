"""亮色皮肤 + 左栏新对话按钮 + 顶栏广场隐藏 的回归测试（2026-12-30）。

用户需求：
- 「回话下第一个按钮放一个新增回话的入口，原来右上角的继续留着」
- 「右上角新对话按钮旁边 那个广场给隐藏了去」
- 「新增个亮色的皮肤配合，也就是白色居多的，切换入口放在用户下拉那里，默认用白色」

覆盖：
1. 亮色主题变量齐全（每个暗色变量都有对应）
2. 亮色主题的对比度过 WCAG AA（正文 4.5:1）
3. 默认是亮色（localStorage 没有记录时）
4. 防闪烁脚本在 <head> 里
5. applyTheme 同时改 html 和 body
6. 左栏第一个是 ＋ 新对话，顶栏那个还在
7. 顶栏没有广场按钮了
8. 账号菜单里有皮肤切换项
9. 所有裸 fetch 都带 token 头（manageUsers 那组之前是 403）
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


def lum(hexstr):
    h = hexstr.lstrip("#")
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = lin(r), lin(g), lin(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg, bg="#ffffff"):
    l1, l2 = lum(fg), lum(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


page = open(PAGE, encoding="utf-8").read()

section("亮色主题变量")
m = re.search(r"html\.light,\s*body\.light\{(.*?)\n\}", page, re.S)
check("有 light 主题块", m is not None)
light_block = m.group(1) if m else ""
dark_block = re.search(r":root\{(.*?)\n\}", page, re.S).group(1)

dark_vars = set(re.findall(r"--([a-z0-9-]+)\s*:", dark_block))
light_vars = set(re.findall(r"--([a-z0-9-]+)\s*:", light_block))
# 这几个跟主题无关（圆角/字体），本来就应该只在 :root 里
theme_independent = {"radius", "radius-sm", "mono"}
missing = dark_vars - light_vars - theme_independent
check("暗色变量在亮色里都有对应", not missing, f"缺={missing}")
extra = light_vars - dark_vars
check("亮色没有多余变量", not extra, f"多={extra}")
print(f"    暗色 {len(dark_vars)} 个变量 / 亮色 {len(light_vars)} 个 "
      f"（主题无关 {len(theme_independent)} 个共用）")

section("亮色对比度（WCAG AA ≥ 4.5:1）")
# 这些是白底上要能读的：正文、次要文字、强调色
light_vals = dict(re.findall(r"--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})", light_block))
for var, floor in [("fg", 4.5), ("fg-dim", 4.5), ("fg-faint", 4.5),
                   ("accent", 4.5), ("ok", 4.5), ("danger", 4.5)]:
    if var in light_vals:
        r = ratio(light_vals[var])
        check(f"--{var} ({light_vals[var]}) 对比度 {r:.2f} ≥ {floor}", r >= floor)
# 主按钮：白字压 accent 底
if "accent" in light_vals:
    r = ratio("#ffffff", light_vals["accent"])
    check(f"白字压 --accent 对比度 {r:.2f} ≥ 4.5", r >= 4.5)

section("亮色用蓝色，不用金色")
# 用户：「屎黄色好难看」—— 亮色主题的强调色必须是蓝的
accent_hex = light_vals.get("accent", "")
r_, g_, b_ = (int(accent_hex[i:i + 2], 16) for i in (1, 3, 5))
check("亮色 accent 是蓝色（蓝分量最高）", b_ > r_ and b_ > g_,
      f"accent={accent_hex} rgb=({r_},{g_},{b_})")
check("亮色 accent 不是金色", accent_hex.lower() not in ("#d9a441", "#996b0c"))
# 去掉注释后，亮色块里不该有任何金色
no_comment = re.sub(r"/\*.*?\*/", "", light_block, flags=re.S)
gold_left = re.findall(r"#d9a441|#996b0c|184,\s*134,\s*11|153,\s*107,\s*12|217,\s*164,\s*65",
                       no_comment)
check("亮色块里没有金色残留", not gold_left, f"残留={gold_left}")
# brand 点的光晕也要跟着换
glow = re.search(r"light \.brand \.dot[^{]*\{[^}]*box-shadow:[^;]*rgba\(([^)]*)\)",
                  page)
check("brand 点光晕是蓝色的",
      glow is not None and "184, 134, 11" not in glow.group(1),
      f"glow={glow.group(1) if glow else None}")
# 暗色主题不受影响 —— 还是金的
check("暗色主题还是金色（没被误改）", "--accent:#d9a441" in page)

section("默认亮色 + 防闪烁")
# 默认值必须是 light —— 但别写死字符串（写法会变），查语义
m_def = re.search(r"currentTheme\(\)\s*\{(.*?)\}", page, re.S)
def_body = m_def.group(1) if m_def else ""
check("currentTheme 默认 light",
      "'light'" in def_body and "'dark'" not in def_body,
      f"函数体={def_body.strip()[:80]}")
check("localStorage 键名", "'gitchat_theme'" in page)
head = page.split("</head>")[0]
check("<head> 里有防闪烁脚本", "gitchat_theme" in head)
check("防闪烁加在 documentElement", "document.documentElement.classList.add('light')" in head)
check("applyTheme 改 html", "document.documentElement.classList.toggle('light'" in page)
check("applyTheme 改 body", "document.body.classList.toggle('light'" in page)

section("左栏新对话入口")
check("有 .side-new 容器", 'class="side-new"' in page)
check("有 .newbtn 按钮", 'class="newbtn"' in page)
check("按钮调 newSession()", 'class="newbtn" onclick="newSession()"' in page)
# 左栏第一个 = newbtn（排在 side-head 之前）
side_start = page.index('<div class="side-left"')
nav_start = page.index('id="sideNav"')
newbtn_at = page.index('class="newbtn"', side_start)
head_at = page.index('class="side-head"', side_start)
check("新对话在左栏第一个（side-head 之前）", newbtn_at < head_at)
check("顶栏的「新对话」还在",
      page.count('onclick="newSession()"') >= 2)

section("顶栏广场按钮已隐藏")
check("顶栏没有 explore-btn 按钮了",
      'class="btn explore-btn"' not in page)
check("explore-btn 的 CSS 规则留着（手机隐藏用）",
      ".explore-btn{display:none}" in page)
check("账号菜单里还有广场", '<button class="ud-item" onclick="openExplore()">广场</button>' in page)
check("左栏还有广场 tab", 'data-view="explore"' in page)

section("皮肤切换入口在账号菜单")
check("菜单里有皮肤切换项", 'id="themeToggle"' in page)
check("菜单项调 toggleTheme()", 'onclick="toggleTheme()"' in page)
check("toggleTheme 存在", "function toggleTheme()" in page)
check("toggleTheme 会关掉账号菜单", "closeUserMenu();" in page)

section("裸 fetch 必须带 token 头")
# manageUsers / 新建 / 删除 用户这组之前用裸 fetch → 403
check("manageUsers 用 api()", "d = await api('api/users');" in page)
check("新建用户用 api()", "await api('api/users', {method: 'POST'" in page)
check("删除用户用 api()", "await api('api/users/' + uid, {method: 'DELETE'})" in page)
check("有 refreshUserList 辅助函数", "function refreshUserList()" in page)

# 逐个 fetch 调用检查（跨行，所以按调用块切，不按行）
# 允许 login/logout —— 那两个故意不带（带 token 反而会被当 admin 通道）
calls = re.findall(r"fetch\(\s*BASE\s*\+\s*'([^']+)'[^;]*?\)\s*;",
                    page, re.S)
bare_bad = []
for target in calls:
    if target.startswith("api/login") or target.startswith("api/logout"):
        continue
    # 找这个调用对应的完整块，检查有没有 token 头
    idx = page.index(f"fetch(\n    BASE + '{target}'") if f"fetch(\n    BASE + '{target}'" in page \
        else page.index(f"fetch(BASE + '{target}'")
    block = page[idx:idx + 420]
    if "X-GitChat-Token" not in block:
        bare_bad.append(target)
check("所有 api fetch 都带 token 头", not bare_bad, f"缺={bare_bad}")
print(f"    检查了 {len(calls)} 个 fetch 调用")

section("亮色主题不残留硬编码暗色")
# 变量定义之外的 rgba(0,0,0) 应该没有了
# （--overlay / --shadow / --shadow-sm 的定义本身当然有 —— 那是暗色主题的默认值）
outside = []
for m2 in re.finditer(r"rgba\(0,0,0[^)]*\)", page):
    line_start = page.rfind("\n", 0, m2.start()) + 1
    line_end = page.find("\n", m2.start())
    line = page[line_start:line_end]
    stripped = line.strip()
    # 跳过注释行和变量定义行
    if stripped.startswith("/*") or stripped.startswith("*") or stripped.startswith("//"):
        continue
    if re.search(r"--(overlay|shadow|shadow-sm)\s*:", stripped):
        continue
    outside.append(stripped)
check("变量定义外没有硬编码黑色", not outside, f"残留={outside}")

print(f"\n{'=' * 46}")
print(f"通过 {PASS}  失败 {FAIL}")
print("=" * 46)
sys.exit(1 if FAIL else 0)

#!/usr/bin/env python3
"""
git_page.py — gitchat 独立前端页面

**为什么不复用 rag-on-book 的 INDEX_HTML**（照 share_page.py 的路子）：
  两者的信息架构没有交集 ——
    书：      书下拉 / 章节目录树 / 引用(章节›小节) / 原文抽屉
    代码项目：仓库下拉 / 目录结构 / 引用(sha+文件+行) / diff 抽屉
  硬复用要加一堆 if (kind=='book') 分支，正是我们刚在 rag-on-book 里删掉的东西。
  这里是一个独立模板，零共享状态。

页面结构（三栏）：
  左：仓库下拉 + 会话列表
  中：聊天消息流 + 证据卡片 + 输入框
  右：仓库速览（概况 / 热点 / 贡献者）
"""

import html as _html

_INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>GitChat — 代码考古</title>
<script>
// 皮肤要在第一次绘制之前定下来 —— 放 <head> 里同步执行，
// 否则页面会先闪一下暗色再切到亮色（用户默认是亮色）。
// 读取逻辑跟页面底部那份保持一致（默认亮色）。
try {
  if ((localStorage.getItem('gitchat_theme') || 'light') === 'light') {
    document.documentElement.classList.add('light');
  }
} catch (e) { /* localStorage 不可用（隐私模式）→ 保持默认暗色 */ }
</script>
<style>
/* ============================================================
   设计令牌 —— 直接复用 rag-on-book（web.py :root）的取值，
   两个应用看起来像同一个产品。改这里 = 同时改两个应用。
   ============================================================ */
:root{
  --bg:#0b0d10; --surface:#12151a; --surface-2:#171b22; --surface-3:#1c212a;
  --line:#242a33; --line-soft:#1e242c;
  --fg:#e6e9ee; --fg-dim:#9aa4b2; --fg-faint:#6b7686;
  --accent:#d9a441; --accent-soft:rgba(217,164,65,.12); --accent-line:rgba(217,164,65,.3);
  --accent-fg:#1a1206;
  --user:#1c2430; --user-line:#2b3644;
  --ok:#5fb98b; --danger:#e08585;
  --orange:#d9a441; --purple:#a78bfa;
  --radius:10px; --radius-sm:7px;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
  /* 遮罩 + 阴影 —— 亮色皮肤要单独一套（暗色的 rgba(0,0,0,.5) 在白底上又重又脏） */
  --overlay:rgba(0,0,0,.55);
  --shadow:0 20px 60px rgba(0,0,0,.5);
  --shadow-sm:0 12px 32px rgba(0,0,0,.45);
  --scroll-thumb:#2a313b; --scroll-thumb-hover:#39424f;
}

/* ---- 亮色皮肤（2026-12-30） ----
   白底为主。金色 accent 保留（品牌色），但压深一点 —— 浅金在白底上看不清。
   变量名跟暗色完全一致，所以所有组件样式一行都不用改。

   选择器要同时认 html.light 和 body.light ——
   <head> 里那段防闪烁脚本加在 <html> 上（要赶在第一次绘制前），
   页面底部那份加在 <body> 上（要控制 .brand .dot 这类 body 后代选择器）。 */
html.light, body.light{
  --bg:#f7f8fa; --surface:#ffffff; --surface-2:#f2f4f7; --surface-3:#e9ecf1;
  --line:#dde1e8; --line-soft:#e8ebf0;
  /* --fg-dim 6.0:1 / --fg-faint 4.6:1 / --accent 6.7:1 —— 都过 WCAG AA（正文 4.5:1）。
     暗色主题那套值直接搬过来会不合格：浅金 #d9a441 在白底上只有 1.9:1，
     浅灰 #6b7686 也只有 4.6:1 且发虚 —— 亮色必须重新配。

     亮色的强调色用**蓝**不用金（用户：「屎黄色好难看」）：
     #1d4ed8 对白底 6.7:1，白字压它也是 6.7:1 —— 文字和按钮底两用都合格。 */
  --fg:#1c2128; --fg-dim:#5a6472; --fg-faint:#6b7686;
  --accent:#1d4ed8; --accent-soft:rgba(29,78,216,.09); --accent-line:rgba(29,78,216,.30);
  --accent-fg:#ffffff;
  --user:#eef1f6; --user-line:#d5dae3;
  --ok:#2f855a; --danger:#c53030;
  --orange:#c05621; --purple:#6b46c1;
  --overlay:rgba(26,32,44,.42);
  --shadow:0 12px 40px rgba(26,32,44,.16);
  --shadow-sm:0 6px 20px rgba(26,32,44,.13);
  --scroll-thumb:#c3cad6; --scroll-thumb-hover:#a3adbd;
}
/* 亮色下代码块/证据块要压住背景 —— 暗色的 --surface 在白底上跟页面没区别 */
html.light code, body.light code{background:#eef1f5}
html.light pre, body.light pre{background:#f7f9fb}
html.light .ev, body.light .ev{background:#fbfcfd}
/* 品牌点在白底上要看得见 → 亮色主题补一圈蓝晕（暗色主题不需要） */
html.light .brand .dot, body.light .brand .dot{
  box-shadow:0 0 0 3px rgba(29,78,216,.16)}
*{box-sizing:border-box}
html,body{height:100%}
body{
  margin:0; background:var(--bg); color:var(--fg);
  font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  overflow:hidden;
}
button,input,select,textarea{font:inherit;color:inherit}
button{cursor:pointer;background:none;border:none}

/* ---- 登录页（跟 rag-on-book 同一套样式） ---- */
.login-page{position:fixed;inset:0;z-index:999;background:var(--bg);
  display:flex;align-items:center;justify-content:center}
.login-page[hidden]{display:none}
.login-card{width:min(340px,88vw);background:var(--surface);border:1px solid var(--line);
  border-radius:var(--radius);padding:28px 26px 24px;text-align:center;
  box-shadow:var(--shadow)}
.login-mark{width:44px;height:44px;margin:0 auto 12px;border-radius:11px;
  background:var(--accent-soft);border:1px solid var(--accent-line);
  color:var(--accent);font-weight:700;font-size:20px;line-height:44px}
.login-title{font-size:17px;font-weight:600}
.login-sub{color:var(--fg-faint);font-size:12.5px;margin:4px 0 20px}
.login-card input{width:100%;margin-bottom:10px;padding:10px 12px;font-size:14px;
  background:var(--surface-2);color:var(--fg);border:1px solid var(--line);
  border-radius:var(--radius-sm);outline:none}
.login-card input:focus{border-color:var(--accent-line)}
.login-err{color:var(--danger);font-size:12.5px;min-height:17px;margin-bottom:6px}
.login-btn{width:100%;padding:10px;font-size:14px;font-weight:600;cursor:pointer;
  background:var(--accent);color:var(--accent-fg);border:none;border-radius:var(--radius-sm)}

/* ---- 用户管理弹窗 ---- */
.um-modal{position:fixed;inset:0;z-index:1000;background:var(--overlay);
  display:flex;align-items:center;justify-content:center;padding:16px}
.um-modal[hidden]{display:none}
.um-card{width:min(400px,92vw);max-height:88vh;overflow:auto;background:var(--surface);
  border:1px solid var(--line);border-radius:var(--radius);padding:18px 20px 20px;
  box-shadow:var(--shadow)}
.um-head{display:flex;align-items:center;margin-bottom:12px}
.um-title{font-size:15px;font-weight:600}
.um-head .spacer{flex:1}
.um-x{background:none;border:none;color:var(--fg-faint);font-size:16px;cursor:pointer;
  padding:2px 6px;border-radius:5px}
.um-x:hover{background:var(--surface-2);color:var(--fg)}
.um-list{border:1px solid var(--line-soft);border-radius:var(--radius-sm);
  max-height:220px;overflow:auto;margin-bottom:16px}
.um-row{display:flex;align-items:center;gap:8px;padding:9px 12px;
  border-bottom:1px solid var(--line-soft);font-size:13px}
.um-row:last-child{border-bottom:none}
.um-name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.um-tag{display:inline-block;padding:0 5px;font-size:10.5px;line-height:1.6;border-radius:4px;
  background:var(--accent-soft);color:var(--accent);border:1px solid var(--accent-line)}
.um-self{color:var(--fg-faint);font-size:11.5px}
.um-btn{padding:3px 10px;font-size:12px;cursor:pointer;border-radius:5px;
  background:none;border:1px solid var(--line);color:var(--fg-dim)}
.um-btn:hover:not(:disabled){border-color:var(--danger);color:var(--danger)}
.um-btn:disabled{opacity:.4;cursor:not-allowed}
.um-empty{padding:14px 12px;color:var(--fg-faint);font-size:12.5px;text-align:center}


.um-form{border-top:1px solid var(--line-soft);padding-top:14px}
.um-sub{font-size:12.5px;color:var(--fg-dim);margin-bottom:9px}
.um-form input[type=text],.um-form input[type=password]{width:100%;margin-bottom:9px;
  padding:9px 11px;font-size:14px;background:var(--surface-2);color:var(--fg);
  border:1px solid var(--line);border-radius:var(--radius-sm);outline:none}
.um-form input[type=text]:focus,.um-form input[type=password]:focus{border-color:var(--accent-line)}
.um-check{display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--fg-dim);
  margin-bottom:10px;cursor:pointer}
.um-check input{width:auto;margin:0}
.login-btn:hover{filter:brightness(1.08)}

/* ---- 账号菜单 ---- */
.user-menu{position:relative}
.user-btn{display:flex;align-items:center;gap:5px;padding:5px 10px;
  background:var(--surface-2);color:var(--fg-dim);font-size:12.5px;
  border:1px solid var(--line);border-radius:var(--radius-sm);max-width:130px}
.user-btn:hover{color:var(--fg);border-color:var(--accent-line)}
.user-btn span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.user-btn .caret{color:var(--fg-faint);font-size:10px}
.user-drop{position:absolute;right:0;top:calc(100% + 6px);min-width:150px;z-index:60;
  background:var(--surface-3);border:1px solid var(--line);border-radius:var(--radius-sm);
  box-shadow:var(--shadow-sm);overflow:hidden}
.user-drop[hidden]{display:none}
.ud-row{padding:9px 12px;color:var(--fg-faint);font-size:11.5px;
  border-bottom:1px solid var(--line-soft)}
.ud-item{display:block;width:100%;text-align:left;padding:9px 12px;cursor:pointer;
  background:none;border:none;color:var(--fg-dim);font-size:13px}
.ud-item:hover{background:var(--surface);color:var(--fg)}
/* **必须显式写** —— 上面 .ud-item{display:block} 的作者样式优先级高于
   UA 的 [hidden]{display:none}，不写这条的话 hidden 属性形同虚设，
   普通用户也能看到「管理用户」按钮（点了只会弹"只有 admin 能管理用户"）。 */
.ud-item[hidden]{display:none}

/* ---- 会话归属徽章（只在 admin 视角出现） ---- */
.owner-badge{display:inline-block;margin-left:6px;padding:1px 6px;font-size:10.5px;
  line-height:1.5;border-radius:4px;vertical-align:middle;
  background:var(--surface-2);color:var(--fg-faint);border:1px solid var(--line)}
.owner-badge.legacy{color:var(--accent);border-color:var(--accent-line);
  background:var(--accent-soft)}
.sess-item .t>div:first-child{display:flex;align-items:center;min-width:0}

/* ---- 布局 ---- */
/* minmax(0,1fr) 而不是 1fr —— 1fr 轨道的最小尺寸是 auto（= min-content），
   顶栏内容的 min-content 宽度（按钮不换行）会把轨道撑得比视口宽，整页横向溢出。

   **grid-template-rows 必须显式写** —— 不写的话两行都是隐式 auto，
   grid 的 align-content:stretch 会把剩余空间平分给两行：
   加载时内容少 → 顶栏那行被撑到 200px+，顶栏自己只画 48px，
   剩下的全是空白，下面整块内容被推到半屏以下（用户截图的现象）。
   auto 1fr = 顶栏按内容高，第二行吃掉剩余。 */
.app{
  display:grid;
  grid-template-columns:240px minmax(0,1fr) 300px;
  grid-template-rows:auto minmax(0,1fr);
  height:100vh;
}
/* 1180 以下：两列（左栏 + 主区）。右栏改成抽屉（见下面 .side-right 的规则），
   不能 display:none —— 否则手机用户完全看不到仓库速览。 */
@media(max-width:1180px){.app{grid-template-columns:210px minmax(0,1fr)}}

/* ---- 顶栏 ---- */
.topbar{
  grid-column:1/-1; height:48px; display:flex; align-items:center; gap:12px;
  padding:0 14px; background:var(--surface); border-bottom:1px solid var(--line);
}
.menu-btn{
  display:none; background:transparent; border:1px solid var(--line); color:var(--fg-dim);
  border-radius:var(--radius-sm); padding:5px 9px; cursor:pointer; font-size:13px; flex-shrink:0;
  transition:border-color .15s, color .15s;
}
.menu-btn:hover{border-color:var(--accent-line);color:var(--accent)}
.brand{font-weight:650; letter-spacing:.3px; display:flex; align-items:center; gap:7px;
  white-space:nowrap; flex-shrink:0}
.brand .dot{width:8px;height:8px;border-radius:50%;background:var(--accent);flex-shrink:0}
/* .sub 必须 nowrap —— flex 子项默认 min-width:auto，但中文可以在 20px 宽里
   一字一行地换行（实测「代码考古」竖着排了 4 行，撑高 topbar 70px）。 */
.brand .sub{font-size:11px;color:var(--fg-faint);font-weight:400;white-space:nowrap}
.repo-select{
  background:var(--surface-2); border:1px solid var(--line); border-radius:var(--radius-sm);
  padding:5px 9px; min-width:200px; max-width:340px; font-family:inherit; font-size:13px;
  cursor:pointer; outline:none;
}
.repo-select:focus{outline:none;border-color:var(--accent-line)}
.repo-meta{font-size:12px;color:var(--fg-dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.spacer{flex:1}
/* 次要按钮 —— 跟 rag-on-book 的 .toc-toggle / .newbtn 同一套：
   透明底 + 1px 边 + 灰字，hover 变金（accent）。 */
.btn{
  padding:5px 11px; border-radius:var(--radius-sm); border:1px solid var(--line);
  background:transparent; color:var(--fg-dim); font-size:12.5px; flex-shrink:0;
  cursor:pointer; font-family:inherit;
  transition:border-color .15s, background .15s, color .15s;
}
.btn:hover{border-color:var(--accent-line);background:var(--accent-soft);color:var(--accent)}
.btn:disabled{opacity:.45;cursor:default}
.sess-title{font-size:13px;color:var(--fg-dim);max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* ---- 遮罩（手机抽屉） ---- */
.scrim{position:fixed; inset:0; background:var(--overlay); z-index:34; display:none}
.scrim.open{display:block}

/* ---- 左栏 ---- */
.side-left{background:var(--surface);border-right:1px solid var(--line);display:flex;flex-direction:column;overflow:hidden}
.side-head{padding:10px 12px;border-bottom:1px solid var(--line-soft);display:flex;align-items:center;gap:8px}
.side-head h3{margin:0;font-size:12px;text-transform:uppercase;letter-spacing:.8px;color:var(--fg-faint);font-weight:600}
.side-list{flex:1;overflow-y:auto;padding:6px}

/* ---- 左栏第一个：＋ 新对话 ---- */
/* 顶栏那个「新对话」在右上角 —— 鼠标得跑过去。左栏第一位再放一个，
   左手边就能开新会话。 */
.side-new{padding:10px 10px 4px}
.newbtn{
  width:100%;display:flex;align-items:center;justify-content:center;gap:6px;
  padding:8px 12px;font-size:13px;font-weight:500;cursor:pointer;
  background:var(--accent);color:var(--accent-fg);
  border:none;border-radius:var(--radius-sm);
}
.newbtn:hover{filter:brightness(1.08)}
.newbtn .ni-ic{font-size:14px;line-height:1;font-weight:400}

/* ---- 左栏导航（会话 / 广场 / 我的分享） ---- */
/* 广场和「我的分享」是列表型内容 —— 跟会话列表放一起，
   顶栏留给操作型的东西（切仓库/新对话/账号）。 */
.side-nav{display:flex;gap:4px;padding:8px 6px 6px;border-bottom:1px solid var(--line-soft)}
.nav-item{
  flex:1;min-width:0;
  display:flex;align-items:center;justify-content:center;gap:4px;
  padding:6px 4px;font-size:12px;cursor:pointer;
  background:none;border:1px solid transparent;border-radius:var(--radius-sm);
  color:var(--fg-dim);white-space:nowrap;overflow:hidden;
}
.nav-item .ni-ic{font-size:12px;line-height:1;flex-shrink:0}
.nav-item:hover{background:var(--surface-2);color:var(--fg)}
.nav-item.active{background:var(--accent-soft);color:var(--accent);
  border-color:var(--accent-line);font-weight:600}
/* 窄屏三个按钮挤不下 —— 收成图标（文字藏起来，title 保留） */
@media(max-width:820px){
  .side-nav{padding:7px 6px 6px}
  .nav-item{flex:0 0 auto;padding:6px 10px}
}
/* 手机上左栏是 270px 的抽屉 —— 三个文字按钮放得下，
   反而是 emoji 图标更难懂（💬✦🔗 谁都猜不到是什么）。藏图标留文字。 */
@media(max-width:820px){
  .nav-item .ni-ic{display:none}
}
/* 会话行 —— 跟 rag-on-book 的 .sess-item 同一套：
   左缘 2px 强调条表示选中，右侧 ✎/🗑 hover 才出现 */
.sess-item{
  padding:9px 10px 9px 12px; cursor:pointer; margin-bottom:2px;
  display:flex; align-items:flex-start; gap:8px;
  border-left:2px solid transparent; border-radius:0 var(--radius-sm) var(--radius-sm) 0;
  transition:background .12s;
}
.sess-item:hover{background:var(--surface-2)}
.sess-item.active{background:var(--accent-soft);border-left-color:var(--accent)}
.sess-item .t{
  flex:1;min-width:0;font-size:13px;overflow:hidden;
  text-overflow:ellipsis;white-space:nowrap;
}
.sess-item.active .t{color:var(--accent)}
.sess-item .m{font-size:11px;color:var(--fg-faint);margin-top:2px;display:flex;gap:8px}
/* 行内操作按钮 —— 默认藏起来，hover 露出（跟 rag-on-book 一样） */
.sess-item .ops{display:none;gap:2px;flex-shrink:0}
.sess-item:hover .ops{display:flex}
/* 触屏没有 hover —— 常驻显示，否则手机用户根本找不到改名入口 */
@media (hover:none){.sess-item .ops{display:flex}}
.sess-item .ops button{
  background:transparent;border:0;color:var(--fg-faint);cursor:pointer;
  padding:2px 4px;font-size:13px;border-radius:4px;line-height:1;
}
.sess-item .ops button:hover{color:var(--fg);background:var(--surface-3)}
/* 左栏的分享行 —— 复用会话行样式（.sess-item），只加两个小差别：
   整行可点打开；已取消的变淡。 */
.sh-row{cursor:pointer}
.sh-row.revoked{opacity:.55}
.sh-row.revoked .t>div:first-child{text-decoration:line-through}
/* 从「我的收藏」跳过来时闪一下 —— 让用户知道落在哪条上 */
@keyframes favflash{0%,100%{background:transparent}30%{background:var(--accent-soft)}}
.msg.fav-flash{animation:favflash 1.4s ease-out;border-radius:var(--radius)}
.empty-hint{padding:18px 12px;color:var(--fg-faint);font-size:12px;text-align:center}

/* ---- 空状态引导卡 ---- */
/* 新对话时中间那片空白（满屏 370px+）本来什么都没 ——
   放张引导卡，顺便把「广场」推到第一次用的人眼前。 */
.welcome{max-width:520px;margin:6vh auto 0;padding:0 20px;text-align:center}
.w-title{font-size:20px;font-weight:650;color:var(--fg);margin-bottom:8px}
.w-sub{font-size:13px;color:var(--fg-dim);margin-bottom:20px;line-height:1.6}
.w-eg{display:flex;flex-direction:column;gap:8px;align-items:stretch}
.w-chip{
  padding:9px 14px;font-size:12.5px;cursor:pointer;text-align:left;
  background:var(--surface);color:var(--fg-dim);
  border:1px solid var(--line);border-radius:var(--radius-sm);
}
.w-chip:hover{border-color:var(--accent-line);color:var(--accent);background:var(--surface-2)}
.w-foot{margin-top:22px;padding-top:16px;border-top:1px solid var(--line-soft)}
/* 这是引导卡里的行动入口（去广场）—— 用强调色，别灰着，
   否则用户不知道那是个能点的东西 */
.w-link{background:none;border:none;color:var(--accent);font-size:12.5px;cursor:pointer;
  padding:4px 8px;border-radius:5px}
.w-link:hover{background:var(--accent-soft)}
@media(max-width:520px){
  .welcome{margin:4vh auto 0}
  .w-title{font-size:17px}
  .w-chip{font-size:12px;padding:8px 11px}
}

/* ---- 中栏 ---- */
.main{display:flex;flex-direction:column;overflow:hidden}
/* 聊天区 —— 跟 rag-on-book 的 .thread 同一套：宽度上限 820 加在**容器**上，
   不是每条消息上（rag-on-book: .thread{max-width:820px;margin:0 auto}）。
   加在消息上的话，用户消息 align-self:flex-end 会顶到容器右边、
   助手消息 margin:0 auto 居中 → 两者左边缘错开（实测 1920 视口差 260px）。
   上限加在容器上，所有消息共用一条左边缘，必然对齐。 */
.chat{flex:1;overflow-y:auto;padding:24px 20px 8px;display:flex;flex-direction:column;gap:16px}
.chat-inner{max-width:820px;width:100%;margin:0 auto;display:flex;
  flex-direction:column;gap:16px;min-width:0}
.msg{width:100%;min-width:0}
/* .content 是气泡的包裹层 —— 勾选圈（.pick-dot）是它的兄弟节点，
   挂在 .content 上点圈完全不触发，手机上用户就是去点圈的。 */
.msg .content{display:flex;flex-direction:column;gap:0;min-width:0}
.msg .bubble{
  padding:9px 13px; border-radius:var(--radius); white-space:pre-wrap; word-break:break-word;
  background:var(--surface); border:1px solid var(--line-soft);
}
.msg.user .bubble{background:var(--user);border-color:var(--user-line);color:var(--fg)}
.msg .who{font-size:11px;color:var(--fg-faint);margin-bottom:5px;text-transform:uppercase;letter-spacing:.6px}
/* 回答工具条 —— 跟 rag-on-book 的 .msg .acts 同一套：
   29px 方按钮，默认淡，hover 提起注意力 */
.msg .acts{display:flex;align-items:center;gap:2px;margin-top:9px}
.msg .acts .act{
  width:29px;height:29px;display:grid;place-items:center;padding:0;
  border:0;border-radius:7px;background:transparent;color:var(--fg-faint);
  cursor:pointer;transition:background .15s, color .15s;
}
.msg .acts .act svg{width:15px;height:15px;display:block}
.msg .acts .act:hover{background:var(--surface-2);color:var(--fg)}
.msg .acts .act:active{transform:scale(.94)}
.msg .acts .act.ok{color:var(--accent)}
.msg .acts .act.fail{color:var(--danger)}
/* 收藏：未收藏是空心☆（淡灰），收藏了是实心★（强调色）。
   svg 的 fill 默认 none —— .on 时改成 currentColor 实心。

   ⚠️ 这三条必须放在 @media(hover:none) **之后**：
   那条规则是 `.msg .acts .act{color:var(--fg-dim)}`，
   在触摸设备（hover:none）上会把 .on 的强调色覆盖掉 ——
   实心★还是灰的，看着像没收藏成功。
   （同优先级时后写的赢） */
@media (hover:none){.msg .acts .act{color:var(--fg-dim)}}
.msg .acts .act.fav.on{color:var(--accent)}
.msg .acts .act.fav.on svg{fill:currentColor}
.msg .acts .act.fav:not(.on) svg{fill:none}

/* ---------- 分享：选择模式（跟 rag-on-book 同一套） ---------- */
.pick-dot{
  display:none;width:20px;height:20px;flex-shrink:0;align-self:flex-start;
  margin-top:3px;border-radius:50%;border:1.5px solid var(--line);background:var(--surface);
  place-items:center;transition:.15s;
}
.pick-dot::after{content:'✓';font-size:12px;font-weight:700;color:var(--accent-fg);opacity:0}
body.picking .msg.pickable .pick-dot{display:grid}
body.picking .msg.pickable{
  cursor:pointer;-webkit-tap-highlight-color:transparent;
  -webkit-user-select:none;user-select:none;
}
body.picking .msg.assistant.picked .pick-dot,
body.picking .msg.user.picked .pick-dot{background:var(--accent);border-color:var(--accent)}
body.picking .msg.assistant.picked .pick-dot::after,
body.picking .msg.user.picked .pick-dot::after{opacity:1}
body.picking .msg.assistant.picked .bubble,
body.picking .msg.user.picked .bubble{
  background:var(--accent-soft);border-color:var(--accent-line);
}
body.picking .msg .acts{display:none}

/* 分享底部操作条 */
.share-bar{
  position:fixed;left:50%;transform:translateX(-50%);bottom:20px;z-index:60;
  display:none;align-items:center;gap:10px;background:var(--surface-3);
  border:1px solid var(--line);border-radius:12px;padding:9px 12px;
  box-shadow:var(--shadow);
}
body.picking .share-bar{display:flex}
.share-bar .cnt{font-size:13px;color:var(--fg-dim);white-space:nowrap}
.share-bar button{
  border:0;border-radius:8px;padding:7px 13px;font-size:13px;
  cursor:pointer;white-space:nowrap;
}
.share-bar .go{background:var(--accent);color:var(--accent-fg);font-weight:600}
.share-bar .go:disabled{opacity:.4;cursor:default}
.share-bar .cancel{background:var(--surface-2);color:var(--fg-dim)}
@media (max-width:520px){
  .share-bar{left:12px;right:12px;transform:none;justify-content:space-between}
}

/* 分享结果弹层 */
.share-modal{
  position:fixed;inset:0;z-index:70;background:var(--overlay);
  display:grid;place-items:center;padding:20px;
}
.sm-card{
  background:var(--surface-3);border:1px solid var(--line);border-radius:14px;
  padding:18px;width:min(460px,100%);box-shadow:var(--shadow);
}
.sm-card .sm-t{font-size:14.5px;font-weight:600;margin-bottom:11px}
.sm-url{
  width:100%;background:var(--surface);border:1px solid var(--line);color:var(--fg-dim);
  border-radius:8px;padding:9px 11px;font-size:12.5px;font-family:var(--mono);
}
.sm-ops{display:flex;gap:8px;justify-content:flex-end;margin-top:13px}
.sm-ops button{border:0;border-radius:8px;padding:8px 15px;font-size:13px;cursor:pointer}
.sm-ops .sm-copy{background:var(--accent);color:var(--accent-fg);font-weight:600}
.sm-ops .sm-close{background:var(--surface-2);color:var(--fg-dim)}
/* 进度卡 —— 跟 rag-on-book 的 .hit 卡片同一套（surface 底 + line-soft 边） */
.prog-card{
  border:1px solid var(--line-soft);border-radius:var(--radius);padding:10px 12px;
  background:var(--surface);display:flex;flex-direction:column;gap:6px;
}
.prog-head{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--fg)}
.prog-head .spinner{margin:0}
.prog-time{font-size:12px;color:var(--fg-dim);font-variant-numeric:tabular-nums}
.prog-stats{font-size:12px;color:var(--fg-dim)}
/* 停止按钮 —— 危险操作，用 rag-on-book 的 .act.fail 那个红 */
.stop-btn{
  align-self:flex-start;padding:4px 14px;font-size:12px;
  border:1px solid var(--line);border-radius:var(--radius-sm);background:transparent;
  color:var(--fg-dim);cursor:pointer;font-family:inherit;
  transition:border-color .15s, color .15s;
}
.stop-btn:hover:not(:disabled){border-color:var(--danger);color:var(--danger)}
.stop-btn:disabled{opacity:.5;cursor:default}

.evidence{display:flex;flex-direction:column;gap:5px;margin-top:9px}
.ev{
  font-size:12px; background:var(--surface); border:1px solid var(--line-soft);
  border-left:2px solid var(--accent); border-radius:var(--radius-sm); padding:6px 9px;
  font-family:var(--mono); display:flex; gap:9px; align-items:baseline;
}
.ev .k{font-size:10px;color:var(--fg-faint);text-transform:uppercase;letter-spacing:.5px;flex-shrink:0}
.ev .ti{color:var(--fg);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ev .me{color:var(--fg-faint);font-size:11px;flex-shrink:0}
.ev.commit{border-left-color:var(--purple)}
.ev.file{border-left-color:var(--orange)}
.ev.code{border-left-color:var(--ok)}
.ev .detail{color:var(--fg-dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px}
/* 折叠：默认 6 张，其余收在「展开」后面 */
.ev-more{
  font-size:12px;color:var(--accent);cursor:pointer;padding:5px 9px;
  border:1px dashed var(--line);border-radius:var(--radius-sm);text-align:center;user-select:none;
  transition:background .15s;
}
.ev-more:hover{background:var(--accent-soft)}
.ev-rest{display:flex;flex-direction:column;gap:5px}
.composer{padding:14px 20px 16px;border-top:1px solid var(--line);background:var(--surface)}
.input-wrap{max-width:820px;margin:0 auto;position:relative}
.input-row{display:flex;gap:9px;align-items:flex-end}
textarea#q{
  flex:1; resize:none; background:var(--bg); color:var(--fg); border:1px solid var(--line);
  border-radius:var(--radius); padding:10px 13px; min-height:44px; max-height:180px; outline:none;
  font-family:inherit; font-size:14px; line-height:1.55;
  transition:border-color .15s;
}
textarea#q:focus{border-color:var(--accent-line)}
textarea#q::placeholder{color:var(--fg-faint)}
/* 主按钮 —— 跟 rag-on-book 的 .send 一致：accent 实底 + 深色字 */
.send{
  padding:0 18px; height:44px; border-radius:var(--radius); border:0;
  background:var(--accent); color:var(--accent-fg); cursor:pointer;
  font-family:inherit; font-size:13.5px; font-weight:600; flex-shrink:0;
  transition:opacity .15s;
}
.send:hover{opacity:.88}
.send:disabled{opacity:.45;cursor:wait}
.hint{max-width:820px;margin:7px auto 0;font-size:11px;color:var(--fg-faint);display:flex;justify-content:space-between;gap:10px;align-items:center}

/* ---- 联网搜索开关（跟 DeepSeek 聊天里的「深度搜索」一个位置） ---- */
.web-toggle{display:flex;align-items:center;gap:6px;cursor:pointer;user-select:none;
  padding:3px 9px;border-radius:var(--radius-sm);border:1px solid var(--line);
  color:var(--fg-faint);font-size:11.5px;line-height:1.4}
.web-toggle:hover{border-color:var(--accent-line);color:var(--fg-dim)}
.web-toggle input{position:absolute;opacity:0;width:0;height:0}
/* 未勾选时的圆点 —— 勾上后变成金色实心 */
.web-dot{width:8px;height:8px;border-radius:50%;border:1.5px solid var(--fg-faint);
  transition:background .15s,border-color .15s;flex:0 0 auto}
.web-toggle input:checked ~ .web-dot{background:var(--accent);border-color:var(--accent)}
.web-toggle input:checked ~ span:last-child{color:var(--accent)}
/* 键盘可达：focus 时圈出来（鼠标点击看不出来） */
.web-toggle input:focus-visible ~ .web-dot{box-shadow:0 0 0 3px var(--accent-soft)}
.web-toggle input:checked + .web-dot{background:var(--accent);border-color:var(--accent)}

/* 抽屉里/窄屏才出现的元素（桌面端隐藏） */
.drawer-only{display:none}

/* ---- 滚动条 —— 跟 rag-on-book 一套（细、暗、带边框） ---- */
::-webkit-scrollbar{width:9px;height:9px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:var(--scroll-thumb);border-radius:5px;border:2px solid var(--bg)}
::-webkit-scrollbar-thumb:hover{background:var(--scroll-thumb-hover)}

/* ---- 右栏 ---- */
.side-right{background:var(--surface);border-left:1px solid var(--line);overflow-y:auto;padding:14px}
/* 1180 以下右栏是隐藏的 —— 但手机用户仍需要看仓库速览（提交数/热点/贡献者）。
   所以在 1180~821 之间把右栏变成一个可点开的浮层（顶栏「仓库」按钮），
   820 以下用同一个抽屉机制。 */
.info-btn{display:none}
@media(max-width:1180px){
  .info-btn{display:block}
  .side-right{
    position:fixed; top:0; bottom:0; right:0; width:300px; max-width:86vw; z-index:35;
    transform:translateX(100%); transition:transform .22s;
    border-left:1px solid var(--line); box-shadow:none;
  }
  .side-right.open{transform:translateX(0); box-shadow:var(--shadow)}
}
@media(max-width:820px){
  .side-right{width:min(300px,86vw)}
}
.card{margin-bottom:16px}
.card h4{
  margin:0 0 8px;font-size:11px;text-transform:uppercase;letter-spacing:.8px;
  color:var(--fg-faint);font-weight:600;display:flex;justify-content:space-between;align-items:center;
}
.kv{display:flex;justify-content:space-between;font-size:12.5px;padding:3px 0;border-bottom:1px solid var(--line-soft)}
.kv .k{color:var(--fg-dim)}
.kv .v{font-family:var(--mono);font-size:12px;text-align:right;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:60%}
.bar{height:4px;background:var(--surface-3);border-radius:2px;overflow:hidden;margin-top:2px}
.bar i{display:block;height:100%;background:var(--accent)}
.hot{display:flex;justify-content:space-between;gap:8px;font-size:12px;padding:3px 0;font-family:var(--mono)}
.hot .p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;direction:rtl;text-align:left}
.hot .n{color:var(--fg-faint);flex-shrink:0}
/* 热点文件行：主指标（改动次数）亮一点，churn 辅助值淡一点。
   两个数挤在一起会看成一坨 —— 得分清哪个是排序键。 */
.hot .n .c{color:var(--fg-faint);opacity:.7;margin-left:6px}
.warn{background:var(--accent-soft);border:1px solid var(--accent-line);color:var(--accent);
  font-size:11.5px;padding:7px 9px;border-radius:var(--radius-sm);margin-bottom:12px;line-height:1.5}
.spinner{display:inline-block;width:12px;height:12px;border:2px solid var(--line);border-top-color:var(--accent);
  border-radius:50%;animation:spin .8s linear infinite;vertical-align:-1px}
@keyframes spin{to{transform:rotate(360deg)}}
.err{color:var(--danger);font-size:12px;padding:8px 0}

/* ---- 分支选择（右栏） ---- */
/* 三个控件排一行：下拉框 + 刷新按钮 + 缓存状态。窄了会换行。 */
.branch-bar{display:flex;align-items:center;gap:6px;margin-bottom:8px;flex-wrap:wrap}
/* 提示这行字：分析分支 ≠ 硬盘上的当前分支（用户会以为切换会动工作区） */
.branch-note{flex-basis:100%;font-size:10.5px;color:var(--fg-faint);line-height:1.5}
/* 统计时间窗选择器（2026-12-30 加）—— 放在分支选择器下面，
   两个都是"控制下面统计的开关"，长得像、挨着放才讲得通。 */
.since-bar{display:flex;align-items:center;gap:6px;margin:2px 0 8px}
.since-label{font-size:10.5px;color:var(--fg-faint);flex-shrink:0}
.since-bar select{
  flex:1;min-width:0;
  background:var(--surface-2);color:var(--fg);border:1px solid var(--line);
  border-radius:var(--radius-sm);padding:5px 8px;font-size:11.5px;
  cursor:pointer;appearance:none;
  background-image:linear-gradient(45deg,transparent 50%,var(--fg-dim) 50%),
                   linear-gradient(135deg,var(--fg-dim) 50%,transparent 50%);
  background-position:calc(100% - 14px) 52%,calc(100% - 9px) 52%;
  background-size:5px 5px,5px 5px;background-repeat:no-repeat;
  padding-right:26px;
}
.branch-bar select{
  flex:1;min-width:0;
  background:var(--surface-2);color:var(--fg);border:1px solid var(--line);
  border-radius:var(--radius-sm);padding:6px 8px;font-size:12px;font-family:var(--mono);
  cursor:pointer;appearance:none;
  background-image:linear-gradient(45deg,transparent 50%,var(--fg-dim) 50%),
                   linear-gradient(135deg,var(--fg-dim) 50%,transparent 50%);
  background-position:calc(100% - 13px) 12px, calc(100% - 9px) 12px;
  background-size:4px 4px,4px 4px;background-repeat:no-repeat;
  padding-right:24px;
}
.branch-bar select:focus{outline:none;border-color:var(--accent)}
.branch-bar select:disabled{opacity:.5;cursor:not-allowed}
.branch-bar select option{background:var(--surface-2);color:var(--fg)}
/* 刷新按钮 —— 图标旋转表示正在重算 */
.icon-btn{
  flex-shrink:0;width:28px;height:28px;padding:0;
  display:inline-flex;align-items:center;justify-content:center;
  background:var(--surface-2);color:var(--fg-dim);
  border:1px solid var(--line);border-radius:var(--radius-sm);
  cursor:pointer;font-size:13px;line-height:1;
}
.icon-btn:hover{color:var(--accent);border-color:var(--accent-line)}
.icon-btn:disabled{opacity:.5;cursor:not-allowed}
.icon-btn.spinning i{display:inline-block;animation:spin .8s linear infinite}
/* 缓存状态 —— 告诉用户"这份数据是缓存的 / 刚重算的" */
.cache-note{font-size:11px;color:var(--fg-faint);display:flex;align-items:center;gap:5px}
.cache-note .dot-c{width:6px;height:6px;border-radius:50%;background:var(--accent);flex-shrink:0}
.cache-note.fresh .dot-c{background:var(--fg-faint)}
/* 统计范围说明 —— 告诉用户这张榜覆盖了哪段时间/多少提交。
   没有它，「最近 2 万个提交」在不同仓库对应不同月份数，没人敢信这张榜。 */
.scope-note{
  font-size:10.5px;color:var(--fg-faint);line-height:1.5;margin:-2px 0 8px;
  padding:5px 7px;border-radius:var(--radius-sm);
  background:var(--surface-2);border:1px solid var(--line-soft);
}
/* 分支搜索框 —— 隐藏的输入框，输入时浮在下拉框上方 */
.branch-search{
  width:100%;margin-bottom:6px;
  background:var(--surface-2);color:var(--fg);border:1px solid var(--accent-line);
  border-radius:var(--radius-sm);padding:6px 8px;font-size:12px;font-family:var(--mono);
}
.branch-search:focus{outline:none}
code{font-family:var(--mono);background:var(--surface-2);padding:1px 4px;border-radius:4px;font-size:.92em}
pre{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius-sm);padding:10px;
  overflow-x:auto;font-family:var(--mono);font-size:12px;margin:8px 0}

/* ============================================================
   移动端适配（学 rag-on-book 的做法）
   ============================================================ */

/* 820 以下：单列。左栏变抽屉（fixed + translateX），顶栏出菜单按钮。
   注意：媒体查询里改 grid-template-columns 必须把基础规则的选择器
   一起写全，否则列数切不掉 —— rag-on-book 踩过这个坑。 */
@media(max-width:820px){
  /* minmax(0,1fr) 而不是 1fr —— 1fr 的轨道最小尺寸是 auto（= min-content），
     顶栏内容的 min-content 宽度（按钮不换行）会把轨道撑到 409px > 390px，
     整页跟着横向溢出。minmax(0,1fr) 允许轨道收缩到容器宽度。 */
  .app{grid-template-columns:minmax(0,1fr); grid-template-rows:auto 1fr}
  /* 顶栏占第 1 行，主区第 2 行。
     必须显式指定 row —— .side-left 变 position:fixed 后脱离 grid 流，
     grid 会自己少算一行，主区被挤到第 2 行（上面留一大块空白）。
     rag-on-book 踩过同款坑（它的 .sidebar 用 grid-column:1 兜住）。 */
  .topbar{grid-row:1; grid-column:1; min-width:0}
  .main{grid-row:2; grid-column:1; min-width:0}
  .side-left{
    position:fixed; top:0; bottom:0; left:0; width:270px; z-index:35;
    transform:translateX(-100%); transition:transform .22s;
    box-shadow:none;
  }
  .side-left.open{transform:translateX(0); box-shadow:var(--shadow)}
  /* 抽屉 z-index 必须高于 .scrim(34) —— 否则遮罩盖在抽屉上，
     手指滑动全被遮罩吃掉、一碰就关（rag-on-book 踩过）。 */
  .menu-btn{display:block}
  .chat{padding:14px 12px 8px; gap:12px}
  .composer{padding:11px 14px 13px}
  .topbar{padding:0 10px; gap:8px; height:46px}
  /* 手机一行放不下：品牌和仓库说明都隐藏，仓库选择器吃满剩余宽度。
     会话名也不占顶栏 —— 抽屉里有完整会话列表。 */
  .repo-meta{display:none}
  .brand{display:none}
  .sess-title{display:none}
  /* 顶栏内容宽度不能超过视口 —— .app 是 grid，列宽 1fr 会被内容顶开。
     min-width:0 让 flex 子项能真的收缩（不设的话 select/按钮的 min-content
     宽度会把整行撑到 409px > 390px）。 */
  .topbar > *{min-width:0}
  .repo-select{flex:1 1 auto; min-width:0; max-width:none; padding:5px 7px; font-size:13px}
  /* 「仓库」按钮保留 —— 右栏在手机上是抽屉，分支选择在里面。
     但它可以压缩：只留图标。 */
  .info-btn{padding:5px 8px;font-size:12px}
  .drawer-only{display:block}
  .btn{padding:5px 9px; font-size:12px}
  /* 顶栏在手机上一行要放：☰ + 仓库选择器 + 账号 + 仓库 + 广场 + 新对话 ——
     塞不下。「广场」收进账号菜单（.explore-btn 隐藏，菜单里有「我的分享」，
     广场也放进去一份），手机上从账号菜单进。 */
  .explore-btn{display:none}
  /* **账号按钮不能被压**（2026-12-30 修）。
     之前 .user-menu 没设 flex-shrink，容器按内容收缩后，
     用户按钮溢出容器 19px，正好压在右边的「仓库」按钮上（实测重叠 11px）。
     修法：
       1. .user-menu 固定不缩（flex-shrink:0）
       2. .user-btn 也不缩，且 max-width 收窄 —— 让用户名自己省略号
       3. 仓库选择器是可缩的那个（flex:1 1 auto + min-width:0）
     宁可仓库名被截断，也不能让两个按钮叠在一起。 */
  .user-menu{flex-shrink:0}
  .user-btn{flex-shrink:0;max-width:76px}
  .user-btn .caret{display:none}
  /* 消息气泡留出呼吸位 */
  .msg .bubble{padding:10px 12px}
  .ev{flex-wrap:wrap; gap:4px 8px}
  .ev .ti{flex:1 1 100%; white-space:normal; word-break:break-all}
  .ev .detail{flex:1 1 100%; white-space:normal; word-break:break-all}
  /* 窄屏隐藏快捷键提示 —— **必须是直接子元素**（.hint > span）。
     写成 `.hint span:last-child` 会连「联网搜索」开关里的文字 span 一起
     干掉（它也是它父元素 label 的 last-child）→ 开关只剩一个点。 */
  .hint > span:last-child{display:none}
}

/* 520 以下：更窄的机型 */
@media(max-width:520px){
  .chat{padding:12px 10px 6px}
  .send{padding:0 14px}
  textarea#q{font-size:16px}   /* iOS 聚焦时自动放大 —— <16px 会触发缩放 */
}

/* iOS：输入框聚焦时不要自动放大（font-size<16px 会触发页面缩放） */
@media(hover:none){
  textarea#q{font-size:16px}
  .repo-select{font-size:16px}
  .btn{font-size:14px}
}

/* 触摸设备：去掉点击高亮闪蓝 */
@media(hover:none){
  .btn,.send,.sess-item,.menu-btn,.repo-select{-webkit-tap-highlight-color:transparent}
}

/* 安全区（刘海屏 / 底部横条） */
.composer{padding-bottom:max(12px, env(safe-area-inset-bottom))}
.topbar{padding-top:env(safe-area-inset-top)}
.hint{padding-bottom:env(safe-area-inset-bottom)}
</style>
</head>
<body>

<!-- ===== 登录页（没登录时盖住整个应用） ===== -->
<div class="login-page" id="loginPage" hidden>
  <form class="login-card" id="loginForm" onsubmit="return doLogin(event)">
    <div class="login-mark">G</div>
    <div class="login-title">GitChat</div>
    <div class="login-sub">代码考古 · 登录后使用</div>
    <input type="text" id="loginUser" placeholder="用户名" autocomplete="username" autofocus>
    <input type="password" id="loginPass" placeholder="密码" autocomplete="current-password">
    <div class="login-err" id="loginErr"></div>
    <button type="submit" class="login-btn">登录</button>
  </form>
</div>

<!-- ===== 用户管理弹窗（admin） ===== -->
<div class="um-modal" id="userModal" hidden>
  <div class="um-card">
    <div class="um-head">
      <span class="um-title">用户管理</span>
      <button class="um-x" onclick="closeUserModal()" aria-label="关闭">✕</button>
    </div>

    <div class="um-list" id="umList"></div>

    <div class="um-form">
      <div class="um-sub">新建用户</div>
      <input type="text" id="umUser" placeholder="用户名" autocomplete="off">
      <input type="password" id="umPass" placeholder="密码" autocomplete="new-password">
      <label class="um-check"><input type="checkbox" id="umAdmin"> 管理员权限</label>
      <div class="login-err" id="umErr"></div>
      <button class="login-btn" onclick="createUser()">创建</button>
    </div>
  </div>
</div>

<div class="app">
  <div class="topbar">
    <button class="menu-btn" onclick="toggleSidebar()" aria-label="会话列表">☰</button>
    <div class="brand"><span class="dot"></span>GitChat<span class="sub">代码考古</span></div>
    <select class="repo-select" id="repoSel" onchange="onRepoChange(this.value)"></select>
    <span class="repo-meta" id="repoMeta"></span>
    <span class="spacer"></span>
    <span class="sess-title" id="sessTitle">新对话</span>
    <div class="user-menu">
      <button class="btn user-btn" id="userBtn" onclick="toggleUserMenu(event)" title="账号">
        <span id="userName">—</span><span class="caret">▾</span>
      </button>
      <div class="user-drop" id="userDrop" hidden>
        <div class="ud-row" id="udRole"></div>
        <button class="ud-item" onclick="openMyShares()">我的分享</button>
        <button class="ud-item" onclick="openMyFavorites()">我的收藏</button>
        <button class="ud-item" onclick="openExplore()">广场</button>
        <button class="ud-item" onclick="toggleTheme()" id="themeToggle">亮色皮肤</button>
        <button class="ud-item" id="udManage" onclick="manageUsers()">管理用户</button>
        <button class="ud-item" onclick="doLogout()">退出登录</button>
      </div>
    </div>
    <button class="btn info-btn" onclick="toggleInfo()">仓库</button>
    <button class="btn" onclick="newSession()">新对话</button>
  </div>

  <div class="side-left" id="sideLeft">
    <!-- 「＋ 新对话」放在左栏第一位 —— 顶栏那个只在右边，
         左手边就能开新会话，不用把鼠标移到右上角。 -->
    <div class="side-new">
      <button class="newbtn" onclick="newSession()">
        <span class="ni-ic">＋</span><span>新对话</span>
      </button>
    </div>

    <div class="side-head"><h3>会话</h3><span class="spacer"></span>
      <button class="btn drawer-only" onclick="toggleSidebar()" style="padding:3px 8px;font-size:12px">关闭</button>
    </div>

    <!-- 左栏导航：会话 / 广场 / 我的分享。
         广场和「我的分享」都是**列表型**内容，跟会话列表同构 —— 放左栏
         比放顶栏合理（顶栏是操作区：切仓库/新对话/账号）。 -->
    <div class="side-nav" id="sideNav">
      <button class="nav-item active" data-view="sessions" onclick="switchView('sessions')">
        <span class="ni-ic">💬</span><span>会话</span>
      </button>
      <button class="nav-item" data-view="explore" onclick="switchView('explore')">
        <span class="ni-ic">✦</span><span>广场</span>
      </button>
      <button class="nav-item" data-view="mine" onclick="switchView('mine')">
        <span class="ni-ic">🔗</span><span>我的分享</span>
      </button>
    </div>

    <div class="side-list" id="sessList"><div class="empty-hint">加载中…</div></div>
  </div>

  <div class="main">
    <!-- .chat 是滚动容器（高度/overflow），.chat-inner 是宽度上限 820 的内容层。
         上限加在内层 —— 所有消息共用一条左边缘，标签自然对齐。 -->
    <div class="chat" id="msgs"><div class="chat-inner" id="msgsInner"></div></div>
    <div class="composer">
      <div class="input-wrap">
        <div class="input-row">
          <textarea id="q" placeholder="问：这个项目是怎么演化成今天这样的？" onkeydown="onKey(event)"></textarea>
          <button class="send" id="btn" onclick="send()">发送</button>
        </div>
        <div class="hint">
          <label class="web-toggle" title="勾上后这次回答会联网搜索（跟 DeepSeek 聊天里的「深度搜索」一个位置）">
            <input type="checkbox" id="webSearch">
            <span class="web-dot"></span>
            <span>联网搜索</span>
          </label>
          <span class="spacer"></span>
          <span id="hintLeft"></span>
          <span>Enter 发送 · Shift+Enter 换行</span>
        </div>
      </div>
    </div>
  </div>

  <div class="side-right" id="sideRight">
    <div class="side-head drawer-only">
      <h3>仓库速览</h3><span class="spacer"></span>
      <button class="btn" onclick="toggleInfo()">关闭</button>
    </div>
    <div id="sideRightBody"><div class="empty-hint">选择一个仓库</div></div>
  </div>
</div>
<div class="scrim" id="scrim" onclick="toggleSidebar()"></div>

<script>
const BASE = location.pathname.endsWith('/') ? location.pathname : location.pathname.replace(/[^/]*$/, '');
// **必须是 let 不是 const** —— 退出登录要能把它清掉。
// token 通道优先级高于 cookie（后端 effective_user 先看 token），
// 所以只要还在发 token，点多少次「退出登录」都还是 admin。
let TOKEN = localStorage.getItem('gitchat_token') || new URLSearchParams(location.search).get('token') || '';
if (TOKEN) localStorage.setItem('gitchat_token', TOKEN);

// 从地址栏抹掉 ?token= —— 免得刷新又把它读回来
if (new URLSearchParams(location.search).get('token')) {
  const u = new URL(location.href);
  u.searchParams.delete('token');
  history.replaceState(null, '', u.pathname + u.search + u.hash);
}

// 退出登录：token 通道 + cookie 登录态一起清
function clearToken() {
  TOKEN = '';
  localStorage.removeItem('gitchat_token');
}

// ---- 皮肤：默认亮色（用户拍板） ----
// 亮色是默认，所以要在**第一次绘制之前**就把 body.light 加上，
// 否则会先闪一下暗色。放在 <script> 最顶上（在样式表后面但 JS 同步执行，
// 浏览器还没绘制，所以不会闪）。
const THEME_KEY = 'gitchat_theme';
function currentTheme() {
  return localStorage.getItem(THEME_KEY) || 'light';   // 默认亮色
}
function applyTheme(t) {
  // 两处都要改 —— <head> 里防闪烁那段加在 <html> 上，
  // 这里加在 <body> 上（body 后代选择器需要）。只改一处的话，
  // 从亮色切到深色时 <html> 还留着 .light，变量还是亮的。
  document.documentElement.classList.toggle('light', t === 'light');
  document.body.classList.toggle('light', t === 'light');
  const btn = document.getElementById('themeToggle');
  if (btn) btn.textContent = (t === 'light') ? '深色皮肤' : '亮色皮肤';
}
function toggleTheme() {
  const next = (currentTheme() === 'light') ? 'dark' : 'light';
  localStorage.setItem(THEME_KEY, next);
  applyTheme(next);
  closeUserMenu();
}
applyTheme(currentTheme());

let REPOS = [], REPO = null, SID = null, SESSIONS = [];
// 当前登录用户 + 是否 admin（启动时从 /api/me 拿）
let ME = {id:0, username:'', is_admin:false};
let UM_USERS = {};
let IS_ADMIN = false;

// 手机抽屉：左栏滑出/滑入 + 遮罩。
// 桌面端 (>820px) 左栏是常驻列，抽屉逻辑不生效 —— CSS 已处理位置，
// 这里只管 class 的开关。
function toggleSidebar() {
  document.getElementById('sideLeft').classList.toggle('open');
  document.getElementById('scrim').classList.toggle('open');
}
function closeSidebar() {
  document.getElementById('sideLeft').classList.remove('open');
  document.getElementById('scrim').classList.remove('open');
}

// 右栏（仓库速览）在窄屏是抽屉。桌面端它是常驻列，这个开关不生效。
function toggleInfo() {
  document.getElementById('sideRight').classList.toggle('open');
  document.getElementById('scrim').classList.toggle('open');
}

async function api(path, opts = {}) {
  opts.headers = Object.assign({'X-GitChat-Token': TOKEN}, opts.headers || {});
  if (opts.body && typeof opts.body !== 'string') {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.body);
  }
  const r = await fetch(BASE + path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
  return data;
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

// ===== 登录 / 账号 =====

async function doLogin(e) {
  if (e) e.preventDefault();
  const u = document.getElementById('loginUser').value.trim();
  const p = document.getElementById('loginPass').value;
  const err = document.getElementById('loginErr');
  err.textContent = '';
  if (!u || !p) { err.textContent = '用户名和密码都要填'; return false; }
  const r = await fetch(BASE + 'api/login', {
    method: 'POST',
    headers: Object.assign({'Content-Type': 'application/json'},
                           TOKEN ? {'X-GitChat-Token': TOKEN} : {}),
    body: JSON.stringify({username: u, password: p}),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { err.textContent = d.error || '登录失败'; return false; }
  location.reload();
  return false;
}

async function doLogout() {
  // **先清 token 再打后端** —— token 通道优先级高于 cookie，
  // 不清的话后端永远当你是 admin，注销等于没点。
  clearToken();
  // 不用再带 token 头 —— 带上反而会被当成 admin 通道
  await fetch(BASE + 'api/logout', {method: 'POST'});
  location.reload();
}

function toggleUserMenu(e) {
  if (e) e.stopPropagation();
  const d = document.getElementById('userDrop');
  d.hidden = !d.hidden;
}
// 关掉账号菜单 —— 点菜单里的项时用（否则菜单会浮在新弹窗上面）
function closeUserMenu() {
  document.getElementById('userDrop').hidden = true;
}
document.addEventListener('click', e => {
  if (!e.target.closest('.user-menu')) closeUserMenu();
});

// admin 才有 —— 用户管理弹窗（列出 / 新建 / 删除）
// 重新拉用户名单并刷新弹窗 —— 带 token 头（裸 fetch 不带 → 403）
async function refreshUserList() {
  try {
    const d = await api('api/users');
    openUserModal(d.users || []);
  } catch (e) {
    alert(e.message || '加载用户列表失败');
  }
}

async function manageUsers() {
  document.getElementById('userDrop').hidden = true;
  // **必须用 api()** —— 它会带 X-GitChat-Token 头。
  // 直接 fetch(BASE+'api/users') 不带头 → 403（token 通道下没有 cookie 兜底），
  // 结果弹窗永远打不开。之前就是这么写的（bug）。
  let d;
  try {
    d = await api('api/users');
  } catch (e) {
    alert(e.message || '只有 admin 能管理用户');
    return;
  }
  openUserModal(d.users || []);
}

function openUserModal(users) {
  const box = document.getElementById('userModal');
  const list = document.getElementById('umList');
  const me = ME ? ME.id : 0;

  // 用户名单独存一份 —— onclick 里只传 uid，用户名从 UM_USERS 取。
  // （用户名允许包含引号等字符，塞进 inline onclick 会被注入。）
  UM_USERS = {};
  users.forEach(u => { UM_USERS[u.id] = u.username; });

  list.innerHTML = users.map(u => {
    const self = u.id === me;
    return `<div class="um-row">
      <span class="um-name">${esc(u.username)}${u.is_admin ? ' <span class="um-tag">admin</span>' : ''}</span>
      ${self ? '<span class="um-self">（我）</span>' : ''}
      <span class="um-act">
        <button class="um-btn" ${self ? 'disabled' : ''}
          onclick="deleteUser(${u.id})">删除</button>
      </span>
    </div>`;
  }).join('') || '<div class="um-empty">还没有别的用户</div>';

  box.hidden = false;
  document.getElementById('umUser').focus();
}

function closeUserModal() {
  document.getElementById('userModal').hidden = true;
}

async function createUser() {
  const nameEl = document.getElementById('umUser');
  const passEl = document.getElementById('umPass');
  const adminEl = document.getElementById('umAdmin');
  const errEl = document.getElementById('umErr');
  const username = nameEl.value.trim();
  const password = passEl.value;
  errEl.textContent = '';

  if (!username || !password) {
    errEl.textContent = '用户名和密码都要填';
    return;
  }
  // 用 api() —— 它带 X-GitChat-Token 头（裸 fetch 不带 → 403）
  try {
    await api('api/users', {method: 'POST',
                            body: {username, password, is_admin: adminEl.checked}});
  } catch (e) {
    errEl.textContent = e.message || '创建失败';
    return;
  }
  nameEl.value = ''; passEl.value = ''; adminEl.checked = false;
  await refreshUserList();
}

async function deleteUser(uid) {
  const username = (UM_USERS && UM_USERS[uid]) || ('id=' + uid);
  if (!confirm('确定删除用户「' + username + '」？\n\n他的会话会保留（显示为「已注销用户」）。')) return;
  try {
    await api('api/users/' + uid, {method: 'DELETE'});
  } catch (e) {
    alert(e.message || '删除失败');
    return;
  }
  await refreshUserList();
}

// md 渲染（轻量：代码块 + 行内 code + 粗体）
function md(text) {
  let s = esc(text);
  s = s.replace(/```([\s\S]*?)```/g, (_, code) => '<pre>' + code.replace(/^\n/, '').replace(/\n$/, '') + '</pre>');
  s = s.replace(/`([^`\n]+)`/g, '<code>$1</code>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  return s;
}

async function init() {
  // ===== 登录门禁 =====
  // 没登录 → 显示登录页，不加载任何数据（后端也会 401，双保险）
  try {
    const me = await api('api/me');
    if (!me.user) {
      document.getElementById('loginPage').hidden = false;
      document.querySelector('.app').style.display = 'none';
      document.getElementById('loginUser').focus();
      return;
    }
    ME = me.user;
    IS_ADMIN = !!ME.is_admin;
    document.getElementById('userName').textContent = ME.username;
    document.getElementById('udRole').textContent = IS_ADMIN ? '管理员' : '普通用户';
    document.getElementById('udManage').hidden = !IS_ADMIN;
  } catch (e) {
    document.getElementById('loginPage').hidden = false;
    document.querySelector('.app').style.display = 'none';
    return;
  }
  try {
    REPOS = await api('api/repos');
  } catch (e) {
    document.getElementById('msgsInner').innerHTML =
      '<div class="msg"><div class="err">加载仓库失败：' + esc(e.message) +
      '<br>如果没带 token，请在地址后加 ?token=你的token</div></div>';
    return;
  }
  const sel = document.getElementById('repoSel');
  if (!REPOS.length) {
    sel.innerHTML = '<option>没有可用仓库</option>';
    return;
  }
  // URL 参数：?repo=xxx&branch=yyy —— 直接跳到指定的仓库和分支。
  // 优先级：URL repo > localStorage 里上次用的仓库 > 第一个仓库。
  const params = new URLSearchParams(location.search);
  const urlRepo = params.get('repo');
  const urlBranch = (params.get('branch') || '').trim();
  const saved = localStorage.getItem('gitchat_repo');
  REPO = (urlRepo && REPOS.find(r => r.id === urlRepo)?.id)
       || (saved && REPOS.find(r => r.id === saved)?.id)
       || REPOS[0].id;
  sel.innerHTML = REPOS.map(r => `<option value="${esc(r.id)}"${r.id === REPO ? ' selected' : ''}>${esc(r.display || r.id)}</option>`).join('');
  // URL 指定的分支 —— 优先级最高，会被存进会话和用户偏好（用户拍板：2.存）
  if (urlBranch) {
    CUR_BRANCH = urlBranch;
    try {
      await fetch(BASE + 'api/user-prefs/branch', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-GitChat-Token': TOKEN},
        body: JSON.stringify({branch: urlBranch, repo: REPO})
      });
    } catch (e) { /* 存不进去也照样跳过去 */ }
  }
  await onRepoChange(REPO);
}

async function onRepoChange(id) {
  REPO = id;
  localStorage.setItem('gitchat_repo', id);
  const m = REPOS.find(r => r.id === id) || {};
  document.getElementById('repoMeta').textContent = m.description || '';
  // 换仓 → 分支重来（分支是跟着仓库走的）
  // 但如果 URL 刚指定了分支，那个分支优先。
  const urlBranch = (new URLSearchParams(location.search).get('branch') || '').trim();
  if (!urlBranch) CUR_BRANCH = '';
  BRANCHES = [];
  await loadRepoInfo(id);
  await loadSessions();
  showWelcome();
}

// ===== 空状态引导卡 =====
// 新对话时中间那一片空白（370px+ 满屏）本来什么都没 —— 放张引导卡，
// 顺便把「广场」这个入口推到第一次用的人眼前。
function showWelcome() {
  const inner = document.getElementById('msgsInner');
  if (!inner) return;
  if (inner.querySelector('.welcome')) return;      // 已经有了就不重复画
  if (inner.innerHTML.trim() !== '') return;        // 有消息就不画
  inner.innerHTML = `<div class="welcome">
    <div class="w-title">代码考古</div>
    <div class="w-sub">问一个关于这个仓库「怎么变成今天这样的」的问题</div>
    <div class="w-eg">
      <button class="w-chip" onclick="askExample('这个仓库最早是怎么搭起来的？')">这个仓库最早是怎么搭起来的？</button>
      <button class="w-chip" onclick="askExample('核心功能是哪几个提交引入的？')">核心功能是哪几个提交引入的？</button>
      <button class="w-chip" onclick="askExample('哪些文件改动最频繁？')">哪些文件改动最频繁？</button>
    </div>
    <div class="w-foot">
      <button class="w-link" onclick="openExplore()">✦ 去广场看看别人分享的</button>
    </div>
  </div>`;
}

// 示例问题 → 填进输入框并发送
function askExample(q) {
  const box = document.getElementById('q');
  box.value = q;
  send();
}

// ---- 分支选择（右栏） ----
// 当前选中的分支（会话级，后端存着 —— 换会话会带回来）
let CUR_BRANCH = '';
let BRANCHES = [];
// 统计时间窗（2026-12-30 加）。空 = 不限时间（但仍受扫描上限约束）。
// 存的是 git 的 --since 表达式（"1 year ago" 之类）。
// **每个仓库各存一份** —— 切仓库时别把上一个仓库的窗口带过来。
let SINCE = '';
let SINCE_BY_REPO = {};

// 拉分支列表。q 非空 → 搜索（子串匹配，含 upstream/*）。
async function loadBranches(repo, q) {
  const url = BASE + 'api/branches?repo=' + encodeURIComponent(repo)
            + (q ? '&q=' + encodeURIComponent(q) : '');
  const r = await fetch(url, {headers: {'X-GitChat-Token': TOKEN}});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status);
  return d.branches || [];
}

// 换分支：存到会话 + 用户偏好 → 重载右栏（统计按新分支重算）
// 两处都存：会话内记住（sessions.branch），跨会话也带出来（user_prefs）。
async function setBranch(branch) {
  CUR_BRANCH = branch || '';
  if (SID) {
    try {
      await fetch(BASE + 'api/sessions/' + encodeURIComponent(SID) + '/branch', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-GitChat-Token': TOKEN},
        body: JSON.stringify({branch: CUR_BRANCH, repo: REPO})
      });
    } catch (e) { /* 存不进去不阻塞显示 */ }
  }
  // 用户级偏好（跨会话带出）—— 失败也不阻塞
  try {
    await fetch(BASE + 'api/user-prefs/branch', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-GitChat-Token': TOKEN},
      body: JSON.stringify({branch: CUR_BRANCH, repo: REPO})
    });
  } catch (e) { /* 同上 */ }
  await loadRepoInfo(REPO);
}

// 读用户级偏好（这个仓库上次选的分支）。失败返回空串。
async function loadUserPrefBranch(repo) {
  try {
    const r = await fetch(BASE + 'api/user-prefs/branch?repo=' + encodeURIComponent(repo),
                          {headers: {'X-GitChat-Token': TOKEN}});
    const d = await r.json();
    return (d && d.branch) || '';
  } catch (e) { return ''; }
}

// 手动刷新：清掉这个仓库这份 ref 的缓存 → 重算
async function refreshRepoInfo() {
  const btn = document.getElementById('btnRefresh');
  if (btn) { btn.disabled = true; btn.classList.add('spinning'); }
  try {
    await fetch(BASE + 'api/cache', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-GitChat-Token': TOKEN},
      body: JSON.stringify({repo: REPO, ref: CUR_BRANCH, since: SINCE})
    });
  } catch (e) { /* 清缓存失败也照样重算 */ }
  await loadRepoInfo(REPO);
  if (btn) { btn.disabled = false; btn.classList.remove('spinning'); }
}

// 分支下拉框 + 刷新按钮
function branchBarHtml(current) {
  const opts = BRANCHES.map(b =>
    `<option value="${esc(b)}"${b === current ? ' selected' : ''}>${esc(b)}</option>`
  ).join('');
  // 明确告诉用户：这个分支只是**分析目标**，不改硬盘上仓库的当前分支。
  // 用户分不清"分析分支"和"仓库当前分支"的时候，会以为切换会动到工作区。
  return `<div class="branch-bar">
    <select id="branchSel" onchange="setBranch(this.value)" title="选择要分析的分支（只读，不改仓库工作区）">
      ${opts || '<option value="">（加载中…）</option>'}
    </select>
    <button class="icon-btn" id="btnRefresh" onclick="refreshRepoInfo()" title="清缓存并重新统计" aria-label="刷新">
      <i>⟳</i>
    </button>
    <div class="branch-note">只读分析目标 · 不改硬盘上的分支</div>
  </div>`;
}

// 统计时间窗选项（2026-12-30 加）。
// 值是 git 的 --since 表达式；空 = 不限时间。
// **「全量」不是真的全量** —— 后端还有扫描上限（20000 个提交），
// 界面上会说明实际算了多少。
const SINCE_OPTIONS = [
  {v: '', label: '全量'},
  {v: '1 year ago', label: '近 1 年'},
  {v: '6 months ago', label: '近 6 月'},
  {v: '3 months ago', label: '近 3 月'},
  {v: '1 month ago', label: '近 1 月'},
];

function sinceBarHtml(current) {
  const opts = SINCE_OPTIONS.map(o =>
    `<option value="${esc(o.v)}"${o.v === current ? ' selected' : ''}>${esc(o.label)}</option>`
  ).join('');
  return `<div class="since-bar">
    <span class="since-label">统计范围</span>
    <select id="sinceSel" onchange="setSince(this.value)" title="热点文件和贡献者统计的时间范围">
      ${opts}
    </select>
  </div>`;
}

// 换时间窗 → 重新拉统计（缓存键含时间窗，不会串）
async function setSince(v) {
  SINCE = v || '';
  if (REPO) SINCE_BY_REPO[REPO] = SINCE;
  if (REPO) await loadRepoInfo(REPO);
}

async function loadRepoInfo(id) {
  const box = document.getElementById('sideRightBody');
  box.innerHTML = '<div class="empty-hint"><span class="spinner"></span> 读取仓库…</div>';
  try {
    // 分支还没定 → 先问后端：这个仓库上次选的是哪个分支（用户偏好）。
    // 没有就用仓库默认分支（origin/HEAD）——跟后端 _resolve_branch 同一套优先级。
    if (!CUR_BRANCH) {
      const pref = await loadUserPrefBranch(id);
      if (pref) CUR_BRANCH = pref;
    }
    // 分支列表和统计并行拉 —— 两个都要等，不如一起
    // 切仓库 → 换回那个仓库自己的时间窗
    SINCE = SINCE_BY_REPO[id] || '';
    const sinceQ = SINCE ? '&since=' + encodeURIComponent(SINCE) : '';
    const [infoR, brR] = await Promise.all([
      fetch(BASE + 'api/repo-info?repo=' + encodeURIComponent(id)
            + (CUR_BRANCH ? '&ref=' + encodeURIComponent(CUR_BRANCH) : '')
            + sinceQ, {
        headers: {'X-GitChat-Token': TOKEN}
      }),
      loadBranches(id, '').catch(() => [])
    ]);
    const d = await infoR.json();
    if (!infoR.ok) throw new Error(d.error || 'HTTP ' + infoR.status);
    BRANCHES = brR;

    // 还是没有 → 用仓库默认分支兜底（origin/HEAD）。
    // 注意：**不要**在这里 reload —— 当前这份统计就是 HEAD 的，等价。
    if (!CUR_BRANCH && d.current_branch) {
      CUR_BRANCH = d.current_branch;
      // 存进会话和用户偏好 —— 下次开新会话还带着（用户拍板：1.做 / 2.存）
      if (SID) {
        try {
          await fetch(BASE + 'api/sessions/' + encodeURIComponent(SID) + '/branch', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-GitChat-Token': TOKEN},
            body: JSON.stringify({branch: CUR_BRANCH, repo: REPO})
          });
        } catch (e) { /* 忽略 */ }
      }
      try {
        await fetch(BASE + 'api/user-prefs/branch', {
          method: 'POST',
          headers: {'Content-Type': 'application/json', 'X-GitChat-Token': TOKEN},
          body: JSON.stringify({branch: CUR_BRANCH, repo: REPO})
        });
      } catch (e) { /* 忽略 */ }
    }

    let h = '';
    if (d.shallow) {
      h += `<div class="warn">浅克隆仓库 —— 历史有边界，${esc(d.first_commit_date || '')} 之前的提交看不到。</div>`;
    }
    // 分支选择器（放在最上面 —— 这是控制下面所有统计的开关）
    h += '<div class="card"><h4>分析分支</h4>';
    h += branchBarHtml(CUR_BRANCH);
    // 时间窗选择器 —— 热点榜和贡献者榜都受它控制（2026-12-30 加）
    h += sinceBarHtml(SINCE);
    h += `<div class="cache-note${d.cached ? '' : ' fresh'}" id="cacheNote">
            <span class="dot-c"></span>${d.cached ? '缓存数据（点 ⟳ 重算）' : '刚刚重新统计'}</div>`;
    h += '</div>';
    // 概况卡是**整个仓库**的事实（不受时间窗影响）—— 得说清楚，
    // 否则跟下面按窗口统计的热点榜放一起会看串。
    h += '<div class="card"><h4>仓库概况 <span class="n">全量 · 不受统计范围影响</span></h4>';
    h += kv('提交数', d.commit_count);
    h += kv('时间跨度', (d.first_commit_date || '?') + ' → ' + (d.last_commit_date || '?'));
    h += kv('贡献者', d.author_count);
    h += kv('HEAD', d.head_short || '');
    h += '</div>';
    if ((d.hotspots || []).length) {
      // **口径必须写在脸上**（2026-12-30 改）。
      // 原来标题写「改动最频繁」、排序按 churn、小字显示 changes 次 ——
      // 三套口径混在一张榜上，看的人根本不知道在排什么。
      // 现在：标题说明按什么排，小字两个数各标清楚，横条长度跟排序键一致。
      const win = d.scan_window || {};
      const winBits = [];
      if (win.scanned_commits) winBits.push(`${win.scanned_commits} 个提交`);
      if (win.from && win.to) winBits.push(`${win.from} → ${win.to}`);
      h += '<div class="card"><h4>热点文件 <span class="n">按改动次数排</span></h4>';
      if (winBits.length) {
        // **必须说清扫了多少个提交** —— 只给日期区间会误导：
        // 提交不是均匀分布的，「2026-11-07 → 2026-12-07」看着像一个月，
        // 实际是 20000 个提交挤在那个区间里（这仓库 2026-12 才密集）。
        //
        // **选了时间窗要说清楚是哪个窗**（2026-12-30）：
        // 用户选了「近 1 年」，但这个窗里有 83152 个提交 > 上限 20000，
        // 还是被截断了 —— 不说就等于骗人。
        let scope = `统计范围：${esc(winBits.join(' · '))}`;
        const sel = SINCE_OPTIONS.find(o => o.v === (win.since || ''));
        if (win.since && sel) scope += `（${esc(sel.label)}）`;
        if (d.truncated) {
          scope += `。该分支共 ${win.total_commits || '?'} 个提交` +
                   (win.since
                     ? `，所选时间窗内有 ${win.total_in_window || '?'} 个提交，`
                     : '，') +
                   `超出扫描上限 ${win.limit || '?'}，只算了最近 ${win.limit || '?'} 个。`;
        } else {
          scope += '。';
        }
        h += `<div class="scope-note">${scope}</div>`;
      }
      const mx = d.hotspots[0].changes || 1;
      for (const f of d.hotspots) {
        h += `<div class="hot"><span class="p" title="${esc(f.path)}">${esc(f.path)}</span>` +
             `<span class="n" title="改动 ${f.changes} 次，累计增删 ${f.churn} 行">${f.changes}次` +
             `<span class="c">· ${f.churn}行</span></span></div>`;
        h += `<div class="bar"><i style="width:${Math.round((f.changes || 0) / mx * 100)}%"></i></div>`;
      }
      h += '</div>';
    }
    if ((d.authors || []).length) {
      h += '<div class="card"><h4>贡献者 <span class="n">按提交数</span></h4>';
      for (const a of d.authors.slice(0, 10)) {
        h += `<div class="hot"><span class="p" title="${esc(a.author)}">${esc(a.author)}</span><span class="n">${a.commits}</span></div>`;
      }
      h += '</div>';
    }
    box.innerHTML = h;
  } catch (e) {
    box.innerHTML = '<div class="err">' + esc(e.message) + '</div>';
  }
}

function kv(k, v) {
  return `<div class="kv"><span class="k">${esc(k)}</span><span class="v" title="${esc(v)}">${esc(v)}</span></div>`;
}

async function loadSessions() {
  // 广场/我的分享视图下，左栏那个容器装的是分享列表 —— 别把它冲掉
  if (SIDE_VIEW && SIDE_VIEW !== 'sessions') return;
  try {
    const d = await api('api/sessions');
    SESSIONS = d.sessions || [];
  } catch (e) { SESSIONS = []; }
  const box = document.getElementById('sessList');
  if (!SESSIONS.length) {
    box.innerHTML = '<div class="empty-hint">还没有会话<br>点右上「新对话」开始</div>';
    return;
  }
  box.innerHTML = SESSIONS.map(s => `
    <div class="sess-item${s.id === SID ? ' active' : ''}" data-sid="${esc(s.id)}" onclick="switchSession('${esc(s.id)}')">
      <div class="t">
        <div>${esc(s.title || '新对话')}${
          (IS_ADMIN && s.user_id !== ME.id)
            ? `<span class="owner-badge${s.user_id===0?' legacy':''}">${esc(s.owner_label||'未归属')}</span>`
            : ''}</div>
        <div class="m"><span>${s.msg_count || 0} 条</span>${s.book ? '<span>' + esc(s.book) + '</span>' : ''}</div>
      </div>
      <div class="ops">
        <button onclick="renameInline(event,'${esc(s.id)}')" title="重命名" aria-label="重命名">✎</button>
        <button onclick="delSession(event,'${esc(s.id)}')" title="删除" aria-label="删除">🗑</button>
      </div>
    </div>`).join('');
}

// 会话改名 —— 跟 rag-on-book 的 renameInline 一致（prompt 改标题）
async function renameInline(ev, sid) {
  ev.stopPropagation();
  const item = ev.target.closest('.sess-item');
  const titleEl = item.querySelector('.t > div');
  const old = titleEl.textContent;
  const neu = prompt('新标题：', old);
  if (neu === null || neu.trim() === '' || neu === old) return;
  const t = neu.trim().slice(0, 80);
  await api('api/sessions/' + sid + '/rename', {method: 'POST', body: {title: t}});
  if (sid === SID) document.getElementById('sessTitle').textContent = t;
  await loadSessions();
}

// 删除会话
async function delSession(ev, sid) {
  ev.stopPropagation();
  if (!confirm('删除这个会话？')) return;
  await api('api/session/' + sid, {method: 'DELETE'});
  if (sid === SID) {
    SID = null;
    document.getElementById('msgsInner').innerHTML = '';
    document.getElementById('sessTitle').textContent = '新对话';
    showWelcome();
  }
  await loadSessions();
}

async function newSession() {
  try {
    const d = await api('api/sessions', {method: 'POST', body: {repo: REPO}});
    SID = d.session_id;
    document.getElementById('msgsInner').innerHTML = '';
    showWelcome();
    document.getElementById('sessTitle').textContent = '新对话';
    // 新会话 → 分支重置。loadRepoInfo 会按优先级补上：
    //   用户偏好（这个仓库上次选的）→ 仓库默认分支。
    CUR_BRANCH = '';
    await loadSessions();
    if (REPO) await loadRepoInfo(REPO);
  } catch (e) { alert(e.message); }
}

async function switchSession(id) {
  try {
    const d = await api('api/session/' + id);
    SID = id;
    document.getElementById('sessTitle').textContent = d.title || '新对话';
    // 先填收藏状态，再渲染 —— 顺序反了的话星标会渲染成未收藏。
    FAVORITES.clear();
    for (const id2 of (d.favorite_ids || [])) FAVORITES.add(Number(id2));
    const inner = document.getElementById('msgsInner');
    inner.innerHTML = (d.messages || []).map(m => renderMsg(m)).join('');
    const box = document.getElementById('msgs');
    box.scrollTop = box.scrollHeight;
    // 换会话 → 换分支。这个会话没记分支（老会话/别的用户的）→
    // 留空让 loadRepoInfo 用用户偏好兜底。
    CUR_BRANCH = d.branch || '';
    await loadSessions();
    if (REPO) await loadRepoInfo(REPO);
    closeSidebar();   // 手机上选完会话要把抽屉收起来，否则挡住对话
  } catch (e) { alert(e.message); }
}

function renderMsg(m) {
  const isUser = m.role === 'user';
  const raw = String(m.content || '');
  return `<div class="msg ${isUser ? 'user' : 'assistant'}" data-raw="${esc(raw)}" data-mid="${esc(m.id || '')}">
    <div class="content">
      <div class="who">${isUser ? '我' : 'GitChat'}</div>
      <div class="bubble">${md(raw)}</div>
      ${isUser ? '' : buildActions(raw, m.id)}
      ${evidenceHtml(m.hits || [])}
    </div>
  </div>`;
}

// 证据卡片：默认只显示前 6 张，其余折叠成「展开 N 条」。
// 手机上一次甩 30 多张卡片会把真正的回答顶到屏幕外（实测 34 张）。
const EV_VISIBLE = 6;

function evidenceHtml(hits) {
  if (!hits.length) return '';
  const shown = hits.slice(0, EV_VISIBLE);
  let h = '<div class="evidence">' + shown.map(x =>
    `<div class="ev ${esc(x.kind || '')}"><span class="k">${esc(x.kind || '')}</span>` +
    `<span class="ti">${esc(x.title || '')}</span>` +
    (x.meta ? `<span class="me">${esc(x.meta)}</span>` : '') +
    (x.detail ? `<span class="detail">${esc(x.detail)}</span>` : '') +
    '</div>').join('');
  if (hits.length > EV_VISIBLE) {
    const rest = hits.slice(EV_VISIBLE).map(x =>
      `<div class="ev ${esc(x.kind || '')}"><span class="k">${esc(x.kind || '')}</span>` +
      `<span class="ti">${esc(x.title || '')}</span>` +
      (x.meta ? `<span class="me">${esc(x.meta)}</span>` : '') +
      (x.detail ? `<span class="detail">${esc(x.detail)}</span>` : '') +
      '</div>').join('');
    h += `<div class="ev-more" onclick="this.nextElementSibling.style.display='flex';this.remove()">` +
         `展开其余 ${hits.length - EV_VISIBLE} 条证据 ↓</div>`;
    h += `<div class="ev-rest" style="display:none">${rest}</div>`;
  }
  return h + '</div>';
}

function onKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
}

// ── 进度 + 停止（2026-12-27）────────────────────────────────────────
// task_id 前端生成 —— /api/ask 是阻塞的，响应回来之前拿不到任何 id，
// 就没法拉进度、也没法喊停。自己在发请求那一刻就知道最省事。
let CURRENT_TASK = null;
let PROGRESS_TIMER = null;

function newTaskId() {
  return 'r' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
}

function showProgress(taskId) {
  const inner = document.getElementById('msgsInner');
  inner.insertAdjacentHTML('beforeend',
    `<div class="msg" id="progressBox">
       <div class="who">GitChat</div>
       <div class="prog-card">
         <div class="prog-head">
           <span class="spinner"></span>
           <span id="progAction">正在分析仓库…</span>
           <span class="spacer"></span>
           <span class="prog-time" id="progTime">0s</span>
         </div>
         <div class="prog-stats" id="progStats">第 0 轮 · 0 次工具调用</div>
         <button class="btn stop-btn" onclick="stopRun()">停止</button>
       </div>
     </div>`);
  const box = document.getElementById('msgs');
  box.scrollTop = box.scrollHeight;
  PROGRESS_TIMER = setInterval(() => pollProgress(taskId), 1500);
}

async function pollProgress(taskId) {
  try {
    const d = await api('api/progress');
    const task = (d.tasks || []).find(t => t.task_id === taskId);
    if (!task) return;   // 任务已结束（后端把它摘掉了）—— 不用管，等 ask 返回
    const p = task.progress || {};
    const act = document.getElementById('progAction');
    const st = document.getElementById('progStats');
    const tm = document.getElementById('progTime');
    if (act && p.current_action) act.textContent = p.current_action;
    if (st) st.textContent = `第 ${p.turn || 0} 轮 · ${p.tool_calls || 0} 次工具调用`;
    if (tm) tm.textContent = Math.round(task.elapsed_s || 0) + 's';
  } catch (e) {
    // 轮询失败不打扰用户，但**要留痕** —— 之前这里静默吞掉了一个
    // ReferenceError（run.progress 改名没改全），进度卡看着像"不更新"。
    console.warn('[gitchat] 进度轮询失败:', e && e.message ? e.message : e);
  }
}

function clearProgress() {
  if (PROGRESS_TIMER) { clearInterval(PROGRESS_TIMER); PROGRESS_TIMER = null; }
  const box = document.getElementById('progressBox');
  if (box) box.outerHTML = '';
  CURRENT_TASK = null;
}

async function stopRun() {
  if (!CURRENT_TASK) return;
  const btn = document.querySelector('.stop-btn');
  if (btn) { btn.disabled = true; btn.textContent = '停止中…'; }
  try {
    await api('api/stop', {method: 'POST', body: {task_id: CURRENT_TASK}});
    const act = document.getElementById('progAction');
    if (act) act.textContent = '正在停止…';
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = '停止'; }
  }
}

async function send() {
  const q = document.getElementById('q');
  const text = q.value.trim();
  if (!text) return;
  const btn = document.getElementById('btn');
  btn.disabled = true;
  q.value = '';
  const inner = document.getElementById('msgsInner');
  const box = document.getElementById('msgs');
  inner.insertAdjacentHTML('beforeend',
    `<div class="msg user" data-raw="${esc(text)}"><div class="content">` +
    `<div class="who">我</div><div class="bubble">${md(text)}</div></div></div>`);
  CURRENT_TASK = newTaskId();
  showProgress(CURRENT_TASK);
  box.scrollTop = box.scrollHeight;
  try {
    const d = await api('api/ask', {method: 'POST', body: {
      query: text, session_id: SID, repo: REPO, task_id: CURRENT_TASK,
      // 联网搜索开关 —— 本次请求生效
      web_search: document.getElementById('webSearch').checked,
      // 当前分析分支（右栏选的）—— 本次请求生效
      branch: CUR_BRANCH,
    }});
    SID = d.session_id;
    // 模型自己 checkout 了 → 分支变了，同步到右栏下拉框。
    // 不同步的话，界面显示的还是旧分支，但下一句问的却是新分支 —— 对不上。
    if (d.branch && d.branch !== CUR_BRANCH) {
      CUR_BRANCH = d.branch;
      const sel = document.getElementById('branchSel');
      if (sel) sel.value = CUR_BRANCH;
      if (REPO) loadRepoInfo(REPO);   // 统计按新分支重算
    }
    const ev = evidenceHtml(d.evidence || []);
    const stats = d.agent_stats || {};
    clearProgress();
    const stopped = stats.exit_reason === 'stopped_by_user';
    const ans = stopped ? '（已被你停止）' : (d.answer || '');
    inner.insertAdjacentHTML('beforeend',
      `<div class="msg assistant" data-raw="${esc(ans)}" data-mid="${esc(d.answer_message_id || '')}"><div class="content">` +
      `<div class="who">GitChat</div><div class="bubble">${md(ans)}</div>` +
      `${buildActions(ans, d.answer_message_id)}${ev}` +
      `<div class="hint"><span>${stats.tool_calls || 0} 次工具调用 · ${d.llm_ms || 0}ms</span></div>` +
      `</div></div>`);
    document.getElementById('sessTitle').textContent = text.slice(0, 24);
    await loadSessions();
  } catch (e) {
    clearProgress();
    inner.insertAdjacentHTML('beforeend',
      `<div class="msg assistant"><div class="content"><div class="who">GitChat</div>` +
      `<div class="err">${esc(e.message)}</div></div></div>`);
  } finally {
    btn.disabled = false;
    box.scrollTop = box.scrollHeight;
  }
}

// 点☆收藏/取消收藏 —— 服务端是 toggle，前端只管把返回的状态画出来。
async function toggleFav(btn) {
  const mid = Number(btn.dataset.mid);
  if (!mid) { alert('这条消息没法收藏（缺少消息 id）'); return; }
  btn.disabled = true;
  try {
    const d = await api('api/favorite', {method: 'POST', body: {message_id: mid}});
    const on = !!d.favorited;
    if (on) FAVORITES.add(mid); else FAVORITES.delete(mid);
    // 同一会话里可能有同一条消息的多个 DOM 副本（刷新/切换）→ 全部同步
    for (const b of document.querySelectorAll(`.act.fav[data-mid="${mid}"]`)) {
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.title = on ? '取消收藏' : '收藏';
      b.setAttribute('aria-label', on ? '取消收藏' : '收藏');
    }
  } catch (e) {
    alert(e.message || '收藏失败');
  } finally {
    btn.disabled = false;
  }
}

// ===== 回答工具条（复制 / 分享）=====
// 跟 rag-on-book 的 .msg .acts 同一套：29px 方按钮，SVG 图标。
const ICON_COPY = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11.5" height="11.5" rx="2.6"/><path d="M5.6 15H5a1.5 1.5 0 0 1-1.5-1.5V5A1.5 1.5 0 0 1 5 3.5h8.5A1.5 1.5 0 0 1 15 5v.5"/></svg>';
const ICON_OK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.6l4.6 4.5L19 7.4"/></svg>';
const ICON_FAIL = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7l10 10M17 7L7 17"/></svg>';
const ICON_SHARE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="17.6" cy="5.6" r="2.5"/><circle cx="6.4" cy="12" r="2.5"/><circle cx="17.6" cy="18.4" r="2.5"/><path d="M8.7 10.8l6.6-3.9M8.7 13.2l6.6 3.9"/></svg>';
// 收藏：空心☆ / 实心★ —— 同一个图标换 fill，视觉上就是"未收藏/已收藏"
const ICON_STAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.6 9.7l5.8-.8z"/></svg>';

// 收藏状态：message_id → 是否已收藏。
// 从服务端拿（会话接口返回 favorite_ids），渲染时查这张表。
const FAVORITES = new Set();

function buildActions(text, msgId) {
  if (isTransient(text)) return '';
  const on = msgId != null && FAVORITES.has(Number(msgId));
  const star = msgId == null ? '' :
    `<button class="act fav${on ? ' on' : ''}" type="button" data-act="fav" data-mid="${esc(msgId)}"
             title="${on ? '取消收藏' : '收藏'}" aria-label="${on ? '取消收藏' : '收藏'}"
             aria-pressed="${on ? 'true' : 'false'}">${ICON_STAR}</button>`;
  return `<div class="acts"><button class="act" type="button" data-act="copy" title="复制" aria-label="复制">${ICON_COPY}</button>${star}<button class="act" type="button" data-act="share" title="分享" aria-label="分享">${ICON_SHARE}</button></div>`;
}

// 占位/报错类消息不是"回答"，不该出现工具条
function isTransient(t) { return /^(正在|⚠️|⏳|\(已被你停止\))/.test((t || '').trim()); }

// 公网走的是 http:// —— 非安全上下文里 navigator.clipboard 是 undefined
// （手机浏览器尤其如此），所以必须有 execCommand 兜底，否则按钮点了没反应。
function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).then(() => true).catch(() => legacyCopy(text));
  }
  return Promise.resolve(legacyCopy(text));
}

function legacyCopy(text) {
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;';
    document.body.appendChild(ta);
    ta.select();
    ta.setSelectionRange(0, ta.value.length);   // iOS 必须显式 setSelectionRange
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok;
  } catch (e) { return false; }
}

function doCopyBtn(btn, text) {
  copyText(text).then(ok => {
    clearTimeout(btn._reset);
    btn.classList.toggle('ok', ok);
    btn.classList.toggle('fail', !ok);
    btn.innerHTML = ok ? ICON_OK : ICON_FAIL;
    btn.title = ok ? '已复制' : '复制失败';
    btn._reset = setTimeout(() => {
      btn.classList.remove('ok', 'fail');
      btn.innerHTML = ICON_COPY;
      btn.title = '复制';
    }, 1400);
  });
}

// ===== 我的分享 / 广场 =====
// 「我的分享」= 我创建过的分享，可取消。
// 「广场」= 别人分享的好内容，只读。
// 两个都渲染在**左栏**（列表容器 #sessList），跟会话列表同构。
// SHARE_MODE 决定要不要显示作者、要不要给撤销按钮。

let SHARE_MODE = 'mine';

// 左栏里的分享行 —— 侧栏只有 240px，整行可点打开，
// 取消分享做成 hover 才出现的小 ×（跟会话行的 ✎/🗑 一个套路）。
function shareRowHtml(s, canRevoke) {
  const when = s.created_at ? new Date(s.created_at * 1000).toLocaleString('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit'
  }) : '';
  const label = s.label || s.book || '';
  const author = (SHARE_MODE === 'explore') ? (s.author_label || '未归属') : '';
  const meta = [label, author, when].filter(Boolean)
    .map(x => `<span>${esc(x)}</span>`).join('');
  return `<div class="sess-item sh-row${s.revoked ? ' revoked' : ''}"
              onclick="openSharePage('${esc(s.token)}')" title="打开分享">
    <div class="t">
      <div>${esc(s.title || '未命名分享')}${s.revoked ? '<span class="owner-badge legacy">已取消</span>' : ''}</div>
      <div class="m">${meta}</div>
    </div>
    ${canRevoke && !s.revoked
      ? `<div class="ops">
           <button onclick="event.stopPropagation();revokeShare('${esc(s.token)}', this)"
                   title="取消分享" aria-label="取消分享">✕</button>
         </div>`
      : ''}
  </div>`;
}

function openMyShares() {
  closeUserMenu();
  switchView('mine');
  openSidebarIfNarrow();
}

function openMyFavorites() {
  closeUserMenu();
  switchView('favorites');
  openSidebarIfNarrow();
}

function openExplore() {
  closeUserMenu();
  switchView('explore');
  openSidebarIfNarrow();
}

// 窄屏（≤820）左栏是抽屉 —— 切了视图得把抽屉拉开，否则用户点了没反应。
function openSidebarIfNarrow() {
  if (window.matchMedia('(max-width:820px)').matches) {
    document.getElementById('sideLeft').classList.add('open');
    document.getElementById('scrim').classList.add('open');
  }
}

// ===== 左栏视图切换：会话 / 广场 / 我的分享 / 我的收藏 =====
// 四种视图共用左栏那一个列表容器（#sessList）——
// 广场、我的分享、我的收藏都是列表型内容，跟会话列表同构。
let SIDE_VIEW = 'sessions';

const SIDE_TITLES = {
  sessions: '会话',
  explore: '广场',
  mine: '我的分享',
  favorites: '我的收藏',
};

async function switchView(view) {
  SIDE_VIEW = view;
  // 导航项高亮（「我的收藏」不在导航里 —— 它从账号菜单进，不占左栏 tab 位）
  for (const b of document.querySelectorAll('#sideNav .nav-item')) {
    b.classList.toggle('active', b.dataset.view === view);
  }
  // 左栏标题跟着变
  const head = document.querySelector('.side-left .side-head h3');
  if (head) head.textContent = SIDE_TITLES[view] || '';
  const box = document.getElementById('sessList');
  if (view === 'sessions') {
    await loadSessions();
    return;
  }
  box.innerHTML = '<div class="empty-hint"><span class="spinner"></span> 加载中…</div>';
  try {
    if (view === 'favorites') { await loadFavorites(box); return; }
    SHARE_MODE = view;           // 'explore' | 'mine'
    const d = await api(view === 'mine' ? 'api/shares/mine' : 'api/shares/explore');
    const list = d.shares || [];
    if (!list.length) {
      box.innerHTML = `<div class="empty-hint">${view === 'mine'
        ? '你还没分享过对话<br>在回答右边点分享图标试试'
        : '广场还是空的<br>等别人分享吧'}</div>`;
      return;
    }
    box.innerHTML = list.map(s => shareRowHtml(s, view === 'mine')).join('');
  } catch (e) {
    box.innerHTML = '<div class="err">' + esc(e.message) + '</div>';
  }
}

// 「我的收藏」列表 —— 跟分享列表同构（标题 + 摘要 + 仓库 + 时间）。
async function loadFavorites(box) {
  const d = await api('api/favorites');
  const list = d.favorites || [];
  if (!list.length) {
    box.innerHTML = '<div class="empty-hint">还没收藏过<br>在回答右边点 ☆ 试试</div>';
    return;
  }
  box.innerHTML = list.map(favoriteRowHtml).join('');
}

function favoriteRowHtml(f) {
  const when = f.fav_at ? new Date(f.fav_at * 1000).toLocaleString('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit'
  }) : '';
  const meta = [f.session_title || '未命名会话', f.label || '', when]
    .filter(Boolean).map(x => `<span>${esc(x)}</span>`).join('');
  const excerpt = (f.excerpt || '').replace(/\s+/g, ' ').trim();
  return `<div class="sess-item sh-row" data-mid="${esc(f.message_id)}"
              onclick="jumpToFavorite('${esc(f.session_id)}', ${esc(f.message_id)})"
              title="跳到这条回答">
    <div class="t">
      <div>★ ${esc(excerpt.slice(0, 40) || '（空回答）')}</div>
      <div class="m">${meta}</div>
    </div>
    <div class="ops">
      <button onclick="event.stopPropagation();removeFavorite(${esc(f.message_id)}, this)"
              title="取消收藏" aria-label="取消收藏">✕</button>
    </div>
  </div>`;
}

// 点收藏 → 跳到那条回答（在原会话里，滚到它）
async function jumpToFavorite(sessionId, messageId) {
  if (!sessionId) return;
  await switchSession(sessionId);
  const el = document.querySelector(`.msg[data-mid="${messageId}"]`);
  if (el) {
    el.scrollIntoView({block: 'center'});
    // 闪一下，让用户知道跳到哪了
    el.classList.add('fav-flash');
    setTimeout(() => el.classList.remove('fav-flash'), 1400);
  }
}

// 收藏列表里直接取消收藏
async function removeFavorite(mid, btn) {
  try {
    // 用 POST + action='remove'，**不用 DELETE 带 body** ——
    // 公网代理只对 POST/PUT/PATCH 转发 body，DELETE 的 body 会被丢掉。
    await api('api/favorite', {method: 'POST', body: {message_id: mid, action: 'remove'}});
    FAVORITES.delete(Number(mid));
    btn.closest('.sess-item')?.remove();
    // 列表空了的话给个提示，别留个白框
    const box = document.getElementById('sessList');
    if (!box.querySelector('.sess-item')) {
      box.innerHTML = '<div class="empty-hint">还没收藏过<br>在回答右边点 ☆ 试试</div>';
    }
  } catch (e) {
    alert(e.message || '取消收藏失败');
  }
}

// 打开分享页 —— 新标签页，链接本身就是凭证
function openSharePage(token) {
  window.open(BASE + 's/' + token, '_blank', 'noopener');
}

// 取消分享
async function revokeShare(token, btn) {
  if (!confirm('取消分享后，这个链接立即失效（内容仍保留在本机数据库）。确定？')) return;
  if (btn) btn.disabled = true;
  try {
    await api('api/share/' + token, {method: 'DELETE'});
    // 原地把这行标成已取消，不用整个列表重载。
    // 两种行结构都要处理：左栏的 .sh-row（会话行样式）和弹窗的 .sh-item。
    const item = btn ? (btn.closest('.sh-row') || btn.closest('.sh-item')) : null;
    if (item) {
      btn.remove();
      if (item.classList.contains('sh-row')) {
        // 左栏行：标题后面加「已取消」徽章 + 整行变淡
        const title = item.querySelector('.t > div');
        if (title && !title.querySelector('.owner-badge')) {
          const t = document.createElement('span');
          t.className = 'owner-badge legacy';
          t.textContent = '已取消';
          title.appendChild(t);
        }
      } else {
        const meta = item.querySelector('.sh-m');
        if (meta && !meta.querySelector('.tag.revoked')) {
          const t = document.createElement('span');
          t.className = 'tag revoked';
          t.textContent = '已取消';
          meta.appendChild(t);
        }
      }
      item.style.opacity = '.55';
      item.classList.add('revoked');
    }
  } catch (e) {
    alert(e.message);
    if (btn) btn.disabled = false;
  }
}

// ===== 分享：手选几轮对话 =====
// 跟 rag-on-book 同一套交互：点回答右侧的分享图标 → 进入选择模式 →
// 勾选要分享的轮次 → 底部条点「分享」→ 出链接。
let picking = false;

// 把 DOM 里的消息和库里的消息按「角色 + 内容」对齐，拿到 message id。
// 为什么不在渲染时就带 id：/api/ask 的返回体里没有消息 id，
// 刚生成那条在库里有 id 但前端不知道；进选择模式时拉一次会话即可。
function alignMessageIds(msgs) {
  const nodes = Array.from(document.querySelectorAll('#msgs .msg'));
  const used = new Set();
  nodes.forEach(n => {
    const role = n.classList.contains('user') ? 'user' : 'assistant';
    const raw = n.dataset.raw || '';
    const hit = msgs.find(m => !used.has(m.id) && m.role === role && String(m.content || '') === raw);
    if (hit) { used.add(hit.id); n.dataset.mid = String(hit.id); }
  });
}

function ensureShareBar() {
  let bar = document.getElementById('shareBar');
  if (bar) return bar;
  bar = document.createElement('div');
  bar.id = 'shareBar';
  bar.className = 'share-bar';
  bar.innerHTML = `<span class="cnt" id="shareCnt">已选 0 轮</span>
    <span style="display:flex;gap:8px">
      <button class="cancel" type="button" id="shareCancel">取消</button>
      <button class="go" type="button" id="shareGo" disabled>分享</button>
    </span>`;
  document.body.appendChild(bar);
  bar.querySelector('#shareCancel').onclick = exitPickMode;
  bar.querySelector('#shareGo').onclick = submitShare;
  return bar;
}

// 一轮 = 提问 + 回答。点提问或点回答都算选这一轮，统一归到 assistant 节点上。
function turnOf(el) {
  if (el.classList.contains('assistant')) return el;
  const nx = el.nextElementSibling;
  return (nx && nx.classList.contains('assistant')) ? nx : null;
}
function pairOf(turn) {
  const pv = turn.previousElementSibling;
  return (pv && pv.classList.contains('user')) ? pv : null;
}

function addPickDot(el) {
  if (el.querySelector('.pick-dot')) return;
  const dot = document.createElement('div');
  dot.className = 'pick-dot';
  el.insertBefore(dot, el.firstChild);
}

async function enterPickMode() {
  if (!SID) { alert('先开始一段对话再分享'); return; }
  try {
    const d = await api('api/session/' + encodeURIComponent(SID));
    alignMessageIds(d.messages || []);
  } catch (e) { alert('读取会话失败：' + e.message); return; }

  let n = 0;
  document.querySelectorAll('#msgs .msg.assistant').forEach(el => {
    if (!el.dataset.mid) return;             // 占位/报错消息不在库里，不能选
    el.classList.add('pickable');
    addPickDot(el);
    const q = pairOf(el);
    if (q) { q.classList.add('pickable'); addPickDot(q); }
    n++;
  });
  if (!n) { alert('这段会话里还没有可分享的回答'); return; }
  ensureShareBar();
  picking = true;
  document.body.classList.add('picking');
  updateShareCnt();
}

function exitPickMode() {
  picking = false;
  document.body.classList.remove('picking');
  document.querySelectorAll('#msgs .msg').forEach(el => {
    el.classList.remove('pickable', 'picked');
    const d = el.querySelector('.pick-dot');
    if (d) d.remove();
  });
}

// 点提问或点回答都作用在同一个 turn 上；提问和回答一起高亮
function togglePick(el) {
  const turn = turnOf(el);
  if (!turn) return;
  const on = !turn.classList.contains('picked');
  turn.classList.toggle('picked', on);
  const q = pairOf(turn);
  if (q) q.classList.toggle('picked', on);
  updateShareCnt();
}

function pickedIds() {
  const ids = [];
  document.querySelectorAll('#msgs .msg.assistant.picked').forEach(el => {
    const q = pairOf(el);
    if (q && q.dataset.mid) ids.push(+q.dataset.mid);
    if (el.dataset.mid) ids.push(+el.dataset.mid);
  });
  return ids;
}

function updateShareCnt() {
  const n = document.querySelectorAll('#msgs .msg.assistant.picked').length;
  const cnt = document.getElementById('shareCnt');
  const go = document.getElementById('shareGo');
  if (cnt) cnt.textContent = '已选 ' + n + ' 轮';
  if (go) go.disabled = (n === 0);
}

async function submitShare() {
  const ids = pickedIds();
  if (!ids.length) return;
  const go = document.getElementById('shareGo');
  if (go) { go.disabled = true; go.textContent = '生成中…'; }
  try {
    const d = await api('api/share', {
      method: 'POST', body: {session_id: SID, message_ids: ids}
    });
    exitPickMode();
    showShareResult(location.origin + BASE + 's/' + d.token, d.created);
  } catch (e) {
    alert('分享失败：' + e.message);
  } finally {
    if (go) { go.disabled = false; go.textContent = '分享'; }
  }
}

function showShareResult(url, created) {
  const el = document.createElement('div');
  el.className = 'share-modal';
  el.innerHTML = `<div class="sm-card">
      <div class="sm-t">${created ? '分享链接已生成' : '这个选择之前分享过，还是同一个链接'}</div>
      <input class="sm-url" readonly value="${esc(url)}">
      <div class="sm-ops">
        <button class="sm-copy" type="button">复制链接</button>
        <button class="sm-close" type="button">关闭</button>
      </div>
    </div>`;
  el.querySelector('.sm-close').onclick = () => el.remove();
  el.onclick = e => { if (e.target === el) el.remove(); };
  el.querySelector('.sm-copy').onclick = () => copyText(url).then(ok => {
    const b = el.querySelector('.sm-copy');
    b.textContent = ok ? '已复制' : '复制失败';
    setTimeout(() => { b.textContent = '复制链接'; }, 1400);
  });
  document.body.appendChild(el);
  const inp = el.querySelector('.sm-url');
  inp.focus(); inp.select();
}

// 消息点击委托 —— 复制 / 分享 / 选择模式勾选
document.addEventListener('click', e => {
  const msg = e.target.closest('#msgs .msg');
  if (!msg) return;
  if (document.body.classList.contains('picking')) {
    if (msg.classList.contains('pickable')) { e.preventDefault(); togglePick(msg); }
    return;
  }
  const act = e.target.closest('.act');
  if (!act) return;
  e.preventDefault();
  if (act.dataset.act === 'share') enterPickMode();
  else if (act.dataset.act === 'fav') toggleFav(act);
  else doCopyBtn(act, msg.dataset.raw || '');
});

init();
</script>
</body>
</html>
"""

INDEX_HTML = _INDEX_HTML

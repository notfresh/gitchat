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
}
*{box-sizing:border-box}
html,body{height:100%}
body{
  margin:0; background:var(--bg); color:var(--fg);
  font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  overflow:hidden;
}
button,input,select,textarea{font:inherit;color:inherit}
button{cursor:pointer;background:none;border:none}

/* ---- 布局 ---- */
.app{display:grid;grid-template-columns:240px 1fr 300px;height:100vh}
/* 1180 以下：两列（左栏 + 主区）。右栏改成抽屉（见下面 .side-right 的规则），
   不能 display:none —— 否则手机用户完全看不到仓库速览。 */
@media(max-width:1180px){.app{grid-template-columns:210px 1fr}}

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
.brand{font-weight:650; letter-spacing:.3px; display:flex; align-items:center; gap:7px}
.brand .dot{width:8px;height:8px;border-radius:50%;background:var(--accent)}
.brand .sub{font-size:11px;color:var(--fg-faint);font-weight:400}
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
.scrim{position:fixed; inset:0; background:rgba(0,0,0,.45); z-index:34; display:none}
.scrim.open{display:block}

/* ---- 左栏 ---- */
.side-left{background:var(--surface);border-right:1px solid var(--line);display:flex;flex-direction:column;overflow:hidden}
.side-head{padding:10px 12px;border-bottom:1px solid var(--line-soft);display:flex;align-items:center;gap:8px}
.side-head h3{margin:0;font-size:12px;text-transform:uppercase;letter-spacing:.8px;color:var(--fg-faint);font-weight:600}
.side-list{flex:1;overflow-y:auto;padding:6px}
.sess-item{padding:8px 10px;border-radius:var(--radius-sm);cursor:pointer;margin-bottom:2px;border:1px solid transparent}
.sess-item:hover{background:var(--surface-2)}
.sess-item.active{background:var(--accent-soft);border-color:var(--accent-line)}
.sess-item .t{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sess-item .m{font-size:11px;color:var(--fg-faint);margin-top:2px;display:flex;gap:8px}
.empty-hint{padding:18px 12px;color:var(--fg-faint);font-size:12px;text-align:center}

/* ---- 中栏 ---- */
.main{display:flex;flex-direction:column;overflow:hidden}
/* 聊天区 —— 跟 rag-on-book 同一套节奏（padding 24 20 8，宽度上限 820） */
.chat{flex:1;overflow-y:auto;padding:24px 20px 8px;display:flex;flex-direction:column;gap:16px}
.msg{max-width:820px;width:100%;margin:0 auto}
.msg.user{align-self:flex-end}
.msg .bubble{
  padding:9px 13px; border-radius:var(--radius); white-space:pre-wrap; word-break:break-word;
  background:var(--surface); border:1px solid var(--line-soft);
}
.msg.user .bubble{background:var(--user);border-color:var(--user-line);color:var(--fg)}
.msg .who{font-size:11px;color:var(--fg-faint);margin-bottom:5px;text-transform:uppercase;letter-spacing:.6px}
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
.hint{max-width:820px;margin:7px auto 0;font-size:11px;color:var(--fg-faint);display:flex;justify-content:space-between;gap:10px}

/* 抽屉里/窄屏才出现的元素（桌面端隐藏） */
.drawer-only{display:none}

/* ---- 滚动条 —— 跟 rag-on-book 一套（细、暗、带边框） ---- */
::-webkit-scrollbar{width:9px;height:9px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:#2a313b;border-radius:5px;border:2px solid var(--bg)}
::-webkit-scrollbar-thumb:hover{background:#39424f}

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
  .side-right.open{transform:translateX(0); box-shadow:-8px 0 30px rgba(0,0,0,.5)}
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
.warn{background:var(--accent-soft);border:1px solid var(--accent-line);color:var(--accent);
  font-size:11.5px;padding:7px 9px;border-radius:var(--radius-sm);margin-bottom:12px;line-height:1.5}
.spinner{display:inline-block;width:12px;height:12px;border:2px solid var(--line);border-top-color:var(--accent);
  border-radius:50%;animation:spin .8s linear infinite;vertical-align:-1px}
@keyframes spin{to{transform:rotate(360deg)}}
.err{color:var(--danger);font-size:12px;padding:8px 0}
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
  .app{grid-template-columns:1fr; grid-template-rows:auto 1fr}
  /* 顶栏占第 1 行，主区第 2 行。
     必须显式指定 row —— .side-left 变 position:fixed 后脱离 grid 流，
     grid 会自己少算一行，主区被挤到第 2 行（上面留一大块空白）。
     rag-on-book 踩过同款坑（它的 .sidebar 用 grid-column:1 兜住）。 */
  .topbar{grid-row:1; grid-column:1}
  .main{grid-row:2; grid-column:1}
  .side-left{
    position:fixed; top:0; bottom:0; left:0; width:270px; z-index:35;
    transform:translateX(-100%); transition:transform .22s;
    box-shadow:none;
  }
  .side-left.open{transform:translateX(0); box-shadow:8px 0 30px rgba(0,0,0,.5)}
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
  .repo-select{flex:1 1 auto; min-width:0; max-width:none; padding:5px 7px; font-size:13px}
  .drawer-only{display:block}
  .btn{padding:5px 9px; font-size:12px}
  /* 消息气泡留出呼吸位 */
  .msg .bubble{padding:10px 12px}
  .ev{flex-wrap:wrap; gap:4px 8px}
  .ev .ti{flex:1 1 100%; white-space:normal; word-break:break-all}
  .ev .detail{flex:1 1 100%; white-space:normal; word-break:break-all}
  .hint span:last-child{display:none}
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
<div class="app">
  <div class="topbar">
    <button class="menu-btn" onclick="toggleSidebar()" aria-label="会话列表">☰</button>
    <div class="brand"><span class="dot"></span>GitChat<span class="sub">代码考古</span></div>
    <select class="repo-select" id="repoSel" onchange="onRepoChange(this.value)"></select>
    <span class="repo-meta" id="repoMeta"></span>
    <span class="spacer"></span>
    <span class="sess-title" id="sessTitle">新对话</span>
    <button class="btn info-btn" onclick="toggleInfo()">仓库</button>
    <button class="btn" onclick="newSession()">新对话</button>
  </div>

  <div class="side-left" id="sideLeft">
    <div class="side-head"><h3>会话</h3><span class="spacer"></span>
      <button class="btn drawer-only" onclick="toggleSidebar()" style="padding:3px 8px;font-size:12px">关闭</button>
    </div>
    <div class="side-list" id="sessList"><div class="empty-hint">加载中…</div></div>
  </div>

  <div class="main">
    <div class="chat" id="msgs"></div>
    <div class="composer">
      <div class="input-wrap">
        <div class="input-row">
          <textarea id="q" placeholder="问：这个项目是怎么演化成今天这样的？" onkeydown="onKey(event)"></textarea>
          <button class="send" id="btn" onclick="send()">发送</button>
        </div>
        <div class="hint"><span id="hintLeft"></span><span>Enter 发送 · Shift+Enter 换行</span></div>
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
const TOKEN = localStorage.getItem('gitchat_token') || new URLSearchParams(location.search).get('token') || '';
if (TOKEN) localStorage.setItem('gitchat_token', TOKEN);

let REPOS = [], REPO = null, SID = null, SESSIONS = [];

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

// md 渲染（轻量：代码块 + 行内 code + 粗体）
function md(text) {
  let s = esc(text);
  s = s.replace(/```([\s\S]*?)```/g, (_, code) => '<pre>' + code.replace(/^\n/, '').replace(/\n$/, '') + '</pre>');
  s = s.replace(/`([^`\n]+)`/g, '<code>$1</code>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  return s;
}

async function init() {
  try {
    REPOS = await api('api/repos');
  } catch (e) {
    document.getElementById('msgs').innerHTML =
      '<div class="msg"><div class="err">加载仓库失败：' + esc(e.message) +
      '<br>如果没带 token，请在地址后加 ?token=__TOKEN__</div></div>';
    return;
  }
  const sel = document.getElementById('repoSel');
  if (!REPOS.length) {
    sel.innerHTML = '<option>没有可用仓库</option>';
    return;
  }
  const urlRepo = new URLSearchParams(location.search).get('repo');
  const saved = localStorage.getItem('gitchat_repo');
  REPO = (urlRepo && REPOS.find(r => r.id === urlRepo)?.id)
       || (saved && REPOS.find(r => r.id === saved)?.id)
       || REPOS[0].id;
  sel.innerHTML = REPOS.map(r => `<option value="${esc(r.id)}"${r.id === REPO ? ' selected' : ''}>${esc(r.display || r.id)}</option>`).join('');
  await onRepoChange(REPO);
}

async function onRepoChange(id) {
  REPO = id;
  localStorage.setItem('gitchat_repo', id);
  const m = REPOS.find(r => r.id === id) || {};
  document.getElementById('repoMeta').textContent = m.description || '';
  await loadRepoInfo(id);
  await loadSessions();
}

async function loadRepoInfo(id) {
  const box = document.getElementById('sideRightBody');
  box.innerHTML = '<div class="empty-hint"><span class="spinner"></span> 读取仓库…</div>';
  try {
    const r = await fetch(BASE + 'api/repo-info?repo=' + encodeURIComponent(id), {
      headers: {'X-GitChat-Token': TOKEN}
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status);
    let h = '';
    if (d.shallow) {
      h += `<div class="warn">浅克隆仓库 —— 历史有边界，${esc(d.first_commit_date || '')} 之前的提交看不到。</div>`;
    }
    h += '<div class="card"><h4>概况</h4>';
    h += kv('提交数', d.commit_count);
    h += kv('时间跨度', (d.first_commit_date || '?') + ' → ' + (d.last_commit_date || '?'));
    h += kv('贡献者', d.author_count);
    h += kv('当前分支', d.current_branch);
    h += kv('HEAD', d.head_short || '');
    h += '</div>';
    if ((d.hotspots || []).length) {
      h += '<div class="card"><h4>热点文件 <span class="n">改动最频繁</span></h4>';
      const mx = d.hotspots[0].churn || 1;
      for (const f of d.hotspots) {
        h += `<div class="hot"><span class="p" title="${esc(f.path)}">${esc(f.path)}</span><span class="n">${f.changes}次</span></div>`;
        h += `<div class="bar"><i style="width:${Math.round((f.churn || 0) / mx * 100)}%"></i></div>`;
      }
      h += '</div>';
    }
    if ((d.authors || []).length) {
      h += '<div class="card"><h4>贡献者</h4>';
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
    <div class="sess-item${s.id === SID ? ' active' : ''}" onclick="switchSession('${esc(s.id)}')">
      <div class="t">${esc(s.title || '新对话')}</div>
      <div class="m"><span>${s.msg_count || 0} 条</span>${s.book ? '<span>' + esc(s.book) + '</span>' : ''}</div>
    </div>`).join('');
}

async function newSession() {
  try {
    const d = await api('api/sessions', {method: 'POST', body: {repo: REPO}});
    SID = d.session_id;
    document.getElementById('msgs').innerHTML = '';
    document.getElementById('sessTitle').textContent = '新对话';
    await loadSessions();
  } catch (e) { alert(e.message); }
}

async function switchSession(id) {
  try {
    const d = await api('api/session/' + id);
    SID = id;
    document.getElementById('sessTitle').textContent = d.title || '新对话';
    const box = document.getElementById('msgs');
    box.innerHTML = (d.messages || []).map(m => renderMsg(m)).join('');
    box.scrollTop = box.scrollHeight;
    await loadSessions();
    closeSidebar();   // 手机上选完会话要把抽屉收起来，否则挡住对话
  } catch (e) { alert(e.message); }
}

function renderMsg(m) {
  const isUser = m.role === 'user';
  return `<div class="msg ${isUser ? 'user' : ''}">
    <div class="who">${isUser ? '我' : 'GitChat'}</div>
    <div class="bubble">${md(m.content || '')}</div>${evidenceHtml(m.hits || [])}</div>`;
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
  const box = document.getElementById('msgs');
  box.insertAdjacentHTML('beforeend',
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
  const box = document.getElementById('msgs');
  box.insertAdjacentHTML('beforeend', `<div class="msg user"><div class="who">我</div><div class="bubble">${md(text)}</div></div>`);
  CURRENT_TASK = newTaskId();
  showProgress(CURRENT_TASK);
  box.scrollTop = box.scrollHeight;
  try {
    const d = await api('api/ask', {method: 'POST', body: {
      query: text, session_id: SID, repo: REPO, task_id: CURRENT_TASK
    }});
    SID = d.session_id;
    const ev = evidenceHtml(d.evidence || []);
    const stats = d.agent_stats || {};
    clearProgress();
    const stopped = stats.exit_reason === 'stopped_by_user';
    const ans = stopped ? '（已被你停止）' : (d.answer || '');
    box.insertAdjacentHTML('beforeend',
      `<div class="msg"><div class="who">GitChat</div><div class="bubble">${md(ans)}</div>${ev}` +
      `<div class="hint" style="max-width:820px;margin:6px 0 0"><span>${stats.tool_calls || 0} 次工具调用 · ${d.llm_ms || 0}ms</span></div></div>`);
    document.getElementById('sessTitle').textContent = text.slice(0, 24);
    await loadSessions();
  } catch (e) {
    clearProgress();
    box.insertAdjacentHTML('beforeend',
      `<div class="msg"><div class="who">GitChat</div><div class="err">${esc(e.message)}</div></div>`);
  } finally {
    btn.disabled = false;
    box.scrollTop = box.scrollHeight;
  }
}

init();
</script>
</body>
</html>
"""

INDEX_HTML = _INDEX_HTML

#!/usr/bin/env python3
"""
git_share.py — gitchat 分享页的证据渲染 + 仓库显示名解析。

**为什么不复用 rag-on-book 的 share_page.render_page 默认版**：
  证据形状根本不同 —— 书是「章节 › 小节」（heading_path），代码是
  「commit / file / code」三类卡片（kind + title + meta + detail）。
  强行统一成一个形状会多出一堆 if。

**为什么不复制整个 share_page.py**：
  页面骨架、配色、排版必须跟 rag-on-book 的分享页**完全一样**（用户要求
  "风格完全一样"），所以骨架复用 share_page.render_page，只有证据这一段
  用参数注入换成 git 版本 —— 两边的页面改一次同步生效。

依赖：gitchat → rag-on-book（会话层 + 分享页骨架）。
"""

from __future__ import annotations

import html as _html


def _esc(s: str) -> str:
    return _html.escape(str(s or ""), quote=False)


# 证据卡片左侧色条 —— 跟主应用（git_page.py 的 .ev.commit/.ev.file/.ev.code）一致
_KIND_COLOR = {
    "commit": "var(--purple)",
    "file": "var(--orange)",
    "code": "var(--ok)",
}
_KIND_LABEL = {
    "commit": "COMMIT",
    "file": "FILE",
    "code": "CODE",
}


def hits_html(hits) -> str:
    """git 证据卡片（commit / file / code）—— 形状跟主应用的 .ev 卡片一样。"""
    if not hits:
        return ""
    rows = []
    for h in hits:
        kind = (h.get("kind") or "").strip()
        color = _KIND_COLOR.get(kind, "var(--accent)")
        label = _KIND_LABEL.get(kind, kind or "EV")
        title = h.get("title") or ""
        meta = h.get("meta") or ""
        detail = h.get("detail") or ""
        rows.append(
            f'<li class="ev" style="border-left-color:{color}">'
            f'<span class="k">{_esc(label)}</span>'
            f'<span class="ti">{_esc(title)}</span>'
            + (f'<span class="me">{_esc(meta)}</span>' if meta else "")
            + (f'<span class="dt">{_esc(detail)}</span>' if detail else "")
            + '</li>'
        )
    return (f'<div class="hits"><div class="hits-head">📎 证据 {len(hits)} 条</div>'
            f'<ul class="ev-list">{"".join(rows)}</ul></div>')


# 分享页里的 .ev 卡片样式 —— 跟主应用一致，但排版更适合窄栏
EV_CSS = """
  .hits ul.ev-list { list-style:none; margin:0; padding:0; display:flex; flex-direction:column; gap:5px; }
  .hits ul.ev-list .ev { display:flex; gap:9px; align-items:baseline; font-size:12px;
    background:var(--surface); border:1px solid var(--line-soft); border-left:2px solid var(--accent);
    border-radius:var(--radius-sm); padding:6px 9px; font-family:var(--mono); }
  .hits ul.ev-list .ev .k { font-size:10px; color:var(--fg-faint); text-transform:uppercase;
    letter-spacing:.5px; flex-shrink:0; }
  .hits ul.ev-list .ev .ti { color:var(--fg); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .hits ul.ev-list .ev .me { color:var(--fg-faint); font-size:11px; flex-shrink:0; }
  .hits ul.ev-list .ev .dt { color:var(--fg-dim); font-size:11px; overflow:hidden;
    text-overflow:ellipsis; white-space:nowrap; }
"""

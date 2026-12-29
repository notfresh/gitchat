#!/usr/bin/env python3
"""前端注销逻辑的功能测试（真跑 JS，不是文本匹配）。

背景：gitchat 的 token 通道优先级**高于** cookie 登录态
（后端 users.effective_user() 先看 token 再看 cookie）。
前端每个请求都带 `X-GitChat-Token` → 只要 token 还在，
点多少次「退出登录」后端都认为你是 admin，**注销等于没点**。

修法：TOKEN 改成 let，退出时 clearToken()（清内存 + 清 localStorage），
注销请求也不带 token 头；进页面时把地址栏的 ?token= 抹掉。

这个测试把 git_page.py 里的 <script> 抽出来，用 node + 最小 DOM 替身跑
doLogout()，断言真的清干净了。

需要 node（本机有 /root/.hermes/node/bin/node）。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_PY = os.path.join(HERE, "git_page.py")

HARNESS = r'''
const store = {};
const localStorage = {
  getItem: k => (k in store ? store[k] : null),
  setItem: (k,v) => { store[k] = String(v); },
  removeItem: k => { delete store[k]; },
};
let location_search = '?token=SECRET123';
let reloaded = 0;
const history = { replaceState: (a,b,u) => { location_search = ''; } };
const location = {
  get pathname() { return '/gitchat/'; },
  get search() { return location_search; },
  get href() { return 'http://x/gitchat/' + location_search; },
  reload: () => { reloaded++; },
};
let fetches = [];
async function fetch(url, opts) {
  fetches.push({url, opts});
  return {ok: true, json: async () => ({ok:true}), text: async () => ''};
};
const noop = () => {};
const fakeEl = () => ({
  addEventListener: noop, appendChild: noop, removeChild: noop,
  setAttribute: noop, getAttribute: () => null, style: {},
  classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
  innerHTML: '', textContent: '', value: '', hidden: false, checked: false,
  querySelector: () => null, querySelectorAll: () => [],
  getBoundingClientRect: () => ({x:0,y:0,width:0,height:0}),
  focus: noop, click: noop, remove: noop,
});
globalThis.document = {
  addEventListener: noop, removeEventListener: noop,
  getElementById: () => fakeEl(),
  querySelector: () => fakeEl(),
  querySelectorAll: () => [],
  createElement: () => fakeEl(),
  body: fakeEl(), documentElement: fakeEl(),
};
globalThis.window = globalThis;
globalThis.location = location;
globalThis.localStorage = localStorage;
globalThis.history = history;
globalThis.alert = noop;
globalThis.confirm = () => true;
globalThis.reloaded = 0;
'''

ASSERTIONS = r'''
(async () => {
  const results = [];
  const check = (name, cond) => results.push((cond ? 'PASS' : 'FAIL') + ' | ' + name);

  check('TOKEN 从 ?token= 读到', TOKEN === 'SECRET123');
  check('token 存进 localStorage', localStorage.getItem('gitchat_token') === 'SECRET123');
  check('地址栏的 ?token= 被抹掉', !location.search.includes('token'));

  await doLogout();
  check('退出后 TOKEN 清空', TOKEN === '');
  check('退出后 localStorage 清空', localStorage.getItem('gitchat_token') === null);
  const last = fetches[fetches.length-1];
  check('注销请求不带 token 头',
        !(last.opts && last.opts.headers && last.opts.headers['X-GitChat-Token']));
  check('注销后刷新页面', reloaded === 1);

  console.log(results.join('\n'));
  console.log(results.every(r => r.startsWith('PASS')) ? 'ALL PASS' : 'HAS FAIL');
})();
'''


def _node() -> str | None:
    return shutil.which("node") or shutil.which("nodejs")


def main() -> int:
    node = _node()
    if not node:
        print("  ⊘ 跳过（没装 node）")
        return 0

    html = open(PAGE_PY, encoding="utf-8").read()
    m = re.search(r'_INDEX_HTML = r"""(.*?)"""', html, re.S)
    if not m:
        print("  ✗ 抽不出 _INDEX_HTML")
        return 1
    scripts = re.findall(r"<script>(.*?)</script>", m.group(1), re.S)
    if not scripts:
        print("  ✗ 页面里没有 <script>")
        return 1
    js = "\n".join(scripts)

    tmp = "/tmp/gitchat_logout_test.js"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(HARNESS + js + ASSERTIONS)

    r = subprocess.run([node, tmp], capture_output=True, text=True, timeout=120)
    out = (r.stdout or "") + (r.stderr or "")
    for line in out.strip().split("\n"):
        if line.strip():
            print("  " + line)

    if "ALL PASS" not in out:
        print("  ✗ 注销逻辑测试没过")
        return 1
    return 0


if __name__ == "__main__":
    print("=== 前端注销逻辑测试 ===")
    sys.exit(main())

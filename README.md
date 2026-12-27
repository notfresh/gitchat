# gitchat — 代码考古（git 历史分析）

用 git 历史当证据，回答「这个项目是怎么演化成今天这样的」。

## 定位

- **独立项目**（2026-12-27 立项）：跟 rag-on-book 是兄弟，不是子模块。
- 只做代码/git 分析，**不做读书**。
- 依赖方向：`gitchat → rag-on-book`（会话层）+ `gitchat → minimal-agent-v2`（内核）。
  rag-on-book 与 gitchat 互不依赖。

## 为什么不用语义向量检索

2026-12-27 实测：bge-small-zh-v1.5 检索真代码片段时，rank0/rank1 相似度只差
0.01~0.03（"怎么检索书里的段落" 把 get_client 排在 search 前面），而且它是中文
模型、代码是英文。改用 `git grep`（走 git 索引）：rag-on-book 上 2ms，
hermes-agent-plus 上 939ms，命中精确。

**让模型用关键词（函数名/类名）来搜，比它猜语义可靠得多。**

## 结构

```
gitchat/
  server.py       ← 入口（:84），Flask 路由 + token 鉴权 + 内核装配
  git_data.py     ← 唯一的 git 命令执行点（只读）
  git_tools.py    ← 11 个 agent 工具（register_external 注册）
  git_cache.py    ← 聚合统计缓存（键含 HEAD sha，拉代码自动失效）
  repos.py        ← 仓库白名单
  git_page.py     ← 独立前端页面
  repos/<id>/repo.json   ← 仓库登记表
```

**新增仓库**：在 `repos/<id>/repo.json` 里加个文件，不用改代码。

## 工具（11 个）

| 工具 | 作用 |
|---|---|
| list_repos | 列出可分析仓库 |
| switch_repo | 切换当前仓库 |
| repo_overview | 提交数/时间跨度/贡献者数/浅克隆标记 |
| git_log | 提交历史（作者/关键字/路径/时间过滤） |
| commit_detail | 单提交改了哪些文件、增删行 |
| file_history | 文件演化史（含改名追踪） |
| code_grep | 代码关键词搜索 |
| code_read | 读文件片段 |
| file_symbols | 列文件里的符号 |
| git_authors | 贡献者统计 |
| hotspots | 热点文件（churn） |

## 安全边界

- **模型不能传任意路径** —— git 工具只接受 `repos.py` 白名单里的 repo_id。
- **只跑只读 git 命令** —— 没有 checkout / commit / push / reset。
- **token 鉴权** —— 所有 /api/* 要 `X-GitChat-Token` header 或 `?token=`。

## 跑

```bash
systemctl --user enable --now gitchat.service
curl -H "X-GitChat-Token: __TOKEN__" http://127.0.0.1:84/healthz
```

公网：`http://__PUBLIC_IP__/gitchat/?token=__TOKEN__`

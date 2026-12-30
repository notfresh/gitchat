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
  git_tools.py    ← 13 个 agent 工具（register_external 注册）
  git_cache.py    ← 聚合统计缓存（键含 HEAD sha，拉代码自动失效）
  git_share.py    ← 分享页的 git 证据渲染（commit/file/code 卡片）
  repos.py        ← 仓库白名单
  git_page.py     ← 独立前端页面
  install.sh      ← 新机一键安装
  requirements.txt
  repos/<id>/repo.json   ← 仓库登记表
```

**新增仓库**：在 `repos/<id>/repo.json` 里加个文件，不用改代码。

## 工具（13 个）

| 工具 | 作用 |
|---|---|
| list_repos | 列出可分析仓库 |
| switch_repo | 切换当前仓库 |
| repo_overview | 提交数/时间跨度/贡献者数/浅克隆标记 |
| git_log | 提交历史（作者/关键字/路径/时间过滤，可带 ref） |
| commit_detail | 单提交改了哪些文件、增删行 |
| file_history | 文件演化史（含改名追踪） |
| code_grep | 代码关键词搜索（可带 ref） |
| code_read | 读文件片段（可带 ref） |
| file_symbols | 列文件里的符号 |
| git_authors | 贡献者统计 |
| hotspots | 热点文件（churn） |
| worktree | 分支全貌（tip/日期/是否被占用）+ 现有 worktree 列表 |
| checkout | 切换当前分析的分支（隔离 worktree 模拟，不碰被分析的仓库） |

## 分享 + 会话改名（2026-12-28）

**会话改名/删除** —— 会话行右侧 ✎ / 🗑（桌面 hover 露出，触屏常驻）。
后端复用 rag-on-book 的会话层，前端自己实现。

**分享** —— 点回答右侧的分享图标 → 选择模式勾选要分享的轮次 → 出链接。

| 接口 | 作用 |
|---|---|
| `POST /api/share` | 建快照 `{session_id, message_ids:[...]}` → `{token, url}` |
| `GET /s/<token>` | 只读分享页（**免 token** —— 链接本身就是凭证） |
| `DELETE /api/share/<token>` | 撤销（快照数据保留，只翻权限位） |
| `GET /api/shares/mine` | **我的分享** —— 我创建过的分享（要登录） |
| `GET /api/shares/explore` | **广场** —— 别人分享的好内容（要登录） |

快照语义（跟 rag-on-book 一致）：
- 快照**独立存储** —— 原会话删了分享页照样能看。
- token = sha256(前缀 + 会话id + 排序后的消息id) 前 20 位 → **幂等**，
  同一批轮次重复分享返回同一个链接，不产生垃圾链接。
- 撤销后再分享同一批 → **复活**原记录，不新建。
- 只读：快照生成后没有写入口，分享页不能聊、不能编辑。
- `user_id` 记在**快照上**（不靠 session_id 反查 —— 原会话删了就查不到了）。
  **复活时不换主人** —— admin 分享别人的会话不会把它过户到自己名下。

**我的分享 / 广场**（2026-12-29）：

广场和「我的分享」都是**列表型**内容 —— 跟会话列表同构，所以放**左栏**，
顶栏留给操作型的东西（切仓库/新对话/账号）。

| 入口 | 位置 | 能做什么 |
|---|---|---|
| 会话 / 广场 / 我的分享 | **左栏顶部三个固定 tab** | 点一下左栏原地切换视图 |
| 广场 | 顶栏「✦ 广场」按钮 | 快捷入口（手机上顶栏放不下，从左栏或账号菜单进） |
| 广场 | 空状态引导卡「✦ 去广场看看别人分享的」 | 第一次用的人能看见 |
| 我的分享 | 账号菜单 ▾ | 快捷入口 |

- 左栏标题也跟着切：「会话」→「广场」→「我的分享」。
- 广场只列**未撤销**的；「我的分享」默认也只列未撤销的（`?all=1` 才含已取消的）。
- 两个列表**不含正文**（只有标题/作者/时间），点进去才加载 —— 省带宽。
- 取消分享后链接立即失效（分享页 404），快照数据仍留在库里。
- 点分享行 → **新标签页**打开分享页（读别人的东西跟当前会话是不同上下文）。

**依赖方向**：gitchat → rag-on-book 的 `web.collect_share_snapshot`（挑轮次
规则两边共用一份）、`share_page.render_page`（分享页骨架 + 配色）、
`shares`（快照存储层）。快照库独立：`data/shares.db`。

## 停止 + 进度汇报

内核（minimal-agent-v2）提供两个能力，gitchat 直接接上：

- **进度汇报** —— 任务超过 5 秒（`GITCHAT_PROGRESS_THRESHOLD_S` 可调）自动汇报
  当前动作 / 轮次 / 工具调用数。由内核的**后台 ticker 线程**驱动 ——
  检查点式汇报在一次长请求期间走不到，那样用户会干等 30 秒。
- **主动停止** —— 前端点「停止」→ `/api/stop` → 内核在下一个检查点停下
  （下一轮 / 下一个工具 / 退避等待）。协作式停止：已发出的网络请求收不回来，
  但不会再发起新的。

宿主接口：

| 接口 | 作用 |
|---|---|
| `GET /api/progress` | 拉在跑任务的进度 |
| `POST /api/stop` | 喊停一次运行（body: `{"task_id": "..."}`） |

`task_id` 由**前端生成**并在 ask 请求里带过来 —— ask 是阻塞的，响应回来之前
前端拿不到任何 id，就没法拉进度、也没法喊停。

## 安全边界

- **模型不能传任意路径** —— git 工具只接受 `repos.py` 白名单里的 repo_id。
- **只跑只读 git 命令** —— 没有 commit / push / reset。
  `checkout` 只改 gitchat 自己建的隔离 worktree 的 HEAD 指针，
  **不改被分析的仓库**（详见下节）。
- **token 鉴权** —— 所有 /api/* 要 `X-GitChat-Token` header 或 `?token=`。
  token **必须由环境变量 `GITCHAT_TOKEN` 提供**，代码里没有默认值 ——
  服务跑在公网，源码进公开仓后写死的 token 等于把钥匙挂在门口。
- **被分析的仓库不进本仓** —— 本仓只登记"要分析哪个仓库"，不登记仓库内容。

## 按分支分析（worktree / checkout）

gitchat 能看任意分支，但**绝不碰被分析的仓库**。做法是在 gitchat 自己的
`data/worktrees/<仓库>/analysis` 建一个**隔离 worktree**：

| 手段 | 作用 | 为什么 |
|---|---|---|
| `--no-checkout` | 建 worktree 时不拷文件 | 实测 30009 个文件 = 363MB；no-checkout 只要 **4KB**。gitchat 本来就用 `git show <ref>:<path>` 读文件，不看工作区 |
| `--detach` | 不占分支名 | 主仓库 checkout 在哪个分支都不受影响 |
| `symbolic-ref HEAD` | 改 HEAD 指针切分支 | 普通 `git checkout` 会把文件全拷出来；symbolic-ref 只改指针 |

**主仓库的分支、脏文件、现有 worktree 全部不受影响。** 实测：E2E 走完一轮
checkout，主仓分支不变、脏文件 0、worktree 数 +1。

看别的分支有两种方式：

- **单次查询** —— 工具里带 `ref="main"`（git_log / code_grep / code_read 支持），不改任何状态
- **连续查询** —— 先 `checkout` 切分支，后续调用不带 ref 就以该分支为准

`GITCHAT_WORKTREES_ROOT` 可改 worktree 根目录（默认本仓 `data/worktrees`）。

## 右栏：分支选择 + 项目级缓存（2026-12-29）

右栏顶部「分析分支」是下拉框，选哪个分支，下面的统计就按哪个分支算。

**分支只是读操作的目标，不是硬盘上的 current branch。** 分析走
`git show <ref>:<path>`（读 git 对象），被分析的仓库始终停在它自己的 HEAD 上。
右栏下拉框下面那行小字「只读分析目标 · 不改硬盘上的分支」就是这个意思。

### 分支存哪儿（2026-12-30）

三层，优先级从高到低：

| 层 | 存哪 | 作用范围 |
|---|---|---|
| 1. 显式指定 | URL `?branch=` / 本次请求的 `branch` 参数 | 这一次（且会写进下面两层） |
| 2. 会话分支 | `sessions.branch` | 同一个会话内 |
| 3. 用户偏好 | `user_prefs`（`user_id` × `repo_id`） | **跨会话** —— 新会话默认带出来 |
| 4. 仓库默认 | `origin/HEAD` | 兜底 |

`sessions.branch` 是**会话级**的 —— 换个会话就没了。`user_prefs` 补上了这一段：
用户在这个仓库上次选了哪个分支，新会话直接带出来。**按仓库分别记**（不同仓库
的默认分支不一样），**按用户隔离**（用户 A 的偏好用户 B 读不到）。

**URL 跳转**：`?repo=<id>&branch=<分支>` 直接跳到指定仓库和分支，并**写进会话
和偏好**（用户拍板：2.存）—— 跳过去之后刷新、下次回来还在那个分支。

**模型自己 checkout 也会被记下来** —— 之前 `t_checkout` 只改内存状态，下一句
问话又回到旧分支（用户看到的上下文和实际分析的不一致）。现在 `/api/ask` 结束时
读回 `git_tools.get_current_branch()`，变了就回写会话 + 偏好。

```
GET/POST /api/user-prefs/branch {repo, branch}   # 用户级分支偏好
GET/POST /api/sessions/<sid>/branch               # 会话分支读写
```

**缓存按项目 × 分支分开存**：

| 键 | 含义 |
|---|---|
| `repo_id` | 哪个仓库 |
| `ref` | 哪个分支（空串 = 跟 HEAD 走） |
| `HEAD sha` | 拉了新代码自动失效 |
| `kind` | overview / changes / branchlist |

所以**切到没算过的分支要冷启动一次**（hermes-agent-plus 的 main 分支
8.3 万个提交，要 16 秒），之后这个分支就有自己的缓存了（毫秒级）。

**手动刷新**：右栏 ⟳ 按钮 = 清掉这个仓库这个分支的缓存并重算。

```
GET  /api/repo-info?repo=<id>&ref=<分支>&refresh=1   # 加 refresh=1 就是强制重算
GET  /api/branches?repo=<id>&q=<关键词>              # 分支名列表（q = 子串搜索）
POST /api/cache {repo, ref}                          # 清缓存（ref 留空 = 清该仓库全部）
GET/POST /api/sessions/<sid>/branch                  # 会话分支读写
```

**分支列表默认不含 `upstream/*`** —— hermes-agent-plus 有 3616 个 upstream
分支，全列出来没法用；本地 + origin 只有 18 个。要搜上游分支用 `?q=`。

## 在新机器上装

一条命令（脚本会拉三个仓、装依赖、冒烟测试）：

```bash
git clone https://github.com/notfresh/gitchat.git
cd gitchat && ./install.sh              # 装到 ~/projects/
PREFIX=/opt/apps ./install.sh           # 装到别处
```

装完按脚本打印的那几行 export 走就行。

**手动装**（想看清楚每一步）：

```bash
# 1. 三个仓（gitchat 依赖另外两个）
git clone https://github.com/notfresh/gitchat.git        ~/projects/gitchat
git clone https://github.com/notfresh/mini-hermes-v2.git ~/projects/ragbook-kernel
git clone https://github.com/notfresh/rag-on-book.git   ~/projects/rag-on-book

# 2. 依赖 —— 只有两个
cd ~/projects/gitchat
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 3. 配置
export GITCHAT_TOKEN='你的访问token'            # 必填，代码里没有默认值
export DEEPSEEK_API_KEY='你的DeepSeek key'       # 或写在 ~/.hermes/.env
export GITCHAT_REPOS_ROOT='/你的仓库根目录'      # repo.json 用 ${GITCHAT_REPOS_ROOT} 引用
export RAGBOOK_DIR=~/projects/rag-on-book
export KERNEL_DIR=~/projects/ragbook-kernel

# 4. 起
.venv/bin/python3 server.py                       # 默认 :84，GITCHAT_PORT 改
```

浏览器打开 `http://127.0.0.1:84/?token=你的token`。

### 要准备什么

| 东西 | 说明 |
|---|---|
| Python 3.10+ | 用到 `X \| None` 类型语法 |
| **三个仓** | gitchat + mini-hermes-v2（内核）+ rag-on-book（会话层） |
| **flask + openai** | 就这两个依赖 —— 内核和会话层都是纯标准库 + 自己的模块 |
| **DeepSeek API key** | 问问题要用。`DEEPSEEK_API_KEY` 环境变量，或 `~/.hermes/.env` |
| **一个访问 token** | `GITCHAT_TOKEN` 自己定。源码公开，代码里不写死 |
| **要被分析的 git 仓库** | 放哪都行，在 `repos/<id>/repo.json` 里登记路径 |

**不需要** torch / milvus / embedding 模型 —— 那些是 rag-on-book 索引侧的东西，
gitchat 只读 git 历史，用不上。

### 跑成服务（开机自启）

```ini
# ~/.config/systemd/user/gitchat.service
[Unit]
Description=gitchat 代码考古后端（port 84）
After=network.target

[Service]
Type=simple
WorkingDirectory=%h/projects/gitchat
Environment=KERNEL_DIR=%h/projects/ragbook-kernel
Environment=RAGBOOK_DIR=%h/projects/rag-on-book
Environment=GITCHAT_TOKEN=<你的token>
Environment=GITCHAT_PROGRESS_THRESHOLD_S=5
Environment=GITCHAT_REPOS_ROOT=<你的仓库根目录>
ExecStart=%h/projects/gitchat/.venv/bin/python3 %h/projects/gitchat/server.py
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload && systemctl --user enable --now gitchat.service
```

### 从局域网/公网访问

Flask 自带的 server 只听 `127.0.0.1`。要给别人访问，用 nginx 反代
（记得透传 `X-GitChat-Token`），或者直接改 `server.py` 里的 `app.run(host=...)`。

**分享页 `/s/<token>` 是免 token 的** —— 链接本身就是凭证，给谁谁看。
其他 `/api/*` 都要 token。

## 跑

```bash
# 1. token 必须由环境变量提供（代码里没有默认值）
export GITCHAT_TOKEN='<你的 token>'

# 2. 依赖
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 3. 依赖的兄弟项目（会话层 + Agent 内核）
#    gitchat → rag-on-book（会话层）+ minimal-agent-v2（内核）
export RAGBOOK_DIR=/path/to/rag-on-book
export KERNEL_DIR=/path/to/minimal-agent-v2

# 4. 登录态密钥（**两个应用必须一致**，共用一份 users.db）
export SECRET_KEY='<随机长字符串>'

# 5. 起服务
.venv/bin/python3 server.py          # 默认 :84，端口用 GITCHAT_PORT 改
```

```bash
curl -H "X-GitChat-Token: $GITCHAT_TOKEN" http://127.0.0.1:84/healthz
```

## 用户 + 登录

会话按用户隔离。**用户表跟 rag-on-book 共用一份**（`RAGBOOK_USERS_DB_PATH`
指到 rag-on-book 的 `data/users.db`），所以两个系统同一套账号。

| | 普通用户 | admin |
|---|---|---|
| 看到自己的会话 | ✓ | ✓ |
| 看到别人的会话 | ✗ | ✓ |
| 看到**无归属**的存量会话 | ✗ | ✓ |
| 开自己的对话 | ✓ | ✓ |
| 延续无归属的对话 | ✗ | ✓ |
| 删别人的会话 | ✗ | ✓ |
| 建/删用户 | ✗ | ✓ |

- **user_id 从 1 开始；0 是「无归属」哨兵** —— 存量会话全是 0。
- admin 的会话列表显示**全部**，每行带归属徽章（用户名 / 未归属）。
- **主 token 直通当 admin** —— `GITCHAT_TOKEN` 对就免登录。

首次部署建 admin：

```bash
ADMIN_PASSWORD='<你的密码>' python3 -c "
import sys; sys.path.insert(0, '$RAGBOOK_DIR')
import users; users.ensure_admin()"
```

不设 `ADMIN_PASSWORD` 就随机生成并打印一次（只打印这一次）。

**API**：`POST /api/login` · `POST /api/logout` · `GET /api/me` ·
`GET /api/users` · `POST /api/users` · `DELETE /api/users/<id>`（后三个只有 admin 能用）

## 注册要分析的仓库

在 `repos/<id>/repo.json` 里登记。`path` 支持 `${ENV_VAR}` 引用
（多机部署时仓库根目录不同）：

```json
{
  "id": "hermes-agent-plus",
  "path": "${GITCHAT_REPOS_ROOT}/hermes-agent-plus",
  "display": "hermes-agent-plus",
  "description": "一句话说明"
}
```

被分析的仓库本身**不进本仓**。

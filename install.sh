#!/usr/bin/env bash
# install.sh — 在新机器上装 gitchat。
#
# 三个仓要一起装（gitchat 依赖另外两个）：
#   gitchat         本仓（应用层）
#   mini-hermes-v2  Agent 内核（ConversationLoop / ToolRunner / 停止 / 进度）
#   rag-on-book     会话层 + 分享页骨架（web.py / shares.py / share_page.py）
#
# 用法：
#   ./install.sh                      # 装到 ~/projects/，从 GitHub 拉
#   PREFIX=/opt/apps ./install.sh     # 装到别处
#   ./install.sh --local              # 用本地已有的目录（不 clone）
#
# 装完：
#   export GITCHAT_TOKEN='你的token'
#   export DEEPSEEK_API_KEY='你的key'     # 或者写在 ~/.hermes/.env
#   export GITCHAT_REPOS_ROOT=/你的仓库根目录
#   .venv/bin/python3 server.py
#
# CRLF 会让 bash 报 "invalid option name"（Windows 上 checkout 出来的行尾）。
# 必须在 set 之前跑 —— set 自己那行就带着 \r，一样会炸。
sed -i 's/\r$//' "$0" 2>/dev/null || true

set -eu

PREFIX="${PREFIX:-$HOME/projects}"
GITCHAT_REPO="${GITCHAT_REPO:-https://github.com/notfresh/gitchat.git}"
KERNEL_REPO="${KERNEL_REPO:-https://github.com/notfresh/mini-hermes-v2.git}"
RAGBOOK_REPO="${RAGBOOK_REPO:-https://github.com/notfresh/rag-on-book.git}"

MODE="clone"
if [ "${1:-}" = "--local" ]; then
  MODE="local"
fi

echo "==> 安装到 $PREFIX"
mkdir -p "$PREFIX"

clone_or_use() {
  # $1 = 目标目录名, $2 = repo url, $3 = 本地模式下的候选路径
  local dir="$PREFIX/$1"
  if [ "$MODE" = "local" ]; then
    if [ ! -d "$3" ]; then
      echo "    ✗ 本地模式：找不到 $3" >&2
      exit 1
    fi
    echo "    → 复用本地 $3"
    rm -rf "$dir"
    cp -r "$3" "$dir"
  else
    if [ -d "$dir/.git" ]; then
      echo "    → 已存在，拉取最新"
      git -C "$dir" pull --ff-only
    else
      echo "    → clone $2"
      git clone --depth 1 "$2" "$dir"
    fi
  fi
}

echo "==> 拉三个仓"
clone_or_use gitchat      "$GITCHAT_REPO"  "$PREFIX/gitchat"
clone_or_use ragbook-kernel "$KERNEL_REPO" "$PREFIX/minimal-agent-v2"
clone_or_use rag-on-book  "$RAGBOOK_REPO"  "$PREFIX/rag-on-book"

echo "==> 装 Python 依赖"
cd "$PREFIX/gitchat"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
echo "    ✓ $(.venv/bin/pip list 2>/dev/null | grep -icE 'flask|openai') 个包装好了"

echo "==> 冒烟测试（能不能导入 + 起得来）"
RAGBOOK_DIR="$PREFIX/rag-on-book" \
KERNEL_DIR="$PREFIX/ragbook-kernel" \
GITCHAT_TOKEN="${GITCHAT_TOKEN:-smoke-test-token}" \
.venv/bin/python3 -c "
import server
git = len(server.git_tools.GIT_TOOL_NAMES)
web = len(server.web_search.WEB_TOOL_NAMES)
print('    ✓ 导入成功，工具数:', git + web, '（git', git, '+ 联网', web, '）')
# 联网搜索工具必须真的注册进内核工具表（不然勾选框是摆设）
assert 'web_search' in server._build_tools(True).names(), 'web_search 没进工具表'
assert 'web_search' not in server._build_tools(False).names(), '关闭时不该有 web_search'
print('    ✓ 联网搜索开关生效（开=有 / 关=无）')
" 2>&1 | tail -4

cat <<EOF

装好了。接下来：

  export GITCHAT_TOKEN='你的访问token'          # 必填，代码里没有默认值
  export DEEPSEEK_API_KEY='你的DeepSeek key'     # 或者写在 ~/.hermes/.env
  export GITCHAT_REPOS_ROOT='/你的仓库根目录'    # repo.json 里用 \${GITCHAT_REPOS_ROOT} 引用
  export RAGBOOK_DIR='$PREFIX/rag-on-book'
  export KERNEL_DIR='$PREFIX/ragbook-kernel'

  cd $PREFIX/gitchat && .venv/bin/python3 server.py

然后浏览器打开 http://127.0.0.1:84/?token=你的token

要跑成服务（开机自启）的话，参考 install/systemd 段落，或者直接问 AI 帮你写 unit。
EOF

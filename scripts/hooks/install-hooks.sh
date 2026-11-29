#!/usr/bin/env bash
# =============================================================================
# 安装 ChallengeDaily Git 钩子到当前仓库 .git/hooks/
# -----------------------------------------------------------------------------
# 纪律：不覆盖已有钩子。若 .git/hooks/pre-commit 已存在且不是本仓库自带钩子，
# 先备份为 pre-commit.r19sec.bak.<时间戳>，再安装新钩子；不静默删除旧逻辑。
#
# 用法： bash scripts/hooks/install-hooks.sh
# =============================================================================
set -u

repo_root="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "错误：不在 Git 仓库内"; exit 2; }
git_hooks_dir="$(git rev-parse --git-path hooks)"
src="$repo_root/scripts/hooks/pre-commit"
dst="$git_hooks_dir/pre-commit"

mkdir -p "$git_hooks_dir"

if [ -e "$dst" ]; then
  if grep -q "ChallengeDaily pre-commit 钩子" "$dst" 2>/dev/null; then
    echo "[install-hooks] 已有本仓库 pre-commit 钩子，无需重复安装：$dst"
    exit 0
  fi
  ts="$(date +%Y%m%d%H%M%S)"
  backup="$dst.r19sec.bak.$ts"
  cp -p "$dst" "$backup"
  echo "[install-hooks] 检测到已有钩子，已备份到：$backup"
fi

cp -p "$src" "$dst"
chmod +x "$dst"
echo "[install-hooks] 已安装：$dst"
echo "[install-hooks] 验证： git config --get core.hooksPath （为空即默认 .git/hooks）"
exit 0

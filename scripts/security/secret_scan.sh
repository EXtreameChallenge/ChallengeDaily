#!/usr/bin/env bash
# =============================================================================
# ChallengeDaily - 仓库密钥/凭据扫描器（gitleaks 思路的轻量自研实现）
# -----------------------------------------------------------------------------
# 设计参考（仅借鉴规则分类思路，正则全部为本仓库自写，未复制任何上游代码）：
#   - Gitleaks (MIT)        https://github.com/gitleaks/gitleaks
#     正则规则驱动、pre-commit 低延迟扫描、无在线凭据校验。
#   - TruffleHog (AGPL-3.0) https://github.com/trufflesecurity/trufflehog
#     支持在线验证 800+ 检测器；因 AGPL-3.0 许可不闭源集成，本仓库不内嵌其代码。
#
# 用法：
#   scripts/security/secret_scan.sh --staged   # 扫描暂存区（pre-commit 钩子调用）
#   scripts/security/secret_scan.sh             # 审计模式：扫描已跟踪文件工作区
#
# 退出码：
#   0 = 未发现命中（或仅跳过的文件）
#   1 = 发现疑似密钥/凭据，需人工确认后再提交
#
# 说明：本扫描为前置防线，不替代 CI 服务端扫描；客户端钩子可被 --no-verify 绕过。
# =============================================================================

set -u

# ---- 跳过的文件类型（二进制 / 锁定文件 / 模板示例 / 大体积素材） ----
skip_ext() {
  local f="$1"
  case "${f##*.}" in
    lock|pdf|png|ico|jpg|jpeg|gif|woff|woff2|ttf|otf|eot|map|min|node|tar|gz|zip|lnk)
      return 0 ;;
  esac
  case "$f" in
    *package-lock.json|*yarn.lock|*.min.js|*.min.css|*.map) return 0 ;;
    *.env.example|*/.env.example) return 0 ;;
  esac
  return 1
}

# ---- 占位符/假值判定：命中值明显是示例或空值时放行 ----
is_placeholder() {
  local v="$1"
  local low
  low="$(printf '%s' "$v" | tr 'A-Z' 'a-z')"
  case "$low" in
    *xxxx*|*your_*|*yourapp*|*changeme*|*example*|*dummy*|*placeholder*|\
*none*|*null*|*todo*|*test*|*sample*|*default*) return 0 ;;
  esac
  # 纯短值 / 纯十六进制不足 16 位由正则长度门槛控制
  return 1
}

# ---- 规则表：标签|正则（POSIX ERE） ----
# 每条规则只负责“看起来像凭据”的片段，误报由 is_placeholder 二次过滤。
RULES=(
  "private-key|-----BEGIN [A-Z ]*PRIVATE KEY-----"
  "github-token|(ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}"
  "slack-token|xox[baprs]-[A-Za-z0-9-]{10,}"
  "aws-access-key|AKIA[0-9A-Z]{16}"
  "google-api-key|AIza[0-9A-Za-z_-]{35}"
  "stripe-live-key|sk_live_[0-9a-zA-Z]{16,}"
  "openai-key|sk-[A-Za-z0-9_-]{20,}"
  "bearer-token|Bearer[[:space:]]+[A-Za-z0-9._-]{20,}"
  "basic-auth-url|https?://[^:/@[:space:]]+:[^@[:space:]]+@"
  "secret-assignment|(api[_-]?key|apikey|secret|token|password|passwd|auth_token)[[:space:]]*[:=][[:space:]]*[\"'][A-Za-z0-9/_.\-]{16,}[\"']"
)

SCAN_MODE="${1:-worktree}"
hits=0
scanned=0

scan_file_content() {
  local file="$1" content="$2"
  local rule label regex m line match
  for rule in "${RULES[@]}"; do
    label="${rule%%|*}"
    regex="${rule#*|}"
    while IFS= read -r m; do
      [ -z "$m" ] && continue
      line="${m%%:*}"
      match="${m#*:}"
      if is_placeholder "$match"; then continue; fi
      echo "[BLOCK] $file:$line  [$label] $match"
      hits=$((hits + 1))
    done < <(printf '%s\n' "$content" | grep -nE -o -e "$regex" 2>/dev/null)
  done
}

if [ "$SCAN_MODE" = "--staged" ]; then
  # pre-commit：只扫描即将进入提交的暂存内容（git show :file）
  files="$(git diff --cached --name-only --diff-filter=ACM 2>/dev/null)"
else
  files="$(git ls-files 2>/dev/null)"
fi

for f in $files; do
  [ -z "$f" ] && continue
  if skip_ext "$f"; then continue; fi
  if [ "$SCAN_MODE" = "--staged" ]; then
    content="$(git show ":$f" 2>/dev/null)" || continue
  else
    [ -f "$f" ] || continue
    content="$(cat "$f" 2>/dev/null)" || continue
  fi
  scanned=$((scanned + 1))
  scan_file_content "$f" "$content"
done

echo "[secret-scan] scanned=$scanned files, hits=$hits"
if [ "$hits" -gt 0 ]; then
  echo "[secret-scan] 拦截：检测到疑似密钥/凭据。若为误报，请确认后从暂存区移除或加入白名单说明。"
  exit 1
fi
exit 0

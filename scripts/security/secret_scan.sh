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
    # 测试夹具：专门构造假凭据/假 token 来验证脱敏与安全逻辑，夹具值不是泄漏，
    # 与 .env.example 模板豁免同类；真实密钥若混入夹具仍由人工评审兜底。
    *.test.cjs|*.test.ts|*.test.tsx) return 0 ;;
    # Python 测试夹具（tests/ 下用例），口径同前端测试夹具。
    tests/*.py) return 0 ;;
    # 文档留档：评审报告 / 审计说明 / 话术等 markdown 非运行时文本，示例值非泄漏；
    # 密钥风险由人工评审与 CI 全树扫描兜底。扫描重点放在代码与配置路径。
    *.md) return 0 ;;
    # 文档留档：docs/ 目录下其余非 md 文本
    docs/*) return 0 ;;
  esac
  return 1
}

# ---- 占位符/假值判定：命中值明显是示例或空值时放行 ----
# 口径（返工收紧）：仅整词精确匹配或已知示例前缀放行；不再做子串匹配，
# 避免 "test/none/null" 出现在真实密钥片段内部时被误放行。
is_placeholder() {
  local v="$1" low val
  # 剥离赋值形态的键名前缀（api_key=xxx / token: xxx），只对右侧值判占位；
  # Bearer 等无前缀形态保持原值。再去掉值两侧可选引号。
  val="${v#*=}"
  if [ "$val" = "$v" ]; then val="${v#*:}"; fi
  low="$(printf '%s' "$val" | tr 'A-Z' 'a-z' | tr -d "\"'")"
  # 整词精确匹配
  case "$low" in
    none|null|todo|test|sample|default|dummy|placeholder|changeme|xxxx|yourapp) return 0 ;;
  esac
  # 前缀匹配：示例 / 占位前缀（your_、example、dummy、placeholder、test- 等）
  case "$low" in
    your_*|your-*|example*|dummy*|placeholder*|changeme*|xxxx*|test-*|test_*|sample-*|sample_*) return 0 ;;
  esac
  return 1
}

# ---- 规则表：标签|正则（POSIX ERE） ----
# 每条规则只负责“看起来像凭据”的片段，误报由 is_placeholder 二次过滤。
RULES=(
  "private-key|-----BEGIN [A-Z ]*PRIVATE KEY-----"
  "github-token|(ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}"
  "slack-token|xox[baprs]-[A-Za-z0-9-]{10,}"
  "aws-access-key|AKIA[0-9A-Z]{16}"
  "aws-secret-key|aws_secret_access_key[[:space:]]*[:=][[:space:]]*[\"']?[A-Za-z0-9/+=]{32}[\"']?"
  "aliyun-access-key|LTAI[0-9A-Za-z]{12,}"
  "tencent-secret-id|AKID[0-9A-Za-z]{32,}"
  "google-api-key|AIza[0-9A-Za-z_-]{35}"
  "stripe-live-key|sk_live_[0-9a-zA-Z]{16,}"
  "openai-key|sk-[A-Za-z0-9_-]{20,}"
  "bearer-token|Bearer[[:space:]]+[A-Za-z0-9._-]{20,}"
  "basic-auth-url|https?://[^:/@[:space:]]+:[^@[:space:]]+@"
  "secret-assignment|(api[_-]?key|apikey|secret|token|password|passwd|auth_token)[[:space:]]*[:=][[:space:]]*[\"']?[A-Za-z0-9/_\-]{16,}[\"']?"
  # R20: 手机号形态（带 phone/mobile/tel/手机号 标签），防止幕布账号手机号被提交进仓库；
  # 规则只用正则描述形态，不写真实号码字面量。
  "cn-mobile-phone|(phone|mobile|tel|手机号)[[:space:]]*[:=][[:space:]]*[\"']?1[3-9][0-9]{9}[\"']?"
)

SCAN_MODE="${1:-worktree}"
hits=0
scanned=0
skipped_big=0
# 单文件读取超时兜底（秒）：避免个别大文件 / 慢 fork 卡死整个提交钩子
READ_TIMEOUT=5
# 单文件大小上限（字节，256KB）：超出按非代码大文件跳过并登记
SIZE_LIMIT=262144

# 预拼合并正则：一次 grep 覆盖全部规则；标签分类在 shell 内置正则里判定，
# 避免每规则 fork 一次 grep（Windows 下进程创建开销是主要耗时）。
BIG_RE=""
for _rule in "${RULES[@]}"; do
  _regex="${_rule#*|}"
  if [ -z "$BIG_RE" ]; then BIG_RE="$_regex"; else BIG_RE="$BIG_RE|$_regex"; fi
done

scan_file_content() {
  local file="$1" content="$2"
  local rule label regex m match line line_num=0 trimmed
  while IFS= read -r line; do
    line_num=$((line_num + 1))
    trimmed="${line#"${line%%[![:space:]]*}"}"
    # 跳过纯注释行（JS //、Python/#、块注释 /* 与 *）；行内注释不整行跳过，
    # 同行代码仍参与扫描，避免把尾部注释与真实凭据混在一起时漏扫。
    case "$trimmed" in
      //*|'#'*|'/*'*|'*'*) continue ;;
    esac
    while IFS= read -r m; do
      [ -z "$m" ] && continue
      match="${m#*:}"
      if is_placeholder "$match"; then continue; fi
      # 标签判定：bash 内置正则逐规则匹配，不再 fork 子进程
      for rule in "${RULES[@]}"; do
        label="${rule%%|*}"
        regex="${rule#*|}"
        if [[ "$match" =~ $regex ]]; then
          echo "[BLOCK] $file:$line_num  [$label] $match"
          hits=$((hits + 1))
          break
        fi
      done
    done < <(printf '%s\n' "$line" | grep -nE -o -e "$BIG_RE" 2>/dev/null)
  done <<< "$content"
}

if [ "$SCAN_MODE" = "--staged" ]; then
  # A=added C=copied M=modified R=renamed T=type-changed，覆盖重命名/类型变更文件
  # core.quotepath=false：保留中文/非 ASCII 路径原文，避免转义后 git show 取不到内容
  files="$(git -c core.quotepath=false diff --cached --name-only --diff-filter=ACMRT 2>/dev/null)"
else
  files="$(git -c core.quotepath=false ls-files 2>/dev/null)"
fi

# while+read 逐行处理，兼容含空格 / 中文的路径名（不用 for 分词）
while IFS= read -r f; do
  [ -z "$f" ] && continue
  if skip_ext "$f"; then continue
  fi
  # 大小兜底：超出上限按非代码大文件跳过并登记，不逐行扫描
  if [ "$SCAN_MODE" = "--staged" ]; then
    fsize="$(git cat-file -s ":$f" 2>/dev/null || echo 0)"
  else
    fsize="$(wc -c < "$f" 2>/dev/null || echo 0)"
  fi
  fsize="${fsize:-0}"
  if [ "$fsize" -gt "$SIZE_LIMIT" ]; then
    skipped_big=$((skipped_big + 1))
    continue
  fi
  if [ "$SCAN_MODE" = "--staged" ]; then
    if ! content="$(timeout "$READ_TIMEOUT" git -c core.quotepath=false show ":$f" 2>/dev/null)"; then
      echo "[BLOCK] $f 暂存内容无法读取（fail-closed），请确认文件状态后重试"
      hits=$((hits + 1))
      continue
    fi
  else
    if [ ! -f "$f" ] || ! content="$(timeout "$READ_TIMEOUT" cat "$f" 2>/dev/null)"; then
      echo "[BLOCK] $f 工作区内容无法读取（fail-closed），请确认文件状态后重试"
      hits=$((hits + 1))
      continue
    fi
  fi
  scanned=$((scanned + 1))
  scan_file_content "$f" "$content"
done <<< "$files"

echo "[secret-scan] scanned=$scanned files, skipped_big=$skipped_big, hits=$hits"
if [ "$hits" -gt 0 ]; then
  echo "[secret-scan] 拦截：检测到疑似密钥/凭据。若为误报，请确认后从暂存区移除或加入白名单说明。"
  exit 1
fi
exit 0
